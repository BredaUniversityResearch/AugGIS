using System.Text;

/// <summary>
/// The Guide's text, one section per button, in two groups: Demos (a pair per demo area, then the areas' layers) and
/// Reference (one section per kind of operation, each with its own diagram). VoiceMenu.prefab has one button per
/// section, so add or remove its button with a section.
/// In the private chat the sections that change the shared map are greyed out.
/// </summary>
public static class VoiceGuide
{
	public const string DEMO_GROUP = "Demos";
	public const string REFERENCE_GROUP = "Reference";

	private const string HEADING_COLOUR = VoiceColours.ACCENT;
	private const string ANSWER_COLOUR = VoiceColours.ANSWER;
	private const string NOTE_COLOUR = VoiceColours.SUBTLE;
	private const string OFF_COLOUR = VoiceColours.MUTED;

	/// <summary>The diagram sprites, in the order VoiceGuidePanel holds them.</summary>
	public static readonly string[] DIAGRAM_KEYS =
	{
		"start", "map", "about", "one_layer", "two_layers", "find", "making", "troubleshooting",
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
		// Plain lines, for the pages that hold no examples or more than examples.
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
		// Demos

		new Section(DEMO_GROUP, "German Bight: tour", "German Bight: tour",
			"Config: Voice/demos/german-bight. Group chat, any order. Covers description, statistics, every measure and search.",
			false, null, null,
			new[]
			{
				new Example("what's in the wind farm data", "Fields: 13."),
				new Example("how many wind farms are planned", "Statistics on a text field: 71 of 109."),
				new Example("what's the average capacity of the wind farms", "Statistics on a number field: 709.1 MW over 83 farms."),
				new Example("how many wrecks are there", "Count: 1,378."),
				new Example("how big are the wind farms together", "Area, overlaps once: 6,665.25 km²."),
				new Example("how long are the shipping lanes", "Length: 716.6 km."),
				new Example("how much of the wind farms lies in Natura 2000", "Overlap: 516.74 km², 7.8% of the farm area."),
				new Example("which platforms are inside the wind farms", "Intersects: 1 of 14."),
				new Example("how far are the ports from the wind farms", "Distance, point to polygon: 33.6 km."),
				new Example("how far are the ports from the shipping lanes", "Distance, point to line: 42.1 km."),
				new Example("which wind farm overlaps which Natura site", "Pairs: 10."),
				new Example("how many wrecks are in each wind farm", "Count in each: 104 in 43 farms."),
				new Example("how big is Butendiek", "One shape: 31.44 km², 80 turbines, 288 MW."),
				new Example("the 3 most powerful wind farms", "Top 3 by power_mw: Doordewind II, 2,300 MW."),
				new Example("compare the wind farms with everything else on the map", "Against all layers: overlaps, touches, nearest port."),
				new Example("compare the Natura 2000 layer with the team's Natura layer", "Two versions: 1,717 of 1,718 km² shared."),
				new Example("is there anything about sand extraction", "Search: both catalogues."),
				new Example("how many wrecks are there (private chat)", "1,378. The private chat answers questions."),
			},
			NO_EXAMPLES,
			new[]
			{
				"Details after an answer shows every step the model took and which data it read.",
			}),

		new Section(DEMO_GROUP, "German Bight: script", "German Bight: script",
			"Fresh session, group chat, in this order. Covers map changes, confirmation, a second headset, download and plans.",
			false, null, null,
			new[]
			{
				new Example("1. how many wind farms are there, and how many are planned", "109 on the map, 71 planned."),
				new Example("2. hide the wrecks and the ship density", "Both hidden."),
				new Example("3. undo that", "Both back."),
				new Example("4. only show the wind farms", "Lists the 8 layers it would hide. Yes or no."),
				new Example("5. yes (second headset)", "Refused: only the asker can answer. Still waiting."),
				new Example("6. no, cancel", "Cancelled. Nothing changed."),
				new Example("7. is there a layer about military areas", "Several, team GeoServer and EMODnet, each with why it fits."),
				new Example("8. tell me about the EMODnet military areas polygons layer", "CETMAR for EMODnet, 2020, updated yearly."),
				new Example("9. download the military areas polygons from EMODnet", "16 shapes. Hidden, under Other."),
				new Example("10. show the military areas you downloaded", "On for everyone."),
				new Example("11. which wind farms touch the military areas", "15 of 109."),
				new Example("12. make a heatmap of the wrecks", "4,646 cells of 2.5 km. Densest 0.657 per km²."),
				new Example("13. make a heatmap of the wrecks and mark its 5 peaks", "5 hotspots, as points."),
				new Example("14. make a 2 km zone around the shipping lanes", "2,844.29 km²."),
				new Example("15. draw one outline around all the wind farms", "Convex hull: 40,357.62 km²."),
				new Example("16. cut the Natura 2000 areas out of that outline", "Difference: 27,321.60 km² left."),
				new Example("17. cut the 2 km shipping lane zone out of what's left", "25,600.54 km², 36 parts."),
				new Example("18. show the layer you just made", "On for everyone."),
				new Example("19. make a layer of the planned wind farms, then leave out the ones in Natura 2000",
					"Filter, then select outside: 67 of 71."),
				new Example("20. make a layer of each platform with its nearest port", "14 platforms, 14 lines. 8.7 to 122.3 km."),
				new Example("21. classify the wind farms by power into 5 equal classes", "Equal intervals, 30 to 2,300 MW."),
				new Example("22. make a new layer that colours the wind farms by power in 5 quantiles, so each class has the same number of wind farms",
					"Quantiles: about 20 farms per class."),
				new Example("23. colour the wind farms by the log of their power", "log10, 1.48 to 3.36."),
				new Example("24. colour the wind farms by country", "Categories: Germany 94, Denmark 11, Netherlands 5."),
				new Example("25. make a layer of the 5 most powerful wind farms", "Top 5 as a layer."),
				new Example("26. undo that", "Layer hidden. It stays under Other."),
				new Example("27. hide the wind farms (private chat)", "Refused: the private chat is read-only."),
			},
			NO_EXAMPLES,
			new[]
			{
				"Start from a fresh session: uploaded and made layers last until the host restarts.",
			}),

		new Section(DEMO_GROUP, "Belgian coast: tour", "Belgian coast: tour",
			"Config: Voice/demos/belgian-coast. Group chat, any order. Questions only: two Natura versions, dense points, colour names.",
			false, null, null,
			new[]
			{
				new Example("what's in the aggregate extraction data", "Fields: 26. Material, country, status, years."),
				new Example("how many wind farms are under construction", "Statistics on a type: 5, HKZ Kavel I to IV and East Anglia Three."),
				new Example("what's the total capacity of the wind farms", "19,667 MW over 39 farms. Mean 504.3 MW."),
				new Example("list the ports", "List: 11 names, Antwerp to Vlissingen."),
				new Example("where is Rentel", "South-west of the map, 51.6 N, 2.9 E."),
				new Example("how big is Norther", "38.44 km², 44 turbines, 369.6 MW, in production."),
				new Example("which wind farm has the most turbines", "Hollandse Kust (Zuid), 140."),
				new Example("what part of the map is Natura 2000", "Share: 17.9%, 4,662.91 of 26,035 km²."),
				new Example("how long are the telecom cables", "696.9 km inside the map, 4,567.6 km unclipped."),
				new Example("how many aggregate extraction areas are there", "Count: 269."),
				new Example("how much of the aggregate extraction areas lies in Natura 2000", "1,068.78 km², 13.5%, in 34 areas."),
				new Example("which wind farms touch the shipping lanes", "1 of 45: Princess Elisabeth Zone Lot 2.2."),
				new Example("how many wrecks are in each aggregate extraction area", "1,052 wrecks in 76 of 269 areas."),
				new Example("how far are the ports from the wind farms", "14.4 km, IJmuiden to OWF Egmond aan Zee."),
				new Example("which telecom cables cross Natura 2000", "Lines against polygons: all 21."),
				new Example("compare the Natura 2000 layer with the team's Natura 2000 OR layer",
					"All 26 team shapes match. 2,059.71 of 2,064.47 km² shared."),
				new Example("compare the aggregate extraction areas with everything else on the map",
					"1,047.63 km² with wind farms, 1,068.78 km² with Natura. Nearest port 396 m."),
				new Example("how big are the grey wind farms together", "Grey is Planned: 847.66 km², 11 shapes."),
				new Example("what is the mean depth layer", "EMODnet DTM, about 125 m cells."),
				new Example("is there a layer about dredging", "Search: 7 layers on both catalogues."),
				new Example("how many ports are there (private chat)", "11."),
			},
			NO_EXAMPLES,
			new[]
			{
				"<b>Count in each</b> counts a wreck once per licence area it lies in; the extraction licences overlap.",
			}),

		new Section(DEMO_GROUP, "Belgian coast: script", "Belgian coast: script",
			"Fresh session, group chat, in this order. Recolouring, confirmation, download and eight kinds of plan.",
			false, null, null,
			new[]
			{
				new Example("1. hide the depth and the wrecks", "Both hidden."),
				new Example("2. undo that", "Both back."),
				new Example("3. make the planned wind farms blue", "Planned type recoloured, for everyone."),
				new Example("4. make the wind farms under construction red", "Under Construction recoloured."),
				new Example("5. undo that", "Recolouring undone: the exact earlier colours."),
				new Example("6. only show the wind farms and Natura 2000", "Lists the 6 it would hide. Yes or no."),
				new Example("7. yes (second headset)", "Refused: only the asker can answer."),
				new Example("8. yes, go ahead", "Applied."),
				new Example("9. turn everything on", "Asks first: 3 or more layers change."),
				new Example("10. yes", "All shown."),
				new Example("11. download the EMODnet layer called Dredging", "1,240 features, 1,226 on the map. Hidden, under Other."),
				new Example("12. show the dredging layer you downloaded", "On for everyone."),
				new Example("13. which dredging sites lie in Natura 2000", "960 of 1,226."),
				new Example("14. make a 1 km zone around the telecom cables", "Buffer: 1,049.73 km²."),
				new Example("15. how many wrecks lie in that zone", "96. A made layer can be measured."),
				new Example("16. make a layer of where the wind farms and Natura 2000 overlap", "Intersection: 2 parts, 55.62 km²."),
				new Example("17. melt the Natura 2000 layer and the team's Natura 2000 OR together into one shape", "Union: 4,667.67 km²."),
				new Example("18. make a point in the middle of each wind farm", "Centroids: 45 points."),
				new Example("19. make a layer of each wind farm with its nearest port", "45 lines, 14.4 to 117.6 km."),
				new Example("20. make a new layer of the aggregate extraction areas coloured by how many wrecks lie in each",
					"Count in, then classify: 5 classes, 0 to 312."),
				new Example("21. make a layer of the aggregate extraction areas outside Natura 2000", "Select outside: 230 of 269, kept whole."),
				new Example("22. show the layer you just made", "On for everyone."),
				new Example("23. make the wind farms green (private chat)", "Refused: the private chat is read-only."),
			},
			NO_EXAMPLES,
			new[]
			{
				"<b>Recolouring</b> is stored in the host's database, so late joiners see it. A host restart loses it.",
				"<b>Say 11 and 20 as written.</b> Other wordings can pick a different layer or make the model ask back.",
			}),

		new Section(DEMO_GROUP, "Dutch coast: tour", "Dutch coast: tour",
			"Config: Voice/demos/dutch-coast-north. Group chat, any order. Questions only: many points, lines crossing polygons.",
			false, null, null,
			new[]
			{
				new Example("what's in the platform data", "Fields: 19. Status, platform type, operator, UTM coordinates."),
				new Example("how many platforms are there", "Count: 184."),
				new Example("how long are the pipelines", "468.4 km inside the map, 1,263.2 km unclipped."),
				new Example("how many wind farms are in production", "3: Hollandse Kust (Noord), Egmond aan Zee, Prinses Amalia."),
				new Example("what's the average power of the wind farms", "1,478 MW over 12 farms. Total 17,733 MW."),
				new Example("where is IJmuiden Ver", "South-west of the map, 52.9 N, 3.6 E."),
				new Example("tell me about Hollandse Kust Noord", "Retries with the exact name: 290.26 km², 69 turbines, 759 MW."),
				new Example("the 3 most powerful wind farms", "IJmuiden Ver 4,000 MW; Norfolk Vanguard, Norfolk Boreas 2,100 MW."),
				new Example("how much of the map is Natura 2000", "Share: 21.8%, 4,978.93 of 22,837 km²."),
				new Example("which platforms are inside the wind farms", "Intersects: 50 of 184."),
				new Example("how many platforms are in each wind farm", "61 in 11 of 23 farms. Most in Gebied 2 Noord, 19."),
				new Example("how far are the pipelines from the wind farms", "0 m: they intersect (Orwell to Thames RA, Norfolk Boreas)."),
				new Example("which pipelines cross Natura 2000", "Pairs, lines: 3 crossings, 9.5 to 31.3 km of shared line."),
				new Example("how much of the wind farms lies in Natura 2000", "251.87 km², 5.8%, all in IJmuiden Ver."),
				new Example("compare the platforms with everything else on the map",
					"Touch 50 farm and 25 Natura shapes. Nearest lane 59 m, pipeline 907 m."),
				new Example("how big are the orange wind farms together", "Orange is Production: 316.39 km²."),
				new Example("tell me about the vessel density layer", "Cogea for EMODnet: AIS, 1 km cells, hours per km² per month."),
				new Example("find layers about fishing", "Search: fishing effort by FAO area, by vessel type, ..."),
				new Example("how many wrecks are there (private chat)", "716."),
			},
			NO_EXAMPLES,
			new[]
			{
				"<b>50 against 61</b>: intersects counts each platform once; count in each counts it once per farm, and planning "
					+ "zones overlap.",
				"<b>The extent reaches the UK side</b>, so Norfolk farms and Thames pipelines are on the table too.",
			}),

		new Section(DEMO_GROUP, "Dutch coast: script", "Dutch coast: script",
			"Fresh session, group chat, in this order. Show all and none, a download, and the overlay and attribute plans.",
			false, null, null,
			new[]
			{
				new Example("1. hide the vessel density", "Hidden."),
				new Example("2. bring it back", "Follow-up: shown again."),
				new Example("3. make the wind farms in production yellow", "Production type recoloured."),
				new Example("4. undo that", "Recolouring undone."),
				new Example("5. only show the platforms", "Lists what it would hide. Yes or no."),
				new Example("6. no, cancel", "Cancelled. Nothing changed."),
				new Example("7. turn everything off", "Asks first."),
				new Example("8. yes", "All hidden."),
				new Example("9. turn everything on", "Asks first."),
				new Example("10. yes", "All shown."),
				new Example("11. download the EMODnet layer called Aggregate Extraction Areas", "108 features. Hidden, under Other."),
				new Example("12. show the aggregate extraction areas you downloaded", "On for everyone."),
				new Example("13. which aggregate extraction areas touch the pipelines", "3 of 97, OVN and 2 more."),
				new Example("14. make a heatmap of the platforms", "1,126 cells of 2.5 km, 5 km radius."),
				new Example("15. make a 500 m zone around the platforms and melt it into one shape", "Buffer, then dissolve: 107.73 km²."),
				new Example("16. make it 2 km around the platforms instead", "1,591.09 km²."),
				new Example("17. cut the wind farms to the Natura 2000 areas", "Clip: IJmuiden Ver only, 251.87 km²."),
				new Example("18. merge the pipelines and the shipping lanes into one layer", "Merge: 27 lines, 22 pipelines and 5 lanes."),
				new Example("19. normalise the power of the wind farms by area", "MW per km², 2.6 to 91.3."),
				new Example("20. rescale the power of the wind farms to 0 to 100", "108 to 4,000 MW stretched to 0 to 100."),
				new Example("21. split the wind farms by the Natura sites they lie in", "Overlay: 1 piece, IJmuiden Ver / Bruine Bank."),
				new Example("22. make a layer of the 3 most powerful wind farms", "Top 3 as a layer."),
				new Example("23. undo that", "Layer hidden. It stays under Other."),
				new Example("24. hide the platforms (private chat)", "Refused: the private chat is read-only."),
			},
			NO_EXAMPLES,
			new[]
			{
				"<b>Say 16 with \"around the platforms\".</b> Without it the model may ask which layer.",
				"<b>Not in this script</b>: simplify and symmetric difference (see Troubleshooting).",
			}),

		new Section(DEMO_GROUP, "The three areas", "The three demo areas",
			"Config zips in Voice/demos/<area>/config.zip. Extents in EPSG:3035 (LAEA Europe), metres.", false, null, null,
			NO_EXAMPLES, NO_EXAMPLES,
			new[]
			{
				"<b>German Bight</b> (german-bight), 194 × 270 km: Wind Farms 116, Natura 2000 130, Power Cables 123 lines, wrecks 1,378, "
					+ "4 shipping lanes, 14 platforms, 2 ports; depth and cargo vessel density as pictures. Best for: plans, classification, "
					+ "comparing two Natura versions.",
				"<b>Belgian coast</b> (belgian-coast), 169 × 154 km, the code's default extent: Wind Farms 51, Natura 2000 368 "
					+ "and the team's Natura 2000 OR 29, wrecks 1,241, telecom cables 22, 8 shipping lanes, aggregate extraction areas 272, "
					+ "11 ports; depth as a picture. Best for: overlapping licences, dense points, types by colour.",
				"<b>Dutch coast</b> (dutch-coast-north), 157 × 145 km, Hollandse Kust to Texel: Wind Farms 24, Natura 2000 55 "
					+ "(Wadden Sea), 184 platforms, 52 pipelines, wrecks 716, 5 shipping lanes, 1 port; cargo vessel density as a picture. "
					+ "Best for: points in polygons, lines crossing polygons, zones around points.",
				"Numbers are features on the table; a measure reports the part inside the extent.",
			}),

		// Reference

		new Section(REFERENCE_GROUP, "Start here", "Start here: how a sentence is handled",
			"Speech is transcribed on the helper's machine, a language model turns the text into steps, and the helper runs "
				+ "them on the session's own layer data.", false, "start", null,
			NO_EXAMPLES, NO_EXAMPLES,
			new[]
			{
				"<b>Record</b>: press, speak, press again. The clip goes to the helper as 16 kHz mono WAV.",
				"<b>Thinking</b>: the steps are running. A turn with a measure takes 5 to 15 s.",
				"<b>Group chat</b>: one conversation for the whole table. It may change the shared map.",
				"<b>Private chat</b>: one per headset, read-only. Questions are answered; changes are refused.",
				"<b>Details</b>: the full reply, each step the model took (search, measure, plan) and the data it read.",
				"<b>Follow-ups</b> resolve against the conversation: \"make it 2 km instead\", \"what's left\", \"undo turn 3\".",
				"<b>Asking back</b>: when a sentence fits more than one layer or operation, the helper asks instead of guessing.",
				"<b>Reset layers</b> (press twice): every layer's visibility as the session started, for everyone.",
				"<b>Clear chat</b> (press twice): empties the open chat; in the group chat for everyone. The map is unchanged.",
			}),

		new Section(REFERENCE_GROUP, "Changing the map", "Changing the map: visibility, colour, undo",
			"Every change applies to all headsets and is recorded in the conversation with its turn number and its inverse.",
			true, "map", "Visibility per layer, colour per type, undo per turn.",
			new[]
			{
				new Example("hide the wrecks and the ship density", "Both hidden."),
				new Example("bring the depth back", "Shown again."),
				new Example("only show the wind farms", "Lists what it would hide. Yes or no."),
				new Example("turn everything on", "Asks first when 3 or more layers change."),
				new Example("make the planned wind farms blue", "The Planned type recoloured."),
				new Example("undo that", "Recolouring undone."),
				new Example("yes (second headset)", "Refused: only the asker can confirm."),
			},
			NO_EXAMPLES,
			new[]
			{
				"<b>Operations</b>: show, hide, only show, everything on, everything off, recolour a type, undo, yes, no.",
				"<b>Undo</b> restores the recorded earlier state; it is not a toggle. It only takes back your conversation's changes.",
				"<b>Colours</b>: red, green, blue, black, magenta, yellow, white, orange, purple, cyan, grey. Stored in the host's "
					+ "database, so late joiners get them; lost on a host restart.",
			}),

		new Section(REFERENCE_GROUP, "About a layer", "Describing a layer: metadata, fields, statistics",
			"Read-only queries on one layer's attribute table, and on its server's metadata.", false, "about",
			"Fields are the columns, statistics summarise one column, one shape is one row.",
			new[]
			{
				new Example("what's in the wind farm data", "13 fields, with sample values and ranges."),
				new Example("how many wind farms are planned", "71 of 109 (German Bight)."),
				new Example("what's the total capacity of the wind farms", "19,667 MW over 39 farms (Belgian coast)."),
				new Example("list the ports", "11 names (Belgian coast)."),
				new Example("where is Rentel", "South-west of the map, 51.6 N, 2.9 E."),
				new Example("how big is Butendiek", "31.44 km², 80 turbines, 288 MW."),
				new Example("the 3 most powerful wind farms", "Doordewind II 2,300 MW; N-12.6 and N-12.1 2,000 MW."),
				new Example("tell me about the EMODnet military areas polygons layer", "CETMAR for EMODnet, 2020, updated yearly."),
			},
			NO_EXAMPLES,
			new[]
			{
				"<b>Operations</b>: describe, fields, stats, list, one shape, where, top.",
				"<b>Stats</b>: counts per value for text; lowest, median, mean, highest and sum for numbers. Features with no value are left out.",
				"<b>One shape</b> matches part of a name. <b>Where</b> gives the centroid in WGS84 and its place in the extent.",
				"<b>Describe</b> reads the server's abstract, so it works on online layers; a table layer has no description.",
			}),

		new Section(REFERENCE_GROUP, "One layer", "Measuring one layer: count, area, length, share",
			"Planar measures in EPSG:3035, an equal-area projection, limited to the session's extent.", false, "one_layer",
			"Count: features. Area: dissolved first, so an overlap counts once. Shapes are clipped at the extent.",
			new[]
			{
				new Example("how many wrecks are there", "1,378 (German Bight)."),
				new Example("how big are the wind farms together", "6,665.25 km²."),
				new Example("how long are the telecom cables", "696.9 km inside the map, 4,567.6 km unclipped."),
				new Example("what part of the map is Natura 2000", "17.9% of 26,035 km² (Belgian coast)."),
				new Example("how big are the grey wind farms together", "Grey is Planned: 847.66 km²."),
			},
			new[]
			{
				new Example("how many wind farms are there, and how many are planned", "A count and a statistic: 109, 71 planned."),
			},
			new[]
			{
				"<b>Clipping</b>: area and length cover the part inside the extent; the reply adds the unclipped total when they differ.",
				"<b>Types</b> can be named (\"the planned ones\") or picked by colour (\"the grey ones\"): each type's colour is matched "
					+ "to the nearest of the 11 colour names.",
				"<b>Count</b> includes every feature that intersects the extent.",
			}),

		new Section(REFERENCE_GROUP, "Two layers", "Relating two layers: overlap, intersects, distance",
			"Spatial predicates and measures between layer A and layer B, on the table's own data.", false, "two_layers",
			"Intersects includes a shared boundary. Distance is edge to edge, 0 when the layers intersect.",
			new[]
			{
				new Example("how much of the wind farms lies in Natura 2000", "Overlap: 516.74 km², 7.8% of A."),
				new Example("which platforms are inside the wind farms", "Intersects: 1 of 14."),
				new Example("which wind farm overlaps which Natura site", "Pairs: 10, largest Fanø Bugt, 232.89 km²."),
				new Example("how many wrecks are in each wind farm", "Count in each: 104 in 43 farms."),
				new Example("how far are the ports from the wind farms", "Distance: 33.6 km, Eemshaven to Riffgat."),
				new Example("compare the wind farms with everything else on the map", "A against every other layer."),
				new Example("compare the Natura 2000 layer with the team's Natura layer", "Two versions: matched and unmatched shapes."),
				new Example("how far is Rentel from my line", "Distance to your pen line (layer Drawing). Not yet run with a headset."),
			},
			NO_EXAMPLES,
			new[]
			{
				"<b>Operations</b>: overlap, inside, pairs, count in each, distance, against, compare.",
				"<b>Overlap</b> needs polygons on both sides; for points or lines ask which lie inside.",
				"<b>Compare</b>: two shapes match when the smaller lies at least half inside the larger.",
				"<b>Your drawings are layers</b>: Drawing (pen lines) and Drawing areas (closed loops). \"what I circled\" means Drawing areas.",
			}),

		new Section(REFERENCE_GROUP, "Find & download", "Finding and downloading layers",
			"Search covers EMODnet and the team GeoServer, about 1,300 layers, by words and by meaning. Download: group chat only.",
			false, "find", "A found layer is fetched for the extent and added hidden, under Other.",
			new[]
			{
				new Example("is there a layer about dredging", "7 layers on both catalogues, each with why it fits."),
				new Example("download the dredging areas from EMODnet", "1,240 features. Hidden, under Other."),
				new Example("download the wind farm polygons from EMODnet", "Already on the map. Not added again."),
				new Example("download the layer about unicorn migration", "Nothing close. Nothing added."),
				new Example("show the dredging layer you downloaded", "On for everyone."),
			},
			new[]
			{
				new Example("find a shipping lane layer and tell me how long the lanes are", "A search, then a length."),
			},
			new[]
			{
				"<b>Download</b>: WFS for the extent, in EPSG:3035. Legend rules become types; a mixed layer is split by geometry. "
					+ "The host sends it to every headset, late joiners too.",
				"<b>Pictures</b> (WMS: depth, vessel density) download but are not put on the map yet.",
				"<b>Lifetime</b>: until the host restarts.",
			}),

		new Section(REFERENCE_GROUP, "Making layers", "Making layers: geoprocessing plans",
			"A sentence becomes a plan: steps on table layers, each step's output the next step's input, ending in one new layer.",
			true, "making", "Steps chain; only the last result becomes a layer.",
			new[]
			{
				new Example("make a 1 km zone around the telecom cables", "Buffer: 1,049.73 km²."),
				new Example("make it 2 km instead", "A second zone; the first stays."),
				new Example("make a layer of where the wind farms and Natura 2000 overlap", "Intersection: 2 parts."),
				new Example("cut the Natura 2000 areas out of that outline", "Difference."),
				new Example("make a point in the middle of each wind farm", "Centroids: 45 points."),
				new Example("make a layer of each platform with its nearest port", "Nearest: one line per platform."),
				new Example("make a heatmap of the wrecks and mark its 5 peaks", "Grid density, then 5 points."),
				new Example("classify the wind farms by power into 5 equal classes", "Equal intervals, one colour each."),
				new Example("make a layer of the aggregate extraction areas outside Natura 2000", "Select outside: 230 of 269."),
			},
			new[]
			{
				new Example("make a layer of the planned wind farms, then leave out the ones in Natura 2000", "Filter, then select outside."),
			},
			new[]
			{
				"<b>Shape</b>: buffer, dissolve, simplify, centroid, hull.",
				"<b>Overlay</b>: clip, intersect, difference, union, symmetric difference, merge, combine, overlay.",
				"<b>Select</b>: filter on a field, select inside, select outside, top.",
				"<b>Relate</b>: count in, nearest.",
				"<b>Values</b>: normalise (per km², share of total, 0 to 1, z-score), rescale, log, classify.",
				"<b>Density</b>: heatmap, peaks.",
				"<b>Result</b>: hidden under Other, for every headset. Undo hides it; it cannot be deleted yet. A repeated name gets \"(2)\".",
			}),

		new Section(REFERENCE_GROUP, "Troubleshooting", "Troubleshooting",
			"When an answer looks wrong, the cause is usually one of these.", false, "troubleshooting", null,
			NO_EXAMPLES, NO_EXAMPLES,
			new[]
			{
				"<b>A number is higher than expected.</b> Overlapping zones or licences count a point once per zone. Overlapping zones "
					+ "made by a buffer count their overlap twice in a sum; area dissolves first, so it does not.",
				"<b>The number differs from another source.</b> Measures read the host's copy of the layer. Only when the host does not "
					+ "answer is the online original used, and that can differ (Belgian wind farms: EMODnet 1,782.8 km², team GeoServer 419.7 km²).",
				"<b>Area or length is smaller than the layer's own figure.</b> Shapes are clipped at the extent; ask for the whole size. "
					+ "Attribute values (power, turbines) are always for the whole shape.",
				"<b>\"Sorry, I could not work that out.\"</b> The turn hit its 6-step limit, usually 3 searches and 3 measures. Ask in two sentences.",
				"<b>\"Not measured\".</b> The operation does not fit the geometry: overlap needs polygons on both sides; picture layers and "
					+ "groups only show, hide and describe.",
				"<b>It answers a slightly different question.</b> It should say so first; read the first sentence. \"Biggest\" can mean "
					+ "area or power: name the field.",
				"<b>The session stops after a plan.</b> Some polygons with holes made by simplify or symmetric difference "
					+ "crash the host's triangulation. Restart the host, and leave those two steps out on large areas with holes.",
				"<b>A download is refused.</b> Nothing of that layer lies in the extent, or it is already on the table.",
				"<b>A name comes out garbled.</b> Non-ASCII letters can be transcribed wrongly (Fanø as \"Fanm\"). Say part of the name.",
				"<b>Earlier turns are ignored.</b> After about 25 turns the oldest are dropped from the model's context. Repeat the request.",
				"<b>Lists stop at 5</b> names (8 for pairs). Unnamed features show as n/a.",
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

	/// <summary>One chip's text per example, chained ones marked, each with its answer.</summary>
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

	/// <summary>The diagram's caption and the section's notes, shown under the chips.</summary>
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
