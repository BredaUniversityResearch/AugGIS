using System;
using System.Collections.Generic;
using POV_Unity;
using UnityEngine;

/// <summary>
/// Applies the operations the interface returned to the session's layers, through the same
/// server RPC the layer menu uses, and describes what it did for the voice panel.
/// The actions are the ones the interface allows: show, hide and toggle.
/// </summary>
public static class VoiceLayerCommands
{
	public const string NOTHING_APPLIED = "nothing to apply";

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
	/// starting layers on, the rest off (LayerManager.OnLayerImported). Only layers whose state differs
	/// are sent. Returns one line for the panel.
	/// </summary>
	public static string ResetToSessionStart(List<ALayer> a_layers)
	{
		if (LayerManager.Instance == null || !LayerManager.Instance.IsSpawned)
		{
			return "no session, the map was not reset";
		}

		ImportedConfigRoot config = ImportedConfigRoot.Instance;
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

		if (shown.Count == 0 && hidden.Count == 0)
		{
			return "the map was already as the session started";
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
		LayerManager.Instance.SetLayerVisualizationServerRPC(a_layer.LayerIndex, a_mode);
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
		LayerInstanceData data = LayerManager.Instance.GetLayerData(a_layer.LayerIndex);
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
