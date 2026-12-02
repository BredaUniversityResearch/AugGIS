using System.Collections.Generic;
using Sirenix.OdinInspector;
using TMPro;
using UnityEngine;

/// <summary>
/// Shows the length (open lines) or area (closed lines) of a PenLine as floating text above it while the line is in measurement mode.
/// Dots never show a label.
/// </summary>
[RequireComponent(typeof(PenLine))]
public class PenLineMeasurementLabel : MonoBehaviour
{
	[SerializeField] [Required] private GameObject m_labelPrefab; //Needs a TMP_Text somewhere in its children. Authored at world scale (1 unit = 1 metre).
	[SerializeField] private float m_heightAboveLine = 0.03f; //World-space metres above the drawing plane.
	[SerializeField] private float m_labelScale = 1f; //World-space scale of the label, kept constant regardless of the map scale.

#if !UNITY_SERVER
	private PenLine m_line;
	private GameObject m_label;
	private TMP_Text m_text;
	private bool m_dirty = true;
	private Vector3 m_localAnchor;
	private readonly List<Vector2> m_configPoints = new List<Vector2>();

	private void Awake()
	{
		m_line = GetComponent<PenLine>();
		m_line.PointsChangedEvent += MarkDirty;
		m_line.ClosedChangedEvent += OnStateChanged;
		m_line.MeasuringChangedEvent += OnStateChanged;
	}

	private void OnDestroy()
	{
		if (m_line != null)
		{
			m_line.PointsChangedEvent -= MarkDirty;
			m_line.ClosedChangedEvent -= OnStateChanged;
			m_line.MeasuringChangedEvent -= OnStateChanged;
		}
		if (m_label != null)
		{
			Destroy(m_label);
		}
	}

	private void MarkDirty()
	{
		m_dirty = true;
	}

	private void OnStateChanged(bool a_value)
	{
		m_dirty = true;
	}

	private void LateUpdate()
	{
		bool visible = m_line.IsMeasuring && !m_line.IsDot && m_line.PointCount >= 2;
		if (!visible)
		{
			if (m_label != null && m_label.activeSelf)
				m_label.SetActive(false);
			return;
		}

		if (!EnsureLabel())
			return;

		if (!m_label.activeSelf)
		{
			m_label.SetActive(true);
			m_dirty = true;
		}

		if (m_dirty)
		{
			m_dirty = false;
			UpdateText();
			m_localAnchor = m_line.IsClosed ? m_line.GetLocalCentroid() : GetLocalMidpointAlongLine();
		}

		//Placement is done every frame: the line (or the whole map) can move or scale without the points changing
		Transform labelTransform = m_label.transform;
		Vector3 worldAnchor = transform.TransformPoint(m_localAnchor) + transform.up * m_heightAboveLine;
		labelTransform.position = worldAnchor;
		SetWorldScale(labelTransform, m_labelScale);

		Camera camera = Camera.main;
		if (camera != null)
		{
			//Yaw-only billboard, world-space UI faces away from the viewer
			Vector3 direction = worldAnchor - camera.transform.position;
			direction.y = 0f;
			if (direction.sqrMagnitude > 1e-8f)
			{
				labelTransform.rotation = Quaternion.LookRotation(direction, Vector3.up);
			}
		}
	}

	private bool EnsureLabel()
	{
		if (m_label != null)
			return true;
		if (m_labelPrefab == null)
			return false;

		m_label = Instantiate(m_labelPrefab, transform);
		m_label.name = "MeasurementLabel";
		m_text = m_label.GetComponentInChildren<TMP_Text>(true);
		Debug.Assert(m_text != null, "PenLineMeasurementLabel prefab has no TMP_Text.", this);
		return true;
	}

	private void UpdateText()
	{
		if (m_text == null)
			return;

		PenLineMeasurement.ToConfigXZ(m_line, m_configPoints);
		m_text.text = m_line.IsClosed
			? PenLineMeasurement.FormatArea(PenLineMeasurement.Area(m_configPoints))
			: PenLineMeasurement.FormatLength(PenLineMeasurement.Length(m_configPoints));
	}

	/// <summary>
	/// Point halfway along the line's length, in line-local space.
	/// </summary>
	private Vector3 GetLocalMidpointAlongLine()
	{
		IReadOnlyList<PenLinePoint> points = m_line.Points;
		float total = 0f;
		for (int i = 1; i < points.Count; i++)
		{
			total += Vector3.Distance(points[i - 1].Position, points[i].Position);
		}

		float remaining = total * 0.5f;
		for (int i = 1; i < points.Count; i++)
		{
			Vector3 a = points[i - 1].Position;
			Vector3 b = points[i].Position;
			float segment = Vector3.Distance(a, b);
			if (segment >= remaining && segment > 1e-8f)
				return Vector3.Lerp(a, b, remaining / segment);
			remaining -= segment;
		}
		return points[points.Count - 1].Position;
	}

	private static void SetWorldScale(Transform a_transform, float a_worldScale)
	{
		Transform parent = a_transform.parent;
		float parentScale = parent != null ? Mathf.Abs(parent.lossyScale.x) : 1f;
		a_transform.localScale = Vector3.one * (parentScale > 1e-6f ? a_worldScale / parentScale : a_worldScale);
	}
#endif
}
