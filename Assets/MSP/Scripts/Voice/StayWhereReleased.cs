using UnityEngine;
using UnityEngine.XR.Interaction.Toolkit;
using UnityEngine.XR.Interaction.Toolkit.Interactables;

/// <summary>
/// Puts a menu in front of the player when it first appears, then leaves it where it is: it does not follow
/// the head. Where the player last let go of it is saved, so the next session opens it there, unless that spot
/// is far from where the player now stands.
/// </summary>
[RequireComponent(typeof(XRGrabInteractable))]
public class StayWhereReleased : MonoBehaviour
{
	private const string SAVE_KEY = "VoicePanelPose";
	private const float FURTHEST_SAVED_METRES = 3f;

	[SerializeField]
	private float m_distance = 0.65f;

	[SerializeField]
	private float m_drop = 0.08f;

	private XRGrabInteractable m_grab;
	private bool m_placed;

	private void Awake()
	{
		m_grab = GetComponent<XRGrabInteractable>();
	}

	private void OnEnable()
	{
		m_grab.selectExited.AddListener(OnReleased);
	}

	private void OnDisable()
	{
		m_grab.selectExited.RemoveListener(OnReleased);
	}

	// In Update, not Start: the head's position is only known once tracking has started.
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
		m_placed = true;
		if (TryLoad(head.transform.position))
		{
			return;
		}
		PlaceInFront(head.transform);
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

	private bool TryLoad(Vector3 a_headPosition)
	{
		string saved = PlayerPrefs.GetString(SAVE_KEY, "");
		if (saved == "")
		{
			return false;
		}
		string[] parts = saved.Split(';');
		if (parts.Length != 7)
		{
			return false;
		}
		float[] values = new float[7];
		for (int index = 0; index < 7; index++)
		{
			bool isNumber = float.TryParse(parts[index], System.Globalization.NumberStyles.Float,
				System.Globalization.CultureInfo.InvariantCulture, out values[index]);
			if (!isNumber)
			{
				return false;
			}
		}
		Vector3 position = new Vector3(values[0], values[1], values[2]);
		bool isFar = Vector3.Distance(position, a_headPosition) > FURTHEST_SAVED_METRES;
		if (isFar)
		{
			return false;
		}
		transform.position = position;
		transform.rotation = new Quaternion(values[3], values[4], values[5], values[6]);
		return true;
	}

	private void OnReleased(SelectExitEventArgs a_args)
	{
		Vector3 position = transform.position;
		Quaternion rotation = transform.rotation;
		float[] values = { position.x, position.y, position.z, rotation.x, rotation.y, rotation.z, rotation.w };
		string[] parts = new string[7];
		for (int index = 0; index < 7; index++)
		{
			parts[index] = values[index].ToString("R", System.Globalization.CultureInfo.InvariantCulture);
		}
		PlayerPrefs.SetString(SAVE_KEY, string.Join(";", parts));
		PlayerPrefs.Save();
	}
}
