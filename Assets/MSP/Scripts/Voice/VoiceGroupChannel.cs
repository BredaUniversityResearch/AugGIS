using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Net;
using System.Text;
using MSP.Scripts.GisData;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using POV_Unity;
using Unity.Collections;
using Unity.Netcode;
using UnityEngine;
using UnityEngine.Networking;

/// <summary>
/// Routes all voice requests through the session host. Only the host talks to the voice service;
/// group turns and map resets run one at a time on the host so two headsets cannot race or double-upload.
/// </summary>
public class VoiceGroupChannel : NetworkBehaviour
{
	private const int MAX_TURNS = 60;
	private const int HEALTH_TIMEOUT_SECONDS = 5;
	private const string EMPTY_STATE = "{}";

	private const string MSG_SUBMIT_VOICE = "Voice.SubmitVoice";
	private const string MSG_SNAPSHOT = "Voice.Snapshot";
	private const string MSG_GROUP_TURN = "Voice.GroupTurn";
	private const string MSG_PRIVATE_RESPONSE = "Voice.PrivateResponse";

	private static readonly Dictionary<int, string> SCENE_LAYERS = new Dictionary<int, string>
	{
		{ DrawingLayerPayloadProvider.DRAWING_LAYER_ID, DrawingLayerPayloadProvider.DRAWING_LAYER_NAME },
		{ DrawingLayerPayloadProvider.DRAWING_AREAS_LAYER_ID, DrawingLayerPayloadProvider.DRAWING_AREAS_LAYER_NAME },
		{ PlaceableLayerPayloadProvider.PLACEABLE_LAYER_ID, PlaceableLayerPayloadProvider.PLACEABLE_LAYER_NAME }
	};

	[SerializeField]
	private string m_defaultServiceHost = "127.0.0.1";

	[SerializeField]
	private int m_servicePort = 8080;

	[SerializeField]
	private int m_timeoutSeconds = 120;

	public static VoiceGroupChannel Instance { get; private set; }
	public static event Action<VoiceGroupChannel> Spawned;

	public event Action<VoiceGroupSnapshot> SnapshotReceived;
	public event Action<VoiceLoggedTurn> GroupTurnReceived;
	public event Action<VoiceResponse> PrivateResponseReceived;
	public event Action<string> TranscriptReceived;
	public event Action<string> RequestFailed;
	public event Action<VoiceCleared> Cleared;
	public event Action<VoiceHealth, string> HealthReceived;

	public bool IsAvailable => IsSpawned;

	private string m_groupState = EMPTY_STATE;
	private readonly List<VoiceLoggedTurn> m_turns = new List<VoiceLoggedTurn>();
	private VoiceCleared m_cleared = new VoiceCleared();
	private readonly Dictionary<ulong, string> m_privateStates = new Dictionary<ulong, string>();
	private readonly Queue<IEnumerator> m_groupQueue = new Queue<IEnumerator>();
	private bool m_groupBusy;

	private void Awake()
	{
		Instance = this;
	}

	public override void OnNetworkSpawn()
	{
		base.OnNetworkSpawn();
		Instance = this;
		if (IsServer)
		{
			m_groupState = EMPTY_STATE;
			m_turns.Clear();
			m_cleared = new VoiceCleared();
			m_privateStates.Clear();
			m_groupQueue.Clear();
			m_groupBusy = false;
			NetworkManager.OnClientDisconnectCallback += OnClientDisconnected;
			NetworkManager.CustomMessagingManager.RegisterNamedMessageHandler(MSG_SUBMIT_VOICE, OnSubmitVoiceMessage);
		}
		if (IsClient)
		{
			NetworkManager.CustomMessagingManager.RegisterNamedMessageHandler(MSG_SNAPSHOT, OnSnapshotMessage);
			NetworkManager.CustomMessagingManager.RegisterNamedMessageHandler(MSG_GROUP_TURN, OnGroupTurnMessage);
			NetworkManager.CustomMessagingManager.RegisterNamedMessageHandler(MSG_PRIVATE_RESPONSE, OnPrivateResponseMessage);
		}
		Spawned?.Invoke(this);
	}

	public override void OnNetworkDespawn()
	{
		base.OnNetworkDespawn();
		if (NetworkManager != null)
		{
			if (IsServer)
			{
				NetworkManager.OnClientDisconnectCallback -= OnClientDisconnected;
			}
			if (NetworkManager.CustomMessagingManager != null)
			{
				NetworkManager.CustomMessagingManager.UnregisterNamedMessageHandler(MSG_SUBMIT_VOICE);
				NetworkManager.CustomMessagingManager.UnregisterNamedMessageHandler(MSG_SNAPSHOT);
				NetworkManager.CustomMessagingManager.UnregisterNamedMessageHandler(MSG_GROUP_TURN);
				NetworkManager.CustomMessagingManager.UnregisterNamedMessageHandler(MSG_PRIVATE_RESPONSE);
			}
		}
		if (Instance == this)
		{
			Instance = null;
		}
	}

	private void OnClientDisconnected(ulong a_clientId)
	{
		m_privateStates.Remove(a_clientId);
	}

	public void SubmitVoice(byte[] a_wav, bool a_isGroup, string a_speaker)
	{
		byte[] wav = a_wav ?? Array.Empty<byte>();
		string speaker = a_speaker ?? "";
		if (IsServer)
		{
			HandleSubmitVoice(NetworkManager.LocalClientId, wav, a_isGroup, speaker);
			return;
		}

		byte[] speakerBytes = Encoding.UTF8.GetBytes(speaker);
		int size = sizeof(int) + wav.Length + sizeof(byte) + sizeof(int) + speakerBytes.Length + 16;
		using (FastBufferWriter writer = new FastBufferWriter(size, Allocator.Temp))
		{
			writer.WriteValueSafe(wav.Length);
			if (wav.Length > 0)
			{
				writer.WriteBytesSafe(wav, wav.Length);
			}
			writer.WriteValueSafe((byte)(a_isGroup ? 1 : 0));
			writer.WriteValueSafe(speakerBytes.Length);
			if (speakerBytes.Length > 0)
			{
				writer.WriteBytesSafe(speakerBytes, speakerBytes.Length);
			}
			NetworkManager.CustomMessagingManager.SendNamedMessage(
				MSG_SUBMIT_VOICE,
				NetworkManager.ServerClientId,
				writer,
				NetworkDelivery.ReliableFragmentedSequenced);
		}
	}

	private void OnSubmitVoiceMessage(ulong a_senderClientId, FastBufferReader a_reader)
	{
		if (!IsServer)
		{
			return;
		}
		a_reader.ReadValueSafe(out int wavLength);
		byte[] wav = wavLength > 0 ? new byte[wavLength] : Array.Empty<byte>();
		if (wavLength > 0)
		{
			a_reader.ReadBytesSafe(ref wav, wavLength);
		}
		a_reader.ReadValueSafe(out byte isGroupByte);
		a_reader.ReadValueSafe(out int speakerLength);
		string speaker = "";
		if (speakerLength > 0)
		{
			byte[] speakerBytes = new byte[speakerLength];
			a_reader.ReadBytesSafe(ref speakerBytes, speakerLength);
			speaker = Encoding.UTF8.GetString(speakerBytes);
		}
		HandleSubmitVoice(a_senderClientId, wav, isGroupByte != 0, speaker);
	}

	private void HandleSubmitVoice(ulong a_senderId, byte[] a_wav, bool a_isGroup, string a_speaker)
	{
		if (a_isGroup)
		{
			EnqueueGroupWork(RunVoiceTurn(a_wav, true, a_speaker, a_senderId));
		}
		else
		{
			StartCoroutine(RunVoiceTurn(a_wav, false, a_speaker, a_senderId));
		}
	}

	private void SendJsonToClient(string a_messageName, ulong a_targetClientId, string a_json, Action<string> a_localHandler)
	{
		if (!IsClientConnected(a_targetClientId))
		{
			return;
		}
		if (a_targetClientId == NetworkManager.LocalClientId)
		{
			a_localHandler?.Invoke(a_json);
			return;
		}
		byte[] bytes = Encoding.UTF8.GetBytes(a_json ?? "");
		using (FastBufferWriter writer = new FastBufferWriter(sizeof(int) + bytes.Length + 16, Allocator.Temp))
		{
			writer.WriteValueSafe(bytes.Length);
			if (bytes.Length > 0)
			{
				writer.WriteBytesSafe(bytes, bytes.Length);
			}
			NetworkManager.CustomMessagingManager.SendNamedMessage(
				a_messageName,
				a_targetClientId,
				writer,
				NetworkDelivery.ReliableFragmentedSequenced);
		}
	}

	private void SendJsonToAllClients(string a_messageName, string a_json, Action<string> a_localHandler)
	{
		if (!IsSpawned || NetworkManager == null)
		{
			return;
		}
		if (IsClient)
		{
			a_localHandler?.Invoke(a_json);
		}
		List<ulong> remoteClients = new List<ulong>();
		foreach (ulong clientId in NetworkManager.ConnectedClientsIds)
		{
			if (!IsClient || clientId != NetworkManager.LocalClientId)
			{
				remoteClients.Add(clientId);
			}
		}
		if (remoteClients.Count == 0)
		{
			return;
		}
		byte[] bytes = Encoding.UTF8.GetBytes(a_json ?? "");
		using (FastBufferWriter writer = new FastBufferWriter(sizeof(int) + bytes.Length + 16, Allocator.Temp))
		{
			writer.WriteValueSafe(bytes.Length);
			if (bytes.Length > 0)
			{
				writer.WriteBytesSafe(bytes, bytes.Length);
			}
			NetworkManager.CustomMessagingManager.SendNamedMessage(
				a_messageName,
				remoteClients,
				writer,
				NetworkDelivery.ReliableFragmentedSequenced);
		}
	}

	private static string ReadJson(FastBufferReader a_reader)
	{
		a_reader.ReadValueSafe(out int length);
		if (length <= 0)
		{
			return "";
		}
		byte[] bytes = new byte[length];
		a_reader.ReadBytesSafe(ref bytes, length);
		return Encoding.UTF8.GetString(bytes);
	}

	private void OnSnapshotMessage(ulong a_senderClientId, FastBufferReader a_reader)
	{
		DeliverSnapshot(ReadJson(a_reader));
	}

	private void OnGroupTurnMessage(ulong a_senderClientId, FastBufferReader a_reader)
	{
		DeliverGroupTurn(ReadJson(a_reader));
	}

	private void OnPrivateResponseMessage(ulong a_senderClientId, FastBufferReader a_reader)
	{
		DeliverPrivateResponse(ReadJson(a_reader));
	}

	private void DeliverSnapshot(string a_json)
	{
		VoiceGroupSnapshot snapshot = Deserialize<VoiceGroupSnapshot>(a_json);
		if (snapshot != null)
		{
			SnapshotReceived?.Invoke(snapshot);
		}
	}

	private void DeliverGroupTurn(string a_json)
	{
		VoiceLoggedTurn turn = Deserialize<VoiceLoggedTurn>(a_json);
		if (turn != null)
		{
			GroupTurnReceived?.Invoke(turn);
		}
	}

	private void DeliverPrivateResponse(string a_json)
	{
		VoiceResponse response = Deserialize<VoiceResponse>(a_json);
		if (response != null)
		{
			PrivateResponseReceived?.Invoke(response);
		}
	}

	public void RequestSnapshot()
	{
		RequestSnapshotServerRpc();
	}

	public void ClearChat(bool a_isGroup, string a_speaker)
	{
		ClearChatServerRpc(a_isGroup, a_speaker ?? "");
	}

	public void NoteMapReset(string a_speaker)
	{
		NoteMapResetServerRpc(a_speaker ?? "");
	}

	public void RequestHealth()
	{
		RequestHealthServerRpc();
	}

	[Rpc(SendTo.Server, RequireOwnership = false)]
	private void RequestSnapshotServerRpc(RpcParams a_rpcParams = default)
	{
		ulong senderId = a_rpcParams.Receive.SenderClientId;
		VoiceGroupSnapshot snapshot = new VoiceGroupSnapshot();
		snapshot.epoch = m_cleared.epoch;
		snapshot.cleared_by = m_cleared.cleared_by;
		snapshot.cleared_at = m_cleared.cleared_at;
		snapshot.turns = new List<VoiceLoggedTurn>(m_turns);

		string json = JsonConvert.SerializeObject(snapshot);
		SendJsonToClient(MSG_SNAPSHOT, senderId, json, DeliverSnapshot);
	}

	[Rpc(SendTo.Server, RequireOwnership = false)]
	private void ClearChatServerRpc(bool a_isGroup, string a_speaker, RpcParams a_rpcParams = default)
	{
		ulong senderId = a_rpcParams.Receive.SenderClientId;
		if (!a_isGroup)
		{
			m_privateStates.Remove(senderId);
			return;
		}

		string speaker = a_speaker;
		if (string.IsNullOrWhiteSpace(speaker))
		{
			speaker = "Someone";
		}

		VoiceCleared cleared = new VoiceCleared();
		cleared.epoch = m_cleared.epoch + 1;
		cleared.cleared_by = speaker;
		cleared.cleared_at = DateTime.Now.ToString("HH:mm");
		m_cleared = cleared;
		m_groupState = EMPTY_STATE;
		m_turns.Clear();

		ClearedClientRpc(JsonConvert.SerializeObject(cleared));
	}

	[Rpc(SendTo.Server, RequireOwnership = false)]
	private void NoteMapResetServerRpc(string a_speaker, RpcParams a_rpcParams = default)
	{
		ulong senderId = a_rpcParams.Receive.SenderClientId;
		EnqueueGroupWork(RunMapReset(a_speaker, senderId));
	}

	[Rpc(SendTo.Server, RequireOwnership = false)]
	private void RequestHealthServerRpc(RpcParams a_rpcParams = default)
	{
		ulong senderId = a_rpcParams.Receive.SenderClientId;
		StartCoroutine(RunHealthCheck(senderId));
	}

	private void EnqueueGroupWork(IEnumerator a_work)
	{
		m_groupQueue.Enqueue(a_work);
		if (!m_groupBusy)
		{
			StartCoroutine(DrainGroupQueue());
		}
	}

	private IEnumerator DrainGroupQueue()
	{
		m_groupBusy = true;
		try
		{
			while (m_groupQueue.Count > 0)
			{
				IEnumerator next = m_groupQueue.Dequeue();
				yield return StartCoroutine(next);
			}
		}
		finally
		{
			m_groupBusy = false;
		}
	}

	private bool IsClientConnected(ulong a_clientId)
	{
		return IsSpawned && NetworkManager != null && NetworkManager.ConnectedClients.ContainsKey(a_clientId);
	}

	private IEnumerator RunVoiceTurn(byte[] a_wav, bool a_isGroup, string a_speaker, ulong a_senderId)
	{
		int epochAtStart = m_cleared.epoch;
		string state = m_groupState;
		if (!a_isGroup)
		{
			if (!m_privateStates.TryGetValue(a_senderId, out state))
			{
				state = EMPTY_STATE;
			}
		}

		List<ALayer> commandable;
		WWWForm form;
		try
		{
			commandable = VoiceLayerCommands.CommandableLayers();
			form = new WWWForm();
			form.AddBinaryData("audio", a_wav, "sentence.wav", "audio/wav");
			form.AddField("table", BuildTableJson(commandable));
			form.AddField("conversation", state);
			string mode = a_isGroup ? VoiceWords.MODE_GROUP : VoiceWords.MODE_PRIVATE;
			form.AddField("mode", mode);
			form.AddField("speaker", a_speaker);
			string region = SessionRegion();
			if (region != null)
			{
				form.AddField("region", region);
			}
			form.AddField("session_host", HostLanAddress());
		}
		catch (Exception exception)
		{
			Debug.LogException(exception);
			SendFailure(a_senderId, "The session host could not prepare that voice request.");
			yield break;
		}

		string url = $"{ServiceBaseUrl}/voice";
		VoiceResponse response;
		string newState;

		using (UnityWebRequest request = UnityWebRequest.Post(url, form))
		{
			request.timeout = m_timeoutSeconds;
			yield return request.SendWebRequest();

			if (!IsSpawned)
			{
				yield break;
			}

			bool connectionProblem = request.result == UnityWebRequest.Result.ConnectionError
				|| request.result == UnityWebRequest.Result.DataProcessingError;
			if (connectionProblem)
			{
				SendFailure(a_senderId, "The voice service did not answer. Please try again.");
				yield break;
			}

			try
			{
				string text = request.downloadHandler.text;
				response = VoiceResponse.FromJson(text);
				newState = StateOf(JObject.Parse(text));
			}
			catch (Exception)
			{
				SendFailure(a_senderId, "The voice service returned an unreadable answer.");
				yield break;
			}

			if (!string.IsNullOrWhiteSpace(response.transcript) && IsClientConnected(a_senderId))
			{
				TranscriptClientRpc(response.transcript, RpcTarget.Single(a_senderId, RpcTargetUse.Temp));
			}

			if (request.result != UnityWebRequest.Result.Success)
			{
				string reason = response.error;
				if (string.IsNullOrEmpty(reason))
				{
					reason = "the voice service could not handle that request";
				}
				SendFailure(a_senderId, $"Voice service error: {reason}");
				yield break;
			}
		}

		bool heardNothing = string.IsNullOrWhiteSpace(response.transcript);
		if (!a_isGroup || heardNothing)
		{
			if (!a_isGroup && !heardNothing && IsClientConnected(a_senderId))
			{
				m_privateStates[a_senderId] = newState;
			}
			SendJsonToClient(MSG_PRIVATE_RESPONSE, a_senderId, JsonConvert.SerializeObject(response), DeliverPrivateResponse);
			yield break;
		}

		if (m_cleared.epoch != epochAtStart)
		{
			SendFailure(a_senderId, "The group chat was cleared while that sentence was running.");
			yield break;
		}

		string applied = VoiceLayerCommands.NOTHING_APPLIED;
		try
		{
			if (response.IsWaitingForYesOrNo)
			{
				applied = "nothing yet, waiting for a yes or no";
			}
			else
			{
				applied = VoiceLayerCommands.Apply(response, commandable);
			}
		}
		catch (Exception exception)
		{
			Debug.LogException(exception);
			applied = "failed to apply map commands";
		}

		m_groupState = newState;
		VoiceLoggedTurn logged = new VoiceLoggedTurn();
		logged.turn = response.turn;
		logged.speaker = response.speaker;
		logged.sender_client_id = a_senderId;
		logged.at = DateTime.Now.ToString("HH:mm");
		logged.applied = applied;
		logged.response = response;

		AddLoggedTurn(logged);
		SendJsonToAllClients(MSG_GROUP_TURN, JsonConvert.SerializeObject(logged), DeliverGroupTurn);
	}

	private IEnumerator RunMapReset(string a_speaker, ulong a_senderId)
	{
		int epochAtStart = m_cleared.epoch;
		string payload;
		try
		{
			JObject body = new JObject();
			body["state"] = JObject.Parse(m_groupState);
			body["speaker"] = a_speaker;
			payload = body.ToString(Formatting.None);
		}
		catch (Exception exception)
		{
			Debug.LogException(exception);
			SendFailure(a_senderId, "The map was reset, but the group chat state could not be read.");
			yield break;
		}

		string url = $"{ServiceBaseUrl}/map-reset";
		using (UnityWebRequest request = UnityWebRequest.Post(url, payload, "application/json"))
		{
			request.timeout = m_timeoutSeconds;
			yield return request.SendWebRequest();

			if (!IsSpawned)
			{
				yield break;
			}

			if (request.result != UnityWebRequest.Result.Success)
			{
				SendFailure(a_senderId, "The map was reset, but the voice service did not answer.");
				yield break;
			}

			VoiceResponse response;
			string newState;
			try
			{
				JObject answer = JObject.Parse(request.downloadHandler.text);
				response = VoiceResponse.FromJson(answer["response"].ToString(Formatting.None));
				newState = StateOf(answer);
			}
			catch (Exception)
			{
				SendFailure(a_senderId, "The map was reset, but the voice service answer was unreadable.");
				yield break;
			}

			if (m_cleared.epoch != epochAtStart)
			{
				yield break;
			}

			m_groupState = newState;
			VoiceLoggedTurn logged = new VoiceLoggedTurn();
			logged.turn = response.turn;
			logged.speaker = response.speaker;
			logged.sender_client_id = a_senderId;
			logged.at = DateTime.Now.ToString("HH:mm");
			logged.applied = VoiceLayerCommands.NOTHING_APPLIED;
			logged.response = response;

			AddLoggedTurn(logged);
			SendJsonToAllClients(MSG_GROUP_TURN, JsonConvert.SerializeObject(logged), DeliverGroupTurn);
		}
	}

	private IEnumerator RunHealthCheck(ulong a_senderId)
	{
		string url = $"{ServiceBaseUrl}/health";
		using (UnityWebRequest request = UnityWebRequest.Get(url))
		{
			request.timeout = HEALTH_TIMEOUT_SECONDS;
			yield return request.SendWebRequest();

			if (!IsClientConnected(a_senderId))
			{
				yield break;
			}

			if (request.result != UnityWebRequest.Result.Success)
			{
				HealthClientRpc("", "Voice service unreachable", RpcTarget.Single(a_senderId, RpcTargetUse.Temp));
				yield break;
			}

			string json = request.downloadHandler.text;
			try
			{
				JsonConvert.DeserializeObject<VoiceHealth>(json);
			}
			catch (Exception)
			{
				HealthClientRpc("", "Voice service unreadable", RpcTarget.Single(a_senderId, RpcTargetUse.Temp));
				yield break;
			}

			HealthClientRpc(json ?? "", "", RpcTarget.Single(a_senderId, RpcTargetUse.Temp));
		}
	}

	private void AddLoggedTurn(VoiceLoggedTurn a_turn)
	{
		m_turns.Add(a_turn);
		if (m_turns.Count > MAX_TURNS)
		{
			m_turns.RemoveAt(0);
		}
	}

	private void SendFailure(ulong a_senderId, string a_message)
	{
		if (IsClientConnected(a_senderId))
		{
			RequestFailedClientRpc(a_message ?? "Voice request failed.", RpcTarget.Single(a_senderId, RpcTargetUse.Temp));
		}
	}

	[Rpc(SendTo.SpecifiedInParams)]
	private void TranscriptClientRpc(string a_transcript, RpcParams a_rpcParams = default)
	{
		TranscriptReceived?.Invoke(a_transcript);
	}

	[Rpc(SendTo.SpecifiedInParams)]
	private void RequestFailedClientRpc(string a_message, RpcParams a_rpcParams = default)
	{
		RequestFailed?.Invoke(a_message);
	}

	[Rpc(SendTo.Everyone)]
	private void ClearedClientRpc(string a_json)
	{
		VoiceCleared cleared = Deserialize<VoiceCleared>(a_json);
		if (cleared != null)
		{
			Cleared?.Invoke(cleared);
		}
	}

	[Rpc(SendTo.SpecifiedInParams)]
	private void HealthClientRpc(string a_healthJson, string a_error, RpcParams a_rpcParams = default)
	{
		VoiceHealth health = null;
		if (!string.IsNullOrEmpty(a_healthJson))
		{
			health = Deserialize<VoiceHealth>(a_healthJson);
		}
		HealthReceived?.Invoke(health, a_error);
	}

	private string ServiceBaseUrl
	{
		get
		{
			string host = VoiceHelperAddress.Saved;
			if (host.Length == 0)
			{
				host = m_defaultServiceHost;
			}
			return $"http://{host}:{m_servicePort}";
		}
	}

	private static string HostLanAddress()
	{
		if (SessionManager.Instance == null)
		{
			return "";
		}
		IPAddress address = SessionManager.Instance.GetLocalIPAdress();
		if (address == null)
		{
			return "";
		}
		return address.ToString();
	}

	private static string BuildTableJson(List<ALayer> a_layers)
	{
		HashSet<string> shownNames = new HashSet<string>(VoiceLayerCommands.ShownNames(a_layers));
		WorldManager worldManager = null;
		if (SessionManager.Instance != null)
		{
			worldManager = SessionManager.Instance.WorldManager;
		}

		JArray table = new JArray();
		foreach (ALayer layer in a_layers)
		{
			string displayName = VoiceLayerCommands.DisplayName(layer);
			JObject entry = new JObject();
			entry["id"] = layer.LayerId;
			entry["name"] = displayName;
			entry["shown"] = shownNames.Contains(displayName);
			entry["types"] = VoiceLayerCommands.TypesWithColours(layer);
			table.Add(entry);
		}

		foreach (KeyValuePair<int, string> sceneLayer in SCENE_LAYERS)
		{
			JObject entry = new JObject();
			entry["id"] = sceneLayer.Key;
			entry["name"] = sceneLayer.Value;
			entry["scene"] = true;
			if (worldManager != null)
			{
				entry["types"] = worldManager.GetSceneLayerTypes(sceneLayer.Key);
			}
			else
			{
				entry["types"] = new JArray();
			}
			table.Add(entry);
		}

		return table.ToString(Formatting.None);
	}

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
			numbers.Add(corner.ToString("F0", CultureInfo.InvariantCulture));
		}
		return string.Join(",", numbers);
	}

	private static string StateOf(JObject a_answer)
	{
		JToken state = a_answer["state"];
		if (state == null || state.Type != JTokenType.Object)
		{
			return EMPTY_STATE;
		}
		return state.ToString(Formatting.None);
	}

	private static T Deserialize<T>(string a_json) where T : class
	{
		try
		{
			JsonSerializerSettings settings = new JsonSerializerSettings();
			settings.NullValueHandling = NullValueHandling.Ignore;
			return JsonConvert.DeserializeObject<T>(a_json, settings);
		}
		catch (JsonException e)
		{
			Debug.LogWarning($"[Voice] Unreadable message: {e.Message}");
			return null;
		}
	}
}
