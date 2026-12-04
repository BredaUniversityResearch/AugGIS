using System;
using System.Collections.Generic;
using TMPro;
using UnityEngine;

/// <summary>
/// The voice panel: Record sends a sentence through the host to the voice service; Group and Private
/// chat tabs; Reset layers and Clear chat need two presses; Guide and Details open side columns.
/// </summary>
[RequireComponent(typeof(VoiceRecorder))]
[RequireComponent(typeof(VoiceClient))]
public class VoiceMenu : MonoBehaviour
{
	private const float CONFIRM_SECONDS = 4f;
	private const float NOTICE_SECONDS = 4f;
	private const string RESET_WORD = "Reset layers";
	private const string CLEAR_WORD = "Clear chat";
	private const float NEVER = -100f;

	[SerializeField]
	private CustomXRToggle m_recordToggle;

	[SerializeField]
	private TMP_Text m_recordLabel;

	[SerializeField]
	private CustomXRButton m_resetButton;

	[SerializeField]
	private TMP_Text m_resetLabel;

	[SerializeField]
	private CustomXRButton m_clearButton;

	[SerializeField]
	private TMP_Text m_clearLabel;

	[SerializeField]
	private CustomXRToggle m_guideToggle;

	[SerializeField]
	private CustomXRToggle m_groupTab;

	[SerializeField]
	private CustomXRToggle m_privateTab;

	[SerializeField]
	private TMP_Text m_healthText;

	[SerializeField]
	private string m_recordWord = "Record";

	[SerializeField]
	private TMP_Text m_statusText;

	[SerializeField]
	private TMP_Text m_timerText;

	[SerializeField]
	private VoiceConversationView m_conversationView;

	[SerializeField]
	private CustomXRToggle m_detailsToggle;

	[SerializeField]
	private VoiceDetailsView m_details;

	[SerializeField]
	private float m_detailsWidth = 600f;

	[SerializeField]
	private VoiceGuidePanel m_guidePanel;

	[SerializeField]
	private float m_guideWidth = 720f;

	[SerializeField]
	private RectTransform[] m_centredOnChat;
	private float[] m_centredStartX;

	private VoiceRecorder m_recorder;
	private VoiceClient m_client;
	private float m_sendStartTime;
	private string m_pendingTranscript;

	private RectTransform m_panelRect;
	private float m_closedWidth;

	private EVoiceChat m_openChat = EVoiceChat.Group;
	private EVoiceChat m_sentenceChat = EVoiceChat.Group;
	private int m_privateTurnCount;

	private readonly HashSet<int> m_groupTurnsShown = new HashSet<int>();
	private int m_groupEpoch = -1;

	private float m_resetAskedAt = NEVER;
	private float m_clearAskedAt = NEVER;

	private string m_notice = "";
	private float m_noticeAt = NEVER;

	private void Awake()
	{
		m_recorder = GetComponent<VoiceRecorder>();
		m_client = GetComponent<VoiceClient>();

		m_recordToggle.OnPressOn.AddListener(OnRecordToggled);
		m_recordToggle.OnPressOff.AddListener(OnRecordToggled);
		m_resetButton.OnPress.AddListener(OnResetPressed);
		m_clearButton.OnPress.AddListener(OnClearPressed);
		m_guideToggle.OnPressOn.AddListener(OnGuideToggled);
		m_guideToggle.OnPressOff.AddListener(OnGuideToggled);
		m_groupTab.OnPressOn.AddListener(OnGroupTabPressed);
		m_groupTab.OnPressOff.AddListener(OnGroupTabPressed);
		m_privateTab.OnPressOn.AddListener(OnPrivateTabPressed);
		m_privateTab.OnPressOff.AddListener(OnPrivateTabPressed);
		m_detailsToggle.OnPressOn.AddListener(OnDetailsToggled);
		m_detailsToggle.OnPressOff.AddListener(OnDetailsToggled);
		m_details.SourcesOpened += OnSourcesOpened;

		m_panelRect = GetComponent<RectTransform>();
		m_closedWidth = m_panelRect.sizeDelta.x;
		m_centredStartX = new float[m_centredOnChat.Length];
		for (int index = 0; index < m_centredOnChat.Length; index++)
		{
			m_centredStartX[index] = m_centredOnChat[index].anchoredPosition.x;
		}
	}

	private void Start()
	{
		m_guidePanel.SetOpen(false);
		m_guideToggle.IsSelected = false;
		SetDrawerOpen(false);
		ShowChat(EVoiceChat.Group);
	}

	private void OnEnable()
	{
		m_recorder.StateChanged += OnRecorderStateChanged;
		m_recorder.Rejected += OnRecordingRejected;
		m_client.TranscriptReceived += OnTranscriptReceived;
		m_client.GroupTurnReceived += OnGroupTurn;
		m_client.PrivateResponseReceived += OnPrivateResponse;
		m_client.Failed += OnSendFailed;
		m_client.HealthReceived += OnHealthReceived;
		m_client.GroupSnapshotReceived += OnGroupSnapshot;
		m_client.GroupCleared += OnGroupCleared;
		m_client.ChannelReady += OnChannelReady;

		m_recordLabel.text = m_recordWord;
		m_resetLabel.text = RESET_WORD;
		m_clearLabel.text = CLEAR_WORD;
		ShowNotice("");
		m_timerText.text = "";
		if (m_client.IsChannelReady)
		{
			m_healthText.text = "Checking the voice service...";
			m_client.CheckHealth();
			m_client.RequestGroupSnapshot();
		}
		else
		{
			m_healthText.text = "Connecting to session host...";
		}
	}

	private void OnDisable()
	{
		m_recorder.StateChanged -= OnRecorderStateChanged;
		m_recorder.Rejected -= OnRecordingRejected;
		m_client.TranscriptReceived -= OnTranscriptReceived;
		m_client.GroupTurnReceived -= OnGroupTurn;
		m_client.PrivateResponseReceived -= OnPrivateResponse;
		m_client.Failed -= OnSendFailed;
		m_client.HealthReceived -= OnHealthReceived;
		m_client.GroupSnapshotReceived -= OnGroupSnapshot;
		m_client.GroupCleared -= OnGroupCleared;
		m_client.ChannelReady -= OnChannelReady;

		bool isRecording = m_recorder.State == VoiceRecorder.EVoiceRecorderState.Recording;
		if (!isRecording)
		{
			m_conversationView.DropPendingTurn();
		}
	}

	private void OnChannelReady()
	{
		m_healthText.text = "Checking the voice service...";
		m_client.CheckHealth();
		m_client.RequestGroupSnapshot();
	}

	private void Update()
	{
		string state = "";
		switch (m_recorder.State)
		{
			case VoiceRecorder.EVoiceRecorderState.Recording:
				float recorded = m_recorder.ElapsedSeconds;
				m_conversationView.ShowPendingWords($"Recording {recorded:F0}s");
				state = "Recording...";
				m_timerText.text = $"{recorded:F0} s";
				break;
			case VoiceRecorder.EVoiceRecorderState.Sending:
				float waited = Time.time - m_sendStartTime;
				m_conversationView.ShowPendingReply($"Thinking {waited:F0}s");
				state = "Thinking...";
				m_timerText.text = $"{waited:F1} s";
				break;
		}
		m_statusText.text = StatusLine(state);

		bool isAskingToReset = Time.time - m_resetAskedAt < CONFIRM_SECONDS;
		if (!isAskingToReset && m_resetLabel.text != RESET_WORD)
		{
			m_resetLabel.text = RESET_WORD;
		}
		bool isAskingToClear = Time.time - m_clearAskedAt < CONFIRM_SECONDS;
		if (!isAskingToClear && m_clearLabel.text != CLEAR_WORD)
		{
			m_clearLabel.text = CLEAR_WORD;
		}
	}

	private bool IsBusy
	{
		get { return m_recorder.State != VoiceRecorder.EVoiceRecorderState.Idle; }
	}

	private void ShowNotice(string a_notice)
	{
		m_notice = a_notice;
		m_noticeAt = Time.time;
	}

	private string StatusLine(string a_state)
	{
		if (!IsBusy)
		{
			return m_notice;
		}
		bool isNoticeFresh = Time.time - m_noticeAt < NOTICE_SECONDS;
		bool hasNotice = !string.IsNullOrEmpty(m_notice);
		if (isNoticeFresh && hasNotice)
		{
			return m_notice;
		}
		return a_state;
	}

	private void OnRecordToggled()
	{
		bool isStarting = m_recorder.State == VoiceRecorder.EVoiceRecorderState.Idle;
		if (isStarting)
		{
			m_sentenceChat = m_openChat;
			m_client.Chat = m_openChat;
		}
		m_recorder.Toggle();
		bool isRecording = m_recorder.State == VoiceRecorder.EVoiceRecorderState.Recording;
		m_recordToggle.IsSelected = isRecording;
	}

	private void OnGroupTabPressed()
	{
		SwitchChat(EVoiceChat.Group);
	}

	private void OnPrivateTabPressed()
	{
		SwitchChat(EVoiceChat.Private);
	}

	private void SwitchChat(EVoiceChat a_chat)
	{
		if (a_chat == m_openChat)
		{
			ShowTabs();
			return;
		}
		if (IsBusy)
		{
			ShowTabs();
			ShowNotice("Finish the sentence first.");
			return;
		}
		ShowChat(a_chat);
	}

	private void ShowTabs()
	{
		bool isGroup = m_openChat == EVoiceChat.Group;
		m_groupTab.IsSelected = isGroup;
		m_privateTab.IsSelected = !isGroup;
	}

	private void ShowChat(EVoiceChat a_chat)
	{
		m_openChat = a_chat;
		m_client.Chat = a_chat;
		m_resetAskedAt = NEVER;
		m_clearAskedAt = NEVER;
		ShowNotice("");
		bool isGroup = a_chat == EVoiceChat.Group;
		m_resetButton.isInteractable = isGroup;
		ShowTabs();
		m_conversationView.ShowChat(a_chat);
		m_details.ShowChat(a_chat);
		m_guidePanel.ShowChat(a_chat);
	}

	private void OnResetPressed()
	{
		if (IsBusy)
		{
			ShowNotice("Wait for the answer first.");
			return;
		}
		bool isConfirming = Time.time - m_resetAskedAt < CONFIRM_SECONDS;
		if (!isConfirming)
		{
			m_resetAskedAt = Time.time;
			m_clearAskedAt = NEVER;
			m_resetLabel.text = "Press again";
			ShowNotice("Press Reset layers again to switch every layer on or off as the session started, for everyone. Where layers sit on the table stays.");
			return;
		}

		m_resetAskedAt = NEVER;
		m_resetLabel.text = RESET_WORD;
		string mapLine = VoiceLayerCommands.ResetToSessionStart(VoiceLayerCommands.CommandableLayers());
		ShowNotice($"Map: {mapLine}");
		m_client.NoteMapReset();
	}

	private void OnClearPressed()
	{
		if (IsBusy)
		{
			ShowNotice("Wait for the answer first.");
			return;
		}
		bool isConfirming = Time.time - m_clearAskedAt < CONFIRM_SECONDS;
		if (!isConfirming)
		{
			m_clearAskedAt = Time.time;
			m_resetAskedAt = NEVER;
			m_clearLabel.text = "Press again";
			if (m_openChat == EVoiceChat.Group)
			{
				ShowNotice("Press Clear chat again to empty the group chat for everyone. The map stays as it is.");
			}
			else
			{
				ShowNotice("Press Clear chat again to empty your private chat.");
			}
			return;
		}

		m_clearAskedAt = NEVER;
		m_clearLabel.text = CLEAR_WORD;
		if (m_openChat == EVoiceChat.Group)
		{
			ShowNotice("Clearing...");
			m_client.ClearGroupChat();
			return;
		}

		m_client.ClearPrivateChat();
		m_conversationView.Clear(EVoiceChat.Private);
		m_details.Clear(EVoiceChat.Private);
		m_privateTurnCount = 0;
		string at = DateTime.Now.ToString("HH:mm");
		m_conversationView.AddBanner(EVoiceChat.Private, $"Cleared by you ({VoiceClient.SpeakerName()}) at {at}.");
		ShowNotice("");
	}

	private void OnGroupCleared(VoiceCleared a_cleared)
	{
		ClearGroupChat(a_cleared);
		ShowNotice("");
	}

	private void ClearGroupChat(VoiceCleared a_cleared)
	{
		m_groupEpoch = a_cleared.epoch;
		m_groupTurnsShown.Clear();
		m_conversationView.Clear(EVoiceChat.Group);
		m_details.Clear(EVoiceChat.Group);
		string line = $"Cleared by {VoiceText.Plain(a_cleared.cleared_by)} at {VoiceText.Plain(a_cleared.cleared_at)}.";
		m_conversationView.AddBanner(EVoiceChat.Group, line);
	}

	private void OnGuideToggled()
	{
		m_guidePanel.SetOpen(m_guideToggle.IsSelected);
		UpdatePanelWidth();
	}

	private void OnRecorderStateChanged(VoiceRecorder.EVoiceRecorderState a_state)
	{
		bool isRecording = a_state == VoiceRecorder.EVoiceRecorderState.Recording;
		m_recordToggle.IsSelected = isRecording;

		switch (a_state)
		{
			case VoiceRecorder.EVoiceRecorderState.Idle:
				m_recordLabel.text = m_recordWord;
				break;
			case VoiceRecorder.EVoiceRecorderState.Recording:
				m_recordLabel.text = "Press to send";
				ShowNotice("");
				m_conversationView.BeginPendingTurn("Recording 0s");
				break;
			case VoiceRecorder.EVoiceRecorderState.Sending:
				m_recordLabel.text = "Please wait";
				m_sendStartTime = Time.time;
				m_pendingTranscript = null;
				m_conversationView.ShowPendingWords("...");
				break;
		}
	}

	private void OnRecordingRejected(string a_reason)
	{
		m_conversationView.DropPendingTurn();
		m_timerText.text = "";
		ShowNotice(a_reason);
	}

	private void OnTranscriptReceived(string a_transcript)
	{
		m_pendingTranscript = a_transcript;
		m_conversationView.ShowPendingWords(VoiceText.Plain(a_transcript));
	}

	private void OnPrivateResponse(VoiceResponse a_response)
	{
		if (string.IsNullOrWhiteSpace(a_response.transcript))
		{
			FinishPendingTurn(VoiceTurn.Answered(a_response, null), a_response.turn);
			return;
		}
		FinishPendingTurn(VoiceTurn.Answered(a_response, VoiceLayerCommands.NOTHING_APPLIED), a_response.turn);
	}

	private void OnSendFailed(string a_message)
	{
		if (m_pendingTranscript != null || m_timerText.text.Length > 0)
		{
			FinishPendingTurn(VoiceTurn.Failed(m_pendingTranscript, a_message), 0);
			m_client.CheckHealth();
			return;
		}
		ShowNotice(a_message);
	}

	private void OnHealthReceived(VoiceHealth a_health, string a_error)
	{
		m_details.ShowHealth(a_health, a_error);
		m_healthText.text = FormatHealthBadge(a_health, a_error);
	}

	private static string FormatHealthBadge(VoiceHealth a_health, string a_error)
	{
		if (a_health == null)
		{
			string problem = string.IsNullOrEmpty(a_error) ? "Voice service unreachable" : a_error;
			return $"<color={VoiceColours.BAD}><size=150%>•</size></color> {problem}";
		}
		if (a_health.interfaceState != "ok")
		{
			return $"<color={VoiceColours.BAD}><size=150%>•</size></color> service {a_health.interfaceState}";
		}
		if (a_health.whisper != "ok")
		{
			return $"<color={VoiceColours.BAD}><size=150%>•</size></color> speech {a_health.whisper}";
		}
		if (a_health.search != "ok")
		{
			return $"<color={VoiceColours.BAD}><size=150%>•</size></color> search {a_health.search}";
		}
		return $"<color={VoiceColours.GOOD}><size=150%>•</size></color> All services ok";
	}

	private void FinishPendingTurn(VoiceTurn a_turn, int a_turnNumber)
	{
		float took = Time.time - m_sendStartTime;
		if (a_turn.HasFailed)
		{
			m_timerText.text = $"Failed after {took:F1} s";
		}
		else
		{
			m_timerText.text = $"Answered in {took:F1} s";
		}

		int shownNumber = a_turnNumber;
		if (m_sentenceChat == EVoiceChat.Private)
		{
			m_privateTurnCount++;
			shownNumber = m_privateTurnCount;
		}
		m_conversationView.FinishPendingTurn(a_turn, shownNumber, m_sentenceChat);
		m_details.AddTurn(a_turn, shownNumber, m_sentenceChat);
	}

	private void OnGroupSnapshot(VoiceGroupSnapshot a_snapshot)
	{
		NoteGroupClear(a_snapshot);
		foreach (VoiceLoggedTurn logged in a_snapshot.turns)
		{
			ShowGroupTurn(logged, false);
		}
	}

	private void OnGroupTurn(VoiceLoggedTurn a_logged)
	{
		bool isOwnPending = VoiceClient.IsLocalSender(a_logged.sender_client_id) && !a_logged.response.IsMapReset;
		ShowGroupTurn(a_logged, isOwnPending);
	}

	private void ShowGroupTurn(VoiceLoggedTurn a_logged, bool a_finishPending)
	{
		if (m_groupTurnsShown.Contains(a_logged.turn))
		{
			return;
		}
		m_groupTurnsShown.Add(a_logged.turn);

		bool isOwn = VoiceClient.IsLocalSender(a_logged.sender_client_id);
		VoiceTurn turn = VoiceTurn.FromLogged(a_logged, isOwn);
		if (a_finishPending)
		{
			FinishPendingTurn(turn, a_logged.turn);
			return;
		}
		m_conversationView.AddTurn(turn, a_logged.turn, EVoiceChat.Group);
		m_details.AddTurn(turn, a_logged.turn, EVoiceChat.Group);
	}

	private void NoteGroupClear(VoiceCleared a_cleared)
	{
		if (m_groupEpoch < 0)
		{
			m_groupEpoch = a_cleared.epoch;
			return;
		}
		if (a_cleared.epoch > m_groupEpoch)
		{
			ClearGroupChat(a_cleared);
		}
	}

	private void OnDetailsToggled()
	{
		SetDrawerOpen(m_detailsToggle.IsSelected);
		if (m_detailsToggle.IsSelected)
		{
			m_details.OpenHistory();
		}
	}

	private void OnSourcesOpened()
	{
		m_client.CheckHealth();
	}

	private void SetDrawerOpen(bool a_open)
	{
		m_details.gameObject.SetActive(a_open);
		m_detailsToggle.IsSelected = a_open;
		UpdatePanelWidth();
	}

	private void UpdatePanelWidth()
	{
		float leftWidth = 0f;
		if (m_guidePanel.IsOpen)
		{
			leftWidth = m_guideWidth;
		}
		float rightWidth = 0f;
		if (m_details.gameObject.activeSelf)
		{
			rightWidth = m_detailsWidth;
		}
		float width = leftWidth + m_closedWidth + rightWidth;
		float pivotX = (leftWidth + m_closedWidth / 2f) / width;
		m_panelRect.pivot = new Vector2(pivotX, m_panelRect.pivot.y);
		m_panelRect.sizeDelta = new Vector2(width, m_panelRect.sizeDelta.y);
		float chatOffset = (leftWidth - rightWidth) / 2f;
		for (int index = 0; index < m_centredOnChat.Length; index++)
		{
			Vector2 position = m_centredOnChat[index].anchoredPosition;
			position.x = m_centredStartX[index] + chatOffset;
			m_centredOnChat[index].anchoredPosition = position;
		}
	}
}
