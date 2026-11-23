using System;
using System.Collections.Generic;
using System.Text;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

/// <summary>
/// The voice panel's drawer on the right, shown when Details is on. Two tabs. History lists everything
/// AugGIS did in the open chat, one row per action, oldest at the top; pressing a row shows its details
/// on the right: a search's layers from both servers, a download's counts, a measure, a made layer, a
/// change to the map, or what failed. Rows of the other chat are kept but hidden, so switching chats
/// shows each one's own actions. Sources lists the map servers and the voice services, from a health
/// check. The Guide is a column of its own on the left (VoiceGuidePanel).
/// </summary>
public class VoiceDetailsView : MonoBehaviour
{
	[SerializeField]
	private CustomXRToggle m_historyTabButton;

	[SerializeField]
	private TMP_Text m_historyTabLabel;

	[SerializeField]
	private CustomXRToggle m_sourcesTabButton;

	[SerializeField]
	private TMP_Text m_sourcesTabLabel;

	[SerializeField]
	private GameObject m_historyView;

	[SerializeField]
	private GameObject m_sourcesView;

	[SerializeField]
	private ScrollRect m_historyScroll;

	[SerializeField]
	private VoiceHistoryRow m_rowPrefab;

	[SerializeField]
	private ScrollRect m_detailScroll;

	[SerializeField]
	private TMP_Text m_detailText;

	[SerializeField]
	private TMP_Text m_sourcesText;

	/// <summary>Raised when the Sources tab is opened, so the panel can check the services again.</summary>
	public event Action SourcesOpened;

	private const string NO_ENTRY = "<b>Nothing yet in this chat</b>\n\nEach search, measure, made layer, download and change to the map gets a row on the left. Press a row to see it here.";

	private List<VoiceHistoryEntry> m_entries = new List<VoiceHistoryEntry>();
	private List<VoiceHistoryRow> m_rows = new List<VoiceHistoryRow>();
	// The chat each row belongs to, by the same index.
	private List<EVoiceChat> m_rowChats = new List<EVoiceChat>();
	private int m_selectedIndex = -1;
	private EVoiceChat m_openChat = EVoiceChat.Group;

	// The frame the list was last scrolled by code. ScrollRect reports the move a frame later, and
	// that move is not a finger dragging.
	private int m_scrolledByCodeFrame = -1;

	private void Awake()
	{
		m_historyTabButton.OnPressOn.AddListener(OnHistoryTabPressed);
		m_historyTabButton.OnPressOff.AddListener(OnHistoryTabPressed);
		m_sourcesTabButton.OnPressOn.AddListener(OnSourcesTabPressed);
		m_sourcesTabButton.OnPressOff.AddListener(OnSourcesTabPressed);
		m_historyScroll.onValueChanged.AddListener(OnHistoryScrolled);
		m_detailText.text = NO_ENTRY;
		m_sourcesText.text = "Checking...";
		ShowHistoryTab();
	}

	public void AddTurn(VoiceTurn a_turn, int a_turnNumber, EVoiceChat a_chat)
	{
		List<VoiceHistoryEntry> entries = VoiceHistoryEntry.FromTurn(a_turn, a_turnNumber);
		if (entries.Count == 0)
		{
			return;
		}

		foreach (VoiceHistoryEntry entry in entries)
		{
			int index = m_entries.Count;
			m_entries.Add(entry);
			VoiceHistoryRow row = Instantiate(m_rowPrefab, m_historyScroll.content);
			row.Setup(index, entry, m_historyScroll.viewport);
			row.Pressed += Select;
			row.gameObject.SetActive(a_chat == m_openChat);
			m_rows.Add(row);
			m_rowChats.Add(a_chat);
		}

		if (a_chat != m_openChat)
		{
			return;
		}
		// The first new entry is the one a search turn is about; a download comes after its search.
		Select(m_entries.Count - entries.Count);
		ScrollHistoryToBottom();
	}

	/// <summary>Shows only the rows of one chat.</summary>
	public void ShowChat(EVoiceChat a_chat)
	{
		m_openChat = a_chat;
		int lastShown = -1;
		for (int index = 0; index < m_rows.Count; index++)
		{
			bool isShown = m_rowChats[index] == a_chat;
			m_rows[index].gameObject.SetActive(isShown);
			if (isShown)
			{
				lastShown = index;
			}
		}
		if (lastShown < 0)
		{
			Unselect();
			return;
		}
		Select(lastShown);
		ScrollHistoryToBottom();
	}

	/// <summary>Removes every row of one chat.</summary>
	public void Clear(EVoiceChat a_chat)
	{
		for (int index = m_rows.Count - 1; index >= 0; index--)
		{
			if (m_rowChats[index] != a_chat)
			{
				continue;
			}
			Destroy(m_rows[index].gameObject);
			m_rows.RemoveAt(index);
			m_entries.RemoveAt(index);
			m_rowChats.RemoveAt(index);
		}
		// The rows left have new indexes, so each is told its own again.
		for (int index = 0; index < m_rows.Count; index++)
		{
			m_rows[index].Setup(index, m_entries[index], m_historyScroll.viewport);
		}
		Unselect();
	}

	private void Unselect()
	{
		if (m_selectedIndex >= 0 && m_selectedIndex < m_rows.Count)
		{
			m_rows[m_selectedIndex].SetSelected(false);
		}
		m_selectedIndex = -1;
		m_detailText.text = NO_ENTRY;
	}

	/// <summary>Opens the History tab.</summary>
	public void OpenHistory()
	{
		ShowTab(m_historyView);
	}

	public void Select(int a_index)
	{
		if (a_index < 0 || a_index >= m_rows.Count)
		{
			// A press that landed in the same frame as New conversation, on a row that is about to go.
			return;
		}
		if (m_selectedIndex >= 0 && m_selectedIndex < m_rows.Count)
		{
			m_rows[m_selectedIndex].SetSelected(false);
		}
		m_selectedIndex = a_index;
		m_rows[a_index].SetSelected(true);
		m_detailText.text = m_entries[a_index].detail;

		LayoutRebuilder.ForceRebuildLayoutImmediate(m_detailScroll.content);
		m_detailScroll.StopMovement();
		m_detailScroll.verticalNormalizedPosition = 1f;
	}

	/// <param name="a_health">The interface's health answer, or null when it did not answer.</param>
	public void ShowHealth(VoiceHealth a_health)
	{
		string checkedAt = DateTime.Now.ToString("HH:mm:ss");
		if (a_health == null)
		{
			m_sourcesText.text = $"<b>No answer from the voice interface</b>\n\nSo it is not known which map servers answer. Checked {checkedAt}.";
			return;
		}

		StringBuilder sb = new StringBuilder();
		sb.Append("<b>Map servers</b>\n");
		sb.Append($"<size=85%>The catalogue the voice searches: {a_health.catalogue_layers} layers.</size>\n\n");
		if (a_health.sources == null || a_health.sources.Count == 0)
		{
			sb.Append("The search service did not say which servers it read.\n");
		}
		else
		{
			foreach (KeyValuePair<string, string> source in a_health.sources)
			{
				sb.Append(DescribeSource(source.Key, source.Value, a_health.geoserver_login));
				sb.Append("\n");
			}
		}

		sb.Append("\n<b>Voice services</b>\n");
		sb.Append($"interface {a_health.interfaceState}\nspeech {a_health.whisper}\nsearch {a_health.search}\n");
		sb.Append($"\n<size=85%>Checked {checkedAt}. Opening this tab checks again.</size>");
		m_sourcesText.text = sb.ToString();
	}

	// The search service gives a count, or a count and why it came from the saved list.
	private static string DescribeSource(string a_server, string a_count, bool a_hasGeoServerLogin)
	{
		string line = $"{VoiceText.Plain(a_server)}: {VoiceText.Plain(a_count)}";
		if (int.TryParse(a_count, out _))
		{
			line = $"{VoiceText.Plain(a_server)}: {a_count} layers";
		}
		bool isGeoServer = a_server == "GeoServer";
		if (isGeoServer && a_hasGeoServerLogin)
		{
			line += ", login ok";
		}
		else if (isGeoServer)
		{
			line += ", no login, so its downloads are refused";
		}
		return line;
	}

	private void OnHistoryTabPressed()
	{
		ShowTab(m_historyView);
	}

	private void OnSourcesTabPressed()
	{
		ShowTab(m_sourcesView);
		SourcesOpened?.Invoke();
	}

	private void ShowHistoryTab()
	{
		ShowTab(m_historyView);
	}

	private void ShowTab(GameObject a_view)
	{
		m_historyView.SetActive(a_view == m_historyView);
		m_sourcesView.SetActive(a_view == m_sourcesView);
		m_historyTabLabel.text = TabLabel("History", a_view == m_historyView);
		m_sourcesTabLabel.text = TabLabel("Sources", a_view == m_sourcesView);
		m_historyTabButton.IsSelected = a_view == m_historyView;
		m_sourcesTabButton.IsSelected = a_view == m_sourcesView;
	}

	private static string TabLabel(string a_name, bool a_isOpen)
	{
		if (a_isOpen)
		{
			return $"<b><u>{a_name}</u></b>";
		}
		return a_name;
	}

	private void ScrollHistoryToBottom()
	{
		LayoutRebuilder.ForceRebuildLayoutImmediate(m_historyScroll.content);
		m_historyScroll.StopMovement();
		m_historyScroll.verticalNormalizedPosition = 0f;
		m_scrolledByCodeFrame = Time.frameCount;
	}

	// A finger moving the list is dragging, not pressing, so a hold that started under it is stopped.
	private void OnHistoryScrolled(Vector2 a_position)
	{
		bool movedByCode = Time.frameCount <= m_scrolledByCodeFrame + 1;
		if (movedByCode)
		{
			return;
		}
		foreach (VoiceHistoryRow row in m_rows)
		{
			row.CancelPress();
		}
	}
}
