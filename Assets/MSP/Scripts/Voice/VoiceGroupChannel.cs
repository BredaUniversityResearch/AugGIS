using System;
using System.Collections.Generic;
using System.Text;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using Unity.Collections;
using Unity.Netcode;
using UnityEngine;

/// <summary>
/// The group chat's one copy, kept by the session host, and the way headsets reach it. The helper keeps no
/// conversation, so the host holds the group chat's state (what the helper needs with each sentence) and its
/// turns (what the panels show). A headset asks for both before it speaks, sends back the new state with the
/// turn it said, and the host passes that turn to every headset; a late joiner gets them all. The chat ends
/// with the session, since the host keeps it in memory.
///
/// Messages are Netcode named messages split into chunks, as NetworkDataMessenger sends a config, because a
/// state of a long chat is far bigger than one message may be. Named messages need no NetworkObject, so this
/// is a plain component that runs on the host and on every headset.
/// </summary>
public class VoiceGroupChannel : MonoBehaviour
{
	private const string MESSAGE_GET = "VoiceGroup.Get";
	private const string MESSAGE_PUT = "VoiceGroup.Put";
	private const string MESSAGE_CLEAR = "VoiceGroup.Clear";
	private const string MESSAGE_SNAPSHOT = "VoiceGroup.Snapshot";
	private const string MESSAGE_TURN = "VoiceGroup.Turn";
	private const string MESSAGE_CLEARED = "VoiceGroup.Cleared";
	private const string MESSAGE_REJECTED = "VoiceGroup.Rejected";

	private static readonly string[] MESSAGE_NAMES =
	{
		MESSAGE_GET, MESSAGE_PUT, MESSAGE_CLEAR, MESSAGE_SNAPSHOT, MESSAGE_TURN, MESSAGE_CLEARED, MESSAGE_REJECTED
	};

	private const int CHUNK_SIZE = 1024;
	// Four ints in front of each chunk: transfer, index, count and the whole message's length.
	private const int HEADER_SIZE = 16;
	// The most turns the host keeps for the panels; the state the helper needs is kept whole.
	private const int MAX_TURNS = 60;
	private const string EMPTY_STATE = "{}";

	/// <summary>The host sent the whole group chat, after <see cref="RequestSnapshot"/>.</summary>
	public event Action<VoiceGroupSnapshot> SnapshotReceived;

	/// <summary>A turn someone said in the group chat, this headset included, now kept by the host.</summary>
	public event Action<VoiceLoggedTurn> TurnReceived;

	/// <summary>Someone cleared the group chat.</summary>
	public event Action<VoiceCleared> Cleared;

	/// <summary>The host refused a turn because another was said first; the put id it refused.</summary>
	public event Action<string> PutRejected;

	// The host's copy.
	private string m_state = EMPTY_STATE;
	private List<VoiceLoggedTurn> m_turns = new List<VoiceLoggedTurn>();
	private VoiceCleared m_cleared = new VoiceCleared();

	// Chunks still arriving, by sender and message name.
	private Dictionary<string, Incoming> m_incoming = new Dictionary<string, Incoming>();
	private int m_nextTransfer;
	private bool m_isRegistered;

	private class Incoming
	{
		public int transfer;
		public byte[] data;
		public int received;
		public int count;
	}

	/// <summary>Whether there is a session host to reach.</summary>
	public bool IsAvailable
	{
		get
		{
			NetworkManager network = NetworkManager.Singleton;
			return network != null && network.IsListening && (network.IsConnectedClient || network.IsServer);
		}
	}

	// Handlers can only be registered once Netcode runs, and are dropped when it shuts down.
	private void Update()
	{
		NetworkManager network = NetworkManager.Singleton;
		bool isRunning = network != null && network.IsListening && network.CustomMessagingManager != null;
		if (isRunning && !m_isRegistered)
		{
			Register(network.CustomMessagingManager);
		}
		if (!isRunning && m_isRegistered)
		{
			m_isRegistered = false;
			m_incoming.Clear();
		}
	}

	private void OnDestroy()
	{
		NetworkManager network = NetworkManager.Singleton;
		if (!m_isRegistered || network == null || network.CustomMessagingManager == null)
		{
			return;
		}
		foreach (string name in MESSAGE_NAMES)
		{
			network.CustomMessagingManager.UnregisterNamedMessageHandler(name);
		}
	}

	private void Register(CustomMessagingManager a_messaging)
	{
		foreach (string name in MESSAGE_NAMES)
		{
			string captured = name;
			a_messaging.RegisterNamedMessageHandler(name, (a_sender, a_reader) => OnChunk(captured, a_sender, a_reader));
		}
		m_isRegistered = true;
		m_state = EMPTY_STATE;
		m_turns.Clear();
		m_cleared = new VoiceCleared();
	}

	/// <summary>Asks the host for the whole group chat; it arrives as <see cref="SnapshotReceived"/>.</summary>
	public void RequestSnapshot()
	{
		Deliver(MESSAGE_GET, NetworkManager.ServerClientId, "{}");
	}

	/// <summary>
	/// Sends the host the group chat's new state with the turn that made it. The host keeps it only when the
	/// state it holds is still at a_baseTurn; otherwise someone spoke first and <see cref="PutRejected"/> is raised.
	/// </summary>
	/// <returns>The put's id, which comes back on the turn or the refusal.</returns>
	public string Put(int a_baseTurn, string a_state, VoiceLoggedTurn a_turn)
	{
		VoicePut put = new VoicePut();
		put.put_id = Guid.NewGuid().ToString("N");
		put.base_turn = a_baseTurn;
		put.state = a_state;
		a_turn.put_id = put.put_id;
		put.turn = a_turn;
		Deliver(MESSAGE_PUT, NetworkManager.ServerClientId, JsonConvert.SerializeObject(put));
		return put.put_id;
	}

	/// <summary>Asks the host to empty the group chat for everyone, naming who cleared it.</summary>
	public void Clear(string a_speaker)
	{
		Dictionary<string, string> body = new Dictionary<string, string>();
		body["speaker"] = a_speaker;
		Deliver(MESSAGE_CLEAR, NetworkManager.ServerClientId, JsonConvert.SerializeObject(body));
	}

	/// <summary>The turn a group chat state is at: the helper writes it as "turn"; 0 for a new chat.</summary>
	public static int TurnOf(string a_state)
	{
		if (string.IsNullOrEmpty(a_state))
		{
			return 0;
		}
		JObject state;
		try
		{
			state = JObject.Parse(a_state);
		}
		catch (JsonException)
		{
			return 0;
		}
		JToken turn = state["turn"];
		if (turn == null || turn.Type != JTokenType.Integer)
		{
			return 0;
		}
		return turn.Value<int>();
	}

	private void OnHostReceived(string a_name, ulong a_sender, string a_json)
	{
		switch (a_name)
		{
			case MESSAGE_GET:
				Deliver(MESSAGE_SNAPSHOT, a_sender, JsonConvert.SerializeObject(Snapshot()));
				break;
			case MESSAGE_PUT:
				HostPut(a_sender, a_json);
				break;
			case MESSAGE_CLEAR:
				HostClear(a_json);
				break;
		}
	}

	private VoiceGroupSnapshot Snapshot()
	{
		VoiceGroupSnapshot snapshot = new VoiceGroupSnapshot();
		snapshot.epoch = m_cleared.epoch;
		snapshot.cleared_by = m_cleared.cleared_by;
		snapshot.cleared_at = m_cleared.cleared_at;
		snapshot.state = m_state;
		snapshot.turns = new List<VoiceLoggedTurn>(m_turns);
		return snapshot;
	}

	private void HostPut(ulong a_sender, string a_json)
	{
		VoicePut put = JsonConvert.DeserializeObject<VoicePut>(a_json);
		if (put == null || put.turn == null)
		{
			return;
		}
		if (put.base_turn != TurnOf(m_state))
		{
			Deliver(MESSAGE_REJECTED, a_sender, JsonConvert.SerializeObject(put.put_id));
			return;
		}

		m_state = put.state;
		m_turns.Add(put.turn);
		if (m_turns.Count > MAX_TURNS)
		{
			m_turns.RemoveAt(0);
		}
		DeliverToAll(MESSAGE_TURN, JsonConvert.SerializeObject(put.turn));
	}

	private void HostClear(string a_json)
	{
		Dictionary<string, string> body = JsonConvert.DeserializeObject<Dictionary<string, string>>(a_json);
		string speaker = "Someone";
		if (body != null && body.ContainsKey("speaker") && !string.IsNullOrWhiteSpace(body["speaker"]))
		{
			speaker = body["speaker"];
		}

		VoiceCleared cleared = new VoiceCleared();
		cleared.epoch = m_cleared.epoch + 1;
		cleared.cleared_by = speaker;
		cleared.cleared_at = DateTime.Now.ToString("HH:mm");
		m_cleared = cleared;
		m_state = EMPTY_STATE;
		m_turns.Clear();
		DeliverToAll(MESSAGE_CLEARED, JsonConvert.SerializeObject(cleared));
	}

	private void OnHeadsetReceived(string a_name, string a_json)
	{
		JsonSerializerSettings settings = new JsonSerializerSettings();
		settings.NullValueHandling = NullValueHandling.Ignore;
		switch (a_name)
		{
			case MESSAGE_SNAPSHOT:
				SnapshotReceived?.Invoke(JsonConvert.DeserializeObject<VoiceGroupSnapshot>(a_json, settings));
				break;
			case MESSAGE_TURN:
				TurnReceived?.Invoke(JsonConvert.DeserializeObject<VoiceLoggedTurn>(a_json, settings));
				break;
			case MESSAGE_CLEARED:
				Cleared?.Invoke(JsonConvert.DeserializeObject<VoiceCleared>(a_json, settings));
				break;
			case MESSAGE_REJECTED:
				PutRejected?.Invoke(JsonConvert.DeserializeObject<string>(a_json));
				break;
		}
	}

	private void Received(string a_name, ulong a_sender, string a_json)
	{
		bool isForHost = a_name == MESSAGE_GET || a_name == MESSAGE_PUT || a_name == MESSAGE_CLEAR;
		try
		{
			if (isForHost)
			{
				if (NetworkManager.Singleton.IsServer)
				{
					OnHostReceived(a_name, a_sender, a_json);
				}
				return;
			}
			OnHeadsetReceived(a_name, a_json);
		}
		catch (JsonException e)
		{
			Debug.LogWarning($"[Voice] Unreadable group chat message {a_name}: {e.Message}");
		}
	}

	private void DeliverToAll(string a_name, string a_json)
	{
		foreach (ulong clientId in NetworkManager.Singleton.ConnectedClientsIds)
		{
			Deliver(a_name, clientId, a_json);
		}
	}

	// A message to this machine itself (a host speaking to its own server part) is handed over directly,
	// because Netcode does not send a named message to the sender.
	private void Deliver(string a_name, ulong a_target, string a_json)
	{
		NetworkManager network = NetworkManager.Singleton;
		if (network == null || !network.IsListening)
		{
			return;
		}
		if (a_target == network.LocalClientId)
		{
			Received(a_name, a_target, a_json);
			return;
		}

		byte[] data = Encoding.UTF8.GetBytes(a_json);
		int count = Mathf.Max(1, Mathf.CeilToInt(data.Length / (float)CHUNK_SIZE));
		int transfer = m_nextTransfer;
		m_nextTransfer++;
		for (int index = 0; index < count; index++)
		{
			int start = index * CHUNK_SIZE;
			int length = Mathf.Min(CHUNK_SIZE, data.Length - start);
			using (FastBufferWriter writer = new FastBufferWriter(HEADER_SIZE + CHUNK_SIZE + 8, Allocator.Temp))
			{
				writer.WriteValueSafe(transfer);
				writer.WriteValueSafe(index);
				writer.WriteValueSafe(count);
				writer.WriteValueSafe(data.Length);
				writer.WriteBytesSafe(data, length, start);
				network.CustomMessagingManager.SendNamedMessage(a_name, a_target, writer, NetworkDelivery.ReliableSequenced);
			}
		}
	}

	// Chunks of one message arrive in order (ReliableSequenced), so each is copied to its place and the
	// message is read once the last one is in.
	private void OnChunk(string a_name, ulong a_sender, FastBufferReader a_reader)
	{
		a_reader.ReadValueSafe(out int transfer);
		a_reader.ReadValueSafe(out int index);
		a_reader.ReadValueSafe(out int count);
		a_reader.ReadValueSafe(out int total);

		string key = $"{a_sender}/{a_name}";
		bool isNew = !m_incoming.ContainsKey(key) || m_incoming[key].transfer != transfer;
		if (isNew)
		{
			Incoming started = new Incoming();
			started.transfer = transfer;
			started.data = new byte[total];
			started.count = count;
			m_incoming[key] = started;
		}
		Incoming incoming = m_incoming[key];

		int start = index * CHUNK_SIZE;
		int length = Mathf.Min(CHUNK_SIZE, total - start);
		byte[] chunk = new byte[length];
		a_reader.ReadBytesSafe(ref chunk, length);
		Buffer.BlockCopy(chunk, 0, incoming.data, start, length);
		incoming.received++;

		if (incoming.received < incoming.count)
		{
			return;
		}
		m_incoming.Remove(key);
		Received(a_name, a_sender, Encoding.UTF8.GetString(incoming.data));
	}
}
