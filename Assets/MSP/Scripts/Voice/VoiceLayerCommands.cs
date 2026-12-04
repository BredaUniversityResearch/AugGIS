using System;
using System.Collections.Generic;
using MSP.Scripts.GisData;
using Newtonsoft.Json.Linq;
using POV_Unity;
using UnityEngine;

/// <summary>
/// Applies the operations the interface returned to the session's layers, through the same
/// server RPC the layer menu uses, and describes what it did for the voice panel.
/// The actions are the ones the interface allows: show, hide, toggle, and colour, which the
/// host stores in the database before every headset draws the layer again.
/// </summary>
public static class VoiceLayerCommands
{
	public const string NOTHING_APPLIED = "nothing to apply";
	private const string RECOLOUR_UNDONE = "Recolouring undone";

	/// <summary>
	/// The loaded session's layers a voice command may act on. Static layers and layers with no
	/// display method are left out: the layer menu leaves them out too, and a static layer has no
	/// control anywhere to switch it back on, so hiding one by voice would be a one-way trip.
	/// </summary>
	public static List<ALayer> CommandableLayers()
	{
		List<ALayer> layers = new List<ALayer>();

		if (LayerManager.Instance == null)
		{
			return layers;
		}

		ImportedConfigRoot config = ImportedConfigRoot.Instance;
		if (config == null || !config.ImportComplete)
		{
			// m_displayMethodConfig is only filled during the import, so there is nothing to filter on yet.
			return layers;
		}

		foreach (ALayer layer in LayerManager.Instance.AllLayers)
		{
			if (layer.DisplayMethods.Count == 0)
			{
				continue;
			}
			if (config.m_displayMethodConfig.IsStaticLayer(layer))
			{
				continue;
			}
			layers.Add(layer);
		}
		return layers;
	}

	/// <summary>The name a layer is sent and spoken by: its short name, or its full name when it has none.</summary>
	public static string DisplayName(ALayer a_layer)
	{
		if (string.IsNullOrEmpty(a_layer.@short))
		{
			return a_layer.name;
		}
		return a_layer.@short;
	}

	/// <summary>The display names of the given layers, in the same order.</summary>
	public static List<string> Names(List<ALayer> a_layers)
	{
		List<string> names = new List<string>();
		foreach (ALayer layer in a_layers)
		{
			names.Add(DisplayName(layer));
		}
		return names;
	}

	/// <summary>
	/// Applies every operation in order and returns one line per operation, or a reason when
	/// nothing was applied. <paramref name="a_layers"/> is the set a command may act on, which
	/// is also the set whose names were sent to the interface.
	/// </summary>
	public static string Apply(VoiceResponse a_response, List<ALayer> a_layers)
	{
		if (a_response.operations.Count == 0)
		{
			return NOTHING_APPLIED;
		}

		if (LayerManager.Instance == null || !LayerManager.Instance.IsSpawned)
		{
			// The RPC needs a spawned LayerManager, so say so rather than throwing on the panel.
			Debug.LogWarning("[Voice] No spawned LayerManager, commands not applied.");
			return "no session, nothing applied";
		}

		List<string> lines = new List<string>();
		foreach (VoiceOperation op in a_response.operations)
		{
			string line = ApplyOperation(op, a_layers);
			if (!string.IsNullOrEmpty(line))
			{
				lines.Add(line);
			}
		}

		if (lines.Count == 0)
		{
			return NOTHING_APPLIED;
		}
		return string.Join("\n", lines);
	}

	private static string ApplyOperation(VoiceOperation a_operation, List<ALayer> a_layers)
	{
		List<ALayer> named = Resolve(a_operation.layers, a_layers);
		if (named.Count == 0)
		{
			Debug.LogWarning($"[Voice] No layer in this session matches '{a_operation}', ignored.");
			return null;
		}

		switch (a_operation.action)
		{
			case VoiceWords.ACTION_SHOW:
				SetAll(named, VisibleMode());
				return $"shown: {NameList(named)}";
			case VoiceWords.ACTION_HIDE:
				SetAll(named, LayerVisualizationMode.Off);
				return $"hidden: {NameList(named)}";
			case VoiceWords.ACTION_TOGGLE:
				return ApplyToggle(named);
			case VoiceWords.ACTION_COLOUR:
				return ApplyColour(a_operation, named);
		}

		Debug.LogWarning($"[Voice] Unknown action '{a_operation.action}', ignored.");
		return null;
	}

	private static string ApplyToggle(List<ALayer> a_named)
	{
		List<ALayer> shown = new List<ALayer>();
		List<ALayer> hidden = new List<ALayer>();

		foreach (ALayer layer in a_named)
		{
			if (IsOff(layer))
			{
				Set(layer, VisibleMode());
				shown.Add(layer);
			}
			else
			{
				Set(layer, LayerVisualizationMode.Off);
				hidden.Add(layer);
			}
		}

		List<string> parts = new List<string>();
		if (shown.Count > 0)
		{
			parts.Add($"shown: {NameList(shown)}");
		}
		if (hidden.Count > 0)
		{
			parts.Add($"hidden: {NameList(hidden)}");
		}
		return string.Join("\n", parts);
	}

	// The host stores the colour and then every headset draws the layer again, so the line says what was asked for.
	private static string ApplyColour(VoiceOperation a_operation, List<ALayer> a_named)
	{
		WorldManager worldManager = null;
		if (SessionManager.Instance != null)
		{
			worldManager = SessionManager.Instance.WorldManager;
		}
		if (worldManager == null)
		{
			return "no session, no colour changed";
		}

		List<string> lines = new List<string>();
		foreach (ALayer layer in a_named)
		{
			int[] typeIndices = TypeIndices(layer, a_operation.types);
			if (typeIndices.Length == 0)
			{
				Debug.LogWarning($"[Voice] Layer '{DisplayName(layer)}' has none of the types '{a_operation}' names, ignored.");
				continue;
			}
			bool hasExactFields = a_operation.fields != null && a_operation.fields.Count > 0;
			if (hasExactFields)
			{
				worldManager.SetTypeColourFields(layer.LayerId, FieldsByType(typeIndices, a_operation.fields));
			}
			else
			{
				worldManager.ChangeTypeColours(layer.LayerId, typeIndices, a_operation.colour);
			}

			string typeList = string.Join(", ", a_operation.types);
			if (a_operation.undo)
			{
				lines.Add($"{RECOLOUR_UNDONE}: {DisplayName(layer)} ({typeList})");
			}
			else
			{
				lines.Add($"coloured: {DisplayName(layer)} ({typeList}) {a_operation.name}");
			}
		}

		if (lines.Count == 0)
		{
			return null;
		}
		return string.Join("\n", lines);
	}

	// The same colour fields for each of the types, as WorldManager.SetTypeColourFields takes them; a null field is removed.
	private static string FieldsByType(int[] a_typeIndices, Dictionary<string, string> a_fields)
	{
		JObject fields = new JObject();
		foreach (KeyValuePair<string, string> field in a_fields)
		{
			if (field.Value == null)
			{
				fields[field.Key] = JValue.CreateNull();
			}
			else
			{
				fields[field.Key] = field.Value;
			}
		}

		JObject fieldsByType = new JObject();
		foreach (int typeIndex in a_typeIndices)
		{
			fieldsByType[typeIndex.ToString()] = fields.DeepClone();
		}
		return fieldsByType.ToString(Newtonsoft.Json.Formatting.None);
	}

	// The positions in the layer's types of the type names given, matched without case like layer names.
	private static int[] TypeIndices(ALayer a_layer, List<string> a_typeNames)
	{
		List<int> indices = new List<int>();
		if (a_layer.types == null)
		{
			return indices.ToArray();
		}

		for (int i = 0; i < a_layer.types.Length; i++)
		{
			string typeName = a_layer.types[i].Value<string>("name");
			foreach (string wanted in a_typeNames)
			{
				bool matches = string.Equals(typeName, wanted, StringComparison.OrdinalIgnoreCase);
				if (matches && !indices.Contains(i))
				{
					indices.Add(i);
				}
			}
		}
		return indices.ToArray();
	}

	/// <summary>
	/// Each type of the layer with the colour it shows now, [{"name": "Planned", "colour": "#FF0400"}, ...], sent with
	/// each sentence so the interface can name the types and undo a colour change.
	/// </summary>
	public static JArray TypesWithColours(ALayer a_layer)
	{
		JArray types = new JArray();
		if (a_layer.types == null)
		{
			return types;
		}

		string drawnField = DrawnColourField(a_layer);
		foreach (JObject type in a_layer.types)
		{
			string typeName = type.Value<string>("name");
			if (string.IsNullOrEmpty(typeName))
			{
				continue;
			}
			JObject entry = new JObject();
			entry["name"] = typeName;
			entry["colour"] = LayerTypeColour.Current(type, drawnField);
			// Every colour field as it is, so an undo can put a type with different fill and line colours back exactly
			entry["fields"] = LayerTypeColour.Fields(type);
			types.Add(entry);
		}
		return types;
	}

	// The same tags VectorLayer uses to pick its display method.
	private static string DrawnColourField(ALayer a_layer)
	{
		if (a_layer.HasTag("Polygon"))
		{
			return "polygonColor";
		}
		if (a_layer.HasTag("Line"))
		{
			return "lineColor";
		}
		return "pointColor";
	}

	// The interface only returns names it was sent, but a name is matched without case so a model
	// that recapitalises one does not silently drop the command. Two layers sharing a short name
	// both match, which is what a speaker naming that short name means.
	private static List<ALayer> Resolve(List<string> a_names, List<ALayer> a_layers)
	{
		List<ALayer> found = new List<ALayer>();

		foreach (string name in a_names)
		{
			foreach (ALayer layer in a_layers)
			{
				bool matches = string.Equals(DisplayName(layer), name, StringComparison.OrdinalIgnoreCase);
				if (matches && !found.Contains(layer))
				{
					found.Add(layer);
				}
			}
		}
		return found;
	}

	/// <summary>
	/// Puts every layer in <paramref name="a_layers"/> back as the session started it: the config's
	/// starting layers on, the rest off (LayerManager.OnLayerImported), and every type colour changed
	/// since then back to its start colour (the host remembers those). Only layers whose state differs
	/// are sent. Returns one line for the panel.
	/// </summary>
	public static string ResetToSessionStart(List<ALayer> a_layers)
	{
		if (LayerManager.Instance == null || !LayerManager.Instance.IsSpawned)
		{
			return "no session, the map was not reset";
		}

		ImportedConfigRoot config = ImportedConfigRoot.Instance;
		if (config == null)
		{
			return "no layers loaded yet, the map was not reset";
		}

		if (SessionManager.Instance != null && SessionManager.Instance.WorldManager != null)
		{
			SessionManager.Instance.WorldManager.ResetTypeColours();
		}

		List<ALayer> shown = new List<ALayer>();
		List<ALayer> hidden = new List<ALayer>();
		foreach (ALayer layer in a_layers)
		{
			bool startsOn = config.m_displayMethodConfig.IsStartingLayer(layer);
			bool isOn = !IsOff(layer);
			if (startsOn && !isOn)
			{
				Set(layer, VisibleMode());
				shown.Add(layer);
			}
			if (!startsOn && isOn)
			{
				Set(layer, LayerVisualizationMode.Off);
				hidden.Add(layer);
			}
		}

		// Only the host knows which colours changed, so this line says what was asked for.
		string colourLine = RECOLOUR_UNDONE;
		if (shown.Count == 0 && hidden.Count == 0)
		{
			return "every layer was already shown or hidden as the session started\n" + colourLine;
		}
		List<string> parts = new List<string>();
		if (shown.Count > 0)
		{
			parts.Add($"shown again: {NameList(shown)}");
		}
		if (hidden.Count > 0)
		{
			parts.Add($"hidden again: {NameList(hidden)}");
		}
		parts.Add(colourLine);
		return string.Join("\n", parts);
	}

	private static void SetAll(List<ALayer> a_layers, LayerVisualizationMode a_mode)
	{
		foreach (ALayer layer in a_layers)
		{
			Set(layer, a_mode);
		}
	}

	private static void Set(ALayer a_layer, LayerVisualizationMode a_mode)
	{
		LayerManager.Instance.SetLayerVisualization(a_layer.LayerId, a_mode);
	}

	/// <summary>
	/// The names of the layers in <paramref name="a_layers"/> that are on right now, sent with each sentence so
	/// the interface can undo a change to the real earlier state. Empty outside a session.
	/// </summary>
	public static List<string> ShownNames(List<ALayer> a_layers)
	{
		List<string> names = new List<string>();
		if (LayerManager.Instance == null || !LayerManager.Instance.IsSpawned)
		{
			return names;
		}

		foreach (ALayer layer in a_layers)
		{
			if (!IsOff(layer))
			{
				names.Add(DisplayName(layer));
			}
		}
		return names;
	}

	private static bool IsOff(ALayer a_layer)
	{
		LayerInstanceData data = LayerManager.Instance.GetLayerData(a_layer.LayerId);
		return data.m_visualizationMode == LayerVisualizationMode.Off;
	}

	// The mode the layer menu switches a layer on with, so voice and the menu agree on "visible".
	private static LayerVisualizationMode VisibleMode()
	{
		return LayerManager.Instance.LayerVisualisationSetting;
	}

	private static string NameList(List<ALayer> a_layers)
	{
		return string.Join(", ", Names(a_layers));
	}
}
