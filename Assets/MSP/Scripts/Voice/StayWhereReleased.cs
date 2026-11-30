using POV_Unity;
using UnityEngine;
using UnityEngine.UI;

/// <summary>
/// Puts the voice panel beside the layer menu, facing the same way, when the session starts, then leaves it
/// wherever the player puts it: it does not follow the head. Nothing is kept between sessions.
/// It waits until the layer menu is drawn and has stopped moving, because the menu is still being put in
/// place around the table during its first moments. Without a settled layer menu after a few seconds, the
/// panel goes in front of the player instead.
/// </summary>
public class StayWhereReleased : MonoBehaviour
{
	private const float GAP_METRES = 0.08f;
	private const float WAIT_FOR_LAYER_MENU_SECONDS = 10f;
	// The layer menu counts as settled once its corner has moved less than this for SETTLED_SECONDS.
	private const float STILL_METRES = 0.005f;
	private const float SETTLED_SECONDS = 0.5f;

	[SerializeField]
	private float m_distance = 0.65f;

	[SerializeField]
	private float m_drop = 0.08f;

	private bool m_placed;
	private float m_waitedSeconds;
	private Vector3 m_lastLayerMenuCorner;
	private float m_stillSeconds;

	// In Update, not Start: the head's position is only known once tracking has started, and the layer menu
	// only appears once the map is loaded.
	private void Update()
	{
		if (m_placed)
		{
			return;
		}
		Camera head = Camera.main;
		if (head == null)
		{
			return;
		}

		RectTransform layerRect = ShownLayerMenuCanvas();
		if (layerRect != null && HasSettled(layerRect))
		{
			m_placed = PlaceBeside(layerRect);
			if (m_placed)
			{
				return;
			}
		}

		m_waitedSeconds += Time.deltaTime;
		if (m_waitedSeconds < WAIT_FOR_LAYER_MENU_SECONDS)
		{
			return;
		}
		m_placed = true;
		PlaceInFront(head.transform);
	}

	// The canvas of a layer menu that is drawing something. The layer menu component stays active while its
	// menu is hidden, so a shown graphic is what tells a visible menu apart.
	private static RectTransform ShownLayerMenuCanvas()
	{
		LayerMenu[] layerMenus = FindObjectsByType<LayerMenu>(FindObjectsSortMode.None);
		foreach (LayerMenu layerMenu in layerMenus)
		{
			if (!layerMenu.isActiveAndEnabled)
			{
				continue;
			}
			Graphic shownGraphic = layerMenu.GetComponentInChildren<Graphic>();
			if (shownGraphic == null)
			{
				continue;
			}
			RectTransform canvasRect = CanvasRectOf(layerMenu.transform);
			if (canvasRect != null)
			{
				return canvasRect;
			}
		}
		return null;
	}

	private bool HasSettled(RectTransform a_layerRect)
	{
		Vector3[] corners = new Vector3[4];
		a_layerRect.GetWorldCorners(corners);
		Vector3 corner = corners[2];
		float moved = Vector3.Distance(corner, m_lastLayerMenuCorner);
		m_lastLayerMenuCorner = corner;
		if (moved > STILL_METRES)
		{
			m_stillSeconds = 0f;
			return false;
		}
		m_stillSeconds += Time.deltaTime;
		return m_stillSeconds >= SETTLED_SECONDS;
	}

	private bool PlaceBeside(RectTransform a_layerRect)
	{
		RectTransform ownRect = CanvasRectOf(transform);
		if (ownRect == null)
		{
			return false;
		}

		// Turn the panel so its canvas faces the way the layer menu's canvas does.
		Quaternion turn = a_layerRect.rotation * Quaternion.Inverse(ownRect.rotation);
		transform.rotation = turn * transform.rotation;

		Vector3[] layerCorners = new Vector3[4];
		a_layerRect.GetWorldCorners(layerCorners);
		Vector3[] ownCorners = new Vector3[4];
		ownRect.GetWorldCorners(ownCorners);

		// Corners run bottom-left, top-left, top-right, bottom-right.
		Vector3 right = (layerCorners[3] - layerCorners[0]).normalized;
		Vector3 layerRightEdge = (layerCorners[2] + layerCorners[3]) * 0.5f;
		float ownHalfWidth = Vector3.Distance(ownCorners[0], ownCorners[3]) * 0.5f;
		Vector3 ownCentre = (ownCorners[0] + ownCorners[2]) * 0.5f;
		Vector3 centreOffset = transform.position - ownCentre;

		Vector3 wantedCentre = layerRightEdge + right * (GAP_METRES + ownHalfWidth);
		transform.position = wantedCentre + centreOffset;
		return true;
	}

	private static RectTransform CanvasRectOf(Transform a_start)
	{
		Canvas canvas = a_start.GetComponentInChildren<Canvas>();
		if (canvas == null)
		{
			canvas = a_start.GetComponentInParent<Canvas>();
		}
		if (canvas == null)
		{
			return null;
		}
		return canvas.GetComponent<RectTransform>();
	}

	private void PlaceInFront(Transform a_head)
	{
		Vector3 forward = a_head.forward;
		forward.y = 0f;
		if (forward.sqrMagnitude < 0.0001f)
		{
			forward = Vector3.forward;
		}
		forward.Normalize();
		transform.position = a_head.position + forward * m_distance + Vector3.down * m_drop;
		transform.rotation = Quaternion.LookRotation(forward, Vector3.up);
	}
}
