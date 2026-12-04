using System;
using System.Collections.Generic;
using System.Text;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

/// <summary>
/// The details drawer: a paged History tab (one row per action in the open chat) and a Sources tab
/// (health of the servers and voice service).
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
	private Transform m_historyListParent;

	[SerializeField]
	private int m_historyPageSize = 7;

	[SerializeField]
	private CustomXRButton m_prevPageButton;

	[SerializeField]
	private CustomXRButton m_nextPageButton;

	[SerializeField]
	private TMP_Text m_pageLabel;

	[SerializeField]
	private VoiceHistoryRow m_rowPrefab;

	[SerializeField]
	private ScrollRect m_detailScroll;

	[SerializeField]
	private TMP_Text m_detailText;

	[SerializeField]
	private TMP_Text m_sourcesText;

	/// <summary>Raised when the Sources tab is opened, so the panel can check the voice service again.</summary>
	public event Action SourcesOpened;

	private const string NO_ENTRY = "<b>Nothing yet in this chat</b>\n\nEach search, measure, made layer, download and change to the map gets a row on the left. Press a row to see it here.";

	private readonly List<VoiceHistoryEntry> m_entries = new List<VoiceHistoryEntry>();
	private readonly List<VoiceHistoryRow> m_rows = new List<VoiceHistoryRow>();
	private readonly List<EVoiceChat> m_rowChats = new List<EVoiceChat>();
	private int m_selectedIndex = -1;
	private EVoiceChat m_openChat = EVoiceChat.Group;
	private int m_currentPage;

	private void Awake()
	{
		m_historyTabButton.OnPressOn.AddListener(OnHistoryTabPressed);
		m_historyTabButton.OnPressOff.AddListener(OnHistoryTabPressed);
		m_sourcesTabButton.OnPressOn.AddListener(OnSourcesTabPressed);
		m_sourcesTabButton.OnPressOff.AddListener(OnSourcesTabPressed);
		if (m_prevPageButton != null)
		{
			m_prevPageButton.OnPress.AddListener(OnPrevPagePressed);
		}
		if (m_nextPageButton != null)
		{
			m_nextPageButton.OnPress.AddListener(OnNextPagePressed);
		}
		m_detailText.text = NO_ENTRY;
		m_sourcesText.text = "Checking...";
		ShowHistoryTab();
		RefreshHistoryPage();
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
			VoiceHistoryRow row = Instantiate(m_rowPrefab, m_historyListParent);
			row.Setup(index, entry);
			row.Pressed += Select;
			row.gameObject.SetActive(false);
			m_rows.Add(row);
			m_rowChats.Add(a_chat);
		}

		if (a_chat != m_openChat)
		{
			return;
		}

		int firstNew = m_entries.Count - entries.Count;
		m_currentPage = LastPageIndex();
		RefreshHistoryPage();
		Select(firstNew);
	}

	public void ShowChat(EVoiceChat a_chat)
	{
		m_openChat = a_chat;
		List<int> chatIndices = IndicesForChat(a_chat);
		if (chatIndices.Count == 0)
		{
			m_currentPage = 0;
			RefreshHistoryPage();
			Unselect();
			return;
		}

		m_currentPage = LastPageIndex();
		RefreshHistoryPage();
		Select(chatIndices[chatIndices.Count - 1]);
	}

	public void Clear(EVoiceChat a_chat)
	{
		VoiceHistoryEntry keptSelection = null;
		if (a_chat != m_openChat && m_selectedIndex >= 0 && m_selectedIndex < m_entries.Count)
		{
			keptSelection = m_entries[m_selectedIndex];
		}

		for (int index = m_rows.Count - 1; index >= 0; index--)
		{
			if (m_rowChats[index] != a_chat)
			{
				continue;
			}
			m_rows[index].gameObject.SetActive(false);
			Destroy(m_rows[index].gameObject);
			m_rows.RemoveAt(index);
			m_entries.RemoveAt(index);
			m_rowChats.RemoveAt(index);
		}
		for (int index = 0; index < m_rows.Count; index++)
		{
			m_rows[index].Setup(index, m_entries[index]);
		}

		if (a_chat == m_openChat)
		{
			m_currentPage = 0;
			Unselect();
		}
		else
		{
			m_selectedIndex = -1;
			if (keptSelection != null)
			{
				int keptIndex = m_entries.IndexOf(keptSelection);
				if (keptIndex >= 0)
				{
					m_selectedIndex = keptIndex;
					m_rows[keptIndex].SetSelected(true);
				}
			}
		}
		RefreshHistoryPage();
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

	public void OpenHistory()
	{
		ShowTab(m_historyView);
	}

	public void Select(int a_index)
	{
		if (a_index < 0 || a_index >= m_rows.Count)
		{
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

	public void ShowHealth(VoiceHealth a_health, string a_error = "")
	{
		string checkedAt = DateTime.Now.ToString("HH:mm:ss");
		if (a_health == null)
		{
			string reason = string.IsNullOrEmpty(a_error) ? "No answer from the voice service" : a_error;
			m_sourcesText.text = $"<b>{VoiceText.Plain(reason)}</b>\n\nSo it is not known which map servers answer. Checked {checkedAt}.";
			return;
		}

		StringBuilder sb = new StringBuilder();
		sb.Append("<b>Map servers</b>\n");
		sb.Append($"<size=85%>The catalogue the voice service searches: {a_health.catalogue_layers} layers.</size>\n\n");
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

		sb.Append("\n<b>Voice service</b>\n");
		sb.Append($"service {a_health.interfaceState}\nspeech {a_health.whisper}\nsearch {a_health.search}\n");
		sb.Append($"\n<size=85%>Checked {checkedAt}. Opening this tab checks again.</size>");
		m_sourcesText.text = sb.ToString();
	}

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

	private void OnPrevPagePressed()
	{
		if (m_currentPage > 0)
		{
			m_currentPage--;
			RefreshHistoryPage();
		}
	}

	private void OnNextPagePressed()
	{
		if (m_currentPage < LastPageIndex())
		{
			m_currentPage++;
			RefreshHistoryPage();
		}
	}

	private List<int> IndicesForChat(EVoiceChat a_chat)
	{
		List<int> indices = new List<int>();
		for (int index = 0; index < m_rowChats.Count; index++)
		{
			if (m_rowChats[index] == a_chat)
			{
				indices.Add(index);
			}
		}
		return indices;
	}

	private int PageSize
	{
		get { return Mathf.Max(1, m_historyPageSize); }
	}

	private int LastPageIndex()
	{
		List<int> indices = IndicesForChat(m_openChat);
		if (indices.Count == 0)
		{
			return 0;
		}
		return (indices.Count - 1) / PageSize;
	}

	private void RefreshHistoryPage()
	{
		List<int> chatIndices = IndicesForChat(m_openChat);
		int pageCount = Mathf.Max(1, (chatIndices.Count + PageSize - 1) / PageSize);
		m_currentPage = Mathf.Clamp(m_currentPage, 0, pageCount - 1);

		int start = m_currentPage * PageSize;
		int end = Mathf.Min(start + PageSize, chatIndices.Count);
		HashSet<int> visible = new HashSet<int>();
		for (int i = start; i < end; i++)
		{
			visible.Add(chatIndices[i]);
		}

		for (int index = 0; index < m_rows.Count; index++)
		{
			m_rows[index].gameObject.SetActive(visible.Contains(index));
		}

		if (m_prevPageButton != null)
		{
			m_prevPageButton.isInteractable = m_currentPage > 0;
		}
		if (m_nextPageButton != null)
		{
			m_nextPageButton.isInteractable = m_currentPage < pageCount - 1;
		}
		if (m_pageLabel != null)
		{
			m_pageLabel.text = $"{m_currentPage + 1} / {pageCount}";
		}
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
}
