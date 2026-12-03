using TMPro;
using UnityEngine;
using UnityEngine.UI;

/// <summary>
/// The Guide column on the left of the voice panel: a fixed list of section buttons on the left,
/// and the chosen section's heading, diagram, example chips, and notes on the right.
/// </summary>
public class VoiceGuidePanel : MonoBehaviour
{
	[SerializeField]
	private CustomXRButton[] m_sectionRows;

	[SerializeField]
	private GameObject[] m_sectionMarkers;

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

	[SerializeField]
	private Sprite[] m_diagrams;

	[SerializeField]
	private TMP_Text m_guideText;

	[SerializeField]
	private ScrollRect m_guideScroll;

	private EVoiceChat m_openChat = EVoiceChat.Group;
	private int m_openSection;

	private void Awake()
	{
		for (int index = 0; index < m_sectionRows.Length; index++)
		{
			int section = index;
			m_sectionRows[index].OnPress.AddListener(() => ShowSection(section));
		}
	}

	public void ShowChat(EVoiceChat a_chat)
	{
		m_openChat = a_chat;
		ShowSection(m_openSection);
	}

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
		for (int index = 0; index < m_sectionMarkers.Length; index++)
		{
			m_sectionMarkers[index].SetActive(index == a_section);
		}
		m_headingText.text = VoiceGuide.HeadingText(m_openChat, a_section);
		ShowDiagram(a_section);
		ShowChips(a_section);
		m_guideText.text = VoiceGuide.NotesText(m_openChat, a_section);
		if (!gameObject.activeInHierarchy)
		{
			return;
		}
		LayoutRebuilder.ForceRebuildLayoutImmediate(m_guideScroll.content);
		m_guideScroll.StopMovement();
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

	private string SectionLabel(int a_section)
	{
		string label = VoiceGuide.ShortTitle(a_section);
		if (VoiceGuide.IsOff(m_openChat, a_section))
		{
			label = $"<color={VoiceColours.MUTED}>{label}</color>";
		}
		if (a_section == m_openSection)
		{
			label = $"<b>{label}</b>";
		}
		return label;
	}
}
