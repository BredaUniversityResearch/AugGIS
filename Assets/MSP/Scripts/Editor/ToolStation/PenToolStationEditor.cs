using UnityEditor;
using UnityEngine;

[CustomEditor(typeof(PenToolStation))]
public class PenToolStationEditor : ToolStationEditor
{
	SerializedProperty m_colorPalette;
	SerializedProperty m_thicknessEntries;

	
	private int m_assignedColorEntryCount = 0;
	private int m_assignedThicknessEntryCount = 0;

	// Called in OnEnable in the base class
	protected override void LoadProperties()
	{
		base.LoadProperties();

		m_colorPalette = serializedObject.FindProperty("m_colorPalette");
		m_thicknessEntries = serializedObject.FindProperty("m_thicknessEntries");
	}

	protected override void OnCategoryEntryCreated(ToolStationCategoryEntry a_entry, CategorySettings a_categorySettings, CategoryEntrySettings a_entrySettings)
	{
		if(a_categorySettings.name.ToLower() == "color")
		{
			PenToolStationColorCategoryEntry entry = a_entry as PenToolStationColorCategoryEntry;
			PenColorPalette palette = m_colorPalette.objectReferenceValue as PenColorPalette;
			if (palette == null || m_assignedColorEntryCount >= palette.Count)
			{
				Debug.LogError($"{nameof(PenToolStation)} has no colour palette assigned, or the palette has fewer colours than the colour category has entries.", target);
				return;
			}

			entry.SetPenColor(palette.Entries[m_assignedColorEntryCount].Color);
			m_assignedColorEntryCount++;
		}
		else if(a_categorySettings.name.ToLower() == "thickness")
		{
			(a_entry as PenToolStationThicknessCategoryEntry).SetThickness(m_thicknessEntries.GetArrayElementAtIndex(m_assignedThicknessEntryCount).floatValue);
			m_assignedThicknessEntryCount++;
		}
	}

	protected override void DestroyMenu()
	{
		base.DestroyMenu();
		m_assignedColorEntryCount = 0;
		m_assignedThicknessEntryCount = 0;
	}
}
