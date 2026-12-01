using UnityEngine;

/// <summary>
/// The voice helper's address typed in the main menu, kept between runs. Empty means the default:
/// the session host when joined to one, otherwise the address set on <see cref="VoiceClient"/>.
/// </summary>
public static class VoiceHelperAddress
{
	private const string PREFS_KEY = "VoiceHelperHost";

	public static string Saved
	{
		get { return PlayerPrefs.GetString(PREFS_KEY, "").Trim(); }
	}

	public static void Save(string a_host)
	{
		string host = a_host.Trim();
		PlayerPrefs.SetString(PREFS_KEY, host);
		PlayerPrefs.Save();
	}
}
