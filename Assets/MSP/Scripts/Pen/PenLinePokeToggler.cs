using Sirenix.OdinInspector;
using UnityEngine;
using UnityEngine.UI;
using UnityEngine.XR.Interaction.Toolkit.Interactors;

/// <summary>
/// Lives on a hand. Poking a finished PenLine with the index finger and holding it there fills a radial ring around the fingertip,
/// and toggles the line's measurement mode once the ring is full.
/// The fingertip is the poke interactor's attach transform.
/// </summary>
public class PenLinePokeToggler : MonoBehaviour
{
	[SerializeField] [Required] private XRPokeInteractor m_pokeInteractor;
	[SerializeField] [Required] private NearFarInteractor m_nearFarInteractor; //Same hand. A hand that holds something (pen, pawn, point handle) does not toggle.
	[SerializeField] [Required] private GameObjectSet m_lineSet; //Set holding all PenLines (DrawingLineSet).
	[SerializeField] [Required] private Transform m_ringRoot; //Root of the ring visual (e.g. a world-space canvas), placed at the fingertip.
	[SerializeField] [Required] private Image m_progressRing; //Filled (Radial 360) image.
	[SerializeField] private float m_touchDistance = 0.012f; //World-space metres. Fingertip distance to the line to start a hold.
	[SerializeField] private float m_releaseDistance = 0.025f; //World-space metres. Fingertip distance to the line that cancels a hold.
	[SerializeField] private float m_holdDuration = 1f; //Seconds.
	[SerializeField] private float m_ringWorldSize = 1f; //World-space scale of the ring root.

#if !UNITY_SERVER
	private PenLine m_target;
	private float m_progress;
	private bool m_latched; //Set after a toggle, cleared once the fingertip leaves all lines, so a long hold toggles once.

	private void Awake()
	{
		SetRingVisible(false);
	}

	private void OnDisable()
	{
		ResetHold();
		m_latched = false;
	}

	private void Update()
	{
		if (!m_pokeInteractor.isActiveAndEnabled || IsHandBusy())
		{
			ResetHold();
			return;
		}

		Transform tip = m_pokeInteractor.attachTransform != null ? m_pokeInteractor.attachTransform : m_pokeInteractor.transform;
		Vector3 tipPosition = tip.position;

		if (m_latched)
		{
			if (FindClosestLine(tipPosition, m_releaseDistance) == null)
				m_latched = false;
			return;
		}

		if (m_target != null && (!IsToggleable(m_target) || WorldDistance(m_target, tipPosition) > m_releaseDistance))
		{
			ResetHold();
		}

		if (m_target == null)
		{
			m_target = FindClosestLine(tipPosition, m_touchDistance);
			m_progress = 0f;
			if (m_target == null)
				return;
		}

		m_progress += Time.deltaTime;
		if (m_progress >= m_holdDuration)
		{
			m_target.RequestSetMeasuring(!m_target.IsMeasuring);
			ResetHold();
			m_latched = true;
			return;
		}

		UpdateRing(tipPosition, m_progress / m_holdDuration);
	}

	private bool IsHandBusy()
	{
		return (m_nearFarInteractor != null && m_nearFarInteractor.hasSelection) || m_pokeInteractor.hasSelection;
	}

	private static bool IsToggleable(PenLine a_line)
	{
		return a_line != null && a_line.isActiveAndEnabled && a_line.IsFinished && !a_line.IsDot && a_line.PointCount >= 2;
	}

	private PenLine FindClosestLine(Vector3 a_worldPosition, float a_maxWorldDistance)
	{
		PenLine closest = null;
		float closestDistance = a_maxWorldDistance;

		foreach (GameObject lineObject in m_lineSet)
		{
			if (lineObject == null || !lineObject.TryGetComponent(out PenLine line) || !IsToggleable(line))
				continue;

			Bounds bounds = line.GetWorldBounds();
			bounds.Expand(a_maxWorldDistance * 2f);
			if (!bounds.Contains(a_worldPosition))
				continue;

			float distance = WorldDistance(line, a_worldPosition);
			if (distance <= closestDistance)
			{
				closestDistance = distance;
				closest = line;
			}
		}
		return closest;
	}

	private static float WorldDistance(PenLine a_line, Vector3 a_worldPosition)
	{
		Vector3 local = a_line.GlobalToLocal(a_worldPosition);
		float localDistance = PenLine.DistanceToPolyline(local, a_line.Points, a_line.IsClosed);
		return localDistance * Mathf.Abs(a_line.transform.lossyScale.x);
	}

	private void ResetHold()
	{
		m_target = null;
		m_progress = 0f;
		SetRingVisible(false);
	}

	private void UpdateRing(Vector3 a_tipPosition, float a_fill)
	{
		SetRingVisible(true);
		m_progressRing.fillAmount = a_fill;
		m_ringRoot.position = a_tipPosition;
		SetWorldScale(m_ringRoot, m_ringWorldSize);

		Camera camera = Camera.main;
		if (camera != null)
		{
			Vector3 direction = a_tipPosition - camera.transform.position;
			if (direction.sqrMagnitude > 1e-8f)
			{
				m_ringRoot.rotation = Quaternion.LookRotation(direction, camera.transform.up);
			}
		}
	}

	private void SetRingVisible(bool a_visible)
	{
		if (m_ringRoot != null && m_ringRoot.gameObject.activeSelf != a_visible)
		{
			m_ringRoot.gameObject.SetActive(a_visible);
		}
	}

	private static void SetWorldScale(Transform a_transform, float a_worldScale)
	{
		Transform parent = a_transform.parent;
		float parentScale = parent != null ? Mathf.Abs(parent.lossyScale.x) : 1f;
		a_transform.localScale = Vector3.one * (parentScale > 1e-6f ? a_worldScale / parentScale : a_worldScale);
	}
#endif
}
