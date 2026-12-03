using System;
using System.Collections.Generic;
using Newtonsoft.Json;

/// <summary>The words the interface and the headset agree on, as they appear in the interface's JSON.</summary>
public static class VoiceWords
{
	public const string ACTION_SHOW = "show";
	public const string ACTION_HIDE = "hide";
	public const string ACTION_TOGGLE = "toggle";
	public const string ACTION_COLOUR = "colour";

	public const string KIND_CONFIRM = "confirm";

	public const string DOWNLOAD_PICTURE = "picture";
	public const string DOWNLOAD_GROUP = "group";

	public const string SOURCE_GEOSERVER = "geoserver";
	public const string SOURCE_EMODNET = "emodnet";

	public const string ON_MAP_NO = "no";

	public const string MODE_GROUP = "group";
	public const string MODE_PRIVATE = "private";

	public const string MEASURE_PLAN = "plan";
	public const string MEASURE_DESCRIBE = "describe";

	public const string KIND_MAP_RESET = "map_reset";
}

/// <summary>
/// The panel's two chats. Group is shared by every headset in the session and may change the map;
/// Private is this headset's own and may only ask.
/// </summary>
public enum EVoiceChat
{
	Group,
	Private
}

/// <summary>One change to layers on the map: show, hide, toggle or colour, and the layers it applies to.</summary>
[Serializable]
public class VoiceOperation
{
	public string action;
	public List<string> layers = new List<string>();

	// Only for colour: the layer's types to change, the colour as "#RRGGBB" or "#RRGGBBAA", and the word it was said as.
	public List<string> types = new List<string>();
	public string colour;
	public string name;
	// Only for an undo of a colour: each colour field exactly as it was ("polygonColor" -> "#85E2EC33"), null for a
	// field the types did not have. When given, it is used instead of colour.
	public Dictionary<string, string> fields;
	// Only for colour: true when this puts back the colours from before an earlier change.
	public bool undo;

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
	// Whether the layer's server writes a description of it, which "what is this layer" reads out.
	public bool has_description;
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

[Serializable]
public class VoiceSearch
{
	public string query;
	public bool nothing_close;
	public VoiceLayersByServer results = new VoiceLayersByServer();
}

/// <summary>
/// The outcome of one spoken download. The helper puts a layer of shapes on the session host's map itself,
/// so only the counts and the line to show come back, never the layer.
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
	// A question such as "overlap", "count" or "stats", or "plan" for a layer made on the helper.
	public string op;
	// The titles of the layers measured; b is "" for a question about one layer.
	public string a;
	public string b;
	// Null when the measure was refused.
	public double? value;
	public string unit;
	public string line;
	// The shape names the answer is about, at most a few.
	public List<string> details = new List<string>();
	// How the helper worked the number out, variables first, one per line.
	public string working;
	// For a plan, the operation of each step, such as "heatmap" then "peaks".
	public List<string> plan_ops = new List<string>();
	public int took_ms;

	public bool IsMadeLayer
	{
		get { return op == VoiceWords.MEASURE_PLAN; }
	}
}

/// <summary>Who cleared a conversation and when, from <c>POST /clear</c> or a group chat poll.</summary>
[Serializable]
public class VoiceCleared
{
	// How many times the conversation was cleared: a change means it was cleared since the last look.
	public int epoch;
	public string cleared_by;
	// "HH:mm" on the session host's clock.
	public string cleared_at;
}

/// <summary>One turn of the group chat as the session host keeps it, for the panels of every headset.</summary>
[Serializable]
public class VoiceLoggedTurn
{
	public int turn;
	public string speaker;
	public string at;
	public VoiceResponse response;
	// Set by VoiceGroupChannel.Put, so the headset that said it knows the host kept it.
	public string put_id;
}

/// <summary>The whole group chat as the host sends it: its last clear, the state the helper needs, the turns.</summary>
[Serializable]
public class VoiceGroupSnapshot : VoiceCleared
{
	// The helper's conversation state as JSON, sent with the next group sentence; "{}" for a new chat.
	public string state = "{}";
	public List<VoiceLoggedTurn> turns = new List<VoiceLoggedTurn>();
}

/// <summary>A headset's new group chat state and the turn that made it, sent to the host.</summary>
[Serializable]
public class VoicePut
{
	public string put_id;
	// The turn the state was at when the sentence was sent; the host refuses the put if it has moved on.
	public int base_turn;
	public string state;
	public VoiceLoggedTurn turn;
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
/// <see cref="VoiceLayerCommands"/> applies the operations to the session's layers. The answer also holds
/// the conversation's new "state", which VoiceClient takes out as text and keeps (private chat) or hands
/// to the host (group chat); it is not a field here, so it never travels inside a shown turn.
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
	public string error;

	// The turn number in its conversation, shared by everyone in the group chat; 0 when nothing was heard.
	public int turn;
	// "group" or "private", and who said it, such as "Anna" or "Headset 2".
	public string mode;
	public string speaker;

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

	/// <summary>Not a sentence: someone put the map back as the session started, and "reply" says who and when.</summary>
	public bool IsMapReset
	{
		get { return kind == VoiceWords.KIND_MAP_RESET; }
	}
}
