using System.Collections.Generic;
using Newtonsoft.Json.Linq;
using POV_Unity;
using UnityEngine;

namespace MSP.Scripts.GisData
{
    public class DrawingLayerPayloadProvider : ILayerPayloadProvider
    {
        public const int DRAWING_LAYER_ID = -1;

        GameObjectSet m_drawingLineSet;

        public DrawingLayerPayloadProvider(GameObjectSet a_drawingLineSet)
        {
            m_drawingLineSet = a_drawingLineSet;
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
            if(a_layerId != DRAWING_LAYER_ID)
            {
                a_manifest = null;
                return false;

            }

				a_manifest = new JObject
				{
					["id"] = DRAWING_LAYER_ID,
					["kind"] = LayerKind.Vector.ToString(),
					["sortOrder"] = 1,
					["name"] = "Drawing",
					["short"] = "Drawing",
					["tags"] = new JArray("Line", "Drawing"),
					["types"] = new JArray(new JObject { ["name"] = "Drawing" }),
					["data"] = BuildVectorData()
				};
				return true;
        }

        private JObject BuildVectorData()
		{
			JArray objects = new JArray();
			foreach (GameObject lineObject in m_drawingLineSet)
		    {
                if (lineObject == null)
                    continue;

				PenLine line = lineObject.GetComponent<PenLine>();
				if (line == null || line.PointCount == 0)
					continue;

				objects.Add(new JObject
				{
					["points"] = BuildConfigSpacePoints(line),
					["gaps"] = JValue.CreateNull(),
					["types"] = new JArray(0),
					["metadata"] = new JObject
					{
						["colour"] = "#" + ColorUtility.ToHtmlStringRGBA(line.LineColor),
						["width"] = line.LineWidth,
						["closed"] = line.IsClosed
					}
				});
			}

			return new JObject { ["objects"] = objects };
		}

		//Converts the line's points into dataset-projection coordinates ([[x, y], ...]),
		//the same space SqliteLayerPayloadProvider serves. Pen points are in the line's
		//local space; layers render in ImportedConfigRoot's local space, where a config
		//point (x, y) sits at ConfigToWorldSpaceXZ(x, y), so we go
		//line local -> Unity world -> ImportedConfigRoot local -> config (projected metres).
		//Height above the map is dropped, as it is for every vector layer.
		private static JArray BuildConfigSpacePoints(PenLine a_line)
		{
			ImportedConfigRoot configRoot = ImportedConfigRoot.Instance;
			Transform lineTransform = a_line.transform;
			Transform rootTransform = configRoot.transform;

			JArray points = new JArray();
			foreach (PenLinePoint point in a_line.Points)
			{
				Vector3 world = lineTransform.TransformPoint(point.Position);
				Vector3 rootLocal = rootTransform.InverseTransformPoint(world);
				Vector3 config = configRoot.WorldToConfigSpace(rootLocal);
				points.Add(new JArray(config.x, config.z));
			}
			return points;
		}
    }
}