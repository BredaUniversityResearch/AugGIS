using System.Text;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

/// <summary>
/// The voice panel's conversation: every sentence as a scrolling list of bubbles, what you said and
/// under it the reply with what changed on the map. Replies are text, not buttons, so a finger can
/// drag the list anywhere without pressing one. Each chat (group, private) has its own list, and only
/// the open one is shown. A banner at the top of a list says who cleared it and when, and a notice in
/// the list says who reset the map. What each
/// sentence did in detail is in the details drawer (VoiceDetailsView).
/// </summary>
public class VoiceConversationView : MonoBehaviour
{
	// How far one press of the arrow buttons moves the list, as a share of what is visible.
	private const float SCROLL_STEP = 0.8f;

	[SerializeField]
	private ScrollRect m_scrollRect;

	[SerializeField]
	private CustomXRButton m_scrollUpButton;

	[SerializeField]
	private CustomXRButton m_scrollDownButton;

	[SerializeField]
	private GameObject m_userBubblePrefab;

	[SerializeField]
	private GameObject m_thinkingBubblePrefab;

	[SerializeField]
	private GameObject m_replyBubblePrefab;

	// The same reply in red, for a sentence that failed.
	[SerializeField]
	private GameObject m_failedReplyBubblePrefab;

	// The sentence being recorded or waiting for its answer, shown below the finished turns.
	private GameObject m_pendingTurn;
	private TMP_Text m_pendingWordsText;
	private TMP_Text m_pendingReplyText;

	// One list of turns per chat, inside the scrolling content; only the open chat's is switched on.
	private Transform m_groupTurns;
	private Transform m_privateTurns;
	private EVoiceChat m_openChat = EVoiceChat.Group;

	private void Awake()
	{
		m_scrollUpButton.OnPress.AddListener(OnScrollUpPressed);
		m_scrollDownButton.OnPress.AddListener(OnScrollDownPressed);
		m_groupTurns = AddChatList("GroupTurns");
		m_privateTurns = AddChatList("PrivateTurns");
		ShowChat(EVoiceChat.Group);
	}

	/// <summary>Shows one chat's turns and hides the other's.</summary>
	public void ShowChat(EVoiceChat a_chat)
	{
		m_openChat = a_chat;
		m_groupTurns.gameObject.SetActive(a_chat == EVoiceChat.Group);
		m_privateTurns.gameObject.SetActive(a_chat == EVoiceChat.Private);
		ScrollToBottom();
	}

	/// <summary>Adds the bubble for a sentence that is being recorded, below the open chat's turns.</summary>
	public void BeginPendingTurn(string a_words)
	{
		DropPendingTurn();
		m_pendingTurn = AddTurnRow(ListOf(m_openChat), "Turn in progress");
		m_pendingWordsText = AddTextBubble(m_userBubblePrefab, m_pendingTurn.transform, a_words);
		ScrollToBottom();
	}

	/// <summary>A line at the top of a chat's list, such as who cleared it and when.</summary>
	public void AddBanner(EVoiceChat a_chat, string a_text)
	{
		GameObject row = AddNoticeRow(a_chat, "Banner", a_text);
		row.transform.SetAsFirstSibling();
		ScrollToBottom();
	}

	/// <summary>A line below the chat's latest turn, such as who reset the map and when.</summary>
	public void AddNotice(EVoiceChat a_chat, string a_text)
	{
		AddNoticeRow(a_chat, "Notice", a_text);
		ScrollToBottom();
	}

	private GameObject AddNoticeRow(EVoiceChat a_chat, string a_name, string a_text)
	{
		GameObject row = AddTurnRow(ListOf(a_chat), a_name);
		AddTextBubble(m_thinkingBubblePrefab, row.transform, $"<size=85%><i>{a_text}</i></size>");
		return row;
	}

	private Transform ListOf(EVoiceChat a_chat)
	{
		if (a_chat == EVoiceChat.Private)
		{
			return m_privateTurns;
		}
		return m_groupTurns;
	}

	// A list the scrolling content lays out like a turn row: its height is what its turns need.
	private Transform AddChatList(string a_name)
	{
		GameObject list = new GameObject(a_name, typeof(RectTransform), typeof(VerticalLayoutGroup));
		list.transform.SetParent(m_scrollRect.content, false);
		list.layer = m_scrollRect.content.gameObject.layer;
		VerticalLayoutGroup layout = list.GetComponent<VerticalLayoutGroup>();
		VerticalLayoutGroup contentLayout = m_scrollRect.content.GetComponent<VerticalLayoutGroup>();
		layout.spacing = contentLayout.spacing;
		layout.childControlWidth = true;
		layout.childControlHeight = true;
		layout.childForceExpandWidth = true;
		layout.childForceExpandHeight = false;
		return list.transform;
	}

	public void ShowPendingWords(string a_words)
	{
		if (m_pendingTurn == null)
		{
			return;
		}
		m_pendingWordsText.text = a_words;
	}

	/// <summary>Shows a waiting line, such as "Thinking 3s", where the reply will come.</summary>
	public void ShowPendingReply(string a_text)
	{
		if (m_pendingTurn == null)
		{
			return;
		}
		if (m_pendingReplyText == null)
		{
			m_pendingReplyText = AddTextBubble(m_thinkingBubblePrefab, m_pendingTurn.transform, a_text);
			ScrollToBottom();
			return;
		}
		m_pendingReplyText.text = a_text;
	}

	public void DropPendingTurn()
	{
		if (m_pendingTurn == null)
		{
			return;
		}
		// Destroy only happens at the end of the frame. Switched off, the row already stops counting
		// for the list's height, so a finished turn added right after scrolls to the right bottom.
		m_pendingTurn.SetActive(false);
		Destroy(m_pendingTurn);
		m_pendingTurn = null;
		m_pendingWordsText = null;
		m_pendingReplyText = null;
	}

	/// <summary>Replaces the sentence in progress with its finished turn and scrolls to it.</summary>
	public void FinishPendingTurn(VoiceTurn a_turn, int a_turnNumber, EVoiceChat a_chat)
	{
		DropPendingTurn();
		AddTurn(a_turn, a_turnNumber, a_chat);
	}

	public void AddTurn(VoiceTurn a_turn, int a_turnNumber, EVoiceChat a_chat)
	{
		bool isMapReset = a_turn.response != null && a_turn.response.IsMapReset;
		if (isMapReset)
		{
			AddNotice(a_chat, VoiceText.Plain(a_turn.response.reply));
			return;
		}
		GameObject row = AddTurnRow(ListOf(a_chat), $"Turn {a_turnNumber}");
		// Nothing heard has no words to show, only the reply saying so.
		if (!a_turn.NothingHeard)
		{
			AddTextBubble(m_userBubblePrefab, row.transform, DescribeWords(a_turn));
		}

		GameObject replyPrefab = m_replyBubblePrefab;
		if (a_turn.HasFailed || a_turn.HasRefusedDownload)
		{
			replyPrefab = m_failedReplyBubblePrefab;
		}
		AddTextBubble(replyPrefab, row.transform, DescribeReply(a_turn));
		ScrollToBottom();
	}

	/// <summary>
	/// Removes every finished turn and banner of one chat. A sentence still being recorded stays,
	/// because it will be sent as the first sentence after the reset.
	/// </summary>
	public void Clear(EVoiceChat a_chat)
	{
		foreach (Transform turnRow in ListOf(a_chat))
		{
			bool isPending = turnRow.gameObject == m_pendingTurn;
			if (!isPending)
			{
				// Switched off first, so a banner added in the same frame lays out against an empty list.
				turnRow.gameObject.SetActive(false);
				Destroy(turnRow.gameObject);
			}
		}
	}

	private GameObject AddTurnRow(Transform a_list, string a_name)
	{
		GameObject row = new GameObject(a_name, typeof(RectTransform), typeof(VerticalLayoutGroup));
		row.transform.SetParent(a_list, false);
		row.layer = m_scrollRect.content.gameObject.layer;
		VerticalLayoutGroup layout = row.GetComponent<VerticalLayoutGroup>();
		layout.spacing = 4f;
		layout.childControlWidth = true;
		layout.childControlHeight = true;
		layout.childForceExpandWidth = true;
		layout.childForceExpandHeight = false;
		return row;
	}

	private static TMP_Text AddTextBubble(GameObject a_prefab, Transform a_parent, string a_text)
	{
		GameObject bubble = Instantiate(a_prefab, a_parent);
		TMP_Text text = bubble.GetComponentInChildren<TMP_Text>();
		text.text = a_text;
		return text;
	}

	private void ScrollToBottom()
	{
		// The list's height is worked out at the end of the frame, so it is worked out now, or the
		// scroll would stop at the old bottom, one turn short.
		LayoutRebuilder.ForceRebuildLayoutImmediate(m_scrollRect.content);
		m_scrollRect.StopMovement();
		m_scrollRect.verticalNormalizedPosition = 0f;
	}

	private void OnScrollUpPressed()
	{
		ScrollBy(1f);
	}

	private void OnScrollDownPressed()
	{
		ScrollBy(-1f);
	}

	// 1 moves towards the first turn, -1 towards the newest.
	private void ScrollBy(float a_direction)
	{
		float visibleHeight = m_scrollRect.viewport.rect.height;
		float hiddenHeight = m_scrollRect.content.rect.height - visibleHeight;
		if (hiddenHeight <= 0f)
		{
			return;
		}

		float step = SCROLL_STEP * visibleHeight / hiddenHeight;
		float position = m_scrollRect.verticalNormalizedPosition + a_direction * step;
		m_scrollRect.StopMovement();
		m_scrollRect.verticalNormalizedPosition = Mathf.Clamp01(position);
	}

	private static string DescribeWords(VoiceTurn a_turn)
	{
		if (a_turn.transcript == null)
		{
			return "<i>nothing was heard</i>";
		}
		string words = VoiceText.Plain(a_turn.transcript);
		if (!a_turn.isOwn)
		{
			return $"<size=80%><b>{VoiceText.Plain(a_turn.speaker)}</b></size>\n{words}";
		}
		return words;
	}

	private static string DescribeReply(VoiceTurn a_turn)
	{
		if (a_turn.HasFailed)
		{
			return $"<b>Failed</b>\n{VoiceText.Plain(a_turn.error)}";
		}
		if (a_turn.NothingHeard)
		{
			return "<i>nothing was heard</i>";
		}

		StringBuilder sb = new StringBuilder();
		// A follow-up says how it was understood, so the speaker sees at once whether it was.
		if (!string.IsNullOrWhiteSpace(a_turn.response.understood))
		{
			sb.Append($"<size=85%><i>Understood:</i> {VoiceText.Plain(a_turn.response.understood)}</size>\n");
		}
		if (!string.IsNullOrWhiteSpace(a_turn.response.reply))
		{
			sb.Append($"{VoiceText.Plain(a_turn.response.reply)}\n");
		}
		else
		{
			// The interface sends a download's line as the reply, so this is only for a reply that went missing.
			foreach (VoiceDownload download in a_turn.response.downloads)
			{
				sb.Append($"{VoiceText.Plain(download.line)}\n");
			}
		}
		// An answer that changed nothing says nothing about the map, so it does not read as a failure.
		if (a_turn.applied != VoiceLayerCommands.NOTHING_APPLIED)
		{
			sb.Append($"<size=85%>On the map: {a_turn.applied}</size>");
		}
		return sb.ToString().TrimEnd('\n');
	}
}
