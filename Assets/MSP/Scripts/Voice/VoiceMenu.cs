using System;
using System.Collections.Generic;
using TMPro;
using UnityEngine;

/// <summary>
/// The voice panel inside a session. One Record toggle sends a spoken sentence to the interface,
/// which decides whether it changes the map, searches, measures, makes a layer or downloads one.
/// Two chats, picked with the Group chat and Private tabs above the conversation. The group chat is shared by every
/// headset in the session and kept by the session host (VoiceGroupChannel): its changes are applied to
/// the shared map, and the host passes every turn to every headset. The private chat is this headset's
/// own and only answers questions. Reset layers (group chat only, pressed twice) switches every layer on
/// or off as the session started, for everyone, and the group chat says who did it and when. Clear chat
/// (pressed twice) empties the open chat; the group chat for every headset, which then shows who cleared
/// it and when at the top.
/// Guide opens a column of example sentences on the left; Details opens the drawer of actions on the right.
/// </summary>
[RequireComponent(typeof(VoiceRecorder))]
[RequireComponent(typeof(VoiceClient))]
public class VoiceMenu : MonoBehaviour
{
	// A second press of Reset layers or Clear chat within this many seconds does it; the first only asks.
	private const float CONFIRM_SECONDS = 4f;
	private const float NOTICE_SECONDS = 4f;
	private const string RESET_WORD = "Reset layers";
	private const string CLEAR_WORD = "Clear chat";
	private const string HEALTH_GOOD = "#3FBF6F";
	private const string HEALTH_BAD = "#E2574C";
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

	// The two chats' tabs; one is always selected.
	[SerializeField]
	private CustomXRToggle m_groupTab;

	[SerializeField]
	private CustomXRToggle m_privateTab;

	// The strip under the conversation: the services on the left, the state in the middle, the timer on the right.
	[SerializeField]
	private TMP_Text m_healthText;

	// Option 1's look (AugGIS2): the health line as a coloured dot and one word, and Record's own word.
	[SerializeField]
	private bool m_isHealthShort;

	[SerializeField]
	private string m_recordWord = "Record";

	// While a sentence is under way, what is happening to it; otherwise the last notice, such as a button's answer.
	[SerializeField]
	private TMP_Text m_statusText;

	// Counts up while a sentence is recorded and sent, then says how long the answer took.
	[SerializeField]
	private TMP_Text m_timerText;

	[SerializeField]
	private VoiceConversationView m_conversationView;

	[SerializeField]
	private CustomXRToggle m_detailsToggle;

	[SerializeField]
	private VoiceDetailsView m_details;

	// How much wider the panel gets when the drawer opens, in canvas units.
	[SerializeField]
	private float m_detailsWidth = 600f;

	[SerializeField]
	private VoiceGuidePanel m_guidePanel;

	// How much wider the panel gets, on the left, when the guide opens.
	[SerializeField]
	private float m_guideWidth = 720f;

	// Kept centred over the conversation when the panel widens: the title and the grab handle.
	[SerializeField]
	private RectTransform[] m_centredOnChat;
	private float[] m_centredStartX;

	private VoiceRecorder m_recorder;
	private VoiceClient m_client;
	private float m_sendStartTime;

	// The words of the sentence being sent, for when the interface sends them and then fails.
	private string m_pendingTranscript;

	private RectTransform m_panelRect;
	private float m_closedWidth;

	private EVoiceChat m_openChat = EVoiceChat.Group;
	// The chat the sentence being recorded or sent belongs to.
	private EVoiceChat m_sentenceChat = EVoiceChat.Group;
	private int m_privateTurnCount;

	// The group chat turns already shown, so a poll adds only the new ones, and the clear they belong to.
	private HashSet<int> m_groupTurnsShown = new HashSet<int>();
	private int m_groupEpoch = -1;

	// When Reset layers and Clear chat were pressed the first time; a second press within CONFIRM_SECONDS does it.
	private float m_resetAskedAt = NEVER;
	private float m_clearAskedAt = NEVER;

	// The last notice for the status strip and when it came. While busy it shows for NOTICE_SECONDS, then the state returns.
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

	// In Start, not Awake: the drawer and the conversation have to have run their own Awake first.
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
		m_client.ResponseReceived += OnResponseReceived;
		m_client.Failed += OnSendFailed;
		m_client.HealthChecked += OnHealthChecked;
		m_client.HealthReceived += m_details.ShowHealth;
		if (m_client.Group != null)
		{
			m_client.Group.SnapshotReceived += OnGroupSnapshot;
			m_client.Group.TurnReceived += OnGroupTurn;
			m_client.Group.Cleared += OnGroupCleared;
		}
		m_client.MapResetNoted += OnMapResetNoted;
		m_client.RequestFailed += OnRequestFailed;

		m_recordLabel.text = m_recordWord;
		m_resetLabel.text = RESET_WORD;
		m_clearLabel.text = CLEAR_WORD;
		ShowNotice("");
		m_timerText.text = "";
		m_healthText.text = "Checking the voice service...";
		m_client.CheckHealth();
		RequestGroupChat();
	}

	private void OnDisable()
	{
		m_recorder.StateChanged -= OnRecorderStateChanged;
		m_recorder.Rejected -= OnRecordingRejected;
		m_client.TranscriptReceived -= OnTranscriptReceived;
		m_client.ResponseReceived -= OnResponseReceived;
		m_client.Failed -= OnSendFailed;
		m_client.HealthChecked -= OnHealthChecked;
		m_client.HealthReceived -= m_details.ShowHealth;
		if (m_client.Group != null)
		{
			m_client.Group.SnapshotReceived -= OnGroupSnapshot;
			m_client.Group.TurnReceived -= OnGroupTurn;
			m_client.Group.Cleared -= OnGroupCleared;
		}
		m_client.MapResetNoted -= OnMapResetNoted;
		m_client.RequestFailed -= OnRequestFailed;

		// Switching off drops a request under way (see VoiceClient.OnDisable), so its answer never comes.
		// A recording carries on while the panel is hidden, so its turn stays for when it is sent.
		bool isRecording = m_recorder.State == VoiceRecorder.EVoiceRecorderState.Recording;
		if (!isRecording)
		{
			m_conversationView.DropPendingTurn();
		}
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

	// Idle, the strip keeps the last notice. Busy, a fresh notice shows for a moment and then the state comes back.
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
		// A press while a previous recording is still being sent is ignored by the recorder, so put the toggle back.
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

	// A press on the open tab, which a toggle reads as "off", keeps it open.
	private void SwitchChat(EVoiceChat a_chat)
	{
		if (a_chat == m_openChat)
		{
			ShowTabs();
			return;
		}
		if (IsBusy)
		{
			// The sentence under way belongs to the chat it was started in.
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
		// The private chat changes nothing anyone else sees, so Reset layers stays visible but greyed out there.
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

	// This headset's map reset, now a turn of the group chat; the host passes it to the others.
	private void OnMapResetNoted(VoiceResponse a_response)
	{
		m_groupTurnsShown.Add(a_response.turn);
		VoiceTurn turn = VoiceTurn.Answered(a_response, VoiceLayerCommands.NOTHING_APPLIED);
		m_conversationView.AddTurn(turn, a_response.turn, EVoiceChat.Group);
		m_details.AddTurn(turn, a_response.turn, EVoiceChat.Group);
	}

	private void OnClearPressed()
	{
		if (IsBusy)
		{
			// The answer still on its way belongs to the old conversation and would bring it back.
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

	private void OnRequestFailed(string a_message)
	{
		ShowNotice(a_message);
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
		// The toggle mirrors the recorder, so a recording stopped by the time cap also switches it off.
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

	private void OnResponseReceived(VoiceResponse a_response)
	{
		bool isGroup = m_sentenceChat == EVoiceChat.Group;
		if (isGroup)
		{
			m_groupTurnsShown.Add(a_response.turn);
		}

		if (string.IsNullOrWhiteSpace(a_response.transcript))
		{
			FinishTurn(VoiceTurn.Answered(a_response, null), a_response.turn);
			return;
		}

		// The change waits in the chat's state until a yes, so nothing is applied now. The interface sends no operations then.
		if (a_response.IsWaitingForYesOrNo)
		{
			FinishTurn(VoiceTurn.Answered(a_response, "nothing yet, waiting for a yes or no"), a_response.turn);
			return;
		}

		// The helper sends no changes for the private chat; this keeps the panel from applying one if it ever did.
		string applied = VoiceLayerCommands.NOTHING_APPLIED;
		if (isGroup)
		{
			applied = VoiceLayerCommands.Apply(a_response, VoiceLayerCommands.CommandableLayers());
		}
		FinishTurn(VoiceTurn.Answered(a_response, applied), a_response.turn);
	}

	private void OnSendFailed(string a_message)
	{
		// Only a sentence's send can fail, so the error goes in that sentence's turn and stays with it.
		FinishTurn(VoiceTurn.Failed(m_pendingTranscript, a_message), 0);
		// A failure is the moment to find out which service is missing.
		m_client.CheckHealth();
	}

	private void OnHealthChecked(string a_line)
	{
		if (m_isHealthShort)
		{
			m_healthText.text = ShortHealth(a_line);
			return;
		}
		m_healthText.text = a_line;
	}

	// "• All services ok" in green when every part of the line says ok, otherwise a red dot and the first part that does not.
	private static string ShortHealth(string a_line)
	{
		string[] parts = a_line.Split(", ");
		foreach (string part in parts)
		{
			bool isOk = part.EndsWith(" ok");
			if (!isOk)
			{
				return $"<color={HEALTH_BAD}><size=150%>•</size></color> {part}";
			}
		}
		return $"<color={HEALTH_GOOD}><size=150%>•</size></color> All services ok";
	}

	// a_turnNumber is the helper's number for the turn, or 0 when it gave none (a failure, nothing heard).
	private void FinishTurn(VoiceTurn a_turn, int a_turnNumber)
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

	// Asks the session host for the whole group chat; it comes back as OnGroupSnapshot.
	private void RequestGroupChat()
	{
		bool hasHost = m_client.Group != null && m_client.Group.IsAvailable;
		if (hasHost)
		{
			m_client.Group.RequestSnapshot();
		}
	}

	// The whole group chat, asked for when the panel opens or before a sentence: shows the turns not shown yet,
	// so a headset that joined late sees what was said before it.
	private void OnGroupSnapshot(VoiceGroupSnapshot a_snapshot)
	{
		NoteGroupClear(a_snapshot);
		foreach (VoiceLoggedTurn logged in a_snapshot.turns)
		{
			ShowGroupTurn(logged);
		}
	}

	// A turn the host just kept. This headset's own turns are shown when their answer arrives, so only the
	// others' are shown here.
	private void OnGroupTurn(VoiceLoggedTurn a_logged)
	{
		bool isMine = a_logged.speaker == VoiceClient.SpeakerName();
		if (isMine)
		{
			return;
		}
		ShowGroupTurn(a_logged);
	}

	private void ShowGroupTurn(VoiceLoggedTurn a_logged)
	{
		if (m_groupTurnsShown.Contains(a_logged.turn))
		{
			return;
		}
		m_groupTurnsShown.Add(a_logged.turn);
		VoiceTurn turn = VoiceTurn.FromOthers(a_logged);
		m_conversationView.AddTurn(turn, a_logged.turn, EVoiceChat.Group);
		m_details.AddTurn(turn, a_logged.turn, EVoiceChat.Group);
	}

	// The first snapshot only learns the epoch. A later, higher one means the group chat was cleared while this
	// panel was closed.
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

	// The guide widens the panel to the left and the drawer to the right. The pivot stays on the middle of the
	// conversation, so the conversation and Record stay where they are.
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
		// The panel's middle moves by half the difference between the two side columns; these move back.
		float chatOffset = (leftWidth - rightWidth) / 2f;
		for (int index = 0; index < m_centredOnChat.Length; index++)
		{
			Vector2 position = m_centredOnChat[index].anchoredPosition;
			position.x = m_centredStartX[index] + chatOffset;
			m_centredOnChat[index].anchoredPosition = position;
		}
	}
}
