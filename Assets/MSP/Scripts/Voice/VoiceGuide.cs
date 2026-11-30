using System.Text;

/// <summary>
/// The Guide's text, one section per button, in three groups: Demo (the two demo scripts, first), Core (what
/// everyone needs) and Additions (finding, downloading and making layers, measures). The prefab builder makes one button per
/// section from this list, so rebuild VoiceMenu.prefab after adding or removing a section.
/// In the private chat the sections that change the shared map are greyed out.
/// </summary>
public static class VoiceGuide
{
	public const string DEMO_GROUP = "Demo";
	public const string CORE_GROUP = "Core";
	public const string ADDITIONS_GROUP = "Additions";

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
		// Demo

		new Section(DEMO_GROUP, "Demo 1", "Demo 1: German Bight",
			"start-session.ps1 german-bight-emodnet. Group chat, any order.", false, null, null,
			new[]
			{
				new Example("what is the Natura 2000 layer", "Describe, a table layer: no description. Offers fields or size."),
				new Example("where does the ports data come from", "Describe, none on the server: offers fields."),
				new Example("what's in the wind farm data", "Fields: 13."),
				new Example("how many wind farms are planned", "Stats on text: 71 of 109."),
				new Example("what's the average capacity of the wind farms", "Stats on numbers: 709.1 MW, over 83 farms."),
				new Example("how many wrecks are there", "Count: 1,378."),
				new Example("how big are the wind farms together", "Area: 6,665.25 km²."),
				new Example("how long are the shipping lanes", "Length: 716.6 km."),
				new Example("how much of the wind farms lies in Natura 2000", "Overlap: 516.74 km², 7.8%."),
				new Example("which platforms are inside the wind farms", "Inside: 1 of 14."),
				new Example("how far are the ports from the wind farms", "Distance, point to area: 33.6 km."),
				new Example("how far are the ports from the shipping lanes", "Distance, point to line: 42.1 km."),
				new Example("which wind farm overlaps which Natura site", "Pairs: 10."),
				new Example("how many wrecks are in each wind farm", "Count in each: 104 in 43 farms."),
				new Example("how big is Butendiek", "One shape: 31.44 km², 80 turbines, 288 MW."),
				new Example("the 3 most powerful wind farms", "Top: Doordewind II, 2,300 MW."),
				new Example("compare the wind farms with everything else on the map", "Against: overlaps, touches, closest port."),
				new Example("compare the Natura 2000 layer with the team's Natura layer", "Compare: 1,717 of 1,718 km² inside."),
				new Example("is there anything about sand extraction", "Search: sand extraction layers, both servers."),
				new Example("hide the wrecks and the ship density", "Hide, two at once."),
				new Example("undo that", "Undo: both back."),
				new Example("only show the wind farms", "Confirm: lists what it hides, asks yes or no."),
			},
			NO_EXAMPLES,
			new[]
			{
				"Private chat: \"how many wrecks are there\" answers. \"hide the wind farms\" changes nothing.",
				"Details after each answer: History shows the working.",
			}),

		new Section(DEMO_GROUP, "Demo 2", "Demo 2: German Bight",
			"Fresh session. Group chat, in this order.", false, null, null,
			new[]
			{
				new Example("1. how many wind farms are there, and how many are planned", "109 on the map, 71 planned."),
				new Example("2. the 3 most powerful wind farms", "Doordewind II, 2,300 MW. N-12.6 and N-12.1, 2,000 MW."),
				new Example("3. how big is Butendiek", "31.44 km². 80 turbines, 288 MW, in production."),
				new Example("4. how much of the wind farms lies in Natura 2000", "516.74 km², 7.8%, in 7 farms."),
				new Example("5. which wind farm overlaps which Natura site", "10 pairs. Biggest: Fanø Bugt, 232.89 km²."),
				new Example("6. how many wrecks are in each wind farm", "104 wrecks in 43 of 109 farms. Most in EN11, 9."),
				new Example("7. how far are the ports from the wind farms", "33.6 km, Eemshaven to Riffgat."),
				new Example("8. compare the wind farms with everything else on the map",
					"516.74 km² in Natura 2000. 43 wrecks, 15 lanes, 1 platform touched. Closest port 33.6 km."),
				new Example("9. compare the Natura 2000 layer with the team's Natura layer",
					"Team's 6 shapes all match. 1,717 of its 1,718 km² shared."),
				new Example("10. hide the wrecks and the ship density", "Both hidden."),
				new Example("11. undo that", "Both back."),
				new Example("12. only show the wind farms", "Lists the 8 layers it would hide. Yes or no."),
				new Example("13. yes (second headset)", "Refused. Only the asker can answer. Still waiting."),
				new Example("14. no, cancel", "Cancelled. Nothing changed."),
				new Example("15. is there a layer about military areas", "EMODnet polygons and points, 3 team GeoServer layers."),
				new Example("16. tell me about the EMODnet military areas polygons layer", "CETMAR for EMODnet, 2020, updated yearly. 16 countries."),
				new Example("17. download the military areas polygons from EMODnet", "16 shapes. Hidden, under Other."),
				new Example("18. show the military areas you downloaded", "On for everyone."),
				new Example("19. which wind farms touch the military areas", "15 of 109."),
				new Example("20. make a heatmap of the wrecks", "4,646 squares of 2.5 km. Densest 0.657 per km²."),
				new Example("21. make a heatmap of the wrecks and mark its 5 peaks", "5 hotspots, as points."),
				new Example("22. make a 2 km zone around the shipping lanes", "2,844.29 km²."),
				new Example("23. draw one outline around all the wind farms", "40,357.62 km²."),
				new Example("24. cut the Natura 2000 areas out of that outline", "27,321.60 km² left."),
				new Example("25. cut the 2 km shipping lane zone out of what's left", "25,600.54 km², 36 pieces."),
				new Example("26. show the layer you just made", "On for everyone."),
				new Example("27. make a layer of the planned wind farms, then leave out the ones in Natura 2000",
					"Two steps, one layer: 67 of 71 planned farms."),
				new Example("28. make a layer of each platform with its nearest port", "14 platforms, 14 lines to the port. 8.7 to 122.3 km."),
				new Example("29. classify the wind farms by power into 5 equal classes", "30 to 2,300 MW. Mostly pale, a few dark giants."),
				new Example("30. make a new layer that colours the wind farms by power in 5 quantiles, so each class has the same number of wind farms",
					"Even shades, about 20 farms each."),
				new Example("31. colour the wind farms by the log of their power", "Log scale, 1.48 to 3.36. Mostly mid to dark."),
				new Example("32. colour the wind farms by turbines per square kilometre", "0.54 to 6,048. Top class off: split farms."),
				new Example("33. colour the wind farms by country", "Germany 94, Denmark 11, Netherlands 5."),
				new Example("34. make a layer of the 5 most powerful wind farms", "Doordewind II, N-12.6, N-12.1, N-10.1, N-11.1."),
				new Example("35. undo that", "Layer hidden. Stays under Other."),
				new Example("36. how many wrecks are there (private chat)", "1,378."),
				new Example("37. hide the wind farms (private chat)", "Refused. Private chat answers questions only."),
			},
			NO_EXAMPLES,
			new[]
			{
				"<b>29 to 34</b>: each is a different picture. Share, 0 to 1 and z-score look like 30; rescale looks like 29.",
				"<b>Power per turbine</b> (one field by another) is not supported yet.",
			}),

		new Section(DEMO_GROUP, "Area: German Bight", "Area: German Bight",
			"The layers on the table, and what each is good for testing.", false, null, null,
			NO_EXAMPLES, NO_EXAMPLES,
			new[]
			{
				"<b>Wind Farms (Polygons)</b> (EMODnet): areas, 116. Status types (Approved, Planned, Production...), power, turbines. Good for: area, top, one shape, filter by status, normalise, rescale, log, classify, overlap, outline, zones.",
				"<b>Natura 2000</b> (EMODnet): areas, 130. Types SPA, SCI, both. Good for: overlap, which touch, cut out, clip, compare with the team's Natura.",
				"<b>Worldwide wreck locations</b> (EMODnet): points, 1,378. 4 wreck types. Good for: count, heatmap, peaks, count in each, inside.",
				"<b>Power Cables</b> (EMODnet): lines, 123. Good for: length, zone around, distance.",
				"<b>National shipping lanes</b> (team GeoServer): lines, 4. Good for: length, zone around, cut out of an area.",
				"<b>Oil Gas Platforms DT</b> (team GeoServer): points, 14. Good for: nearest port, inside wind farms, distance.",
				"<b>Ports Point april2023</b> (team GeoServer): points, only 2. Good for: distance, nearest. Not for an outline: 2 points give a line.",
				"<b>Mean depth</b> and <b>Vessel Density Cargo</b> (EMODnet): pictures. Show, hide and describe only, no measures.",
			}),

		// Core

		new Section(CORE_GROUP, "Start here", "Start here",
			"Record, talk, read the answer.", false, null, null,
			NO_EXAMPLES, NO_EXAMPLES,
			new[]
			{
				"<b>Record</b>: press, talk, press again to send.",
				"<b>Thinking</b>: the helper is working. Wait for the answer.",
				"<b>Group chat</b>: everyone at the table sees it. Can change the map.",
				"<b>Private chat</b>: only you see it. Questions only, no map changes.",
				"<b>Details</b>: full answer, working and sources.",
				"<b>Reset layers</b>: press twice. Every layer back on or off as the session started, for everyone. Group chat only.",
				"<b>Clear chat</b>: press twice. Empties the open chat; the group chat for everyone. The map stays.",
			}),

		new Section(CORE_GROUP, "All tools", "All tools",
			"Everything the helper can do, one line each.", false, null, null,
			NO_EXAMPLES, NO_EXAMPLES,
			new[]
			{
				"<b>Map changes</b> (group chat)\n"
					+ "show, hide → one layer or several, for everyone\n"
					+ "only show → hides the rest. Asks yes or no first\n"
					+ "everything on, everything off → every layer\n"
					+ "undo → takes back a change. A made layer is hidden, not deleted\n"
					+ "yes, no → settles a change it asked about. Only the asker can answer\n"
					+ "Reset layers button → every layer as the session started",
				"<b>Questions</b> (both chats)\n"
					+ "search → layers on EMODnet and the team GeoServer, with why each fits\n"
					+ "describe → what a layer is and who made it, from its server. Online layers only\n"
					+ "fields → a layer's fields, with sample values\n"
					+ "stats → one field summed up: count per value, or lowest, mean, highest, total\n"
					+ "list → the names of a layer's shapes\n"
					+ "one shape → size and data of one shape, by name\n"
					+ "where → where a named shape lies\n"
					+ "top → the shapes with the highest or lowest value",
				"<b>Measures</b> (both chats)\n"
					+ "count → shapes on the map\n"
					+ "area → km², overlaps once\n"
					+ "length → km of lines\n"
					+ "share → part of the map a layer covers\n"
					+ "overlap → area two layers share\n"
					+ "inside → which shapes touch the other layer\n"
					+ "pairs → which shape overlaps which\n"
					+ "count in each → per shape, how many of another layer\n"
					+ "distance → closest gap, and between which two\n"
					+ "against → one layer against every other\n"
					+ "compare → two versions of one subject",
				"<b>Download</b> (group chat)\n"
					+ "download → one found layer onto the map for everyone. Hidden, under Other",
				"<b>Make layers</b> (group chat, hidden under Other)\n"
					+ "buffer → zone around shapes\n"
					+ "dissolve → shapes melted into one\n"
					+ "simplify → fewer points\n"
					+ "centroid → a point in each shape\n"
					+ "hull → one outline around all\n"
					+ "clip → A cut to B's areas\n"
					+ "intersect → only where A and B both lie\n"
					+ "difference → A without B\n"
					+ "union → A or B, as one shape\n"
					+ "symmetric difference → where only one lies\n"
					+ "merge → A and B side by side in one layer\n"
					+ "combine → one object per feature, data of both\n"
					+ "filter → shapes whose field passes a test\n"
					+ "select inside, outside → A's shapes that touch B, or do not, whole\n"
					+ "overlay → one piece per overlap, data of both\n"
					+ "count in → each A shape with how many B lie in it\n"
					+ "nearest → each A shape with its nearest B and how far\n"
					+ "normalise → per km², share of total, 0 to 1, z-score\n"
					+ "rescale → a field stretched to a range, or multiplied\n"
					+ "log → log10 of a field\n"
					+ "classify → a field in classes, one colour each\n"
					+ "heatmap → grid coloured by density\n"
					+ "peaks → densest spots of a heatmap, as points\n"
					+ "top → the highest shapes, as a layer\n"
					+ "chains → several steps in one sentence",
				"<b>Conversation</b>\n"
					+ "group chat → shared. Can change the map\n"
					+ "private chat → yours. Questions only\n"
					+ "follow-ups → \"make it 10 km instead\", \"what's left\"\n"
					+ "asks back → when a request is unclear\n"
					+ "Clear chat button → empties the open chat",
			}),

		new Section(CORE_GROUP, "Show & hide", "Show and hide layers",
			"Changes the map for everyone.", true, null, null,
			new[]
			{
				new Example("hide the depth", "Depth is off."),
				new Example("bring the depth back", "Depth is back on."),
				new Example("only show the wind farms", "Lists every layer it would hide. Asks yes or no."),
				new Example("turn everything on", "All layers shown."),
			},
			new[]
			{
				new Example("hide the wrecks and the ship density", "Both hidden."),
			},
			NO_NOTES),

		new Section(CORE_GROUP, "Undo & confirm", "Undo, yes, no",
			"Take back a change. Answer when the helper asks first.", true, null, null,
			new[]
			{
				new Example("undo that", "Last change taken back, for everyone."),
				new Example("put it back", "Same as undo."),
				new Example("yes, go ahead", "The change it asked about is made."),
				new Example("no, cancel", "Nothing changes."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(CORE_GROUP, "About a layer", "What a layer is and holds",
			"Where it comes from, its fields, its numbers.", false, null, null,
			new[]
			{
				new Example("what is the wind farm layer",
					"EMODnet's offshore wind farms, by CETMAR, updated yearly."),
				new Example("where does the ports data come from", "No description on the server. Offers the fields instead."),
				new Example("what's in the wind farm data", "13 fields: name, n_turbines, power_mw, status, year."),
				new Example("what's the average capacity of the wind farms", "699.5 MW. 47,566 MW over 68 farms."),
				new Example("how many wind farms are planned", "57 planned, of 92 with a status."),
			},
			new[]
			{
				new Example("what's in the Natura data, and where does it come from",
					"Its fields, then: EMODnet, from the European Environment Agency."),
			},
			NO_NOTES),

		new Section(CORE_GROUP, "Size & count", "How big, how many, how long",
			"Totals for one layer, the part on the map.", false, "size",
			"Area: overlaps counted once. Count: shapes. Length: lines.",
			new[]
			{
				new Example("how many wrecks are there", "1,378 wrecks on the map."),
				new Example("how big are the wind farms together", "6,665 km²."),
				new Example("how long are the shipping lanes", "716.6 km on the map."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(CORE_GROUP, "One shape & top", "One shape, the biggest, the most",
			"One shape by name; part of the name is enough. Or shapes sorted by a number.", false, null, null,
			new[]
			{
				new Example("how big is Butendiek", "31.4 km². 80 turbines, 288 MW, in production."),
				new Example("tell me about Horns Rev II", "Size on the map, turbines, power, status, year."),
				new Example("the 3 most powerful wind farms", "Doordewind II, 2,300 MW. Then N-12.6 and N-12.1, 2,000 MW."),
				new Example("which wind farm has the most turbines", "Horns Rev II, 91."),
			},
			NO_EXAMPLES, NO_NOTES),

		// Additions

		new Section(ADDITIONS_GROUP, "Find & download", "Find and download layers",
			"EMODnet and the team GeoServer. Search works in both chats; download in the group chat only.", false, null, null,
			new[]
			{
				new Example("is there anything about shipwrecks", "Worldwide wreck locations, Heritage Ship Wrecks."),
				new Example("find fishing layers", "Fishing layers from both servers, each with why it fits."),
				new Example("download the Natura 2000 layer from EMODnet", "46 shapes, 368 objects. Hidden, under Other."),
				new Example("download the wind farm polygons from EMODnet", "Already on the map. Not added again."),
				new Example("download the layer about unicorn migration", "Nothing close. Nothing added."),
			},
			new[]
			{
				new Example("find a shipping lane layer and tell me how long the lanes are", "A search, then 716.6 km."),
			},
			new[]
			{
				"<b>New layers</b>: hidden, under Other in the layer menu. Turn on there, or say \"show the ... layer\".",
				"<b>Every headset</b> gets them, late joiners too.",
				"<b>Pictures</b> (depth, ship density): download, not put on the map yet.",
				"<b>Host restart</b>: downloaded layers are gone.",
			}),

		new Section(ADDITIONS_GROUP, "Make layers", "Make layers from a plan",
			"A new layer from layers on the table. Group chat only.", true, "cut",
			"Orange is what a made layer keeps: in both, A without B, either as one, a zone around.",
			new[]
			{
				new Example("make a heatmap of the wrecks", "2,992 squares of 2.5 km. Densest 1.3 wrecks per km²."),
				new Example("find the peaks of the wreck density", "5 densest spots, as a point layer."),
				new Example("make a 5 km zone around the wind farms", "4,890.76 km²."),
				new Example("make it 10 km instead", "A second zone, 8,180.31 km²."),
				new Example("merge the wind farms and the shipping lanes into one layer",
					"53 shapes, coloured by source. Two layers: areas, lines."),
				new Example("only the planned wind farms", "11 planned farms as a new layer."),
				new Example("normalise the power of the wind farms by area", "MW per km², 2.85 to 816.5."),
			},
			new[]
			{
				new Example("a 500 m zone around the shipping lanes, then the wind farms outside it",
					"Two steps, one layer: 43 of 45 farms."),
			},
			new[]
			{
				"<b>Lands</b> hidden, under Other.",
				"<b>Undo</b> hides a made layer. It cannot be deleted yet.",
			}),

		new Section(ADDITIONS_GROUP, "Overlap", "How much overlaps",
			"Area two layers share, and its share of the first.", false, "overlap",
			"Orange: where wind farms and Natura 2000 both lie.",
			new[]
			{
				new Example("how much of the wind farms lies in Natura 2000", "516.7 km², 7.8% of the farm area, in 7 farms."),
			},
			new[]
			{
				new Example("how much of the wind farms lies in Natura 2000, and which farms are they",
					"516.7 km² in 7 farms: Horns Rev I, II, III, Butendiek, Nordsøen I, 2 more."),
			},
			NO_NOTES),

		new Section(ADDITIONS_GROUP, "Which touch", "Which touch, who overlaps whom",
			"Shapes of one layer touching the other. A shared border counts.", false, "inside",
			"Orange farms touch Natura 2000. Teal ones do not.",
			new[]
			{
				new Example("which wind farms are in protected areas", "8 of 92 farms touch Natura 2000."),
				new Example("do any wrecks lie in the wind farms", "Yes: 66 of 1,378 wrecks."),
				new Example("which platforms are inside the wind farms", "1 of 14 platforms."),
				new Example("which wind farm overlaps which Natura site", "10 pairs. Biggest: Fanø Bugt in Sydlige Nordsø, 232.9 km²."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ADDITIONS_GROUP, "Count in each", "How many in each",
			"Per shape of one layer: how many of another lie in it.", false, "count_in",
			"Each farm gets its number of wrecks.",
			new[]
			{
				new Example("how many wrecks are in each wind farm", "104 wrecks in 41 of 92 farms. Most in EN11 (9)."),
				new Example("how many platforms are in each wind farm", "1 platform, in Gebied 5 Oost."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ADDITIONS_GROUP, "How far", "How far apart",
			"Shortest gap, edge to edge, and between which two shapes.", false, "distance",
			"One closest gap between the two layers.",
			new[]
			{
				new Example("how far are the ports from the wind farms", "33.6 km, Eemshaven to Riffgat."),
				new Example("how far are the ports from the shipping lanes", "42.1 km, from Eemshaven."),
				new Example("how far are the wind farms from the shipping lanes", "0: EnBW Hohe See lies on a lane."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ADDITIONS_GROUP, "Compare", "Compare layers",
			"One layer against everything else, or two versions of one subject.", false, null, null,
			new[]
			{
				new Example("compare the wind farms with everything else on the map",
					"516.74 km² with Natura 2000. 41 wrecks, 15 lanes touched. 1 platform. Closest port 33.6 km."),
				new Example("compare the Natura 2000 layer with the team's Natura layer",
					"Team's 1,718 km² almost all inside EMODnet's 18,462 km². 9 shapes match."),
			},
			NO_EXAMPLES, NO_NOTES),

		new Section(ADDITIONS_GROUP, "Limits", "Watch out for", "Where an answer can be off.", false, null, null,
			NO_EXAMPLES, NO_EXAMPLES,
			new[]
			{
				"<b>Table data first.</b> Measures use the host's own layers. Host silent: the online twin, which can differ (Belgian coast wind farms: EMODnet 1,782.8 km², team GeoServer 419.7 km²).",
				"<b>Map edge.</b> Area and length: the part on the map, plus the whole size of cut shapes. Data (power, turbines): always the whole shape.",
				"<b>Zones and lots overlap.</b> A wreck in both counts twice: 66 touch a farm, 104 counted per farm.",
				"<b>Overlapping zones</b> count their overlap twice.",
				"<b>Name lists</b> stop at 5 (8 for pairs). Unnamed shapes: n/a.",
				"<b>Garbled names</b>: ø can come out wrong (\"Fanm Bugt\").",
				"<b>Groups and pictures</b> (Power Cables, depth, ship density): show, hide, describe. No measures.",
				"<b>One distance</b>: closest gap only. 0 when touching.",
				"<b>\"Biggest\"</b> may sort by area. Say \"most powerful\" or \"most turbines\".",
				"<b>Descriptions</b>: nearly all EMODnet layers, few team GeoServer layers.",
				"<b>Max 3 measures</b> per sentence. Big layers take a few seconds.",
				"<b>Long chats</b>: after about 25 turns the oldest are dropped. Ask again.",
			}),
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
