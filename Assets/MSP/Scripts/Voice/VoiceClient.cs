using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Net;
using System.Net.Sockets;
using Newtonsoft.Json;
using MSP.Scripts.GisData;
using Newtonsoft.Json.Linq;
using POV_Unity;
using Unity.Netcode;
using Unity.Netcode.Transports.UTP;
using UnityEngine;
using UnityEngine.Networking;

/// <summary>
/// Sends each finished recording to the interface (<c>http://host:8080/voice</c>) together with the
/// session's layer names and the chat's conversation state, and raises the answer.
///
/// The helper keeps no conversation: every sentence carries the state the last answer gave, and the answer
/// gives the new one. This headset keeps its private chat's state. The group chat's is kept by the session
/// host (VoiceGroupChannel): before a group sentence it is fetched from the host, and after the answer the
/// new state goes back with the turn, which the host then shows on every headset. When two people speak at
/// once the host keeps the first; the second is sent again as text on top of it.
/// The interface host is the machine the session was joined from; the inspector value is the fallback.
/// </summary>
[RequireComponent(typeof(VoiceRecorder))]
public class VoiceClient : MonoBehaviour
{
	[SerializeField]
	private string m_defaultInterfaceHost = "127.0.0.1";

	[SerializeField]
	private int m_interfacePort = 8080;

	private const int HEALTH_TIMEOUT_SECONDS = 5;
	// How long the session host may take to send the group chat, or to confirm it kept a turn.
	private const float HOST_TIMEOUT_SECONDS = 8f;
	private const string EMPTY_STATE = "{}";
	// The name a player has before typing one in the main menu (LocalPlayerSessionDataSO).
	private const string UNSET_PLAYER_NAME = "Name";

	// A search takes about 6 seconds alone and about 12 with 8 people asking at once, and a download
	// of a big layer group adds about 20 more.
	[SerializeField]
	private int m_timeoutSeconds = 120;

	public event Action<string> TranscriptReceived;
	public event Action<VoiceResponse> ResponseReceived;
	public event Action<string> Failed;
	public event Action<string> HealthChecked;

	// The whole answer of a health check, for the panel's sources; null when the interface did not answer.
	public event Action<VoiceHealth> HealthReceived;

	// This headset's map reset, written into the group chat as a turn.
	public event Action<VoiceResponse> MapResetNoted;
	// A map reset note or a clear that did not go through, with the line for the panel.
	public event Action<string> RequestFailed;

	// The line Export data ends with: where the files went, or why nothing was exported.
	public event Action<string> ExportFinished;

	/// <summary>Which chat the next recording is sent to.</summary>
	public EVoiceChat Chat { get; set; } = EVoiceChat.Group;

	/// <summary>The session host's group chat, which the panel also listens to; null outside SessionScene.</summary>
	public VoiceGroupChannel Group
	{
		get { return m_group; }
	}

	private VoiceRecorder m_recorder;
	private VoiceGroupChannel m_group;
	private string m_privateState = EMPTY_STATE;
	// The group chat's state as this headset last had it, used only when the host does not answer.
	private string m_lastGroupState = EMPTY_STATE;

	// Filled by the channel's events while a coroutine waits for them.
	private bool m_snapshotArrived;
	private string m_snapshotState = EMPTY_STATE;
	private string m_keptPutId;
	private string m_rejectedPutId;

	private void Awake()
	{
		m_recorder = GetComponent<VoiceRecorder>();
		m_group = FindAnyObjectByType<VoiceGroupChannel>();
	}

	private void OnEnable()
	{
		m_recorder.ClipReady += OnClipReady;
		if (m_group != null)
		{
			m_group.SnapshotReceived += OnSnapshot;
			m_group.TurnReceived += OnGroupTurn;
			m_group.PutRejected += OnPutRejected;
			m_group.Cleared += OnGroupCleared;
		}
	}

	private void OnDisable()
	{
		m_recorder.ClipReady -= OnClipReady;
		if (m_group != null)
		{
			m_group.SnapshotReceived -= OnSnapshot;
			m_group.TurnReceived -= OnGroupTurn;
			m_group.PutRejected -= OnPutRejected;
			m_group.Cleared -= OnGroupCleared;
		}

		// Unity stops this object's coroutines when it is switched off, so a request under way never
		// reaches its end. Without this the recorder would wait for that answer forever.
		m_recorder.NotifySendComplete();
	}

	private void OnClipReady(byte[] a_wav)
	{
		StartCoroutine(SendSentence(a_wav, null, Chat, true));
	}

	/// <summary>
	/// The name the others see beside this headset's sentences: the name typed in the main menu, or
	/// "Headset 2" (by join order) when none was typed.
	/// </summary>
	public static string SpeakerName()
	{
		NetworkManager network = NetworkManager.Singleton;
		bool inSession = network != null && network.IsConnectedClient;
		if (!inSession)
		{
			return SystemInfo.deviceName;
		}

		SessionUserManager users = null;
		if (SessionManager.Instance != null)
		{
			users = SessionManager.Instance.SessionUserManager;
		}
		if (users == null)
		{
			return $"Headset {network.LocalClientId}";
		}
		for (int index = 0; index < users.ConnectedPlayerCount; index++)
		{
			SessionConnectedPlayerData player = users.GetConnectedPlayerDataAtIndex(index);
			if (player.clientID != network.LocalClientId)
			{
				continue;
			}
			string name = player.playerName.ToString().Trim();
			bool hasName = name.Length > 0 && name != UNSET_PLAYER_NAME;
			if (hasName)
			{
				return name;
			}
			return $"Headset {index + 1}";
		}
		return $"Headset {network.LocalClientId}";
	}

	private string InterfaceHost
	{
		get
		{
			// A headset that hosts has no voice helper of its own, so a typed address comes first.
			string typedAddress = VoiceHelperAddress.Saved;
			if (typedAddress.Length > 0)
			{
				return typedAddress;
			}

			string sessionAddress = SessionAddress();
			if (IsRemoteAddress(sessionAddress))
			{
				return sessionAddress;
			}
			return m_defaultInterfaceHost;
		}
	}

	/// <summary>
	/// Asks the interface which of its services are up and raises <see cref="HealthChecked"/> with one
	/// line for the panel.
	/// </summary>
	public void CheckHealth()
	{
		StartCoroutine(RequestHealth());
	}

	private IEnumerator RequestHealth()
	{
		string url = $"http://{InterfaceHost}:{m_interfacePort}/health";

		using (UnityWebRequest request = UnityWebRequest.Get(url))
		{
			request.timeout = HEALTH_TIMEOUT_SECONDS;
			yield return request.SendWebRequest();

			if (request.result != UnityWebRequest.Result.Success)
			{
				HealthChecked?.Invoke($"No answer from {InterfaceHost}:{m_interfacePort}");
				HealthReceived?.Invoke(null);
				yield break;
			}

			VoiceHealth health;
			try
			{
				health = JsonConvert.DeserializeObject<VoiceHealth>(request.downloadHandler.text);
			}
			catch (Exception)
			{
				HealthChecked?.Invoke($"Unreadable answer from {InterfaceHost}:{m_interfacePort}");
				HealthReceived?.Invoke(null);
				yield break;
			}

			HealthChecked?.Invoke($"interface {health.interfaceState}, speech {health.whisper}, search {health.search}");
			HealthReceived?.Invoke(health);
		}
	}

	/// <summary>Forgets the private conversation, so its next sentence starts a new one.</summary>
	public void ClearPrivateChat()
	{
		m_privateState = EMPTY_STATE;
	}

	/// <summary>Asks the session host to empty the group chat for everyone; it answers through Group.Cleared.</summary>
	public void ClearGroupChat()
	{
		if (m_group == null || !m_group.IsAvailable)
		{
			RequestFailed?.Invoke("There is no session host to clear the group chat on.");
			return;
		}
		m_group.Clear(SpeakerName());
	}

	/// <summary>
	/// Writes into the group chat that this headset put the map back as the session started, so the others
	/// see it and the model stops offering to undo older changes. Raises <see cref="MapResetNoted"/>, or
	/// <see cref="RequestFailed"/>; the map itself has already been reset by then.
	/// </summary>
	public void NoteMapReset()
	{
		StartCoroutine(SendMapReset(true));
	}

	private void OnSnapshot(VoiceGroupSnapshot a_snapshot)
	{
		m_snapshotState = a_snapshot.state;
		m_snapshotArrived = true;
	}

	private void OnGroupTurn(VoiceLoggedTurn a_turn)
	{
		m_keptPutId = a_turn.put_id;
	}

	private void OnPutRejected(string a_putId)
	{
		m_rejectedPutId = a_putId;
	}

	private void OnGroupCleared(VoiceCleared a_cleared)
	{
		m_lastGroupState = EMPTY_STATE;
	}

	// Asks the host for the group chat and waits for it. Afterwards m_snapshotArrived says whether it came.
	private IEnumerator FetchGroupState()
	{
		m_snapshotArrived = false;
		if (m_group == null || !m_group.IsAvailable)
		{
			yield break;
		}
		m_group.RequestSnapshot();
		float giveUpAt = Time.realtimeSinceStartup + HOST_TIMEOUT_SECONDS;
		while (!m_snapshotArrived && Time.realtimeSinceStartup < giveUpAt)
		{
			yield return null;
		}
	}

	// Hands the host a turn and waits until it is kept or refused. Afterwards a_outcome[0] is "kept",
	// "rejected" or "no answer".
	private IEnumerator PutGroupTurn(int a_baseTurn, string a_state, VoiceLoggedTurn a_turn, string[] a_outcome)
	{
		m_keptPutId = null;
		m_rejectedPutId = null;
		string putId = m_group.Put(a_baseTurn, a_state, a_turn);
		float giveUpAt = Time.realtimeSinceStartup + HOST_TIMEOUT_SECONDS;
		a_outcome[0] = "no answer";
		while (Time.realtimeSinceStartup < giveUpAt)
		{
			if (m_keptPutId == putId)
			{
				a_outcome[0] = "kept";
				yield break;
			}
			if (m_rejectedPutId == putId)
			{
				a_outcome[0] = "rejected";
				yield break;
			}
			yield return null;
		}
	}

	private static VoiceLoggedTurn LoggedTurn(VoiceResponse a_response)
	{
		VoiceLoggedTurn turn = new VoiceLoggedTurn();
		turn.turn = a_response.turn;
		turn.speaker = a_response.speaker;
		turn.at = DateTime.Now.ToString("HH:mm");
		turn.response = a_response;
		return turn;
	}

	// The "state" of an answer as compact JSON text, or "{}" when it has none.
	private static string StateOf(JObject a_answer)
	{
		JToken state = a_answer["state"];
		if (state == null || state.Type != JTokenType.Object)
		{
			return EMPTY_STATE;
		}
		return state.ToString(Formatting.None);
	}

	/// <summary>
	/// The loaded map's region as "minx,miny,maxx,maxy" in EPSG:3035, from the config this headset
	/// imported, or null before a config is loaded.
	/// </summary>
	private static string SessionRegion()
	{
		ImportedConfigRoot config = ImportedConfigRoot.Instance;
		if (config == null || !config.ImportComplete)
		{
			return null;
		}

		Vector2 bottomLeft = config.AreaCornerBL;
		Vector2 topRight = config.AreaCornerTR;
		float[] corners = { bottomLeft.x, bottomLeft.y, topRight.x, topRight.y };
		List<string> numbers = new List<string>();
		foreach (float corner in corners)
		{
			// Whole metres, and a "." never a "," whatever language the headset is set to.
			numbers.Add(corner.ToString("F0", CultureInfo.InvariantCulture));
		}
		return string.Join(",", numbers);
	}

	/// <summary>
	/// Asks the interface to write every layer on the table into its exports folder. The interface reads the
	/// layers from the session host's layer API itself; <see cref="ExportFinished"/> carries the line for the panel.
	/// </summary>
	public void ExportTable()
	{
		StartCoroutine(RequestExport());
	}

	private IEnumerator RequestExport()
	{
		List<ALayer> layers = new List<ALayer>();
		if (LayerManager.Instance != null)
		{
			layers.AddRange(LayerManager.Instance.AllLayers);
		}

		WWWForm form = new WWWForm();
		form.AddField("session_host", SessionHostForHelper());
		form.AddField("table", TableJson(layers));
		string url = $"http://{InterfaceHost}:{m_interfacePort}/export";

		using (UnityWebRequest request = UnityWebRequest.Post(url, form))
		{
			request.timeout = m_timeoutSeconds;
			yield return request.SendWebRequest();

			bool neverAnswered = request.result == UnityWebRequest.Result.ConnectionError;
			if (neverAnswered)
			{
				ExportFinished?.Invoke($"Nothing exported: no answer from {url}.");
				yield break;
			}

			string line = $"Export answered HTTP {request.responseCode}.";
			try
			{
				JObject answer = JObject.Parse(request.downloadHandler.text);
				string answerLine = answer.Value<string>("line");
				if (!string.IsNullOrEmpty(answerLine))
				{
					line = answerLine;
				}
			}
			catch (Exception)
			{
				// Not JSON: the status line above is all there is to say.
			}
			ExportFinished?.Invoke(line);
		}
	}

	// Layers the host serves from the scene instead of its database: the pen drawings (lines, and closed areas) and
	// the placed tools. They are not in the layer menu, so they are added by id, and the helper reads their shapes
	// from the host like any other table layer. A new layer of this kind needs a line here.
	private static readonly Dictionary<int, string> SCENE_LAYERS = new Dictionary<int, string>
	{
		{ DrawingLayerPayloadProvider.DRAWING_LAYER_ID, DrawingLayerPayloadProvider.DRAWING_LAYER_NAME },
		{ DrawingLayerPayloadProvider.DRAWING_AREAS_LAYER_ID, DrawingLayerPayloadProvider.DRAWING_AREAS_LAYER_NAME },
		{ PlaceableLayerPayloadProvider.PLACEABLE_LAYER_ID, PlaceableLayerPayloadProvider.PLACEABLE_LAYER_NAME }
	};

	// The layers with their ids in the host's database, under the names the helper knows them by, and their types
	// with the colour each shows now, for a colour change and its undo. The scene layers come last, without types.
	private static string TableJson(List<ALayer> a_layers)
	{
		JArray table = new JArray();
		foreach (ALayer layer in a_layers)
		{
			JObject entry = new JObject();
			entry["id"] = layer.LayerId;
			entry["name"] = VoiceLayerCommands.DisplayName(layer);
			entry["types"] = VoiceLayerCommands.TypesWithColours(layer);
			table.Add(entry);
		}
		foreach (KeyValuePair<int, string> sceneLayer in SCENE_LAYERS)
		{
			JObject entry = new JObject();
			entry["id"] = sceneLayer.Key;
			entry["name"] = sceneLayer.Value;
			entry["types"] = new JArray();
			table.Add(entry);
		}
		return table.ToString(Formatting.None);
	}

	// The names a sentence may use: the commandable layers, and the scene layers so they can be measured.
	private static List<string> LayerNames(List<ALayer> a_layers)
	{
		List<string> names = VoiceLayerCommands.Names(a_layers);
		names.AddRange(SCENE_LAYERS.Values);
		return names;
	}

	// The session host's IP as the helper can reach it: the joined host, or this machine's own LAN address when
	// it is the host itself. Empty when neither is known; the helper then tries its Docker host.
	private static string SessionHostForHelper()
	{
		string sessionAddress = SessionAddress();
		if (IsRemoteAddress(sessionAddress))
		{
			return sessionAddress;
		}
		return LocalNetworkAddress();
	}

	// Connecting a UDP socket sends nothing; it only makes the system pick the network card it would use.
	private static string LocalNetworkAddress()
	{
		try
		{
			using (Socket socket = new Socket(AddressFamily.InterNetwork, SocketType.Dgram, ProtocolType.Udp))
			{
				socket.Connect("10.255.255.255", 1);
				IPEndPoint endPoint = socket.LocalEndPoint as IPEndPoint;
				if (endPoint == null)
				{
					return "";
				}
				return endPoint.Address.ToString();
			}
		}
		catch (Exception)
		{
			return "";
		}
	}

	// The IP the session was created or joined with, or null when no session is running.
	private static string SessionAddress()
	{
		if (NetworkManager.Singleton == null)
		{
			return null;
		}
		UnityTransport transport = NetworkManager.Singleton.GetComponent<UnityTransport>();
		if (transport == null)
		{
			return null;
		}
		return transport.ConnectionData.Address;
	}

	// "Any" (0.0.0.0) and loopback (127.x) both mean the session runs on this machine, not on a remote host.
	private static bool IsRemoteAddress(string a_address)
	{
		if (string.IsNullOrEmpty(a_address))
		{
			return false;
		}
		bool isAny = a_address == "0.0.0.0";
		bool isLoopback = a_address.StartsWith("127.");
		return !isAny && !isLoopback;
	}

	// One sentence: the WAV, or a_text for a sentence sent again after the host kept someone else's first.
	// a_mayRetry is false on that second try, so two clashes in a row end as a failure, not a loop.
	private IEnumerator SendSentence(byte[] a_wav, string a_text, EVoiceChat a_chat, bool a_mayRetry)
	{
		bool isGroup = a_chat == EVoiceChat.Group;
		string state = m_privateState;
		bool isShared = false;
		if (isGroup)
		{
			yield return FetchGroupState();
			isShared = m_snapshotArrived;
			state = m_lastGroupState;
			if (isShared)
			{
				state = m_snapshotState;
			}
		}
		int baseTurn = VoiceGroupChannel.TurnOf(state);

		// The layer names travel with the sentence: the interface only lets a command name one of these.
		WWWForm form = new WWWForm();
		if (a_wav != null)
		{
			form.AddBinaryData("audio", a_wav, "sentence.wav", "audio/wav");
		}
		else
		{
			form.AddField("text", a_text);
		}
		List<ALayer> layers = VoiceLayerCommands.CommandableLayers();
		form.AddField("layers", JsonConvert.SerializeObject(LayerNames(layers)));
		// Which of them are on, so an undo puts back the real earlier state.
		form.AddField("shown", JsonConvert.SerializeObject(VoiceLayerCommands.ShownNames(layers)));
		form.AddField("conversation", state);
		string mode = VoiceWords.MODE_PRIVATE;
		if (isGroup)
		{
			mode = VoiceWords.MODE_GROUP;
		}
		form.AddField("mode", mode);
		form.AddField("speaker", SpeakerName());
		// A spoken download is cut to this region. Without it the interface uses its default region.
		string region = SessionRegion();
		if (region != null)
		{
			form.AddField("region", region);
		}
		// The helper puts downloads on this host's map and measures the table's own layers through its layer API.
		form.AddField("session_host", SessionHostForHelper());
		form.AddField("table", TableJson(layers));

		string url = $"http://{InterfaceHost}:{m_interfacePort}/voice";
		float startTime = Time.realtimeSinceStartup;
		VoiceResponse response;
		string newState;

		using (UnityWebRequest request = UnityWebRequest.Post(url, form))
		{
			request.timeout = m_timeoutSeconds;
			yield return request.SendWebRequest();

			float seconds = Time.realtimeSinceStartup - startTime;
			bool neverAnswered = request.result == UnityWebRequest.Result.ConnectionError;
			bool brokenAnswer = request.result == UnityWebRequest.Result.DataProcessingError;
			if (neverAnswered || brokenAnswer)
			{
				Fail(DescribeNoAnswer(request, url, seconds));
				yield break;
			}

			try
			{
				string text = request.downloadHandler.text;
				response = VoiceResponse.FromJson(text);
				newState = StateOf(JObject.Parse(text));
			}
			catch (Exception e)
			{
				Fail($"The interface answered with something unreadable (HTTP {request.responseCode}): {e.Message}");
				yield break;
			}

			if (!string.IsNullOrWhiteSpace(response.transcript))
			{
				TranscriptReceived?.Invoke(response.transcript);
			}

			if (request.result != UnityWebRequest.Result.Success)
			{
				// 400 and 503 carry a JSON body with the reason, and a 503 after speech-to-text carries the transcript.
				string reason = response.error;
				if (string.IsNullOrEmpty(reason))
				{
					reason = "no reason given";
				}
				Fail($"The interface refused (HTTP {request.responseCode}): {reason}");
				yield break;
			}
		}

		bool heardNothing = string.IsNullOrWhiteSpace(response.transcript);
		if (!isGroup || heardNothing)
		{
			if (!isGroup && !heardNothing)
			{
				m_privateState = newState;
			}
			Finish(response);
			yield break;
		}

		m_lastGroupState = newState;
		if (!isShared)
		{
			response.reply = $"{response.reply}\n(The session host did not answer, so this turn was not shared with the group.)";
			Finish(response);
			yield break;
		}

		string[] outcome = new string[1];
		yield return PutGroupTurn(baseTurn, newState, LoggedTurn(response), outcome);
		if (outcome[0] == "rejected" && a_mayRetry)
		{
			// Someone else's turn was kept first; the same words go again, on top of it.
			StartCoroutine(SendSentence(null, response.transcript, a_chat, false));
			yield break;
		}
		if (outcome[0] == "rejected")
		{
			Fail("Two people spoke at the same moment twice in a row, so this was not kept. Say it again.");
			yield break;
		}
		if (outcome[0] == "no answer")
		{
			response.reply = $"{response.reply}\n(The session host did not confirm it kept this turn.)";
		}
		Finish(response);
	}

	private IEnumerator SendMapReset(bool a_mayRetry)
	{
		yield return FetchGroupState();
		bool isShared = m_snapshotArrived;
		string state = m_lastGroupState;
		if (isShared)
		{
			state = m_snapshotState;
		}
		int baseTurn = VoiceGroupChannel.TurnOf(state);

		JObject body = new JObject();
		body["state"] = JObject.Parse(state);
		body["speaker"] = SpeakerName();
		string url = $"http://{InterfaceHost}:{m_interfacePort}/map-reset";
		VoiceResponse response;
		string newState;

		using (UnityWebRequest request = UnityWebRequest.Post(url, body.ToString(Formatting.None), "application/json"))
		{
			request.timeout = HEALTH_TIMEOUT_SECONDS;
			yield return request.SendWebRequest();
			if (request.result != UnityWebRequest.Result.Success)
			{
				RequestFailed?.Invoke($"The map was reset, but the helper did not answer, so the chat does not know ({request.error}).");
				yield break;
			}
			try
			{
				JObject answer = JObject.Parse(request.downloadHandler.text);
				response = VoiceResponse.FromJson(answer["response"].ToString(Formatting.None));
				newState = StateOf(answer);
			}
			catch (Exception)
			{
				RequestFailed?.Invoke("The map was reset, but the helper's answer was unreadable, so the chat does not know.");
				yield break;
			}
		}

		m_lastGroupState = newState;
		if (!isShared)
		{
			MapResetNoted?.Invoke(response);
			yield break;
		}
		string[] outcome = new string[1];
		yield return PutGroupTurn(baseTurn, newState, LoggedTurn(response), outcome);
		if (outcome[0] == "rejected" && a_mayRetry)
		{
			StartCoroutine(SendMapReset(false));
			yield break;
		}
		MapResetNoted?.Invoke(response);
	}

	private void Finish(VoiceResponse a_response)
	{
		m_recorder.NotifySendComplete();
		ResponseReceived?.Invoke(a_response);
	}

	// UnityWebRequest reports a timeout, a refused connection and an unknown host all as ConnectionError,
	// and they need different fixes, so the panel says which one it was.
	private string DescribeNoAnswer(UnityWebRequest a_request, string a_url, float a_seconds)
	{
		string error = a_request.error;
		if (string.IsNullOrEmpty(error))
		{
			error = "unknown error";
		}

		if (error.Contains("timeout"))
		{
			return $"No answer after {a_seconds:F0}s from {a_url}. It may be slow or blocked, try again.";
		}
		if (error.Contains("Cannot connect"))
		{
			return $"Nothing is listening at {a_url}. Are the voice containers running, and is port {m_interfacePort} open in the firewall?";
		}
		if (error.Contains("Cannot resolve"))
		{
			return $"The address in {a_url} does not exist.";
		}
		return $"No answer from {a_url}: {error}";
	}

	private void Fail(string a_message)
	{
		Debug.LogWarning($"[Voice] {a_message}");
		m_recorder.NotifySendComplete();
		Failed?.Invoke(a_message);
	}
}
