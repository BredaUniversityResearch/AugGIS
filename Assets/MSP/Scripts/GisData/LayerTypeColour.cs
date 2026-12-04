using System;
using Newtonsoft.Json.Linq;

namespace MSP.Scripts.GisData
{
	/// <summary>
	/// Reads and changes the colour a layer type shows. A type holds it in the fields the display methods read
	/// (polygonColor, lineColor, pointColor), and sometimes in "colour" too, as "#RRGGBB" or "#RRGGBBAA".
	/// Used for the database's copy of a layer's types and for the copy each machine has loaded.
	/// </summary>
	public static class LayerTypeColour
	{
		private static readonly string[] COLOUR_FIELDS = { "polygonColor", "lineColor", "pointColor", "colour" };
		private static readonly string[] DRAWN_FIELDS = { "polygonColor", "lineColor", "pointColor" };

		/// <summary>The colour the type shows: its first colour field, or "" when it has none.</summary>
		public static string Current(JObject a_type)
		{
			foreach (string field in COLOUR_FIELDS)
			{
				string value = TextField(a_type, field);
				if (value != null)
				{
					return value;
				}
			}
			return "";
		}

		/// <summary>
		/// The colour the type shows on a layer drawn from a_drawnField (lineColor for a line layer), falling back to
		/// its first colour field. A line type can also carry a polygonColor that is never drawn.
		/// </summary>
		public static string Current(JObject a_type, string a_drawnField)
		{
			string drawn = TextField(a_type, a_drawnField);
			if (drawn != null)
			{
				return drawn;
			}
			return Current(a_type);
		}

		/// <summary>
		/// Sets every colour field the type has to a_colour. A "#RRGGBB" colour keeps each field's own
		/// transparency, so a see-through area stays see-through; a "#RRGGBBAA" colour is written as it is.
		/// A type with no colour field gets the three the display methods read.
		/// </summary>
		public static void Set(JObject a_type, string a_colour)
		{
			bool hadField = false;
			foreach (string field in COLOUR_FIELDS)
			{
				string old = TextField(a_type, field);
				if (old == null)
				{
					continue;
				}
				a_type[field] = WithTransparencyOf(a_colour, old);
				hadField = true;
			}

			if (hadField)
			{
				return;
			}
			foreach (string field in DRAWN_FIELDS)
			{
				a_type[field] = a_colour;
			}
		}

		/// <summary>
		/// The type's colour fields as they are now, with a missing one as null, so ApplyFields can put them
		/// back exactly: {"polygonColor": "#85E2EC33", "lineColor": "#2B7DA0FF", "pointColor": null, "colour": null}.
		/// </summary>
		public static JObject Fields(JObject a_type)
		{
			JObject fields = new JObject();
			foreach (string field in COLOUR_FIELDS)
			{
				JToken token = a_type[field];
				if (token == null)
				{
					fields[field] = JValue.CreateNull();
				}
				else
				{
					fields[field] = token.DeepClone();
				}
			}
			return fields;
		}

		/// <summary>Sets the type's colour fields to a_fields exactly; a field that is null there is removed.</summary>
		public static void ApplyFields(JObject a_type, JObject a_fields)
		{
			foreach (JProperty field in a_fields.Properties())
			{
				if (!IsColourField(field.Name))
				{
					continue;
				}
				if (field.Value.Type == JTokenType.Null)
				{
					a_type.Remove(field.Name);
				}
				else
				{
					a_type[field.Name] = field.Value.DeepClone();
				}
			}
		}

		/// <summary>
		/// Whether a_fieldsByType is {"<type index>": {"<colour field>": "#RRGGBB" or "#RRGGBBAA" or null, ...}, ...},
		/// the shape the host sends and stores. Checked on the host, since a headset sends it.
		/// </summary>
		public static bool IsFieldsByType(JObject a_fieldsByType)
		{
			foreach (JProperty type in a_fieldsByType.Properties())
			{
				bool isIndex = int.TryParse(type.Name, out int index) && index >= 0;
				JObject fields = type.Value as JObject;
				if (!isIndex || fields == null)
				{
					return false;
				}
				foreach (JProperty field in fields.Properties())
				{
					bool isNull = field.Value.Type == JTokenType.Null;
					bool isColour = field.Value.Type == JTokenType.String && IsColour(field.Value.Value<string>());
					bool isAllowedValue = isNull || isColour;
					if (!IsColourField(field.Name) || !isAllowedValue)
					{
						return false;
					}
				}
			}
			return true;
		}

		private static bool IsColourField(string a_name)
		{
			return Array.IndexOf(COLOUR_FIELDS, a_name) >= 0;
		}

		/// <summary>Whether a_colour is "#RRGGBB" or "#RRGGBBAA".</summary>
		public static bool IsColour(string a_colour)
		{
			if (string.IsNullOrEmpty(a_colour) || a_colour[0] != '#')
			{
				return false;
			}
			bool rightLength = a_colour.Length == 7 || a_colour.Length == 9;
			if (!rightLength)
			{
				return false;
			}
			for (int i = 1; i < a_colour.Length; i++)
			{
				if (!Uri.IsHexDigit(a_colour[i]))
				{
					return false;
				}
			}
			return true;
		}

		private static string WithTransparencyOf(string a_colour, string a_old)
		{
			bool hasOwnTransparency = a_colour.Length == 9;
			if (hasOwnTransparency)
			{
				return a_colour;
			}
			string oldDigits = a_old.TrimStart('#');
			if (oldDigits.Length == 8)
			{
				return a_colour + oldDigits.Substring(6, 2);
			}
			return a_colour;
		}

		private static string TextField(JObject a_type, string a_field)
		{
			JToken token = a_type[a_field];
			if (token == null || token.Type != JTokenType.String)
			{
				return null;
			}
			return token.Value<string>();
		}
	}
}
