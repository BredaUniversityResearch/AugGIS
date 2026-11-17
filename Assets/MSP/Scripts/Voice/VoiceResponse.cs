using System;
using System.Collections.Generic;
using Newtonsoft.Json;

/// <summary>The words the interface and the headset agree on, as they appear in the interface's JSON.</summary>
public static class VoiceWords
{
	public const string ACTION_SHOW = "show";
	public const string ACTION_HIDE = "hide";
	public const string ACTION_TOGGLE = "toggle";

	public const string KIND_CONFIRM = "confirm";

	public const string DOWNLOAD_PICTURE = "picture";
	public const string DOWNLOAD_GROUP = "group";

	public const string SOURCE_GEOSERVER = "geoserver";
	public const string SOURCE_EMODNET = "emodnet";

	public const string ON_MAP_NO = "no";
}

/// <summary>One change to layers on the map: show, hide or toggle, and the layers it applies to.</summary>
[Serializable]
public class VoiceOperation
{
	public string action;
	public List<string> layers = new List<string>();

	public override string ToString()
	{
		string layerList = string.Join(", ", layers);
		return $"{action}: {layerList}";
	}
}

/// <summary>A layer from the online catalogue that a search found, as the voice panel lists it.</summary>
[Serializable]
public class VoiceFoundLayer
{
	public string id;
	public string spoken;
	public string group;
	public float meaning;
	// "yes", "no" or "unknown": whether the layer's area overlaps the map. Only search results carry it.
	public string on_map;
}

/// <summary>
/// Catalogue layers by the map server they are on, closest first: every layer one search returned,
/// or the layers picked for the speaker.
/// </summary>
[Serializable]
public class VoiceLayersByServer
{
	public List<VoiceFoundLayer> geoserver = new List<VoiceFoundLayer>();
	public List<VoiceFoundLayer> emodnet = new List<VoiceFoundLayer>();

	public int Count
	{
		get { return geoserver.Count + emodnet.Count; }
	}

	public List<VoiceFoundLayer> All()
	{
		List<VoiceFoundLayer> all = new List<VoiceFoundLayer>(geoserver);
		all.AddRange(emodnet);
		return all;
	}
}

/// <summary>
/// What the interface needs back with the next sentence to continue the same conversation: only its id.
/// The helper keeps the whole conversation. Each headset holds its own, so each person has their own.
/// </summary>
[Serializable]
public class VoiceConversation
{
	public string id = "";
}

[Serializable]
public class VoiceSearch
{
	public string query;
	public bool nothing_close;
	public VoiceLayersByServer results = new VoiceLayersByServer();
}

/// <summary>
/// The outcome of one spoken download. The layer is downloaded on the helper and thrown away there,
/// so only the counts and the line to show come back, never the layer itself.
/// </summary>
[Serializable]
public class VoiceDownload
{
	public bool ok;
	public string source;
	public string name;
	public string title;
	// "shapes", "group" or "picture", and "" when the download was refused.
	public string kind;
	public int features;
	public int objects;
	public string line;
	public int took_ms;
}

/// <summary>
/// The outcome of one spoken measure, such as how much of one layer lies in another. It is worked
/// out on the helper and changes nothing on the map.
/// </summary>
[Serializable]
public class VoiceMeasure
{
	public bool ok;
	// "area", "length", "count", "overlap", "inside" or "distance".
	public string op;
	// The titles of the layers measured; b is "" for a question about one layer.
	public string a;
	public string b;
	// Null when the measure was refused.
	public double? value;
	public string unit;
	public string line;
	public int took_ms;
}

/// <summary>What <c>GET /health</c> on the interface returns: one word per service, and whether all are up.</summary>
[Serializable]
public class VoiceHealth
{
	// "interface" is a C# keyword, so this one field cannot carry the JSON's name.
	[JsonProperty("interface")]
	public string interfaceState;
	public string whisper;
	public string search;

	// Each map server and how many layers it gave, such as "EMODnet Bathymetry": "12". Empty when the search did not answer.
	public Dictionary<string, string> sources = new Dictionary<string, string>();
	public int catalogue_layers;
	public bool geoserver_login;
}

/// <summary>
/// What <c>POST /voice</c> on the interface returns for one spoken sentence: what was heard, the
/// changes to apply to the map, the catalogue layers found, the downloads tried, and what to say back.
/// <see cref="VoiceLayerCommands"/> applies the operations to the session's layers.
/// </summary>
[Serializable]
public class VoiceResponse
{
	public string transcript;
	public List<VoiceOperation> operations = new List<VoiceOperation>();
	public VoiceLayersByServer picks = new VoiceLayersByServer();
	public string reply;

	// What the turn was: "done", "follow-up", "confirm" (nothing changed yet, waiting for a yes or no),
	// "confirmed", "cancelled", "clarify" (a question back, with choices), "undone", "measured" or "failed".
	public string kind;
	// For a follow-up, how the model understood the whole request, shown above the reply.
	public string understood;

	public List<VoiceSearch> searches = new List<VoiceSearch>();
	public List<VoiceDownload> downloads = new List<VoiceDownload>();
	public List<VoiceMeasure> measures = new List<VoiceMeasure>();
	public VoiceConversation conversation = new VoiceConversation();
	public string error;

	public static VoiceResponse FromJson(string a_json)
	{
		// A member the JSON gives as null is skipped, so every list keeps its empty default and
		// the panel can walk through it.
		JsonSerializerSettings settings = new JsonSerializerSettings();
		settings.NullValueHandling = NullValueHandling.Ignore;

		VoiceResponse response = JsonConvert.DeserializeObject<VoiceResponse>(a_json, settings);
		if (response == null)
		{
			throw new ArgumentException("Not a VoiceResponse JSON object");
		}
		return response;
	}

	public bool IsWaitingForYesOrNo
	{
		get { return kind == VoiceWords.KIND_CONFIRM; }
	}
}
