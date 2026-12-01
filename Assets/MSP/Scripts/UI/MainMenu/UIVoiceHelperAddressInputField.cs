using Sirenix.OdinInspector;
using TMPro;
using UnityEngine;

public class UIVoiceHelperAddressInputField : MonoBehaviour
{
	[SerializeField]
	[Required]
	private TMP_InputField m_inputField;

	void Start()
	{
		m_inputField.text = VoiceHelperAddress.Saved;
		m_inputField.onValueChanged.AddListener(OnInputFieldValueChanged);
	}

	private void OnInputFieldValueChanged(string a_host)
	{
		VoiceHelperAddress.Save(a_host);
	}
}
