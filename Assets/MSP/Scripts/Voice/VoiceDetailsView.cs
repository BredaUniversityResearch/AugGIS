using System;
using System.Collections.Generic;
using System.Text;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

/// <summary>
/// The voice panel's details drawer, shown when Details is on. Two tabs. History lists everything
/// AugGIS did, one row per action, oldest at the top; pressing a row shows its details on the right:
/// a search's layers from both servers, a download's counts, a change to the map, or what failed.
/// Sources lists the map servers the catalogue comes from and the voice services, from a health check.
/// </summary>
public class VoiceDetailsView : MonoBehaviour
{
	[SerializeField]
	private CustomXRButton m_historyTabButton;

	[SerializeField]
	private TMP_Text m_historyTabLabel;

	[SerializeField]
	private CustomXRButton m_sourcesTabButton;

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

	private const string NO_ENTRY = "<b>Nothing yet</b>\n\nEach search, download and change to the map gets a row on the left. Press a row to see it here.";

	private List<VoiceHistoryEntry> m_entries = new List<VoiceHistoryEntry>();
	private List<VoiceHistoryRow> m_rows = new List<VoiceHistoryRow>();
	private int m_selectedIndex = -1;

	// The frame the list was last scrolled by code. ScrollRect reports the move a frame later, and
	// that move is not a finger dragging.
	private int m_scrolledByCodeFrame = -1;

	private void Awake()
	{
		m_historyTabButton.OnPress.AddListener(OnHistoryTabPressed);
		m_sourcesTabButton.OnPress.AddListener(OnSourcesTabPressed);
		m_historyScroll.onValueChanged.AddListener(OnHistoryScrolled);
		m_detailText.text = NO_ENTRY;
		m_sourcesText.text = "Checking...";
		ShowHistoryTab();
	}

	public void AddTurn(VoiceTurn a_turn, int a_turnNumber)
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
			m_rows.Add(row);
		}

		// The first new entry is the one a search turn is about; a download comes after its search.
		Select(m_entries.Count - entries.Count);
		ScrollHistoryToBottom();
	}

	public void Clear()
	{
		foreach (VoiceHistoryRow row in m_rows)
		{
			Destroy(row.gameObject);
		}
		m_rows.Clear();
		m_entries.Clear();
		m_selectedIndex = -1;
		m_detailText.text = NO_ENTRY;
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
		ShowHistoryTab();
	}

	private void OnSourcesTabPressed()
	{
		ShowSourcesTab();
		SourcesOpened?.Invoke();
	}

	private void ShowHistoryTab()
	{
		m_historyView.SetActive(true);
		m_sourcesView.SetActive(false);
		m_historyTabLabel.text = TabLabel("History", true);
		m_sourcesTabLabel.text = TabLabel("Sources", false);
	}

	private void ShowSourcesTab()
	{
		m_historyView.SetActive(false);
		m_sourcesView.SetActive(true);
		m_historyTabLabel.text = TabLabel("History", false);
		m_sourcesTabLabel.text = TabLabel("Sources", true);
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
