/// <summary>Text for the voice panel's TextMesh Pro labels.</summary>
public static class VoiceText
{
	private const string CLOSING_TAG = "</noparse>";

	/// <summary>
	/// Wraps text that came from outside (a transcript, a layer title, an error) so the label shows
	/// it exactly as it is, with none of it read as styling.
	/// </summary>
	public static string Plain(string a_text)
	{
		if (a_text == null)
		{
			return "<noparse></noparse>";
		}
		string safe = a_text.Replace(CLOSING_TAG, "");
		return $"<noparse>{safe}</noparse>";
	}
}
