using System;
using System.Collections.Generic;
using UnityEngine;

/// <summary>
/// The fixed set of colours a pen can draw with. Shared by the pen tool station (which builds its colour menu from it)
/// and the drawing GIS layer (which turns each colour into a layer type).
/// Lines only store their colour, so a line's palette entry is found by matching that colour.
/// Required to use line colour as type for the REST API export of drawings.
/// </summary>
[CreateAssetMenu(fileName = "PenColorPalette", menuName = "MSP/Pen/Pen Color Palette")]
public class PenColorPalette : ScriptableObject
{
	[Serializable]
	public class Entry
	{
		[SerializeField] private string m_name;
		[SerializeField] private Color m_color = Color.black;

		public string Name => m_name;
		public Color Color => m_color;
	}

	[SerializeField] private Entry[] m_entries = Array.Empty<Entry>();

	public IReadOnlyList<Entry> Entries => m_entries;
	public int Count => m_entries.Length;

	/// <summary>
	/// Finds the entry whose colour matches a_color at 8-bit precision, so tiny float differences
	/// (serialization, networking) don't break the match.
	/// </summary>
	public bool TryGetIndex(Color a_color, out int a_index)
	{
		Color32 target = a_color;
		for (int i = 0; i < m_entries.Length; i++)
		{
			Color32 entryColor = m_entries[i].Color;
			if (entryColor.r == target.r && entryColor.g == target.g && entryColor.b == target.b && entryColor.a == target.a)
			{
				a_index = i;
				return true;
			}
		}

		a_index = -1;
		return false;
	}
}
