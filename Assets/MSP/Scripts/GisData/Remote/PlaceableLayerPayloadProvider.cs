using System.Collections.Generic;
using Newtonsoft.Json.Linq;
using POV_Unity;
using UnityEngine;

namespace MSP.Scripts.GisData
{
	/// <summary>
	/// Serves the tools placed on the map (MapPlaceableTool, e.g. pawns and layer probes) as a point vector layer,
	/// in the same manifest format and coordinate space as SqliteLayerPayloadProvider.
	/// Only tools that are currently placed on the map are included.
	/// Each distinct entry (visuals prefab) becomes one entry in the layer's types catalogue.
	/// </summary>
	public class PlaceableLayerPayloadProvider : ILayerPayloadProvider
	{
		public const int PLACEABLE_LAYER_ID = -2;
		public const string PLACEABLE_LAYER_NAME = "Placed tools";

		private readonly GameObjectSet[] m_placeableSets;

		/// <param name="a_placeableSets">Sets holding the placeable tools, e.g. MapPawnSet and MapToolSet.
		/// Objects without a MapPlaceableTool are skipped, so mixed sets work too.</param>
		public PlaceableLayerPayloadProvider(params GameObjectSet[] a_placeableSets)
		{
			m_placeableSets = a_placeableSets;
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
				["name"] = PLACEABLE_LAYER_NAME,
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

			//entry name -> index into a_types
			Dictionary<string, int> typeIndices = new Dictionary<string, int>();

			foreach (GameObjectSet placeableSet in m_placeableSets)
			{
				if (placeableSet == null)
					continue;

				foreach (GameObject placeableObject in placeableSet)
				{
					if (placeableObject == null)
						continue;

					MapPlaceableTool tool = placeableObject.GetComponent<MapPlaceableTool>();
					if (tool == null || !tool.IsPlaced)
						continue;

					string entryName = placeableObject.TryGetComponent(out IPlaceableVisual visual) && visual.VisualsPrefab != null
						? visual.VisualsPrefab.name
						: placeableObject.name;

					if (!typeIndices.TryGetValue(entryName, out int typeIndex))
					{
						typeIndex = a_types.Count;
						typeIndices.Add(entryName, typeIndex);
						a_types.Add(new JObject { ["name"] = entryName });
					}

					a_objects.Add(new JObject
					{
						["points"] = new JArray { WorldToConfigPoint(tool.transform.position) },
						["gaps"] = JValue.CreateNull(),
						["types"] = new JArray(typeIndex),
						["metadata"] = new JObject
						{
							["entry"] = entryName,
							["heading"] = WorldToConfigHeading(tool.transform.forward)
						}
					});
				}
			}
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
