using TMPro;
using UnityEngine;
using UnityEngine.UI;

/// <summary>
/// The column on the left of the voice panel, shown when Guide is on. Down its left side, one button per
/// section of VoiceGuide under its group's heading; beside them, the picked section's heading, its diagram and
/// its examples. In the private chat the sections that change something shared are greyed but can still be
/// read. The Details drawer opens on the right, so both can be open at once.
/// </summary>
public class VoiceGuidePanel : MonoBehaviour
{
	private const string OFF_COLOUR = "#8A8F98";
	// The share of the visible height one arrow press scrolls.
	private const float SCROLL_STEP = 0.8f;

	// One per VoiceGuide section, in the same order: tabs (AugGIS) or, in option 1's look (AugGIS2), list rows with a
	// marker bar shown on the chosen one. The other array is left empty.
	[SerializeField]
	private CustomXRToggle[] m_sectionButtons;

	[SerializeField]
	private CustomXRButton[] m_sectionRows;

	[SerializeField]
	private GameObject[] m_sectionMarkers;

	// Option 1 only: each example as its own chip under the diagram; the text below then holds the notes.
	[SerializeField]
	private RectTransform m_chipParent;

	[SerializeField]
	private GameObject m_chipPrefab;

	[SerializeField]
	private TMP_Text[] m_sectionLabels;

	[SerializeField]
	private TMP_Text m_headingText;

	[SerializeField]
	private Image m_diagram;

	// One per VoiceGuide.DIAGRAM_KEYS entry, in the same order.
	[SerializeField]
	private Sprite[] m_diagrams;

	[SerializeField]
	private TMP_Text m_guideText;

	[SerializeField]
	private ScrollRect m_guideScroll;

	[SerializeField]
	private CustomXRButton m_scrollUpButton;

	[SerializeField]
	private CustomXRButton m_scrollDownButton;

	private EVoiceChat m_openChat = EVoiceChat.Group;
	private int m_openSection;

	private void Awake()
	{
		for (int index = 0; index < m_sectionButtons.Length; index++)
		{
			int section = index;
			m_sectionButtons[index].OnPressOn.AddListener(() => ShowSection(section));
			m_sectionButtons[index].OnPressOff.AddListener(() => ShowSection(section));
		}
		for (int index = 0; index < m_sectionRows.Length; index++)
		{
			int section = index;
			m_sectionRows[index].OnPress.AddListener(() => ShowSection(section));
		}
		m_scrollUpButton.OnPress.AddListener(OnScrollUpPressed);
		m_scrollDownButton.OnPress.AddListener(OnScrollDownPressed);
	}

	private void OnScrollUpPressed()
	{
		ScrollBy(1f);
	}

	private void OnScrollDownPressed()
	{
		ScrollBy(-1f);
	}

	// 1 moves towards the top, -1 towards the bottom, most of one screen at a time.
	private void ScrollBy(float a_direction)
	{
		float visibleHeight = m_guideScroll.viewport.rect.height;
		float hiddenHeight = m_guideScroll.content.rect.height - visibleHeight;
		if (hiddenHeight <= 0f)
		{
			return;
		}
		float step = SCROLL_STEP * visibleHeight / hiddenHeight;
		float position = m_guideScroll.verticalNormalizedPosition + a_direction * step;
		m_guideScroll.StopMovement();
		m_guideScroll.verticalNormalizedPosition = Mathf.Clamp01(position);
	}

	public void ShowChat(EVoiceChat a_chat)
	{
		m_openChat = a_chat;
		ShowSection(m_openSection);
	}

	/// <summary>Shows or hides the column, opening it scrolled to the top.</summary>
	public void SetOpen(bool a_open)
	{
		gameObject.SetActive(a_open);
		if (a_open)
		{
			ShowSection(m_openSection);
		}
	}

	public bool IsOpen
	{
		get { return gameObject.activeSelf; }
	}

	private void ShowSection(int a_section)
	{
		m_openSection = a_section;
		for (int index = 0; index < m_sectionLabels.Length; index++)
		{
			m_sectionLabels[index].text = SectionLabel(index);
		}
		for (int index = 0; index < m_sectionButtons.Length; index++)
		{
			m_sectionButtons[index].IsSelected = index == a_section;
		}
		for (int index = 0; index < m_sectionMarkers.Length; index++)
		{
			m_sectionMarkers[index].SetActive(index == a_section);
		}
		m_headingText.text = VoiceGuide.HeadingText(m_openChat, a_section);
		ShowDiagram(a_section);
		if (m_chipParent == null)
		{
			m_guideText.text = VoiceGuide.ExamplesText(m_openChat, a_section);
		}
		else
		{
			ShowChips(a_section);
			m_guideText.text = VoiceGuide.NotesText(m_openChat, a_section);
		}
		if (!gameObject.activeInHierarchy)
		{
			return;
		}
		LayoutRebuilder.ForceRebuildLayoutImmediate(m_guideScroll.content);
		m_guideScroll.verticalNormalizedPosition = 1f;
	}

	private void ShowChips(int a_section)
	{
		for (int index = m_chipParent.childCount - 1; index >= 0; index--)
		{
			Destroy(m_chipParent.GetChild(index).gameObject);
		}
		foreach (string chipText in VoiceGuide.ExampleChips(m_openChat, a_section))
		{
			GameObject chip = Instantiate(m_chipPrefab, m_chipParent);
			chip.GetComponentInChildren<TMP_Text>(true).text = chipText;
		}
	}

	// Greyed in a chat that cannot use the section, like the text beside it.
	private void ShowDiagram(int a_section)
	{
		int index = VoiceGuide.DiagramIndex(a_section);
		bool hasDiagram = index >= 0;
		m_diagram.gameObject.SetActive(hasDiagram);
		if (!hasDiagram)
		{
			return;
		}
		m_diagram.sprite = m_diagrams[index];
		Color tint = Color.white;
		if (VoiceGuide.IsOff(m_openChat, a_section))
		{
			tint = new Color(1f, 1f, 1f, 0.35f);
		}
		m_diagram.color = tint;
	}

	// The open section's name bold (its tab is also shown selected); a section the open chat cannot use greyed.
	private string SectionLabel(int a_section)
	{
		string label = VoiceGuide.ShortTitle(a_section);
		if (VoiceGuide.IsOff(m_openChat, a_section))
		{
			label = $"<color={OFF_COLOUR}>{label}</color>";
		}
		if (a_section == m_openSection)
		{
			label = $"<b>{label}</b>";
		}
		return label;
	}
}
