using System.Collections.Generic;
using Newtonsoft.Json.Linq;
using POV_Unity;
using UnityEngine;

namespace MSP.Scripts.GisData
{
    public class DrawingLayerPayloadProvider : ILayerPayloadProvider
    {
        public const int DRAWING_LAYER_ID = -1;
        public const string DRAWING_LAYER_NAME = "Drawing";
        //Closed lines are served as their own polygon layer, because a layer holds one kind of geometry
        public const int DRAWING_AREAS_LAYER_ID = -3;
        public const string DRAWING_AREAS_LAYER_NAME = "Drawing areas";
        private const string OTHER_TYPE_NAME = "Other";
        private const int MIN_LINE_POINTS = 2;
        private const int MIN_AREA_POINTS = 3;

        private readonly GameObjectSet m_drawingLineSet;
        private readonly PenColorPalette m_colorPalette;

        //Layer types are the palette colours in palette order, followed by one "Other" type for lines whose colour isn't in the palette. 
        private int OtherTypeIndex => m_colorPalette != null ? m_colorPalette.Count : 0;

        public DrawingLayerPayloadProvider(GameObjectSet a_drawingLineSet, PenColorPalette a_colorPalette)
        {
            m_drawingLineSet = a_drawingLineSet;
            m_colorPalette = a_colorPalette;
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
            bool isLines = a_layerId == DRAWING_LAYER_ID;
            bool isAreas = a_layerId == DRAWING_AREAS_LAYER_ID;
            if (!isLines && !isAreas)
            {
                a_manifest = null;
                return false;
            }

            string name = DRAWING_LAYER_NAME;
            string geometryTag = "Line";
            if (isAreas)
            {
                name = DRAWING_AREAS_LAYER_NAME;
                geometryTag = "Polygon";
            }

			a_manifest = new JObject
			{
				["id"] = a_layerId,
				["kind"] = LayerKind.Vector.ToString(),
				["sortOrder"] = 1,
				["name"] = name,
				["short"] = name,
				["tags"] = new JArray(geometryTag, "Drawing"),
				["types"] = BuildTypes(),
				["data"] = BuildVectorData(isAreas)
			};
			return true;
        }

        private JArray BuildTypes()
		{
			JArray types = new JArray();
			if (m_colorPalette != null)
			{
				foreach (PenColorPalette.Entry entry in m_colorPalette.Entries)
				{
					types.Add(new JObject
					{
						["name"] = entry.Name,
						["colour"] = ToHex(entry.Color)
					});
				}
			}

			types.Add(new JObject { ["name"] = OTHER_TYPE_NAME });
			return types;
		}

		private int GetTypeIndex(Color a_lineColor)
		{
			if (m_colorPalette != null && m_colorPalette.TryGetIndex(a_lineColor, out int index))
				return index;
			return OtherTypeIndex;
		}

		private static string ToHex(Color a_color)
		{
			return "#" + ColorUtility.ToHtmlStringRGBA(a_color);
		}

        //The open lines, or with a_closed the closed ones; a line with too few points for its shape is left out
        private JObject BuildVectorData(bool a_closed)
		{
			int minPoints = MIN_LINE_POINTS;
			if (a_closed)
			{
				minPoints = MIN_AREA_POINTS;
			}

			JArray objects = new JArray();
			foreach (GameObject lineObject in m_drawingLineSet)
		    {
                if (lineObject == null)
                    continue;

				PenLine line = lineObject.GetComponent<PenLine>();
				if (line == null)
					continue;

				bool otherShape = line.IsClosed != a_closed;
				bool tooFewPoints = line.PointCount < minPoints;
				if (otherShape || tooFewPoints)
					continue;

				objects.Add(new JObject
				{
					["points"] = BuildConfigSpacePoints(line),
					["gaps"] = JValue.CreateNull(),
					["types"] = new JArray(GetTypeIndex(line.LineColor)),
					["metadata"] = new JObject
					{
						["colour"] = ToHex(line.LineColor),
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

			JArray points = new JArray();
			foreach (PenLinePoint point in a_line.Points)
			{
				Vector3 world = a_line.transform.TransformPoint(point.Position);
				Vector3 rootLocal = configRoot.transform.InverseTransformPoint(world);
				Vector3 config = configRoot.WorldToConfigSpace(rootLocal);
				points.Add(new JArray(config.x, config.z));
			}
			return points;
		}
    }
}