using TMPro;
using UnityEngine;

/// <summary>
/// The voice panel inside a session. One Record toggle sends a spoken sentence to the interface,
/// which decides whether it asks to show or hide layers on the map, to search the online
/// catalogue, or to download a layer found earlier, which is done on the helper and never sent
/// here. The panel applies the changes and adds the sentence and its answer to the conversation.
/// The Details toggle widens the panel to the right with a drawer listing what each sentence did
/// (searches with every layer found, downloads, map changes) and the map servers it reads.
/// </summary>
[RequireComponent(typeof(VoiceRecorder))]
[RequireComponent(typeof(VoiceClient))]
public class VoiceMenu : MonoBehaviour
{
	[SerializeField]
	private CustomXRToggle m_recordToggle;

	[SerializeField]
	private TMP_Text m_recordLabel;

	[SerializeField]
	private CustomXRButton m_newConversationButton;

	[SerializeField]
	private TMP_Text m_healthText;

	// For what is not about one sentence: a recording that was not sent, and the answers of New conversation.
	[SerializeField]
	private TMP_Text m_statusText;

	[SerializeField]
	private VoiceConversationView m_conversationView;

	[SerializeField]
	private CustomXRToggle m_detailsToggle;

	[SerializeField]
	private VoiceDetailsView m_details;

	// How much wider the panel gets when the details drawer opens, in canvas units.
	[SerializeField]
	private float m_detailsWidth = 600f;

	private VoiceRecorder m_recorder;
	private VoiceClient m_client;
	private float m_sendStartTime;

	// The words of the sentence being sent, for when the interface sends them and then fails.
	private string m_pendingTranscript;

	private RectTransform m_panelRect;
	private float m_closedWidth;
	private int m_turnCount;

	private void Awake()
	{
		m_recorder = GetComponent<VoiceRecorder>();
		m_client = GetComponent<VoiceClient>();

		m_recordToggle.OnPressOn.AddListener(OnRecordToggled);
		m_recordToggle.OnPressOff.AddListener(OnRecordToggled);
		m_newConversationButton.OnPress.AddListener(OnNewConversationPressed);
		m_detailsToggle.OnPressOn.AddListener(OnDetailsToggled);
		m_detailsToggle.OnPressOff.AddListener(OnDetailsToggled);
		m_details.SourcesOpened += OnSourcesOpened;

		m_panelRect = GetComponent<RectTransform>();
		m_closedWidth = m_panelRect.sizeDelta.x;
	}

	// In Start, not Awake: the drawer has to have run its own Awake before it is switched off.
	private void Start()
	{
		SetDetailsOpen(false);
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

		m_recordLabel.text = "Record";
		m_statusText.text = "";
		m_healthText.text = "Checking the voice service...";
		m_client.CheckHealth();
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
		switch (m_recorder.State)
		{
			case VoiceRecorder.EVoiceRecorderState.Recording:
				string recording = $"Recording {m_recorder.ElapsedSeconds:F0}s";
				m_recordLabel.text = $"{recording}, press to send";
				m_conversationView.ShowPendingWords(recording);
				break;
			case VoiceRecorder.EVoiceRecorderState.Sending:
				float waited = Time.time - m_sendStartTime;
				string thinking = $"Thinking {waited:F0}s";
				m_recordLabel.text = thinking;
				m_conversationView.ShowPendingReply(thinking);
				break;
		}
	}

	private void OnRecordToggled()
	{
		m_recorder.Toggle();
		// A press while a previous recording is still being sent is ignored by the recorder, so put the toggle back.
		bool isRecording = m_recorder.State == VoiceRecorder.EVoiceRecorderState.Recording;
		m_recordToggle.IsSelected = isRecording;
	}

	private void OnNewConversationPressed()
	{
		if (m_recorder.State == VoiceRecorder.EVoiceRecorderState.Sending)
		{
			// The answer still on its way belongs to the old conversation and would bring it back.
			m_statusText.text = "Wait for the answer first.";
			return;
		}

		m_client.StartNewConversation();
		m_conversationView.Clear();
		m_details.Clear();
		m_turnCount = 0;
		m_statusText.text = "New conversation.";
	}

	private void OnRecorderStateChanged(VoiceRecorder.EVoiceRecorderState a_state)
	{
		// The toggle mirrors the recorder, so a recording stopped by the time cap also switches it off.
		bool isRecording = a_state == VoiceRecorder.EVoiceRecorderState.Recording;
		m_recordToggle.IsSelected = isRecording;

		switch (a_state)
		{
			case VoiceRecorder.EVoiceRecorderState.Idle:
				m_recordLabel.text = "Record";
				break;
			case VoiceRecorder.EVoiceRecorderState.Recording:
				m_statusText.text = "";
				m_conversationView.BeginPendingTurn("Recording 0s");
				break;
			case VoiceRecorder.EVoiceRecorderState.Sending:
				m_sendStartTime = Time.time;
				m_pendingTranscript = null;
				m_conversationView.ShowPendingWords("...");
				break;
		}
	}

	private void OnRecordingRejected(string a_reason)
	{
		m_conversationView.DropPendingTurn();
		m_statusText.text = a_reason;
	}

	private void OnTranscriptReceived(string a_transcript)
	{
		m_pendingTranscript = a_transcript;
		m_conversationView.ShowPendingWords(VoiceText.Plain(a_transcript));
	}

	private void OnResponseReceived(VoiceResponse a_response)
	{
		if (string.IsNullOrWhiteSpace(a_response.transcript))
		{
			FinishTurn(VoiceTurn.Answered(a_response, null));
			return;
		}

		// The change is kept on the helper until a yes, so nothing is applied now. The interface sends no operations then.
		if (a_response.IsWaitingForYesOrNo)
		{
			FinishTurn(VoiceTurn.Answered(a_response, "nothing yet, waiting for a yes or no"));
			return;
		}

		string applied = VoiceLayerCommands.Apply(a_response, VoiceLayerCommands.CommandableLayers());
		FinishTurn(VoiceTurn.Answered(a_response, applied));
	}

	private void OnSendFailed(string a_message)
	{
		// Only a sentence's send can fail, so the error goes in that sentence's turn and stays with it.
		FinishTurn(VoiceTurn.Failed(m_pendingTranscript, a_message));
		// A failure is the moment to find out which service is missing.
		m_client.CheckHealth();
	}

	private void OnHealthChecked(string a_line)
	{
		m_healthText.text = a_line;
	}

	private void FinishTurn(VoiceTurn a_turn)
	{
		m_turnCount++;
		m_conversationView.FinishPendingTurn(a_turn, m_turnCount);
		m_details.AddTurn(a_turn, m_turnCount);
	}

	private void OnDetailsToggled()
	{
		SetDetailsOpen(m_detailsToggle.IsSelected);
	}

	private void OnSourcesOpened()
	{
		m_client.CheckHealth();
	}

	// The panel grows to the right only: the pivot moves so the left edge, with the conversation and
	// Record, stays where it is, and the follow behaviour, which moves the pivot, does not notice.
	private void SetDetailsOpen(bool a_open)
	{
		m_details.gameObject.SetActive(a_open);
		m_detailsToggle.IsSelected = a_open;

		float width = m_closedWidth;
		if (a_open)
		{
			width = m_closedWidth + m_detailsWidth;
		}
		float pivotX = m_closedWidth / 2f / width;
		m_panelRect.pivot = new Vector2(pivotX, m_panelRect.pivot.y);
		m_panelRect.sizeDelta = new Vector2(width, m_panelRect.sizeDelta.y);
	}
}
