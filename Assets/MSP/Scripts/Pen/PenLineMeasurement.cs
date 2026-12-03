using System.Collections.Generic;
using System.Globalization;
using POV_Unity;
using UnityEngine;

/// <summary>
/// Real-world measurements of PenLines. Points are converted to the dataset projection (config space),
/// which is a metric equal-area projection (LAEA), so planar lengths and areas are in metres and square metres.
/// </summary>
public static class PenLineMeasurement
{
	/// <summary>
	/// Converts the line's points to dataset-projection metres [x, y] (config x, z), relative to the first point.
	/// Uses the same chain as DrawingLayerPayloadProvider, but leaves out the (large) config offset so float precision is kept.
	/// </summary>
	public static void ToConfigXZ(PenLine a_line, List<Vector2> a_result)
	{
		a_result.Clear();
		ImportedConfigRoot configRoot = ImportedConfigRoot.Instance;
		if (configRoot == null || configRoot.ConfigToWorldScale <= 0f)
			return;

		//WorldToConfigSpace(p) = p / scale + offset, so differences only need the scale
		float metresPerRootUnit = 1f / configRoot.ConfigToWorldScale;
		IReadOnlyList<PenLinePoint> points = a_line.Points;
		Vector3 origin = Vector3.zero;
		for (int i = 0; i < points.Count; i++)
		{
			Vector3 world = a_line.transform.TransformPoint(points[i].Position);
			Vector3 rootLocal = configRoot.transform.InverseTransformPoint(world);
			if (i == 0)
				origin = rootLocal;
			Vector3 delta = (rootLocal - origin) * metresPerRootUnit;
			a_result.Add(new Vector2(delta.x, delta.z));
		}
	}

	/// <summary>
	/// Total length of the open polyline, in the units of the points.
	/// </summary>
	public static double Length(IReadOnlyList<Vector2> a_points)
	{
		double length = 0;
		for (int i = 1; i < a_points.Count; i++)
		{
			double dx = a_points[i].x - a_points[i - 1].x;
			double dy = a_points[i].y - a_points[i - 1].y;
			length += System.Math.Sqrt(dx * dx + dy * dy);
		}
		return length;
	}

	/// <summary>
	/// Area enclosed by the polygon (implicitly closed from the last back to the first point), shoelace formula.
	/// </summary>
	public static double Area(IReadOnlyList<Vector2> a_points)
	{
		if (a_points.Count < 3)
			return 0;

		double sum = 0;
		for (int i = 0; i < a_points.Count; i++)
		{
			Vector2 a = a_points[i];
			Vector2 b = a_points[(i + 1) % a_points.Count];
			sum += (double)a.x * b.y - (double)b.x * a.y;
		}
		return System.Math.Abs(sum) * 0.5;
	}

	public static string FormatLength(double a_metres)
	{
		if (a_metres < 1000)
			return a_metres.ToString("0", CultureInfo.InvariantCulture) + " m";

		double km = a_metres / 1000;
		return km.ToString(km < 10 ? "0.00" : "0.0", CultureInfo.InvariantCulture) + " km";
	}

	public static string FormatArea(double a_squareMetres)
	{
		const double SQUARE_METRES_PER_KM2 = 1000000;
		if (a_squareMetres < SQUARE_METRES_PER_KM2)
			return a_squareMetres.ToString("#,0", CultureInfo.InvariantCulture).Replace(',', ' ') + " m²";

		double km2 = a_squareMetres / SQUARE_METRES_PER_KM2;
		return km2.ToString(km2 < 10 ? "0.00" : "0.0", CultureInfo.InvariantCulture) + " km²";
	}
}
