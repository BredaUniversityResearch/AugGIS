using System.Text;

/// <summary>
/// The Guide's text, one section per button, in four groups: Try (a demo to follow), Ask (questions, answered
/// now), Map (changes to the shared map) and More (limits, and everything that is coming soon, kept on one page).
/// Every example carries an answer the helper gave on the German Bight demo session (2026-11-22), so the
/// numbers are real. In the private chat the sections that change the shared map are greyed out.
/// </summary>
public static class VoiceGuide
{
	public const string TRY_GROUP = "Try";
	public const string ASK_GROUP = "Ask";
	public const string MAP_GROUP = "Map";
	public const string MORE_GROUP = "More";

	private const string HEADING_COLOUR = "#F2A33A";
	private const string ANSWER_COLOUR = "#9FD3C7";
	private const string NOTE_COLOUR = "#B9C0CC";
	private const string OFF_COLOUR = "#8A8F98";

	/// <summary>The diagram sprites, in the order VoiceGuidePanel holds them.</summary>
	public static readonly string[] DIAGRAM_KEYS =
	{
		"size", "overlap", "inside", "pairs", "distance", "count_in", "cut",
	};

	private class Example
	{
		public string said;
		public string answer;

		public Example(string a_said, string a_answer)
		{
			said = a_said;
			answer = a_answer;
		}
	}

	private class Section
	{
		public string group;
		// The name on the section's button in the list.
		public string shortTitle;
		public string title;
		public string intro;
		public bool isGroupOnly;
		public string diagram;
		public string caption;
		public Example[] examples;
		public Example[] chains;
		// Plain lines, for the pages that hold no examples (Limits) or more than examples (Demo).
		public string[] notes;

		public Section(string a_group, string a_shortTitle, string a_title, string a_intro, bool a_isGroupOnly,
			string a_diagram, string a_caption, Example[] a_examples, Example[] a_chains, string[] a_notes)
		{
			group = a_group;
			shortTitle = a_shortTitle;
			title = a_title;
			intro = a_intro;
			isGroupOnly = a_isGroupOnly;
			diagram = a_diagram;
			caption = a_caption;
			examples = a_examples;
			chains = a_chains;
			notes = a_notes;
		}
	}

	private static readonly Example[] NO_EXAMPLES = new Example[0];
	private static readonly string[] NO_NOTES = new string[0];

	private static readonly Section[] SECTIONS =
	{
		new Section(TRY_GROUP, "Demo", "Demo: German Bight, every function",
			"Session german-bight-emodnet: wind farms, Natura 2000, power cables, wrecks, shipping lanes, ports, oil and gas "
			+ "platforms, ship density and depth, off Denmark, Germany and the Netherlands. Start it with "
			+ "start-session.ps1 german-bight-emodnet and say these in order in the group chat; each one tries a different function.",
			false, null, null,
			new[]
			{
				new Example("what is the Natura 2000 layer",
					"Describe: a network of protected marine sites under the Birds and Habitats Directives, made by Cogea for EMODnet."),
				new Example("where does the ports data come from",
					"Describe, no description: the server gives none, and it offers the fields instead."),
				new Example("what's in the wind farm data", "Fields: 13, such as name, turbines, power in MW, status and year."),
				new Example("how many wind farms are planned", "Stats on text: 57 planned, out of 92 with a status."),
				new Example("what's the average capacity of the wind farms", "Stats on numbers: 699.5 MW, that is 47,566 MW over 68 farms."),
				new Example("how many wrecks are there", "Count: 1,378 wrecks on the map."),
				new Example("how big are the wind farms together", "Area: 6,665.27 km², all 92 shapes melted into one."),
				new Example("how long are the shipping lanes", "Length: 716.6 km on the map."),
				new Example("how much of the wind farms lies in Natura 2000",
					"Overlap: 516.74 km², 7.8% of the farm area, in 7 farms including Horns Rev I, II and III."),
				new Example("which platforms are inside the wind farms", "Inside: 1 of the 14 platforms."),
				new Example("how far are the ports from the wind farms",
					"Distance, point to area: 33.6 km, between Eemshaven and Riffgat."),
				new Example("how far are the ports from the shipping lanes", "Distance, point to line: 42.1 km, from Eemshaven."),
				new Example("which wind farm overlaps which Natura site",
					"Pairs: 10; the biggest is Fanø Bugt with Sydlige Nordsø, 232.89 km²."),
				new Example("how many wrecks are in each wind farm",
					"Count in each: 104 wrecks in 41 of the 92 farms; most in EN11 (9), EN9 (7) and N-12.6 (5)."),
				new Example("how big is Butendiek", "One shape: 31.44 km² on the map, 80 turbines, 288 MW."),
				new Example("the 3 most powerful wind farms", "Top: Doordewind II at 2,300 MW, then N-12.6 and N-12.1 at 2,000 MW."),
				new Example("compare the wind farms with everything else on the map",
					"Against: 516.74 km² shared with Natura 2000, 41 wrecks and 15 lanes touched, one platform, the closest port 33.6 km away."),
				new Example("compare the Natura 2000 layer with the team's Natura layer",
					"Compare: the team's 1,718 km² lies almost all (1,717 km²) inside EMODnet's 18,462 km²."),
				new Example("is there anything about sand extraction",
					"Search: aggregate and sand extraction layers from both servers, with why each fits."),
				new Example("hide the wrecks and the ship density", "Show and hide, two at once: both hidden."),
				new Example("undo that", "Undo: both are back."),
				new Example("only show the wind farms", "Confirm: it lists what it would hide and asks yes or no."),
			},
			NO_EXAMPLES,
			new[]
			{
				"Switch on Private and ask \"how many wrecks are there\": the private chat answers too, but \"hide the wind farms\" changes nothing there.",
				"Open Details after each answer: History shows the full answer and its Working.",
				"<b>Data problems found so far</b>",
				"<b>Unnamed shapes</b>: many wrecks have no name in the data, so lists show them as n/a.",
				"<b>Garbled names</b>: Danish ø comes out as another letter, so Fanø Bugt reads \"Fanm Bugt\" and Nordsøen \"Nordsren\".",
				"<b>The map's border</b>: a shape cut by the edge of the map is measured only inside it, but keeps its whole data, so a half-cut farm keeps all its megawatts.",
				"<b>Zones drawn over their lots</b>: a wind farm zone and the lots inside it are separate shapes on top of each other, so a wreck in both counts twice (66 wrecks touch farms, 104 counted per farm).",
				"<b>\"Biggest\" by area</b>: the data's area field is for the whole zone, so \"biggest\" can name an unnamed 10,079 km² zone; \"most powerful\" sorts by megawatts.",
				"<b>Groups and pictures</b>: Power Cables is a group of layers and depth and ship density are pictures, so none of them can be measured.",
				"<b>Missing descriptions</b>: most team GeoServer layers (ports, platforms) have no description on their server.",
			}),

		new Section(ASK_GROUP, "About a layer", "What a layer is and holds",
			"Where a layer comes from, what data it has, and that data summed up.", false, null, null,
			new[]
			{
				new Example("where does the ports data come from", "The server gives no description for it; it offers the fields instead."),
				new Example("what is the wind farm layer",
					"EMODnet's offshore wind farms for European seas, made by CETMAR and updated every year: name, turbines, status, power and area per farm."),
				new Example("what's in the wind farm data",
					"13 fields, such as name, n_turbines, power_mw (30 to 2,300), status and year."),
				new Example("what's the average capacity of the wind farms",
					"699.5 MW on average, from 30 to 2,300 MW; that is 47,566 MW over 68 farms."),
				new Example("how many wind farms are planned", "57 planned, out of 92 with a status."),
			},
			new[]
			{
				new Example("what's in the Natura data, and where does it come from",
					"Its fields, then: EMODnet, from the European Environment Agency's Natura 2000 sites."),
			},
			NO_NOTES),

		new Section(ASK_GROUP, "Size & count", "How big, how many, how long",
			"Totals for one layer, for the part on the map.", false, "size",
			"Area adds up all shapes, counting overlaps once; count counts shapes; length adds up lines.",
			new[]
			{
				new Example("how many wrecks are there", "1,378 wrecks lie on the map."),
				new Example("how big are the wind farms together", "6,665 km², counting overlaps once."),
				new Example("how long are the shipping lanes", "716.6 km on the map."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ASK_GROUP, "One shape", "One shape by its name",
			"The size and data of one shape. Part of its name is enough.", false, null, null,
			new[]
			{
				new Example("how big is Butendiek", "31.4 km² on the map: 80 turbines, 288 MW, in production."),
				new Example("tell me about Horns Rev II", "Its size on the map and its data: turbines, power, status, year."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ASK_GROUP, "The biggest", "The biggest, the smallest, the most",
			"Shapes sorted by a number in their data, named with their values.", false, null, null,
			new[]
			{
				new Example("the 3 most powerful wind farms", "Doordewind II at 2,300 MW, then N-12.6 and N-12.1 at 2,000 MW."),
				new Example("which wind farm has the most turbines", "Horns Rev II, with 91."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ASK_GROUP, "How much overlaps", "How much overlaps",
			"The area two layers share, and what share of the first that is.", false, "overlap",
			"Orange is the part where the wind farms and Natura 2000 both lie.",
			new[]
			{
				new Example("how much of the wind farms lies in Natura 2000",
					"516.7 km², 7.8% of the farm area, in 7 farms such as Horns Rev III and Butendiek; that is 516.7 of 6,665 km²."),
			},
			new[]
			{
				new Example("how much of the wind farms lies in Natura 2000, and which farms are they",
					"516.7 km² in 7 farms: Horns Rev I, II and III, Butendiek, Nordsøen I and 2 more."),
			},
			NO_NOTES),

		new Section(ASK_GROUP, "Which touch", "Which ones touch",
			"Which shapes of one layer touch or overlap the other. A shared border counts.", false, "inside",
			"Orange farms touch Natura 2000; teal ones do not.",
			new[]
			{
				new Example("which wind farms are in protected areas",
					"8 of the 92 farms touch Natura 2000, such as Horns Rev I, II and III and Butendiek."),
				new Example("do any wrecks lie in the wind farms", "Yes: 66 of the 1,378 wrecks."),
				new Example("which platforms are inside the wind farms", "1 of the 14 platforms."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ASK_GROUP, "Who overlaps whom", "Who overlaps whom",
			"Every couple of shapes that overlap, with the size of their shared piece, biggest first.", false, "pairs",
			"Each orange piece is one couple: farm 1 with site X, farm 2 with site X, farm 2 with site Y.",
			new[]
			{
				new Example("which wind farm overlaps which Natura site",
					"10 pairs; the biggest is Fanø Bugt in Sydlige Nordsø (232.9 km²), then Nordsøen I in the same site (109.9 km²)."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ASK_GROUP, "Count in each", "How many in each",
			"For each shape of one layer, how many shapes of another lie in it.", false, "count_in",
			"Each farm gets the number of wrecks inside it.",
			new[]
			{
				new Example("how many wrecks are in each wind farm",
					"104 wrecks lie in 41 of the 92 farms; most in EN11 (9), EN9 (7) and N-12.6 (5)."),
				new Example("how many platforms are in each wind farm", "1 platform, in Gebied 5 Oost."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ASK_GROUP, "How far", "How far apart",
			"The shortest gap between two layers, edge to edge, and which two shapes it is between.", false, "distance",
			"The one closest gap between any shape of one layer and any shape of the other.",
			new[]
			{
				new Example("how far are the ports from the wind farms", "33.6 km, between Eemshaven and Riffgat."),
				new Example("how far are the ports from the shipping lanes", "42.1 km, from Eemshaven."),
				new Example("how far are the wind farms from the shipping lanes", "They touch: EnBW Hohe See lies on a lane, so 0."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ASK_GROUP, "Compare", "Compare layers",
			"One layer against everything else on the map, or two versions of the same subject shape by shape.", false, null, null,
			new[]
			{
				new Example("compare the wind farms with everything else on the map",
					"516.74 km² shared with Natura 2000, 41 wrecks and 15 lanes touched, one platform, the closest port 33.6 km away."),
				new Example("compare the Natura 2000 layer with the team's Natura layer",
					"The team's 1,718 km² lies almost all (1,717 km²) inside EMODnet's 18,462 km²; 9 shapes match."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ASK_GROUP, "Find layers", "Find layers online",
			"Searches EMODnet and the team GeoServer for layers that are not on the table. Results say when a description is available.",
			false, null, null,
			new[]
			{
				new Example("is there anything about shipwrecks",
					"Wreck layers on EMODnet: Worldwide wreck locations and Heritage Ship Wrecks."),
				new Example("find fishing layers", "A short list of fishing layers from both servers, with why each fits."),
			},
			new[]
			{
				new Example("find a shipping lane layer and tell me how long the lanes are",
					"A search, then: 716.6 km on the map."),
			},
			NO_NOTES),

		new Section(MAP_GROUP, "Show & hide", "Show and hide layers",
			"Changes the map for everyone at the table.", true, null, null,
			new[]
			{
				new Example("hide the depth", "Depth is off."),
				new Example("bring the depth back", "Depth is back on the map."),
				new Example("only show the wind farms", "It lists the 8 layers it would hide and asks: say yes or no."),
				new Example("turn everything on", "Everything's already on the map (or: all layers shown)."),
			},
			new[]
			{
				new Example("hide the wrecks and the ship density", "Hid the wreck locations and the cargo vessel density layer."),
			},
			NO_NOTES),

		new Section(MAP_GROUP, "Undo & confirm", "Undo, confirm, cancel",
			"Takes back a change, or answers the helper when it asks first.", true, null, null,
			new[]
			{
				new Example("undo that", "The last change is taken back, for everyone."),
				new Example("put it back", "The same as undo."),
				new Example("yes, go ahead", "The change it asked about is made."),
				new Example("no, cancel", "Nothing changes."),
			},
			NO_EXAMPLES,
			new[]
			{
				"Reset layers switches every layer on or off as the session started, for everyone.",
				"Clear chat empties the open chat; the group chat for everyone.",
			}),

		new Section(MORE_GROUP, "Limits", "What to watch out for", "Where an answer can be off, and why.", false, null, null,
			NO_EXAMPLES, NO_EXAMPLES,
			new[]
			{
				"<b>Measures use the online layer.</b> A layer from your own data (Config Tool) cannot be measured. A table layer with an online twin is measured on the twin, which can hold other shapes: on the Belgian coast EMODnet's wind farms are 1,782.8 km², the team GeoServer's 419.7 km².",
				"<b>Shapes cut at the map's edge.</b> Sizes count only the part on the map, but a shape's data (power, turbines) is for the whole shape. A farm half off the map keeps all its megawatts.",
				"<b>Zones and their lots overlap.</b> Many farms are a zone plus its lots, drawn on top of each other. A wreck in both is counted twice: 66 wrecks touch a farm, but counting per farm gives 104.",
				"<b>Zones around shapes (coming soon) add up the same way.</b> Two zones that overlap count what lies in the overlap twice, so a count after a zone comes out too high.",
				"<b>Name lists stop at 5</b> (8 for overlapping pairs), with \"and 3 more\". Unnamed shapes show as n/a, which is common for wrecks.",
				"<b>Some names are garbled</b>: Danish ø can come out as another letter (Fanø Bugt as \"Fanm Bugt\").",
				"<b>Groups and pictures cannot be measured.</b> Power Cables is a group of layers, depth and ship density are pictures: they can be shown, hidden and described, not counted.",
				"<b>One distance</b> is the closest gap only, edge to edge, and 0 when the layers touch.",
				"<b>\"Biggest\" can mean area or power.</b> Said as \"biggest\", it may sort by area and name a whole zone first (an unnamed 10,079 km² zone); say \"most powerful\" or \"most turbines\" to sort by that.",
				"<b>Descriptions</b> exist for nearly all EMODnet layers and for few team GeoServer layers.",
				"<b>Private chat</b> only answers questions; it never changes the map.",
				"<b>At most 3 measures per sentence.</b> Big layers (over a thousand wrecks) take a few seconds.",
			}),

		new Section(MORE_GROUP, "Coming soon", "Coming soon: making new layers",
			"The helper already understands these and says what it would make, with the numbers; the new layer reaching the table is the part still to come.",
			true, "cut", "Orange is what the new layer would keep: in both, A without B, either as one, a zone around.",
			new[]
			{
				new Example("draw a 2 km zone around the shipping lanes", "It says what the zone would cover."),
				new Example("Natura 2000 without the wind farms", "It says how much protected area would be left."),
				new Example("the wind farms and Natura together as one area", "It says the combined area."),
				new Example("only the planned wind farms", "It says how many it would keep: 57."),
				new Example("leave out the wind farms that are in protected areas", "It says how many would be left."),
				new Example("for each wind farm, the nearest shipping lane", "It says the closest and the furthest."),
				new Example("normalise the capacity by area", "It says the range of megawatts per km²."),
				new Example("colour the wind farms by capacity in 5 classes", "It says the class breaks."),
				new Example("make a heatmap of the wrecks", "It says where the wrecks are densest."),
				new Example("find the peaks of the wreck density", "It names the densest spots."),
				new Example("download the Natura 2000 layer", "It downloads it on the helper and says what it holds."),
			},
			new[]
			{
				new Example("a 500 m zone around the shipping lanes, then the wind farms outside it",
					"It says how many farms would be left."),
			},
			NO_NOTES),
	};

	public static int SectionCount
	{
		get { return SECTIONS.Length; }
	}

	public static string ShortTitle(int a_section)
	{
		return SECTIONS[a_section].shortTitle;
	}

	public static string GroupOf(int a_section)
	{
		return SECTIONS[a_section].group;
	}

	/// <summary>The section's place in DIAGRAM_KEYS, or -1 when it has no diagram.</summary>
	public static int DiagramIndex(int a_section)
	{
		string key = SECTIONS[a_section].diagram;
		return System.Array.IndexOf(DIAGRAM_KEYS, key);
	}

	/// <summary>Whether a section is greyed out in this chat: the private chat cannot change the shared map.</summary>
	public static bool IsOff(EVoiceChat a_chat, int a_section)
	{
		bool isPrivate = a_chat == EVoiceChat.Private;
		return isPrivate && SECTIONS[a_section].isGroupOnly;
	}

	/// <summary>The section's heading and what it does, shown above the diagram.</summary>
	public static string HeadingText(EVoiceChat a_chat, int a_section)
	{
		Section section = SECTIONS[a_section];
		StringBuilder sb = new StringBuilder();
		if (IsOff(a_chat, a_section))
		{
			sb.Append($"<color={OFF_COLOUR}><b>{section.title}</b>\n");
			sb.Append("<size=85%>Group chat only: the private chat only answers questions.</size></color>");
			return sb.ToString();
		}
		sb.Append($"<b><color={HEADING_COLOUR}>{section.title}</color></b>\n");
		sb.Append($"<size=90%>{section.intro}</size>");
		return sb.ToString();
	}

	/// <summary>The diagram's caption, the examples with their answers, and any notes, shown under the diagram.</summary>
	public static string ExamplesText(EVoiceChat a_chat, int a_section)
	{
		Section section = SECTIONS[a_section];
		bool isOff = IsOff(a_chat, a_section);
		StringBuilder sb = new StringBuilder();
		if (isOff)
		{
			sb.Append($"<color={OFF_COLOUR}>");
		}
		if (section.caption != null)
		{
			sb.Append($"<size=85%><color={NOTE_COLOUR}>{section.caption}</color></size>\n\n");
		}
		AppendExamples(sb, section.examples, isOff);
		if (section.chains.Length > 0)
		{
			sb.Append("<b>Chained, in one sentence</b>\n");
			AppendExamples(sb, section.chains, isOff);
		}
		foreach (string note in section.notes)
		{
			sb.Append($"• {note}\n\n");
		}
		if (isOff)
		{
			sb.Append("</color>");
		}
		return sb.ToString();
	}

	/// <summary>Option 1's look: one chip's text per example, the chained ones marked, each with its answer.</summary>
	public static System.Collections.Generic.List<string> ExampleChips(EVoiceChat a_chat, int a_section)
	{
		Section section = SECTIONS[a_section];
		bool isOff = IsOff(a_chat, a_section);
		System.Collections.Generic.List<string> chips = new System.Collections.Generic.List<string>();
		foreach (Example example in section.examples)
		{
			chips.Add(ChipText(example, "", isOff));
		}
		foreach (Example example in section.chains)
		{
			chips.Add(ChipText(example, "<size=80%><b>CHAINED</b></size>\n", isOff));
		}
		return chips;
	}

	/// <summary>Option 1's look: the diagram's caption and the section's notes, shown under the chips.</summary>
	public static string NotesText(EVoiceChat a_chat, int a_section)
	{
		Section section = SECTIONS[a_section];
		StringBuilder sb = new StringBuilder();
		if (section.caption != null)
		{
			sb.Append($"<size=85%><color={NOTE_COLOUR}>{section.caption}</color></size>\n\n");
		}
		foreach (string note in section.notes)
		{
			sb.Append($"• {note}\n\n");
		}
		if (IsOff(a_chat, a_section))
		{
			return $"<color={OFF_COLOUR}>{sb}</color>";
		}
		return sb.ToString();
	}

	private static string ChipText(Example a_example, string a_prefix, bool a_isOff)
	{
		string answerColour = ANSWER_COLOUR;
		if (a_isOff)
		{
			answerColour = OFF_COLOUR;
		}
		return $"{a_prefix}\"{a_example.said}\"\n<size=90%><color={answerColour}>→ {a_example.answer}</color></size>";
	}

	private static void AppendExamples(StringBuilder a_sb, Example[] a_examples, bool a_isOff)
	{
		foreach (Example example in a_examples)
		{
			a_sb.Append($"• \"{example.said}\"\n");
			if (a_isOff)
			{
				a_sb.Append($"<size=90%>   → {example.answer}</size>\n\n");
			}
			else
			{
				a_sb.Append($"<size=90%><color={ANSWER_COLOUR}>   → {example.answer}</color></size>\n\n");
			}
		}
	}
}
