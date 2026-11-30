using System;
using TMPro;
using UnityEngine;
using UnityEngine.UI;
using UnityEngine.XR.Interaction.Toolkit;
using UnityEngine.XR.Interaction.Toolkit.Filtering;
using UnityEngine.XR.Interaction.Toolkit.Interactables;
using UnityEngine.XR.Interaction.Toolkit.Interactors;

/// <summary>
/// One row of the details drawer's history: a team button showing one thing AugGIS did. Pressing it
/// shows that entry's details beside the list.
/// The list hides rows scrolled out of view, but only their picture; the button's touch area is a
/// collider the list cannot hide. So the row is also an XRI hover and select filter, and refuses a
/// fingertip that is outside the list's visible window.
/// </summary>
public class VoiceHistoryRow : MonoBehaviour, IXRHoverFilter, IXRSelectFilter
{
	[SerializeField]
	private CustomXRButton m_button;

	[SerializeField]
	private XRSimpleInteractable m_interactable;

	// The title on one line, cut short with "…"; the whole title is in the details beside the list.
	[SerializeField]
	private TMP_Text m_text;

	[SerializeField]
	private TMP_Text m_subtitleText;

	[SerializeField]
	private Image m_selectedMarker;

	public event Action<int> Pressed;

	private int m_index;
	private RectTransform m_viewport;

	// Set when a drag of the list stopped this row's hold, so it is stopped once, not every frame.
	private bool m_pressCancelled;

	public bool canProcess
	{
		get { return isActiveAndEnabled; }
	}

	private void Awake()
	{
		m_button.OnPress.AddListener(OnButtonPressed);
		m_interactable.hoverFilters.Add(this);
		m_interactable.selectFilters.Add(this);
		m_interactable.selectEntered.AddListener(OnSelectEntered);
	}

	private void OnSelectEntered(SelectEnterEventArgs a_args)
	{
		m_pressCancelled = false;
	}

	public void Setup(int a_index, VoiceHistoryEntry a_entry, RectTransform a_viewport)
	{
		m_index = a_index;
		m_viewport = a_viewport;
		m_text.text = $"<b>{a_entry.title}</b>";
		m_subtitleText.text = $"<color={a_entry.KindColour}>{a_entry.KindWord}</color>, {a_entry.subtitle}";
		SetSelected(false);
	}

	public void SetSelected(bool a_selected)
	{
		m_selectedMarker.enabled = a_selected;
	}

	/// <summary>
	/// Stops a hold that is under way, because the finger is dragging the list rather than pressing.
	/// The team button stops its hold the same way when the finger lifts.
	/// </summary>
	public void CancelPress()
	{
		if (!m_interactable.isSelected || m_pressCancelled)
		{
			return;
		}
		m_pressCancelled = true;
		m_button.ElementReleased();
	}

	public bool Process(IXRHoverInteractor a_interactor, IXRHoverInteractable a_interactable)
	{
		return IsInsideViewport(a_interactor.GetAttachTransform(a_interactable));
	}

	public bool Process(IXRSelectInteractor a_interactor, IXRSelectInteractable a_interactable)
	{
		return IsInsideViewport(a_interactor.GetAttachTransform(a_interactable));
	}

	// Only up and down and left and right count; how far in front of the panel the fingertip is does not.
	private bool IsInsideViewport(Transform a_fingertip)
	{
		if (m_viewport == null || a_fingertip == null)
		{
			return true;
		}
		Vector3 local = m_viewport.InverseTransformPoint(a_fingertip.position);
		return m_viewport.rect.Contains(new Vector2(local.x, local.y));
	}

	private void OnButtonPressed()
	{
		Pressed?.Invoke(m_index);
	}
}
