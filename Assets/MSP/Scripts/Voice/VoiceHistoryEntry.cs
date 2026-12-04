using System.Collections.Generic;
using System.Text;

/// <summary>
/// One thing AugGIS did for a spoken sentence, as the details drawer lists it: a search, a download,
/// a change to the map, a pick from layers found earlier, or a failure. One sentence can give several.
/// </summary>
public class VoiceHistoryEntry
{
	public enum EKind
	{
		Search,
		Download,
		MapChange,
		Pick,
		Measure,
		Made,
		Failed
	}

	private const string GEOSERVER_NAME = "Team GeoServer";
	private const string EMODNET_NAME = "EMODnet";

	private const string GEOSERVER_COLOUR = VoiceColours.GEOSERVER;
	private const string EMODNET_COLOUR = VoiceColours.EMODNET;
	private const string PICKED_COLOUR = VoiceColours.ACCENT;
	private const string OUTSIDE_COLOUR = VoiceColours.MUTED;

	private const string SEARCH_KIND_COLOUR = VoiceColours.ACCENT;
	private const string DOWNLOAD_KIND_COLOUR = VoiceColours.EMODNET;
	private const string MAP_KIND_COLOUR = VoiceColours.MAP_KIND;
	private const string PICK_KIND_COLOUR = VoiceColours.SUBTLE;
	private const string MEASURE_KIND_COLOUR = VoiceColours.MEASURE_KIND;
	private const string MADE_KIND_COLOUR = VoiceColours.MADE_KIND;
	private const string FAILED_KIND_COLOUR = VoiceColours.BAD;

	public EKind kind;

	// The row's first line, such as Searched "wind farms".
	public string title;

	// The row's second line, under the title, such as "turn 2, 20 found".
	public string subtitle;

	// What the right half shows when the row is selected, as TextMesh Pro rich text.
	public string detail;

	/// <summary>The entries for one finished sentence, in the order they happened. Nothing heard gives none.</summary>
	public static List<VoiceHistoryEntry> FromTurn(VoiceTurn a_turn, int a_turnNumber)
	{
		List<VoiceHistoryEntry> entries = new List<VoiceHistoryEntry>();
		if (a_turn.HasFailed)
		{
			entries.Add(Failed(a_turn, a_turnNumber));
			return entries;
		}
		if (a_turn.NothingHeard)
		{
			return entries;
		}

		VoiceResponse response = a_turn.response;
		if (response.IsMapReset)
		{
			entries.Add(MapReset(response, a_turnNumber));
			return entries;
		}
		foreach (VoiceOperation operation in response.operations)
		{
			entries.Add(MapChange(a_turn, operation, a_turnNumber));
		}
		foreach (VoiceSearch search in response.searches)
		{
			entries.Add(Search(search, response.picks, a_turnNumber));
		}

		// Picks with no search this sentence came from layers found earlier, such as "only the Belgian ones".
		bool hasPicks = response.picks.Count > 0;
		if (hasPicks && response.searches.Count == 0)
		{
			entries.Add(Pick(a_turn, a_turnNumber));
		}
		foreach (VoiceDownload download in response.downloads)
		{
			entries.Add(Download(download, a_turnNumber));
		}
		foreach (VoiceMeasure measure in response.measures)
		{
			entries.Add(Measure(a_turn, measure, a_turnNumber));
		}

		// Another headset's group chat turn says whose it was on every row.
		if (!a_turn.isOwn)
		{
			foreach (VoiceHistoryEntry entry in entries)
			{
				entry.subtitle = $"{entry.subtitle}, {VoiceText.Plain(a_turn.speaker)}";
			}
		}
		return entries;
	}

	public string KindColour
	{
		get
		{
			switch (kind)
			{
				case EKind.Search:
					return SEARCH_KIND_COLOUR;
				case EKind.Download:
					return DOWNLOAD_KIND_COLOUR;
				case EKind.MapChange:
					return MAP_KIND_COLOUR;
				case EKind.Pick:
					return PICK_KIND_COLOUR;
				case EKind.Measure:
					return MEASURE_KIND_COLOUR;
				case EKind.Made:
					return MADE_KIND_COLOUR;
				case EKind.Failed:
					return FAILED_KIND_COLOUR;
				default:
					return OUTSIDE_COLOUR;
			}
		}
	}

	public string KindWord
	{
		get
		{
			switch (kind)
			{
				case EKind.Search:
					return "Search";
				case EKind.Download:
					return "Download";
				case EKind.MapChange:
					return "Map";
				case EKind.Pick:
					return "Pick";
				case EKind.Measure:
					return "Measure";
				case EKind.Made:
					return "Made";
				case EKind.Failed:
					return "Failed";
				default:
					return kind.ToString();
			}
		}
	}

	private static VoiceHistoryEntry Search(VoiceSearch a_search, VoiceLayersByServer a_picks, int a_turnNumber)
	{
		VoiceHistoryEntry entry = new VoiceHistoryEntry();
		entry.kind = EKind.Search;
		entry.title = $"Searched \"{VoiceText.Plain(a_search.query)}\"";

		int found = a_search.results.Count;
		entry.subtitle = $"turn {a_turnNumber}, {found} found";
		if (a_search.nothing_close)
		{
			entry.subtitle = $"turn {a_turnNumber}, nothing close";
		}

		HashSet<string> pickedIds = PickedIds(a_picks);
		StringBuilder sb = new StringBuilder();
		sb.Append($"<b>{entry.title}</b>\n<size=85%>Turn {a_turnNumber}. ");
		sb.Append("Each line: closeness to the words (0 to 1), the layer, its sea or theme. ");
		sb.Append($"<color={PICKED_COLOUR}>picked</color> = named in the reply. ");
		sb.Append("Description available = ask \"what is this layer\" to hear it.</size>\n");
		if (a_search.nothing_close)
		{
			sb.Append("\nNothing in the catalogue is close to that.");
			entry.detail = sb.ToString();
			return entry;
		}
		AppendServer(sb, GEOSERVER_NAME, GEOSERVER_COLOUR, a_search.results.geoserver, pickedIds);
		AppendServer(sb, EMODNET_NAME, EMODNET_COLOUR, a_search.results.emodnet, pickedIds);
		entry.detail = sb.ToString();
		return entry;
	}

	private static void AppendServer(StringBuilder a_sb, string a_server, string a_colour, List<VoiceFoundLayer> a_layers, HashSet<string> a_pickedIds)
	{
		a_sb.Append($"\n<b><color={a_colour}>{a_server}</color> ({a_layers.Count})</b>\n");
		foreach (VoiceFoundLayer layer in a_layers)
		{
			string line = $"{layer.meaning:F2}  {VoiceText.Plain(layer.spoken)}  <size=80%>{VoiceText.Plain(layer.group)}</size>";
			if (layer.has_description)
			{
				line = $"{line}  <size=80%>Description available</size>";
			}
			if (a_pickedIds.Contains(layer.id))
			{
				line = $"<b>{line}</b>  <color={PICKED_COLOUR}>picked</color>";
			}
			if (layer.on_map == VoiceWords.ON_MAP_NO)
			{
				line = $"<color={OUTSIDE_COLOUR}>{line}  (outside the map)</color>";
			}
			a_sb.Append(line);
			a_sb.Append("\n");
		}
	}

	private static VoiceHistoryEntry Download(VoiceDownload a_download, int a_turnNumber)
	{
		VoiceHistoryEntry entry = new VoiceHistoryEntry();
		entry.kind = EKind.Download;
		entry.title = $"Downloaded {VoiceText.Plain(a_download.title)}";
		entry.subtitle = $"turn {a_turnNumber}, {DescribeCounts(a_download)}";
		if (!a_download.ok)
		{
			entry.kind = EKind.Failed;
			entry.title = $"Not downloaded: {VoiceText.Plain(a_download.title)}";
			entry.subtitle = $"turn {a_turnNumber}";
		}

		StringBuilder sb = new StringBuilder();
		sb.Append($"<b>{entry.title}</b>\n\n{VoiceText.Plain(a_download.line)}\n\n");
		sb.Append($"Server: {ServerName(a_download.source)}\n");
		sb.Append($"Name on the server: {VoiceText.Plain(a_download.name)}\n");
		if (a_download.ok)
		{
			sb.Append($"Came as: {DescribeCounts(a_download)}\n");
		}
		if (a_download.took_ms > 0)
		{
			sb.Append($"Took: {TookText(a_download.took_ms)}\n");
		}
		entry.detail = sb.ToString();
		return entry;
	}

	// Under a second in milliseconds, so a quick step reads "40 ms" rather than "0.0 s".
	private static string TookText(int a_milliseconds)
	{
		if (a_milliseconds < 1000)
		{
			return $"{a_milliseconds} ms";
		}
		float seconds = a_milliseconds / 1000f;
		return $"{seconds:F1} s";
	}

	private static string DescribeCounts(VoiceDownload a_download)
	{
		if (a_download.kind == VoiceWords.DOWNLOAD_PICTURE)
		{
			return "a picture";
		}
		if (a_download.kind == VoiceWords.DOWNLOAD_GROUP)
		{
			return $"a group, {a_download.objects} objects";
		}
		return $"{a_download.features} shapes, {a_download.objects} objects";
	}

	private static VoiceHistoryEntry MapChange(VoiceTurn a_turn, VoiceOperation a_operation, int a_turnNumber)
	{
		VoiceHistoryEntry entry = new VoiceHistoryEntry();
		entry.kind = EKind.MapChange;
		string layers = string.Join(", ", a_operation.layers);
		entry.title = $"{PastTense(a_operation.action)} {VoiceText.Plain(layers)}";
		entry.subtitle = $"turn {a_turnNumber}";
		entry.detail = $"<b>{entry.title}</b>\n\nSaid: {VoiceText.Plain(a_turn.transcript)}\n\nOn the map: {a_turn.applied}";
		return entry;
	}

	private static string PastTense(string a_action)
	{
		switch (a_action)
		{
			case VoiceWords.ACTION_SHOW:
				return "Showed";
			case VoiceWords.ACTION_HIDE:
				return "Hid";
			case VoiceWords.ACTION_TOGGLE:
				return "Switched";
			case VoiceWords.ACTION_COLOUR:
				return "Coloured";
			default:
				return a_action;
		}
	}

	private static VoiceHistoryEntry Measure(VoiceTurn a_turn, VoiceMeasure a_measure, int a_turnNumber)
	{
		VoiceHistoryEntry entry = new VoiceHistoryEntry();
		entry.kind = EKind.Measure;
		string layers = VoiceText.Plain(a_measure.a);
		if (!string.IsNullOrEmpty(a_measure.b))
		{
			layers = $"{layers} and {VoiceText.Plain(a_measure.b)}";
		}
		entry.title = $"Measured {a_measure.op}: {layers}";
		if (a_measure.op == VoiceWords.MEASURE_DESCRIBE)
		{
			entry.title = $"Description of {layers}";
		}
		if (a_measure.IsMadeLayer)
		{
			entry.kind = EKind.Made;
			string steps = string.Join(" then ", a_measure.plan_ops);
			entry.title = $"Made: {VoiceText.Plain(steps)}";
		}
		entry.subtitle = $"turn {a_turnNumber}";
		if (a_measure.value.HasValue)
		{
			entry.subtitle = $"turn {a_turnNumber}, {a_measure.value.Value:0.##} {VoiceText.Plain(a_measure.unit)}";
		}
		if (!a_measure.ok)
		{
			entry.kind = EKind.Failed;
			entry.subtitle = $"turn {a_turnNumber}, refused";
		}

		StringBuilder sb = new StringBuilder();
		sb.Append($"<b>{entry.title}</b>\n\n");
		if (a_turn.transcript != null)
		{
			sb.Append($"Said: {VoiceText.Plain(a_turn.transcript)}\n\n");
		}
		sb.Append($"{VoiceText.Plain(a_measure.line)}\n");
		if (a_measure.details.Count > 0)
		{
			sb.Append($"\nAbout: {VoiceText.Plain(string.Join(", ", a_measure.details))}\n");
		}
		if (!string.IsNullOrEmpty(a_measure.working))
		{
			sb.Append($"\n<b>Working</b>\n{VoiceText.Plain(a_measure.working)}\n\n");
		}
		if (a_measure.took_ms > 0)
		{
			sb.Append($"Took: {TookText(a_measure.took_ms)}\n");
		}
		if (!a_measure.IsMadeLayer)
		{
			sb.Append("\n<size=85%>A question only: nothing on the map changed.</size>");
		}
		entry.detail = sb.ToString();
		return entry;
	}

	private static VoiceHistoryEntry MapReset(VoiceResponse a_response, int a_turnNumber)
	{
		VoiceHistoryEntry entry = new VoiceHistoryEntry();
		entry.kind = EKind.MapChange;
		entry.title = "Reset layers";
		entry.subtitle = $"turn {a_turnNumber}, {VoiceText.Plain(a_response.speaker)}";
		entry.detail = $"<b>{entry.title}</b>\n\n{VoiceText.Plain(a_response.reply)}\n\nEvery layer is switched on or off as the session started: the config's starting layers on, the rest off. Where layers sit on the table did not change.\n\n<size=85%>Changes before this can no longer be undone by voice.</size>";
		return entry;
	}

	private static VoiceHistoryEntry Pick(VoiceTurn a_turn, int a_turnNumber)
	{
		VoiceLayersByServer picks = a_turn.response.picks;
		VoiceHistoryEntry entry = new VoiceHistoryEntry();
		entry.kind = EKind.Pick;
		entry.title = "Picked from earlier results";
		int count = picks.Count;
		entry.subtitle = $"turn {a_turnNumber}, {count} layers, no new search";

		StringBuilder sb = new StringBuilder();
		sb.Append($"<b>{entry.title}</b>\n\nSaid: {VoiceText.Plain(a_turn.transcript)}\n");
		// Only the servers it picked from: a heading with (0) under it reads as a search that found nothing.
		HashSet<string> none = new HashSet<string>();
		if (picks.geoserver.Count > 0)
		{
			AppendServer(sb, GEOSERVER_NAME, GEOSERVER_COLOUR, picks.geoserver, none);
		}
		if (picks.emodnet.Count > 0)
		{
			AppendServer(sb, EMODNET_NAME, EMODNET_COLOUR, picks.emodnet, none);
		}
		entry.detail = sb.ToString();
		return entry;
	}

	private static VoiceHistoryEntry Failed(VoiceTurn a_turn, int a_turnNumber)
	{
		VoiceHistoryEntry entry = new VoiceHistoryEntry();
		entry.kind = EKind.Failed;
		entry.title = "The sentence failed";
		entry.subtitle = $"turn {a_turnNumber}";

		StringBuilder sb = new StringBuilder();
		sb.Append($"<b>{entry.title}</b>\n\n");
		if (a_turn.transcript != null)
		{
			sb.Append($"Said: {VoiceText.Plain(a_turn.transcript)}\n\n");
		}
		sb.Append($"{VoiceText.Plain(a_turn.error)}\n\n");
		sb.Append("<size=85%>Nothing was changed, searched or downloaded. The Sources tab shows which service is down.</size>");
		entry.detail = sb.ToString();
		return entry;
	}

	private static HashSet<string> PickedIds(VoiceLayersByServer a_picks)
	{
		HashSet<string> ids = new HashSet<string>();
		foreach (VoiceFoundLayer layer in a_picks.All())
		{
			ids.Add(layer.id);
		}
		return ids;
	}

	private static string ServerName(string a_source)
	{
		if (a_source == VoiceWords.SOURCE_GEOSERVER)
		{
			return GEOSERVER_NAME;
		}
		if (a_source == VoiceWords.SOURCE_EMODNET)
		{
			return EMODNET_NAME;
		}
		return a_source;
	}
}
