using System.Collections.Generic;
using Newtonsoft.Json.Linq;
using POV_Unity;
using UnityEngine;

namespace MSP.Scripts.GisData
{
	/// <summary>
	/// Serves the tools placed on the map (MapPlaceableTool, e.g. pawns) as a point
	/// vector layer, in the same manifest format and coordinate space as
	/// SqliteLayerPayloadProvider. Only tools that are currently placed on the map are
	/// included. Each distinct tool station entry (category + entry) becomes one entry
	/// in the layer's types catalogue.
	/// </summary>
	public class PlaceableLayerPayloadProvider : ILayerPayloadProvider
	{
		public const int PLACEABLE_LAYER_ID = -2;

		private readonly GameObjectSet m_placeableSet;
		private readonly ToolStationElementConfig m_toolStationConfig;

		/// <param name="a_placeableSet">Set holding the placeable tools, e.g. MapPawnSet.
		/// Objects without a MapPlaceableTool are skipped, so a mixed set like MapToolSet works too.</param>
		/// <param name="a_toolStationConfig">Optional. Used to name types after their tool station category.</param>
		public PlaceableLayerPayloadProvider(GameObjectSet a_placeableSet, ToolStationElementConfig a_toolStationConfig = null)
		{
			m_placeableSet = a_placeableSet;
			m_toolStationConfig = a_toolStationConfig;
		}

		public bool TryGetAsset(int a_layerId, string a_assetKey, out LayerAsset a_asset)
		{
			a_asset = null;
			return false;
		}

		public bool TryGetDatasetInfo(out JObject a_datasetInfo)
		{
			a_datasetInfo = null;
			return false;
		}

		public bool TryGetManifest(int a_layerId, out JObject a_manifest)
		{
			if (a_layerId != PLACEABLE_LAYER_ID)
			{
				a_manifest = null;
				return false;
			}

			BuildObjectsAndTypes(out JArray objects, out JArray types);

			a_manifest = new JObject
			{
				["id"] = PLACEABLE_LAYER_ID,
				["kind"] = LayerKind.Vector.ToString(),
				["sortOrder"] = 2,
				["name"] = "Placed tools",
				["short"] = "PlacedTools",
				["tags"] = new JArray("Point", "Placeable"),
				["types"] = types,
				["data"] = new JObject { ["objects"] = objects },
				["assets"] = new JArray()
			};
			return true;
		}

		private void BuildObjectsAndTypes(out JArray a_objects, out JArray a_types)
		{
			a_objects = new JArray();
			a_types = new JArray();

			//(category, entry) -> index into a_types
			Dictionary<(int, int), int> typeIndices = new Dictionary<(int, int), int>();

			foreach (GameObject placeableObject in m_placeableSet)
			{
				if (placeableObject == null)
					continue;

				MapPlaceableTool tool = placeableObject.GetComponent<MapPlaceableTool>();
				if (tool == null || !tool.IsPlaced)
					continue;

				ToolStationSelection selection = placeableObject.GetComponent<ToolStationSelection>();
				ToolStation.IndexData indexData = selection != null
					? selection.StationIndexData
					: new ToolStation.IndexData { CategoryIndex = -1, EntryIndex = -1 };

				string visualName = placeableObject.TryGetComponent(out IPlaceableVisual visual) && visual.VisualsPrefab != null
					? visual.VisualsPrefab.name
					: placeableObject.name;
				string categoryName = GetCategoryName(indexData.CategoryIndex);

				(int, int) typeKey = (indexData.CategoryIndex, indexData.EntryIndex);
				if (!typeIndices.TryGetValue(typeKey, out int typeIndex))
				{
					typeIndex = a_types.Count;
					typeIndices.Add(typeKey, typeIndex);
					a_types.Add(new JObject
					{
						["name"] = categoryName != null ? $"{categoryName} - {visualName}" : visualName
					});
				}

				Transform toolTransform = tool.transform;
				a_objects.Add(new JObject
				{
					["points"] = new JArray(WorldToConfigPoint(toolTransform.position)),
					["gaps"] = JValue.CreateNull(),
					["types"] = new JArray(typeIndex),
					["metadata"] = new JObject
					{
						["category"] = categoryName,
						["categoryIndex"] = indexData.CategoryIndex,
						["entryIndex"] = indexData.EntryIndex,
						["visual"] = visualName,
						["heading"] = WorldToConfigHeading(toolTransform.forward)
					}
				});
			}
		}

		private string GetCategoryName(int a_categoryIndex)
		{
			if (m_toolStationConfig == null || a_categoryIndex < 0 || a_categoryIndex >= m_toolStationConfig.categorySettings.Count)
				return null;
			return m_toolStationConfig.categorySettings[a_categoryIndex].name;
		}

		//Unity world position -> dataset-projection [x, y], the same space
		//SqliteLayerPayloadProvider serves (see DrawingLayerPayloadProvider for the chain).
		//Height above the map is dropped.
		private static JArray WorldToConfigPoint(Vector3 a_worldPosition)
		{
			ImportedConfigRoot configRoot = ImportedConfigRoot.Instance;
			Vector3 rootLocal = configRoot.transform.InverseTransformPoint(a_worldPosition);
			Vector3 config = configRoot.WorldToConfigSpace(rootLocal);
			return new JArray(config.x, config.z);
		}

		//Direction the tool faces on the map, in degrees clockwise from the dataset's +y
		//axis (grid north), in [0, 360).
		private static float WorldToConfigHeading(Vector3 a_worldForward)
		{
			Vector3 rootLocal = ImportedConfigRoot.Instance.transform.InverseTransformDirection(a_worldForward);
			float heading = Mathf.Atan2(rootLocal.x, rootLocal.z) * Mathf.Rad2Deg;
			return heading < 0f ? heading + 360f : heading;
		}
	}
}
