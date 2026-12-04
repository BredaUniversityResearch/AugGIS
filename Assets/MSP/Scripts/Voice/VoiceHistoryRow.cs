using System;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

/// <summary>
/// One row of the details drawer's paged history list: a CustomXRButton for one action AugGIS took.
/// </summary>
public class VoiceHistoryRow : MonoBehaviour
{
	[SerializeField]
	private CustomXRButton m_button;

	[SerializeField]
	private TMP_Text m_text;

	[SerializeField]
	private TMP_Text m_subtitleText;

	[SerializeField]
	private Image m_selectedMarker;

	public event Action<int> Pressed;

	private int m_index;

	private void Awake()
	{
		m_button.OnPress.AddListener(OnButtonPressed);
	}

	public void Setup(int a_index, VoiceHistoryEntry a_entry)
	{
		m_index = a_index;
		m_text.text = $"<b>{a_entry.title}</b>";
		m_subtitleText.text = $"<color={a_entry.KindColour}>{a_entry.KindWord}</color>, {a_entry.subtitle}";
		SetSelected(false);
	}

	public void SetSelected(bool a_selected)
	{
		m_selectedMarker.enabled = a_selected;
	}

	private void OnButtonPressed()
	{
		Pressed?.Invoke(m_index);
	}
}
