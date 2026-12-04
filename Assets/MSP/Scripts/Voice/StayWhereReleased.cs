using POV_Unity;
using UnityEngine;

/// <summary>
/// Places the voice panel beside the layer menu when the layer menu opens, or in front of the
/// player's head if no layer menu exists. Once placed, the panel stays wherever the player moves it.
/// </summary>
public class StayWhereReleased : MonoBehaviour
{
	private const float GAP_METRES = 0.08f;

	[SerializeField]
	private float m_distance = 0.65f;

	[SerializeField]
	private float m_drop = 0.08f;

	private LayerMenu m_layerMenu;
	private bool m_placed;

	private void OnEnable()
	{
		if (m_placed)
		{
			return;
		}

		m_layerMenu = FindAnyObjectByType<LayerMenu>(FindObjectsInactive.Include);
		if (m_layerMenu != null)
		{
			m_layerMenu.MenuEnabledEvent.AddListener(OnLayerMenuEnabled);
			if (m_layerMenu.isActiveAndEnabled && CanvasRectOf(m_layerMenu.transform) != null)
			{
				TryPlaceBesideLayerMenu();
			}
			return;
		}

		Camera head = Camera.main;
		if (head != null)
		{
			m_placed = true;
			PlaceInFront(head.transform);
		}
	}

	private void OnDisable()
	{
		if (m_layerMenu != null)
		{
			m_layerMenu.MenuEnabledEvent.RemoveListener(OnLayerMenuEnabled);
		}
	}

	private void OnLayerMenuEnabled()
	{
		if (m_placed)
		{
			return;
		}
		TryPlaceBesideLayerMenu();
	}

	private void TryPlaceBesideLayerMenu()
	{
		if (m_layerMenu == null)
		{
			return;
		}
		RectTransform layerRect = CanvasRectOf(m_layerMenu.transform);
		if (layerRect == null)
		{
			return;
		}
		if (PlaceBeside(layerRect))
		{
			m_placed = true;
			m_layerMenu.MenuEnabledEvent.RemoveListener(OnLayerMenuEnabled);
		}
	}

	private bool PlaceBeside(RectTransform a_layerRect)
	{
		RectTransform ownRect = CanvasRectOf(transform);
		if (ownRect == null)
		{
			return false;
		}

		Quaternion turn = a_layerRect.rotation * Quaternion.Inverse(ownRect.rotation);
		transform.rotation = turn * transform.rotation;

		Vector3[] layerCorners = new Vector3[4];
		a_layerRect.GetWorldCorners(layerCorners);
		Vector3[] ownCorners = new Vector3[4];
		ownRect.GetWorldCorners(ownCorners);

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
