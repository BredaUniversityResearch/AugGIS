/// <summary>
/// One spoken sentence on the voice panel and what came back for it: the answer, or the error
/// that stopped it. The panel keeps one per sentence until the chat is cleared.
/// </summary>
public class VoiceTurn
{
	// Null when no words came back, either because nothing was heard or because the request failed first.
	public string transcript;

	// Null when the sentence failed.
	public VoiceResponse response;

	// What VoiceLayerCommands.Apply did. Null when nothing was heard, because nothing was applied then.
	public string applied;

	// Null unless the sentence failed.
	public string error;

	// Who said it, such as "Headset 2". In the group chat the bubbles of other headsets carry it.
	public string speaker;

	// False for a group chat turn another headset said, which this panel only shows.
	public bool isOwn = true;

	public static VoiceTurn Answered(VoiceResponse a_response, string a_applied)
	{
		VoiceTurn turn = new VoiceTurn();
		turn.response = a_response;
		turn.applied = a_applied;
		turn.speaker = a_response.speaker;
		if (!string.IsNullOrWhiteSpace(a_response.transcript))
		{
			turn.transcript = a_response.transcript;
		}
		return turn;
	}

	/// <summary>A group chat turn broadcast by the session host.</summary>
	public static VoiceTurn FromLogged(VoiceLoggedTurn a_logged, bool a_isOwn)
	{
		string applied = a_logged.applied;
		if (string.IsNullOrEmpty(applied))
		{
			applied = VoiceLayerCommands.NOTHING_APPLIED;
		}
		if (!a_isOwn && a_logged.response.operations.Count > 0)
		{
			applied = $"{applied} (by {a_logged.speaker})";
		}
		VoiceTurn turn = Answered(a_logged.response, applied);
		turn.speaker = a_logged.speaker;
		turn.isOwn = a_isOwn;
		return turn;
	}

	/// <param name="a_transcript">The words, when the interface sent them back before it failed, otherwise null.</param>
	public static VoiceTurn Failed(string a_transcript, string a_error)
	{
		VoiceTurn turn = new VoiceTurn();
		turn.transcript = a_transcript;
		turn.error = a_error;
		return turn;
	}

	public bool HasFailed
	{
		get { return error != null; }
	}

	public bool HasRefusedDownload
	{
		get
		{
			if (response == null)
			{
				return false;
			}
			foreach (VoiceDownload download in response.downloads)
			{
				if (!download.ok)
				{
					return true;
				}
			}
			return false;
		}
	}

	public bool NothingHeard
	{
		get
		{
			bool answered = response != null;
			return answered && transcript == null;
		}
	}
}
