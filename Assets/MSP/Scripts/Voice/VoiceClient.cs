using System;
using Unity.Netcode;
using UnityEngine;

/// <summary>
/// Connects the local headset's VoiceRecorder and VoiceMenu to the session host's VoiceGroupChannel.
/// </summary>
[RequireComponent(typeof(VoiceRecorder))]
public class VoiceClient : MonoBehaviour
{
	private const string UNSET_PLAYER_NAME = "Name";

	public event Action<string> TranscriptReceived;
	public event Action<VoiceLoggedTurn> GroupTurnReceived;
	public event Action<VoiceResponse> PrivateResponseReceived;
	public event Action<string> Failed;
	public event Action<VoiceHealth, string> HealthReceived;
	public event Action<VoiceGroupSnapshot> GroupSnapshotReceived;
	public event Action<VoiceCleared> GroupCleared;
	public event Action ChannelReady;

	public EVoiceChat Chat { get; set; } = EVoiceChat.Group;
	public bool IsChannelReady => EnsureChannel();

	private VoiceRecorder m_recorder;
	private VoiceGroupChannel m_channel;
	private bool m_waitingForReply;

	private void Awake()
	{
		m_recorder = GetComponent<VoiceRecorder>();
	}

	private void OnEnable()
	{
		m_recorder.ClipReady += OnClipReady;
		VoiceGroupChannel.Spawned += OnChannelSpawned;
		BindChannel();
	}

	private void OnDisable()
	{
		m_recorder.ClipReady -= OnClipReady;
		VoiceGroupChannel.Spawned -= OnChannelSpawned;
		UnbindChannel();
		m_waitingForReply = false;
		m_recorder.NotifySendComplete();
	}

	private void OnChannelSpawned(VoiceGroupChannel a_channel)
	{
		BindChannel();
		ChannelReady?.Invoke();
	}

	private bool EnsureChannel()
	{
		if (m_channel == null)
		{
			BindChannel();
		}
		return m_channel != null && m_channel.IsAvailable;
	}

	private void BindChannel()
	{
		VoiceGroupChannel channel = VoiceGroupChannel.Instance;
		if (channel == null || channel == m_channel)
		{
			return;
		}
		UnbindChannel();
		m_channel = channel;
		m_channel.SnapshotReceived += OnSnapshot;
		m_channel.GroupTurnReceived += OnGroupTurn;
		m_channel.PrivateResponseReceived += OnPrivateResponse;
		m_channel.TranscriptReceived += OnTranscript;
		m_channel.RequestFailed += OnRequestFailed;
		m_channel.Cleared += OnCleared;
		m_channel.HealthReceived += OnHealth;
	}

	private void UnbindChannel()
	{
		if (m_channel == null)
		{
			return;
		}
		m_channel.SnapshotReceived -= OnSnapshot;
		m_channel.GroupTurnReceived -= OnGroupTurn;
		m_channel.PrivateResponseReceived -= OnPrivateResponse;
		m_channel.TranscriptReceived -= OnTranscript;
		m_channel.RequestFailed -= OnRequestFailed;
		m_channel.Cleared -= OnCleared;
		m_channel.HealthReceived -= OnHealth;
		m_channel = null;
	}

	private void OnClipReady(byte[] a_wav)
	{
		if (!EnsureChannel())
		{
			m_recorder.NotifySendComplete();
			Failed?.Invoke("Not connected to a session host.");
			return;
		}
		m_waitingForReply = true;
		bool isGroup = Chat == EVoiceChat.Group;
		try
		{
			m_channel.SubmitVoice(a_wav, isGroup, SpeakerName());
		}
		catch (Exception exception)
		{
			Debug.LogException(exception);
			m_waitingForReply = false;
			m_recorder.NotifySendComplete();
			Failed?.Invoke("Could not send recording to the session host.");
		}
	}

	public void CheckHealth()
	{
		if (!EnsureChannel())
		{
			HealthReceived?.Invoke(null, "Not connected to session host");
			return;
		}
		m_channel.RequestHealth();
	}

	public void RequestGroupSnapshot()
	{
		if (EnsureChannel())
		{
			m_channel.RequestSnapshot();
		}
	}

	public void ClearPrivateChat()
	{
		if (EnsureChannel())
		{
			m_channel.ClearChat(false, SpeakerName());
		}
	}

	public void ClearGroupChat()
	{
		if (!EnsureChannel())
		{
			Failed?.Invoke("There is no session host to clear the group chat on.");
			return;
		}
		m_channel.ClearChat(true, SpeakerName());
	}

	public void NoteMapReset()
	{
		if (!EnsureChannel())
		{
			Failed?.Invoke("The map was reset, but there is no session host to update the chat.");
			return;
		}
		m_channel.NoteMapReset(SpeakerName());
	}

	public static bool IsLocalSender(ulong a_clientId)
	{
		NetworkManager network = NetworkManager.Singleton;
		return network != null && network.LocalClientId == a_clientId;
	}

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
			return NumberedName(network);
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
			break;
		}
		return NumberedName(network);
	}

	private static string NumberedName(NetworkManager a_network)
	{
		ulong number = a_network.LocalClientId + 1;
		return $"Headset {number}";
	}

	private void OnSnapshot(VoiceGroupSnapshot a_snapshot)
	{
		GroupSnapshotReceived?.Invoke(a_snapshot);
	}

	private void OnGroupTurn(VoiceLoggedTurn a_turn)
	{
		if (m_waitingForReply && IsLocalSender(a_turn.sender_client_id) && !a_turn.response.IsMapReset)
		{
			m_waitingForReply = false;
			m_recorder.NotifySendComplete();
		}
		GroupTurnReceived?.Invoke(a_turn);
	}

	private void OnPrivateResponse(VoiceResponse a_response)
	{
		if (m_waitingForReply)
		{
			m_waitingForReply = false;
			m_recorder.NotifySendComplete();
		}
		PrivateResponseReceived?.Invoke(a_response);
	}

	private void OnTranscript(string a_transcript)
	{
		TranscriptReceived?.Invoke(a_transcript);
	}

	private void OnRequestFailed(string a_message)
	{
		if (m_waitingForReply)
		{
			m_waitingForReply = false;
			m_recorder.NotifySendComplete();
		}
		Failed?.Invoke(a_message);
	}

	private void OnCleared(VoiceCleared a_cleared)
	{
		GroupCleared?.Invoke(a_cleared);
	}

	private void OnHealth(VoiceHealth a_health, string a_error)
	{
		HealthReceived?.Invoke(a_health, a_error);
	}
}
