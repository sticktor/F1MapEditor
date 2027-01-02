# Changelog

## 1.5.0

- Fixed: the editor closed without a word when the 3D view changed between the workspace *3D* and its own window, and unsaved work was lost. The view is
  now built anew at its new place; the camera, the station and the layers stay. Closing the separate window puts the view back into the workspace
- Fixed: after a crash the recovery copy was only offered if you started the editor with that project. Now the editor asks at the next start and when you
  open the project. A track you have never saved is backed up as well, every minute like the others
- Fixed: turning the mouse wheel over the right column changed drop-down lists and number fields on the way, for example the landscape from grass to
  desert. The wheel now scrolls on. It never changes a list, and a number field only after you have clicked it
- *Scale track* shows what is possible, keeps a number that is not and says why, instead of jumping back to a longer track. If your lap is too short or
  too long for Formula 1, it suggests a length that fits; otherwise it starts without a change
- *Sections: width / banking* count from the finish line like everything else. Until now they counted from your first point and called it "input s".
  Existing sections stay where they are, only the numbers shown change. A new section starts at the station cursor
- *Del* also deletes points selected in the list on the left
- 3D view: *Whole track* really shows the whole track, whatever the shape of the window. A click on the error counter opens the check list. If you keep an
  original track, the view says that it is shown in plain colours and keeps its real surfaces in the game
- Empty check boxes, option buttons and the arrows of the assistants are easier to see. A message about a number that is not accepted no longer pushes the
  table down
- The status line follows a build to its end. It used to stop at a number such as "Light (23 %)" when you reopened the build window
- When your first hill or object switches the ground cover on, the map says so
- Placing a grandstand in a wood works at the first try: with a model chosen, every click places it and replaces what stands under it. The map shows the
  footprint and marks in red what will go before you click. One *Ctrl+Z* brings it all back. *Row along the track* and the 3D view do the same. Tick
  *Allow overlapping models* in the *Model* tab to keep everything. Press *Esc* to select objects again
- *Next steps* also leads through the pit lane and the DRS zones
- The racing line shows how long it still takes, on the map and in an assistant waiting for it, estimated from earlier runs on your computer. Reading
  the model catalogue for the first time shows a progress bar
- Check messages about FIA values say in the list what is off, such as "Starting grid only 12 m wide (FIA at least 15 m)". If the track sticks out of the
  base package, the message says how far and on which side, and *Centre track in the play area* no longer leaves a warning behind
- A right-click on a point always means the point, not the label of a zone beside it. The list of points has the same menu as the map
- Seen from the car, DRS zones are thin lines at the edges of the road instead of a green track. From above they stay green areas
- New projects suggest a base package that is already set up. Monaco is in the list too, greyed out with the reason. If the landscape does not match the
  surroundings of the base package, such as desert in Silverstone, a note says so and names one that fits
- The build dialog says where the package is. Checksum, report files and exit code moved to *Technical details*. The expected size counts the models you
  have placed
- Map: labels keep clear of the handles of a selection and stay inside the picture. An empty track starts with the whole play area in view
- Smaller things: long check messages wrap, the buttons of the *Terrain* box and the 3D toolbar stay where they are, *checked at* follows later checks,
  game tracks are spelled the same everywhere, group names of the assistants are translated, and the help says when a search finds nothing
- New: once you close the lap, a line below the map leads through the next steps: run-off and kerbs, scenery, the 3D view and the build. The first two
  open the matching assistant and calculate its suggestion at once. Finished steps get a tick. ✕ hides the line, *View → Automation* brings it back
- New switch *Advanced settings* in the right column. Without it the properties only list the nine categories most tracks need. The other fourteen, such as
  centreline, sectors or cameras, appear when your project has own values there, when a check message or a click on the map leads to them, and bridges
  as soon as the track crosses itself. New users start without the tick; if you already use the editor, everything stays as it was
- The green dot for own values no longer marks settings that the editor itself puts into every new track
- While you draw, the map shows the length so far and roughly what it will be with the lap closed, next to the range of Formula 1 tracks
  (3.3 to 7.0 km). It no longer says "Preview outdated" the whole time
- The search of the environment catalogue also understands common words in English, German and Korean, such as *grandstand*, *tree*, *church* or *small*.
  Grandstands have a category of their own. While the catalogue loads or nothing matches, the list says so
- The build dialog explains in a sentence what Swofty Launcher does and links to it if it is not installed
- The toolbar button *Assist* is now called *Assistants*, like the page it opens. An assistant started right after closing the lap waits for the preview
  instead of reporting an error
- The very first start now uses the language of Windows (German or Korean), otherwise English. A short note says where to change it. If you already use
  the editor, nothing changes. A new language chosen in *Settings* applies at once instead of after closing the window
- German and Korean: standard buttons (Save, Discard, Cancel) and shortcuts in the menus are translated as well
- The build log is in the language of the editor. Until now it was German for everyone. The same goes for the check of the finished package and the
  messages of the quick swap
- Fixed: some values appeared as German file values in every language, such as the kerb colour *rot* or the garage model *traeger*, and the list of rules
  checked during the build showed internal names. Both are readable now
- About 100 check messages and rule titles are rewritten in plain words. Instead of "37498 PVS cells with a 60 m corridor" they say what happens and
  whether there is anything to do
- The build option *Grid* is now called *Field size* (24 or 26 cars), so it can no longer be confused with the grid of the map
- Fixed: the advice on sector boundaries at crossings (BR-05) was cut into pieces. Some Korean messages, and one German message about a folding pit
  lane, had their numbers swapped
- Letters typed into a number field now get a readable message
- New: dragging a point of a game track or an import takes the line along within 60 m, so no spike appears. Turn the mouse wheel while dragging to change
  the distance, 0 = only this point. Tracks you draw yourself have their points further apart and behave as before
- New check UM-14: a grandstand or building sticks through the barrier into the run-off, for example because the run-off grew after dressing the track.
  UM-15 names grandstands and buildings that are stuck into each other. *Row along the track* now starts with a spacing that fits the width of the model
- Numbers that make no sense, such as a pit lane 200 m wide, are no longer accepted. The field turns red and says which range is allowed; the range is
  also in its tooltip and in the *Generate suggestion* dialog
- *Check* now answers: "checking" while it runs, then the time and the result. Green "No problems found" only appears once all rules have been checked.
  Until now it could appear before the racing line was finished and turn into warnings a moment later
- 28 more check messages say what to do, among them the one about more than 3,000 objects
- The height profile no longer blows up tiny bumps: half a metre looks like half a metre. *Smooth* works more gently, says what it changed and can be
  repeated
- Fixed: with a selection across the finish line, the tools of the height and banking profiles (*Smooth*, *Ramp*, *Smooth transition*) also changed the
  points in the rest of the lap
- Clicking a point shows its properties, unless you are working on something that uses clicks on the map, such as the finish line. The *Environment*
  workspace no longer shows settings of the track such as DRS zones
- Switching to *Plant* drops a grandstand or building chosen before, so you don't plant a forest of them by accident
- *Trace* without a reference image says why it does not start and offers to load one. The cameras on the map disappear again after using the *Cameras* tool
- Map: long hints wrap instead of running out of the picture, and the labels of the finish line and the play area no longer lie on top of others
- Dark trees are easy to see in the model preview, and the preview of the tyre marks shows marks on asphalt instead of coloured stripes
- The progress bar of the build shows the whole build and keeps moving during long steps. The build says that it saves the project first
- *Playtest* is now called *Test notes*, because it does not start the game
- The editor opens with the size and position it had when you closed it, also maximised
- Numbers and dates follow the language everywhere (5,230 m in English, 5.230 m in German)
- Smaller things: the mouse help in the 3D view disappears after 15 seconds, coloured dots in the catalogue filter and the assistants explain the
  colours on the map, run-off for fast corners is orange instead of the red of errors, dividers between the panels are easier to grab, the smallest
  radius of a rounded corner is no longer shown too small, and the question about unsaved changes names the project
- Fixed: *Check*, *Build* and *Playtest* disappeared from the toolbar when the window was not wide enough, in German already at 1440 pixels. The other
  buttons now shrink to their icons first
- Fixed: after switching projects the 3D view kept showing the track of the old project. If the current draft can't be calculated, the 3D view now says so
  and leads to the check list
- *Game look* without a base package did nothing visible. The 3D view now says that it needs one and offers to set it up
- Fixed: the build dialog said "Ready" while the base package was missing
- Fixed: the filter *Not checked* of the check list stayed on, even in the next project, and hid real errors. A new project starts without a filter, and
  the list says how many messages the filter hides
- Fixed: the aerial view of a kept original track was missing after switching the language and after starting the editor with such a project
- The box with the mouse controls in the 3D view was four times as high as its text

## 1.4.1

- Fixed: *Place mountain* stopped the build on nine base packages from your own game, among them Silverstone, the default ("Outer terrain … is
  missing in the base package"). Mountains now raise the land around the track area on every base package, and the game look of the 3D view shows
  them. Water stays flat: next to a lake or the sea a mountain slopes down to the shore. Where a base package has no land (the sea around
  Singapore) or only very coarse land (Bahrain, Mexico, Shanghai), a mountain can be missing or lower than set, and the build says which one (UM-13)
- Fixed: base packages with land right up to the track area (Baku, Mexico, Montréal, Abu Dhabi, Barcelona and eight more) had holes in the ground at
  its edge, on Baku 24 hectares of them. They were hard to see on flat land and gaped under a mountain
- Fixed: on a closed lap the *Points* tool inserted new points behind the selected point instead of at the nearest place, so the road shot across
  the map. It can also drag points now, and *Close lap* switches back to *Select*
- Fixed: a width set for a single point changed the whole lap. The neighbouring points now keep their width, as they already did for banking. Changing
  the width of the whole track still works everywhere else. Tracks you have already saved stay as they are
- Fixed: clicking the road in *Select* did not move the station cursor, although *Start / finish* said so. The finish line went to an old place
- The warning about a pit exit too close to a corner (BO-08) now says by how many metres to end the pit lane earlier. The old advice to shorten the white
  line often had no effect
- Fixed: *Raise the upper part* left a bridge too low when the control points were far apart
- Fixed: *Size* distorted tracks imported from Assetto Corsa. The layout could end up as much as 9 m off, and tight corners had only half their
  radius. Every size now has the shape of the original. Please import tracks again that you loaded with a size other than 100 %
- Fixed: with *Size* above 100 %, tufts of grass of an Assetto Corsa track became trees, and real woods could be missing
- Fixed: enlarging an Assetto Corsa track could cost it its real pit lane, and the note about it gave the wrong reason
- Fixed: on tracks with sloping ground beside the road, the pit lane could cross a steep ramp at its entry or exit. Beside and in the pit lane the
  ground now slopes by no more than 4°
- The notes of an Assetto Corsa import now open in a window of their own; before, the next status message covered them at once
- Fixed: in *New from template …*, a base package suggested for a game track stayed selected when you switched to another source, and the import
  dialog could slide off the screen with a maximised window

## 1.4.0

- AI drivers brake in time and keep their line in medium-fast corners after long straights, in tight corners, in off-camber corners and over
  crests in banked corners. The AI racing line is now stored as finely as on the game's own tracks, and a corner starts for the AI where the
  cars turn in, not where the road is already tight. That also makes the AI faster: 1.6 s a lap on a test track with 20 corners
- Fixed: at speed, cars lost contact with the road where it tilts into a banked corner, and AI cars could slide off there. The road now starts to tilt
  earlier and more gently wherever cars are fast (hint GE-07 says where). On a test oval with 12° corners the AI now takes them at 240 instead of
  175–205 km/h, stays on its line and needs 30.4 s a lap instead of 32–38 s. The *Checks* tab warns if two banked sections are too close together for a
  smooth transition (GE-06)
- Fixed: small ridges across the road wherever its tilt changes, every two metres and up to 5 cm high. They shook the cars in banked corners and also
  on imported tracks (nearly half the lap on Zandvoort and Monaco). The road surface is now as fine there as on the game's own tracks
- Fixed: on every rebuilt Spa the racing line stayed a rough first draft for the whole lap, because the calculation gave up in the wide, tight La Source
  hairpin. The line is also never tighter than the cars can steer, which cost the AI seconds in hairpins such as the one in Monaco
- Las Vegas as base package: grass instead of asphalt beside the track; gravel is no longer stretched on several base packages.
- Fixed on Las Vegas and other base packages: rows of lamps and windows of the old track no longer hang in the sky as white panels, and distant parts of
  the skyline that were removed by mistake are back
- Fixed: signs and flags of buildings removed to make room for your track no longer float in the air (the hotel lettering in Las Vegas, flags of a
  grandstand in Montreal). Signs on buildings that stay are kept.
- Fixed: the game could crash while loading a track when the AI's pit exit happened to join the track exactly where a corner ends.
- New: move a marked stretch by drag and drop. Next to the round rotate handle, a selection of points now has a square handle with arrows that moves it. The
  stretch between selected neighbours is drawn in yellow and can be dragged anywhere along the line, not only at a point. While dragging, the map shows
  how far you have moved it; Esc cancels, and one undo step takes it back
- New: **keep the original track**. Load a game track and choose the same track as the base package (the editor suggests it): the
  build now leaves everything you don't change exactly as in the game – terrain, buildings, trees, crowds, lighting, race logic and
  AI driving data – and rebuilds only the sections you change. A new piece of road joins the original at both ends;
  gravel traps, run-off and barriers beside it stay where there is room, otherwise it gets its own barriers. Buildings beside or above
  the new road stay as well; only the parts that would stand on it are cut out. The old road takes the
  ground beside it, and the AI gets racing line, corners and braking lines for the new piece. Tracks imported with an earlier version have to be
  imported again for this. You can also **move the start/finish line** (timing, grid with its painted boxes, start lights and gantry move, everything else stays),
  **reverse the direction** (terrain, buildings, crowds and pit lane stay as on the game's own reversed tracks; racing line, AI, grid and signs are made for the new
  direction, teams swap garages) or **change the pit lane** (only the pit area is rebuilt). Only a new section that touches another part of the track still needs a
  complete rebuild; the *Checks* tab and the build window say what happens. The map shows the original underneath your track (layer *Original track*): surfaces, buildings,
  grandstands, barriers and trees. The 3D view shows it as well, with the land around it. If the whole track has to be rebuilt, crowds and
  wall advertising are switched on (*Properties → Look and identity*), so the stands aren't empty
- New base packages: Zandvoort, Spielberg and Silverstone in the reverse direction, as F1 25 has them. **Monaco** can now be changed as
  well: load it from the game and it becomes its own base package, the town stays as it is and only the sections you change are
  rebuilt (for other tracks Monaco still isn't offered, it has no free area)
- New: **import tracks from Assetto Corsa** (*Project → New from template … → Assetto Corsa track*). Choose the track folder, the
  downloaded archive (.zip, .7z, .rar) or the .kn5 file, then the layout. The editor takes over the layout, heights, real road
  edges, banking, pit lane, DRS zones, sectors and starting grid, kerbs, gravel, asphalt run-off and barriers, the terrain
  and the scenery: buildings and objects become own models with their textures, trees become trees of F1 25. *Size*
  enlarges narrow tracks (karting, hill roads) together with terrain and scenery. Tracks without an AI line are read from
  their road surface ([#12](https://github.com/sticktor/F1MapEditor/issues/12))
- New: **reverse the driving direction** (*Edit → Reverse driving direction*, also under *Properties → Road (whole track)* and
  *Start / finish* and in the right-click menu of the map). The cars drive the lap the other way round, the track stays exactly
  where it is. Pit lane (side, entry and exit), pole side, DRS and Straight Mode zones, sections, corner settings and sector limits
  turn with it, the way the game does it on its own reversed tracks. One undo step
- AI cars and the racing line are faster in quick corners. The line used to be tightest right at the apex, and that single spot set the
  speed for the whole corner. Corners with a radius of about 50–170 m now get an even arc as on the game's own tracks, and in corners banked towards
  the inside the AI takes the speeds the game uses on its own tracks. On an imported Suzuka the AI laps almost 3 s faster than before and is now as fast as on the
  game's own Suzuka (90.7 s; game: 90.8 s)
- New ground mode *Fixed height* for environment objects: the height is the height itself, whatever the ground does
- Own models that share a texture now store it only once in the package, and several new models are converted at the
  same time
- Builds with many environment objects are minutes faster: placing the 3,000 objects of an imported track now takes about ten seconds
- Fixed: *Save as* left own 3D models, the flag and the loading pictures behind in the old folder
- Fixed: on tracks with a bridge the run-up to the first time trial lap could start right at the crossing; the game then shot the car off at 480 km/h.
  It now starts well clear of the crossing
- Fixed: AI cars braked too late where a fast kink lies in the braking zone of a slow corner, in long corners with two
  tight parts, and on base packages with few AI braking lines (Austria, Montreal, Monza, Bahrain and others). As on the
  original tracks, every braking zone now has its own braking line, and no line hides the corner behind it (check rule
  KI-09). Extra lines need *Adapt AI driving data to the track*, which is on by default
- Fixed: imported game tracks lost gravel traps and paved run-off and had barriers at the wrong distance wherever the barrier runs
  at an angle to the track. On all 25 tracks together, 18 % of the barrier distances were off by more than half or double; now it is
  1.5 %. Import a track again to get the better side areas
- Fixed: the corner numbers in the editor (T4, …) did not match the game on tracks with more than 15 corners
- Fixed: on many base packages things of the original track stayed in the middle of yours: flood lights, signs and windows without a
  house on Las Vegas, thousands of parked cars on Losail, houses on Miami and Imola, trees on Austin, stains and painted logos on
  Spa, Mexico City, Singapore, Suzuka and others. On Bahrain and Losail distant groups of trees no longer float above your terrain.
  The Ferris wheel of Silverstone, Bahrain, Suzuka and Zandvoort now stands on your ground and makes way for your track
- Fixed: every build with own trees stopped on the base packages Losail and Austin ("Base package has no layer speedtrees")
- Fixed: on eight base packages (Spielberg, Bahrain, Interlagos, Imola, Losail, Spa, Austin, Zandvoort) one set of pit garages, used by a
  single game mode, stayed at its old place in the landscape
- Fixed: on most base packages of the game (Las Vegas, Baku, Spa, Montreal, Shanghai and others) single squares of the ground, about
  100 m wide, could be missing in the game, in the worst case with the road on them
- Fixed: on the base packages Zandvoort, Shanghai, Baku, Singapore and Las Vegas your track took on the colours of the game's aerial
  picture: green or sandy asphalt, in places even houses or water. The road is now grey there as on all other base packages
- Fixed: on the base packages Spielberg, Interlagos, Hungaroring, Monza, Shanghai, Singapore, Austin and Zandvoort the original land
  reaches far into the building area. Where your track lies lower it ran underneath: the road was almost black, flickered or
  disappeared under grass. The build now cuts the old land away there, slopes the ground from your track up or down to it and closes
  open edges with a bank. The game look of the 3D view does the same and shows all kinds of ground around the track, not just two
- Fixed: the grass of every build had large brown, dry patches, because two layers of the ground were swapped. It now has the same mix of
  grasses as the original track of the base package. On Zandvoort an aerial photo with ponds shone through in the meadows, on Madrid and
  Miami asphalt, on Spa rock; that is gone. Gravel beds on Zandvoort now look like gravel. The game look of the 3D view shows the grass
  in the colour it has in the game (it was neon green on base packages from your own game)
- Fixed: small ovals could not be built ("too few corner gates for 15 braking lines"). The AI line now gets denser points on tracks with
  only a few short corners
- Fixed: a road section over the whole lap (from 0 to the lap length) had no effect on the road width or banking
- Fixed: *Scale track* left corner settings, own sector limits, red asphalt, the shape of the pit lane and moved cameras at their old
  distances
- Fixed: the build stopped with an error on the base packages Bahrain, Imola, Madrid, Melbourne and Suzuka when a track
  surface, tyre marks, artificial grass or red asphalt was chosen. Surfaces, artificial grass and red asphalt now work on
  every base package. These five always keep their own tyre marks; the editor says so and locks the choice. The game look of
  the 3D view now shows their road texture
- Fixed: a kerb colour stopped the build on 12 base packages from your own game and showed on Silverstone only; on Montréal it
  tinted the road. It now works on 14 of them: the red or black blocks take the colour. Where the kerbs have no such blocks
  (Spielberg, Baku, Interlagos, Jeddah, Melbourne, Mexico City, Montréal, Monza, Austin, Zandvoort) they stay as they are, and
  the build log says why
- Fixed: the first metre or two of the white pit exit line had grass under one half and showed only half its width there. The asphalt now
  starts where the line starts

## 1.3.0

- New: **Assistants** (*Assist* in the toolbar, Ctrl+Shift+G, or *Properties → Assistants*) suggest equipment from
  the track; *Preview* draws the suggestion into the map (layer *Assistant preview*) with a tick list, *Apply* writes
  normal project data as one undo step. Track: **run-off and barriers by speed** (Modern GP, classic gravel, street
  circuit), **kerbs by racing line** (negative, double and sausage kerbs by track-limit strictness), **place the pit
  lane** (rated straights, optionally moving the finish line) and **DRS and overtaking spots**. Environment: **dress
  the track** by theme (street circuit, parkland, desert, coast) with grandstands, buildings, tents and trees and an
  estimate of the package size, **grandstands at the best spots** (view of start, braking zones and apexes, hidden by
  the terrain), **fit terrain to track** (height map) and **tree belt along the track** with free sightlines. Running
  an assistant again replaces only its own unchanged entries; the card shows when the track changed afterwards. On
  tracks loaded from the game the assistants replace the imported run-off and kerb values; your own values only when
  you tick them, and the old values return when you remove the assistant's entries
- Moving the finish line (button, property or assistant) no longer moves your own DRS and Straight Mode zones, corner
  settings and sector limits to another part of the track
- Fixed: a pit lane beside a very tight corner could make the game crash while loading (ZO-06)
- Fixed: the racing line could calculate forever when Windows ran low on memory. The calculation now needs far less
  memory (1.5 GB instead of 19 GB on a PC with 24 threads), carries on when a helper process fails, and changing the
  layout no longer leaves helper processes behind. Short tracks are calculated faster
- Tracks loaded from the game now take over the **banking** of the original road. Before, every cross-section was level: on
  a hillside hairpin (Austria T3) this left a crest on the racing line where AI cars got stuck in the race. Load the
  track again to get the banking into an existing project
- Fixed: gravel beds looked like grass on Silverstone and the other base packages from your own game (the physics was gravel
  all along). They now show gravel
- Fixed: the *Desert* landscape (*Look and identity*, also set by the assistant *Dress the track*) turned the ground pale
  green on the base packages from your own game. The sand now has the colours of Bahrain, gravel beds stay gravel, and the
  colour tone *Lush* no longer tints sand
- Fixed: on tracks with more corners than the base package has braking lines (15), the AI could miss a hard braking zone,
  because neighbouring corners were merged by distance only. On Singapore the whole field ran into the wall in turn 1.
  Now corners that need no extra braking are merged first, and every hard braking zone keeps its own braking line. Tested
  in the game on Singapore and Jeddah
- The check for banking on the starting grid (SA-01) now warns from 2.5° instead of 2.0° (Budapest has 2.1°)

## 1.2.0

- New (PR #11 by fb41974-lang, thank you!): **grandstand crowds** – grandstands of the game tracks placed from the
  environment catalogue get the seats of their original track and keep them when moved or rotated; **crowd clothing
  colours** of six game tracks (Swofty builds); **wall advertising** with the sponsors of Silverstone, Baku or Monaco
  on walls, guardrails and catch fences; **own loading images** for the six loading and preview pictures (*Look and
  identity*)
- New (PR #11): **catch fence on concrete wall** with an adjustable wall height, **TecPro or a tyre wall in front of
  the barrier** at a set distance from the track edge, red and white TecPro and tyre walls, and **red asphalt** over
  the full road width between two points (*Cross-section*)
- The red asphalt now lies where you set it also when the finish line is not at the first point (e.g. all tracks
  loaded from the game); the new check FB-03 reports red asphalt together with artificial grass run-off, which share
  one material slot of the base package
- The pit wall is only cut into whole sections when a catch fence stands on it; all other tracks keep exactly the
  pit wall of 1.1.1

## 1.1.1

- Fixed: when Mapeditor started maximised, the Properties column took about half of the window and the map only a
  third (after the first point it showed banking, height and width there, which made placing points hard). The
  column now keeps its share, and layouts saved that way are reset once
- Racing line: the note shows how long the calculation has been running; after 10 minutes it stops with a message
  and an entry in the error log (`%LOCALAPPDATA%\Mapeditor\protokoll\fehler.log`) instead of calculating forever.
  *Check* starts it again
- Fixed: a cross-section entry that runs from 0 to the full lap length (*Properties → Cross-section*, "from 0 to the
  end of the lap") only applied at the start line, so run-off, kerbs and barrier distance kept their automatic values
  everywhere else. It now covers the whole lap
- Fixed: a barrier close to the road on the pit side (e.g. a guardrail 1.5 m beside the road over the whole lap, as on a
  street circuit) could make the game crash while loading (check ZO-06): behind the pit exit the pit line still runs
  beside the track while it merges, and the track's TS volume ended at that barrier. The build now widens the TS
  volumes there

- Fixed: Mapeditor could stop at start with "'ProfileView' object is not callable" when a saved workspace
  layout had to be recalculated (e.g. after an update).

## 1.1.0

- Fixed: a track loaded from *New from template → game track* could crash the game while loading when its pit lane
  ran around a tight corner on the pit side (e.g. Spa: pit exit behind La Source). The pit lane now ends before such a
  corner, and the build says so. 13 of the 25 game tracks have a shorter pit entry or exit than before. Tested in
  the game with Spa

- Objects of the game tracks: the environment catalogue now also offers the own objects of all 25 game tracks
  (about 2,000: the high-rises of Baku, the cathedral of Singapore, the signs of Las Vegas …). A source list next to
  the category filters by track. Buildings come with their windows and signs. They are copied from your own F1 25
  when you build; the new check UM-12 notes when many of them make the add-on bigger. Tested in the game
- Terrain: the ground of the track area can follow a height map. *New from template → game track* with *Import
  terrain* takes over the hills and valleys of the original track (e.g. the valley of Spa). The *Terrain brush* in the
  Environment tab raises, lowers, smooths, flattens or erases it; the map shows the heights with contour lines, the 3D
  view and the build use them for the ground and the driving physics. Near the track and at the edge of the track area
  the generated ground stays. Tested in the game

## 1.0.1

- Extracting a base package from your game (first build on Spa, Suzuka, … or *Set up base package*) failed with
  "Write-protected folder: …\Mapeditor" when Mapeditor was started by double-clicking the EXE: the tool used the
  program folder as its working folder. It now works in your local app data folder

- Hairpins with *No barrier* on the inside: the run-off areas of the two legs now meet (only a narrow seam is left
  for the ground in case the legs lie at different heights). Before, a 2 m strip and a tongue in front of the apex
  stayed empty between them

## 1.0.0

- Bridges: a track may now cross itself, like Suzuka's figure eight. Where the centre line crosses, the higher part is
  built as a bridge with a concrete deck, barriers close beside the road on the bridge, and abutments, retaining walls and
  embankments below; the ground follows both levels. The check makes sure the upper road lies high enough (BR-01, 5.5 m
  by default) and reports shallow crossings (BR-02), crossings in the pit lane or starting grid (BR-03) and more than two
  levels (BR-04). Suzuka can now be loaded from *Game track from F1 25*. Tested in Time Trial with the AI driving laps
  under and over the bridge

- Bridges can be adjusted under *Properties → Bridges*: deck thickness, clearance below, barrier distance on the
  bridge, the taper before it and the slope of the abutments. *Bridges (each)* gives a single bridge its own values. Lap timing on tracks that cross themselves is right: the
  build keeps every sector boundary away from the stretch between the two passes of a crossing (the game briefly
  mixes up the two levels there), and the new check BR-05 warns when fixed sector boundaries lie in between. A bridge
  above the pit entry is no longer cut open

- Barrier types: in the cross-section tab each section can show its barrier as a concrete wall, guardrail,
  TecPro, tyre wall or catch fence. The build places a row of game models (copied from your own F1 25) along the
  barrier line; the cars still hit the same wall behind it. The 3D view shows the rows instead of the wall (layer
  *Barrier models*), and in curves the pieces close up without gaps
- Loading a game track from *New from template* takes over the barrier type from the game's driving physics:
  guardrails, catch fences and tyre walls where the original has them, instead of a concrete wall everywhere

- *Calculate cameras automatically* places high replay cameras at every bridge: two trigger zones before each
  crossing (one on the upper, one on the lower road) switch to cameras above the bridge that show both levels;
  dragging such a camera on the map keeps its height

- Spa, Interlagos, Madrid and Shanghai as base package: no more see-through gravel beds (Shanghai: walls; Interlagos
  has no solid gravel and uses grass). The base package no longer uses transition materials that only work on top of
  another ground

- 3D view: *Game look* works on every base package from your own game (Catalunya, Spa, Suzuka …); before it stayed
  empty on all of them except Silverstone

- Tracks with tight corners and barriers close to the track (such as the Monaco layout) no longer crash the
  game while loading: the build places more TrackSpace gates in tight corners, and the new check ZO-06 reports
  points of the racing or AI line outside the TrackSpace volumes

- Swofty add-ons built on a base package from your own F1 25 no longer describe themselves as built on the
  Portimão mod; a Portimão mod of an untested version is reported with its version again (instead of “no unique
  main terrain”)

- Monaco is no longer offered as a base package (its town climbs the slope right up to the barriers, there is no free
  area). Its layout stays: in *New from template* Monaco is marked “layout only” and is built into Silverstone, which
  the editor now suggests (tested in the game; Baku and Singapore put water over the harbour section or leave parts of
  their own track floating). *Learn more* opens the new help section *Why not Monaco?*; the README lists Monaco,
  bridges and the single barrier type as known limitations

- New tracks, templates and suggestions let the AI use half of the kerb width, like on the game's own tracks
  (*Racing line → AI uses kerbs*, tested in game); before, the AI kept 1.5 m away from the white line and was
  slower than the player. Existing projects keep their setting

- Saving a new project asks for a *Name* (the track's name) and a *Location* (Documents\Mapeditor by default,
  remembered); the folder is created for you. Before, a bare folder picker opened in the program's directory
- *New from template* starts with *Game track from F1 25* when your game was found (no file needed); the TUM source
  is called “TUM race track (CSV file)”, its columns are in the tooltip
- A new project starts in *Track* with *Select*, the overview on the right and the map on the play area (±1024 m);
  before, it kept the view, workspace and armed building of the previous project, and new points could land outside
  the area. Points outside the play area get a red ring at once
- Yes/no fields in Properties are checkboxes: one click or Space (before: double-click, open the list, choose, Enter)
- A fitted map stays fitted when the window is maximised or resized, until you zoom or pan; switching the workspace
  keeps the spot you were looking at, and leaving *Environment* disarms the model you were placing
- Environment objects can be deleted and edited from the context menu in *Track* too
- **F1** in the height or banking profile opens their help (the category on the right no longer wins); the help on
  the pit lane explains the fine-tuning, the course diagram and *Switch on pit lane*
- Readable names in Environment (“Building commercial A”, “Spruce A 01”, “From the game files (Bahrain)”), the
  file name and source are in the tooltip; the playtest log shows “03.12.2026 11:57” and no playtest state for
  failed builds; *Recently opened* lists project names (path in the tooltip); *Clean up* shows small builds in MB
- “*” in the title only after real changes; keyboard focus is visible on buttons, fields and lists
- No more short messages on top of the status line: the language switch and template imports show a notice over
  the map, the full status text is in its tooltip, and the automatic recovery copy shows its time next to
  “unsaved changes” instead of replacing the preview state every minute
- The check list keeps its scroll position while it is rebuilt; empty tree tables of the 3D view no longer write
  128 warnings to the log, and in the game look trees keep their leaves from any distance: the whole-track
  overview shows crowns instead of bare dark strokes, close-ups and tree shadows stay as they were

- Messages after a build stay readable: a new build replaces the messages of the previous one, the same message from
  the editor's check and the build appears once, and after a change they are marked “from the last build” and no
  longer counted (before: 2 errors · 87 warnings · 18 hints with errors that were already fixed)
- Five or more equal messages become one line with the number of places, e.g. “Environment object on a slope · 62
  places”, with one button for all of them (*Put all 62 objects on foundations*, *Delete all …*) and *List each*; on
  the map they are small dots instead of 62 signs
- The two pit line cases of BO-08 have their own titles; the unit-less ratio of BO-09 is no longer shown; all check
  rules and messages say “base package” instead of “carrier”, and BO-00, KO-01 and PV-01 are worded in plain language
- In the build dialog, buttons of a message hide the dialog so their effect is visible (*Show object* used to act
  behind it), *Delete object* for objects outside the area, the settings fold away once the build starts, and
  extracting a base package shows a running bar instead of a full one

- The layout follows the window: maximising and restoring keep the proportions of the side columns (before: the map
  took all new space or became a narrow strip), and the values in Properties always keep their column (long
  names are shortened instead of the values)
- The lower area (profiles, check list) can no longer collapse to nothing when the window gets small; a collapsed
  layout saved by an older version is ignored
- *Fit* leaves room for the two hint lines at the top of the map; check markers lie below labels and hints; the
  hint above the height and banking profiles wraps instead of being cut off
- The 3D view's control hint is as wide as its text (two lines instead of a narrow column), the disabled *Build*
  button looks disabled, the template dialog shows all of its texts, and switching the language keeps the
  workspace and tool

- **Fixed:** with a base package from your own game, the build stopped with “Environment object outside the track
  area” for objects that lay inside its field (the check compared shifted positions with Portimão's limits). The
  build now checks exactly like the editor
- A stopped build says what to do (“The check found 2 errors – the build stopped. Fix them (list below) and build
  again.”) instead of a German line with a command-line option
- New tracks, templates and suggestions start with a pit lane (before: error BO-00 right away); BO-00 has a button
  *Switch on pit lane*. Templates and suggestions are named “Spielberg (template)” and “Suggestion 417433”
  instead of “Vorlage austria (Spiel)”
- Without Swofty Launcher, the editor explains what it is and offers *Get Swofty Launcher …*; Settings shows the
  game folder the tools use (also when found automatically) and no longer calls an extracted game track “Portimão
  mod”
- The note “… rules are checked during the build” above the check list is a link to these rules

- Older projects that stored a fixed count of 22 grid slots (taken over from the example track) now follow the build
  grid when opened: 24 slots, or 26 with the 26-car grid. The status bar says so and the project counts as changed;
  a count you set yourself afterwards stays
- Help you can find your way in: a table of contents on the left, grouped along the work (getting started, shaping
  the track, race operation, scenery, 3D view, checking, building, settings and maintenance), and a search field
  that keeps only the matching sections. **F1** opens the help at the part you are working on – the workspace,
  the tool, the category on the right or the dialog – instead of at the top. The table of keyboard shortcuts is
  read from the menus, so it is always complete; the 3D view has its own section
- *Tools → Settings …* (Ctrl+,) collects language, update check, F1 25 game folder, Swofty Launcher and base package
  in one dialog. *Tools* keeps check, build, playtest, add-ons and clean-up; project and developer commands
  moved to *Tools → Advanced*. *Project* has only file commands and one *Open project …* (Ctrl+O); the reference
  image is in *Map*, the live map in *View*
- Check messages appear as ✖ ▲ ⓘ markers on the map (several at one place show their number); a click selects the
  message. *View → Map layers → Check messages* switches them off
- *Clean up old builds* has a *Project* column and preselects only older builds of the open project – never the
  newest, builds with playtest “ok”, the package in the game, other projects' builds or shared base packages
  (before: 14 of 15 builds from all projects)
- The playtest log explains itself: what it is for, labelled result and notes, a *Close* button
- No more developer notes in the interface (dates, “test track so far”, “not yet confirmed”)

- Basic settings first: pit lane, centreline, kerb and racing line show their everyday fields at the top (the pit
  lane 10 instead of 31); *▸ Fine tuning* below the table opens the rest and says how many of them have your own
  values. The table is as tall as its rows, so the buttons below it stay in view
- No more data format in fields: the pit lane shape is set only in its diagram (the list field "[[m, m], …]" is
  gone), the finish line with *Finish line at the station cursor* instead of typing "[X,Z]", the clothoid
  transition of a segment with *auto / on / off* plus an optional length instead of "yes/no/length m", and the
  closing rule reads *spread over the lap / stop with an error*; the garage model field has a name

- Properties at a glance: with nothing selected the right column shows an overview of all settings in groups (look,
  track, trackside, race, racing line), each with one sentence; a green dot marks settings with your own values, also
  in the drop-down list. Click a title to open it, *← Overview* leads back
- One number of cars: the starting grid now has as many slots as the build grid (24 by default, 26 with the 26-car
  grid; it was 22, and the build put slots 23/24 straight behind slot 22 without checking them). The grid choice in the
  build dialog is stored in the project at once; preview, check SA-01 and the pit boxes use the same numbers as the
  build. Imported game tracks no longer store a slot count
- One word for "decided by the editor": *auto* in the cross-section (kerb, grass strip, run-off, barrier, kerb and
  sausage kerb details; it said *Automation* or *Default*) and for each corner (it said *automatic*); *—* means the road
  width is not changed; the button *Reset to auto* removes your own sections
- Left column: one line per segment or point, the commands in two rows (*+ Straight*, *+ Arc* / *Split segment*,
  *Delete*); *Straight ↔ arc* and *Convert to control points* are in the *Edit* menu and the right-click menu of a
  segment
- At 1366 px the side columns get their intended width again: a long hint line in the height profile tab used to need
  866 px, which squeezed both side columns to their minimum

- Check list with a way forward: one line per message (symbol, what it is about, where, rule number) instead of two
  or three lines of toolkit text. Next to the list the selected message explains its consequence (an error stops the
  build, a warning does not, a hint is information only) and what to do – written for the rules that occur in real
  projects and build reports. Where the fix is clear, a button does it: *Centre track in the play area*, *Set game
  world offset …*, *Scale track …*, *Set 11 pit boxes*, *Put on a foundation*, *Show object*, *Show properties* or
  the matching properties (starting grid, DRS, Straight Mode, pit lane, centreline); Ctrl+Z takes each back. The
  build dialog shows its messages the same way
- One way of counting: above the list "0 errors · 1 warning · 4 hints · 49 rules are checked during the build"
  instead of "not checked: 49", and the tab shows the same counts ("Checks · ▲ 1 ⓘ 4") instead of "Check (3)"
- Centreline notes (IN-02) say what happened – "Clothoid transitions shortened at short segments", "Small closing gap
  spread over the lap" … – instead of "Note from the definition loader/centreline"; the clothoid message no longer
  contains the setting name `max_anteil`

- Base package: choose when creating a project (*New*, *New from template*, *Generate suggestion*) and in the build
  dialog which world the track is built into: the Portimão mod (download) or a track from your own F1 25 (no download;
  extracted once from the game folder, read only, at the first build): every calendar track from Melbourne to Abu
  Dhabi, each tested in the game; Monaco is listed as not suitable. Every entry has a tooltip and an info line
  explaining what the base package decides
- Game tracks as carrier: the ground around a new track rises to the surrounding hills instead of leaving a gap to the
  sky (Spielberg, Hungaroring); the start light gantry of each game track is found by its distance to the start light,
  so the lights no longer float (Austin, Interlagos, Abu Dhabi …); old walls, kerbs and markings of the original
  layout are removed inside the area, and the original ground outside it stays
- The carrier profile of a game track is derived from its data (main terrain, connecting terrain, materials per class,
  field centre and ground height), so every calendar track can be extracted; the track is lifted to the ground height
  of the original (Imola lay 37 m below its surroundings before)
- Game tracks as carrier are now part of the release (`strecke/spieltraeger.py`)

- Pit wall at the pit exit: the last wall panel took the widest wall offset of the whole pit wall and could stick out up
  to 20 m sideways into the exit, blocking the car. It now follows the wall. The build and check BO-02
  also remove wall triangles that cross the pit driving line. Rebuild tracks with a pit wall; only the wall end
  changes. Contributed by fb41974-lang (PR #10)

- *Tools → Set up base package …* (formerly *Set up carrier package …*): building the base package from your own F1 25 is now the main
  option at the top (no download, Silverstone preselected, highlighted button *Build from my game*); the Portimão mod
  download follows as the alternative
- Environment tab without overflow: the catalogue stays on the left, on the right the tabs *Model*, *Plant area* and
  *Row along the track* (the tool picks the matching one; *Row* used to be cut off on 1920 px and invisible on
  1366 px), and Plant and Row name the models they use; the catalogue buttons sit in their own row,
  *Reload* is now *Reload catalogue*. The right column shows the fields of a selection only with a selection and
  the height/radius of hills and mountains only when one is chosen or armed, so *Look and identity* is in view
- Own models appear on top of the catalogue without the internal `usr_` prefix; after an import the model is chosen,
  the Place tool is active and a note over the map says to click to place it
- No more dead ends: importing a model into an unsaved project offers *Save project now …* and then continues;
  *Tools → Swofty add-ons …* without a known launcher offers *Choose swofty.exe …* and then opens the list
- Crash and error log: every session writes to `%LOCALAPPDATA%\Mapeditor\protokoll` – `absturz.log` (start and end
  of each session, the program location of a crash) and `fehler.log` (unexpected errors with details, which the
  windowed EXE used to lose); the help explains what to attach to a bug report
- Map like an editor: a right-click opens the commands for the spot under the mouse (point or segment, line, zone,
  camera, corner, environment object or empty map; also with the Menu key), dragging with the right mouse button pans
  the map (laptops without a middle button), and small − / Fit / + buttons sit in the bottom left corner. New menu
  *Map* with all tools and their keys; the keys V, P, U, B, N and K now work anywhere in the window unless a text
  field, list or table has the keyboard. The 3D view shows its controls in a hint line at the bottom (switched with
  *Hint labels*)
- *Look and identity*: a new properties category (preselected in the *Environment* workspace) holds the track name in
  the game, the flag, the track surface and tyre marks of a game track, own ground and surroundings maps, landscape
  and colour tone. They used to be in the build dialog; every change can now be undone, and the build dialog shows
  them as one summary line with a *change …* link
- Build dialog: AI driving data, race data and the shared base package moved under *Advanced build options*; one
  main button per state (*Check and build*, after the build *Install and start*), everything else under *More*; the
  instructions match the buttons; one accent colour (green) for the main action everywhere
- First steps with only F1 25: *View example* opens the test track with the game world offset it was driven with, so
  it checks without errors; when the track does not fit into the play area, the check list offers *Centre track in
  the play area* (the offset the check suggests, undo with Ctrl+Z) and no longer repeats the same cause as a second
  warning; *Tools → Set game world offset* has three number fields instead of a JSON list
- Base package list: headings “From your F1 25 · no download” (first) and “Download”, tracks already extracted are
  marked “ready”; the info line names what differs from the Portimão mod; choosing a game track as template suggests
  the same track as base package
- Empty project: the tabs below the map, *Check* and *Build* appear once the lap is closed; the toolbar shows *Close
  lap* only while the lap is open (*Open lap* stays in the *Edit* menu); the start screen no longer cuts off two-line
  descriptions on small screens
- The interface says “base package” everywhere instead of “carrier” (German “Grundpaket”, Korean “기본 패키지”)
- Small usability fixes: the filter of the check list says “All” again (it showed “Every”, in Korean “간격”); the
  *Build* button and the quick start of the help describe the Swofty Launcher instead of the old Track Installer; the
  build dialog separates the package size (“package about 0.45 GB”) from the space a build needs, and a failed build
  without a reason no longer shows a German message; the carrier dialog grows with its text instead of squeezing it;
  the right panel scrolls sideways in a narrow window instead of cutting text off; the suggested build name follows
  this project's own builds, not the newest build of another project in a shared folder; tooltips no longer show a
  command line or claim that everything stays Portimão with another base package
- Checks: a spread closing error below 0.5 m is no longer reported, a larger one is a hint (IN-02); “more PVS cells
  than any original” is a hint when the build narrows the corridor itself, a warning only when even 30 m is too many
  (PV-01)

## 0.7.1

- Per-corner settings `kurven.einzeln` (range in metres from the finish, matched to the corner apex): kerbs, gravel bed,
  distance boards, AI corner speed factor (`curvature_modifiers` of the braking lines in that corner), name; editor page
  *Corners (each)* with game corner numbers, map click selects the corner
- Corner bollards: the game's `dynamic_corner_bollard_a` (`PhysicsEntity` with `PYRB` body and chunks) per corner,
  resources copied read-only from a game track, clones of a carrier `PhysicsEntity`, shown on the map
- Tooltips for all 124 property fields, category-specific where a field name has several meanings
- Starting grid and grid boxes centred on the asphalt; PH-01 checks grid slots against the road edges (world offset
  applied) instead of a fixed 7.5 m from the centreline
- Shared carrier: own textures (`umg_`, `pol_`, `wt_`, `asph_`, `astr_`, `skid_`) stay in the track add-on and do not
  change the carrier id; automatic pit exit line length accepted by the parameter check

## 0.7.0

- Pit lane distance profile `boxengasse.verlauf` (monotone interpolation, bit-identical without it), diagram under Pit
  lane with draggable points (`boxenverlauf.py`), check BO-09 (pit lane folds on the inside of a corner); Issue #8 I8-4
- Pit speed limit start `boxengasse.limiter_start_m`, handle on the map, ranges of both limit lines drawn next to the pit
  lane; the build keeps all boxes and garages inside the limit (10 m margin) and never starts it before the white entry
  line, check BO-10
- PR #9 (fb41974-lang): editable white pit entry/exit lines, pit TS volumes aligned with the exit line, AI pit trigger
  through the whole pit route; merged with the defaults and corner rules of 0.6 (exit lane ends ≥ 120 m before the next
  corner and 30 m before its braking point, exit line shortened before corners, pit line on the fast lane), degenerate TS
  gates fixed, dense AI gates only at the line transitions, check BO-08
- AI corner factors (`curvature_modifiers`) from the corner radius instead of the carrier's order; flat-out kinks dropped
  before corners are merged; start gantry moved with the start lights
- Pit line on asphalt, AI entry lane, safety car main zone after the pit exit (ZO-05), height without overshoot (GE-05),
  AI kerb use, kerb colours, gravel blend, no-barrier ranges, cross-section apply only changed values, catalogue
  previews, tooltips (Issue #8)
- Fixed: replay cameras stayed visible with an unticked layer while a camera group or the Cameras tool was selected

## 0.6.0

- 3D view (View → 3D view, Ctrl+3 in its workspace, Ctrl+Shift+3 in its own window, Qt Quick 3D): mesh from the
  racing-line run, test lap at racing-line speed with onboard, chase and TV cameras, editor camera (orbit around the point
  under the mouse, zoom to the mouse, pan, double-click to fly there, right mouse + W A S D Q E to fly, speed by height),
  layers, time of day, textures, sky and sun, own GLB models and the game's models (read-only, cached), editing objects in
  3D (select, move, rotate, delete), view cone of the 3D camera in the 2D map
- Game look in the 3D view: surfaces with the build's UVs and the game's textures (asphalt or chosen track surface,
  kerb atlas with end pieces, sausage kerbs, grass/gravel per landscape and colour tone baked into the texture, concrete,
  artificial grass), outer terrain of the carrier with the build's mountains and maps, ground cut exactly at the hole,
  garages, pit perches and braking boards from the build steps, and the game's models of the environment; SpeedTree
  plants as GPU instances (level of detail 1, one part per material, cut-out leaves). Read only from the carrier package
  and the game folder, cached under the local application data folder; missing parts are calculated in parallel
- Loading: loading indicator, mesh of the 3D view stored next to the project and reused for the same definition, game
  look index read without a worker process (first time about 15 s instead of about a minute), game models loaded in one
  job, height grid vectorised (also speeds up the build); no flicker of the main window when the 3D view opens first
- Braking boards with their distance and grid slots in the 3D view
- Automatic updates: GitHub `releases/latest` at most once a day (Help → Check for updates …, can be switched off),
  dialog with the release notes, download with SHA-256 check, folder swap after closing, "What's new" once after the
  first start of a new version
- Workspaces Track, Environment, 3D, Review and All (Ctrl+1 … Ctrl+5) in one toolbar with the tools of the workspace;
  panels, tabs and splitter sizes remembered per workspace, View → Workspace → Reset this workspace. Tool Environment
  renamed to Place, project info in the status bar
- Kerb types: sausage kerbs (TRN~ code BUMP, Portimão sausage-kerb material, height/width/distance/piece length/gap,
  check WU-01), raised kerbs with profile, negative kerbs (rumble physics), double kerbs, white end pieces, artificial
  grass run-off (textures copied read-only from the game folder)
- Animations: rigid node animation from glTF (AnimModel + AnimClip, translation/scale/rotation), *Play animation* per
  model, animated materials water / scrolling text / flag (glTF extras `f1_effect` or `modelle.json` → `effekte`),
  check MO-08
- Environment: rows along the track, bands between two stations, infield filling, *Over the track* for gates and
  bridges, foundations on slopes, model library for all projects, Swofty add-ons in the clean-up window
- Visibility corridor chosen automatically when there would be too many PVS cells
- Track surface templates keep only their brightness by default (*Keep the template's colour tone* for the tint)
- Fixed: greenish/olive track edges (dust colour of the template, macro-map grass on the asphalt), grass patches over
  wide road triangles in the 3D view
- Install in launcher (and start): `swofty addons list` runs as a background step instead of blocking the window for up
  to 60 s; the Build window is busy during installation and game (no second build, Cancel during the installation,
  not during the game) and names each step (checking add-ons, installing, enabling, game running, reading the session)
- Distribution about 240 MB unpacked (Qt Quick, QML and Qt Quick 3D are included now)

## 0.5.1

- Track surface and tyre marks (Build window, Advanced): choose the asphalt and the dark tyre-mark strip of an F1 25
  circuit instead of the Portimão carrier's. At build time the textures and the matching material values are copied
  losslessly from the game folder (read-only) into your package; the pit lane stays Portimão. The list comes from a
  fixed catalogue (`ego-werkzeuge/strecke/daten/fahrbahn.json`, circuits with identical textures merged) with small
  previews; `python -m strecke.asphalt_vorlagen analysieren <game folder>` rebuilds it after a game update. Default is
  the carrier, which leaves the package unchanged. New checks FB-01 (unknown surface) and FB-02 (game folder missing).
  Command line: `neue_strecke_tool.py bauen --asphalt-vorlage NAME --skid-vorlage NAME`. Contributed by Ftoaster
  (PR #7). Tested in the game with the Abu Dhabi surface and the Losail tyre marks

## 0.5.0

- Own 3D models from Blender: Import model … in the environment catalogue adds a model (glTF .glb, also .gltf/.obj) to the project (subfolder modelle). It appears under Own models with a preview and notes and is placed, turned and grounded like any other model. The build creates the game resources of the model (geometry, levels of detail, materials, textures) and puts them in your package, no game files are copied for it. Objects named …_LOD1, …_LOD2 become distance versions. Supported: base colour, colour texture, normal map, metal/roughness, transparency (Alpha Blend), cut-outs (Alpha Clip) and double-sided faces. Optional box collision per model (Collision tick in the details, off by default). New checks MO-01 … MO-07 and UM-11 (collision box touches the road or pit lane). Guide for Blender users: docs/own_models_blender.md (German short version: own_models_blender.de.md); also in the ZIP (docs folder) and named in the F1 help
- The build profile used by the command line tools (recommended) now also adapts the AI driving data, so the driving aid's braking zones match the corners of your track, as the editor option already did
- Building for the EGO GameDatabases Editor / Track Installer (including "Transfer to game") is deprecated and will be
  removed in a future version: the build dialog shows a warning banner with a button to switch to Swofty Launcher, and
  every such build logs a warning. Swofty Launcher is now the default build target for projects without a saved choice
  (saved choices are kept)

## 0.4.0

- Korean as third interface language (contributed by [Ftoaster](https://github.com/Ftoaster), PR #6): View → Language
- Own flag in the game menu: the build dialog has a Flag row; pick any image and the build makes the three flag pictures of
  the track from it (instead of the Portuguese flag of the carrier track)
- Leftovers of the carrier track follow your track: garage props, rain blockers, light probes and pit-wall scenes move to
  the new pit boxes, the podium moves with them, intro cameras fly along your centre line, Portimão's sound occluders are
  switched off and the training programme is made from your corners (on by default)
- Environment objects show which way they face: buildings, tents, screens, grandstands … are drawn as their real
  footprint, turned exactly as in the game, with an arrow to their front. The front comes from the game's own tracks
  (125 models, e.g. grandstands and big screens face the track there) or is assumed from the long side; if the arrow is
  wrong for a model, Front +90° fixes it for all objects of that model. Rotate with the round handle at the arrow
  (Shift: 15° steps), Ctrl+wheel (Shift: 1°) or R/Shift+R; T or Face the track turns the selection towards the track
- Objects no longer float: the build puts the footprint on the lowest visible ground point below it (slopes of hills and
  verges), lowers models whose geometry starts above their origin (big screens floated up to 2 m) and reads the height
  from the visible ground instead of the driving physics (up to 1.4 m off next to the track). Per object, Ground can be
  set back to the model origin. New checks UM-09 (object on a slope) and UM-10 (object left out, no ground)
- New check KI-08 (error): a track on which the AI never has to brake (for example an oval without tight corners)
  makes the game hang about 15 s after the race start (issue #5). The check names the speed range and asks for a tight
  corner or a chicane
- Shorter pit lanes: if the straight is short, the entry and exit transitions and the grass strip shrink automatically,
  so a pit lane can be about 310 m long instead of 530 m (hint BO-06 tells you). Pit boxes are 13.2 m apart instead of 14 m
- The light theme is removed; the editor always uses the dark theme (old projects with the light theme open dark)
- Height as colour (View → Map layers): the track coloured by height (blue low, yellow high) or by gradient, on the map
  and in the height profile. With the height profile or banking tab open, the mouse marks the same place on the map and
  in the profile

## 0.3.7

- Live map under the track, in true metres (contributed by [Ftoaster](https://github.com/Ftoaster), PR #3): Project → Live map. Satellite (Esri) or street (OpenStreetMap).
  The map does not stretch when you zoom. Alt+drag moves it, Shift+Alt+wheel rotates it. Tiles are cached in
  %LOCALAPPDATA%\Mapeditor\tiles and are not stored in the project
- F1 25 is found in every Steam library (read from Steam's own library list), not only in the usual folder names. If
  the game is still not found, the editor asks for the folder once and remembers it (Tools → Set F1 25 game folder …).
  The environment catalogue and the game-track templates then work without setting EGO_SPIELORDNER
- Straight lines and corners: Edit → Make corner turns control points into corners with a fixed radius (15 m by default,
  editable in the point properties). The track runs dead straight between corners, also when the lap is closed between two
  corners, instead of bulging or swinging out. Edit → Align to line puts the inner points of a selection exactly on a line
- New check SA-01: warns when the starting grid reaches into a corner or onto banking, and says how many slots fit on the
  straight
- The pit lane is limited to the straight automatically (no longer into banked corners, at most 45 % of the lap, always
  room for all pit boxes); hint BO-06 says when it was shortened
- Fix: corner zones of the racing line (drl) that overlap across the finish line are merged instead of reported as ZO-04

## 0.3.6

- Carrier package setup: if the Portimão mod is missing, Check and build asks whether you saved it elsewhere or still need
  to download it (also under Tools → Set up carrier package …, and as a note when the Build window opens). The download
  button opens the Overtake page in your browser (the download needs a free Overtake account; the editor never asks for
  your login), then watches your Downloads folder read-only and offers the finished file. You can also drop the ZIP on the
  window or choose it. The editor checks the mod (right track, supported version 1.0.0 or 1.0.2) and copies it once to
  %LOCALAPPDATA%\Mapeditor\traeger for all projects; the original stays untouched

## 0.3.5

- Install in launcher: the shared carrier addon is found from the track addon itself and installed along with it when
  Swofty does not have it yet (if Swofty already has it, it is only switched on)
- The chosen swofty.exe is remembered for all projects, not only the one it was picked in
- Build window redesigned: a status card with state, phase chain with times and result (size, SHA-256 copy), the next step
  as the main button (Transfer to game / Install in launcher and start), messages sorted by severity with counts and a
  filter, one-line summary of the build settings
- Build window is more compact: folders and carrier are collapsed (they open by themselves when a build finds a problem),
  Build for / Grid / Track code and the options sit side by side, and the window never grows beyond the screen (it scrolls
  instead). The installation hint appears only for the Track Installer and only while the code is not in the game yet
- Input fields in the Build window are checked while typing (red border with reason); the window can be hidden during a
  build while it continues in the background, with progress in the main window's status bar

## 0.3.4

- Smoother mouse wheel zoom on the map: zooms around the point under the cursor, one wheel notch is always the same step
  (touchpads and fine-step wheels zoomed far too fast), no jump at the zoom limits

## 0.3.3

- World maps: the ground blend map no longer puts dirt patches on asphalt, kerbs and the pit lane (tracks built with
  world maps showed brown-green blotches on the road). Rebuild a track to get the fix

## 0.3.2

- Replays work on your own tracks: the build moves the carrier's replay, TV and pit stop cameras and their trigger zones
  to the new track (before they stayed where the Portimão track runs). A new map layer shows them, and under
  Properties → Cameras (replays) you can switch a camera group off, shift it along the track or move its cameras
- New Cameras tool (K) in the top bar: drag cameras freely and trigger zones along the track, or let the editor
  calculate them for the current track; lines show which cameras each zone switches to (read from the game's event graph)

## 0.3.1

- English is now the default language: a first start opens in English, and texts without a German translation show in
  English. A language chosen before (View → Language) is kept. Messages of the track tools are English first too
- The German interface also translates the import notes in the status bar and the texts of background tasks
- Load a track from the game: New from template lists all F1 25 tracks (read-only). Besides centre line, heights and widths
  it can take over the pit lane, DRS and Straight Mode zones, the starting grid, kerbs, gravel and barrier distances from the
  driving physics, and the scenery (trees, buildings, tents) as environment objects. Packages made from an original track are
  for your own use only
- Templates that do not fit into the game world are rotated first and only scaled down if rotating is not enough; the game
  world offset is set when a track only fits shifted into the hole of the outer terrain
- The rotation handle on the map is labelled in the selected language (it always said "drehen")
- Tight hairpins of imported tracks no longer fold the track edge (Bahrain, Shanghai, Austin)

## 0.3.0

- Trace a track from an image: load a map picture or paste a screenshot (Ctrl+V), measure the scale on its scale bar, click a few support points in driving direction, and the editor finds the track between them. It only takes over a lap that is complete, does not cross itself and drives no part twice; red rings show where the lap is wrong, an orange "B" offers a second possible way
- Scale track: Edit → Scale track … makes the whole track larger or smaller by a factor or brings it to a target length in metres; sections, zones and the environment move along, heights and widths stay

## 0.2.2

- Combine tracks (issue #2): copy and paste track points with Ctrl+C / Ctrl+X / Ctrl+V, also between two editor windows. A pasted piece joins the open end of an open track with its fitting end, red rings show where it overlaps the track, and new commands open a lap at the selection, cut an overlap and reverse a piece
- Pit lane speed limit 60 or 80 km/h (the values of the game's tracks); race data writes it to the game with the time a pit stop costs
- Race data also sets the leaderboard minimum lap time from the track, so short tracks no longer inherit 66 s from the base track
- White lines no longer show holes: the track now lies under the painted lines as on the original tracks, so worn paint shows tarmac instead of a see-through gap
- Known issue: through Swofty Launcher the gate to your pit crew is missing when you drive into the pits yourself

## 0.2.1

- Pit lane on the left works: the build sets the track's mirror flags (`pitMirrored` and friends) like the original left-side tracks
- Shared carrier for Swofty Launcher: the Portimão textures sit once in a carrier addon, each track is 0.45 GB instead of 3 GB
- AI cars leave the pit lane on an exit lane and join the racing line before the next corner, instead of cutting across the track

## 0.2.0

- New build target Swofty Launcher: an addon with its own track code and its own track name in the game's menus, no installer slots
- New check KI-07: an AI route on which the passing space never changes crashes the game as soon as an AI car drives it
- Laps, fuel, tyres and AI lap times are worked out from the track, for both build targets
- Buttons to install an addon in Swofty Launcher, and to start the game from there, with a summary of crashes afterwards
- Grid option for 26 cars: grid slots, garages and pit boxes for the track (the cars themselves need a grid addon)
- The build dialog only shows the buttons you can use right now, Clean up moved to the Tools menu

## 0.1.3

- Works with the Portimão mod 1.0.2 (the current download) as well as 1.0.0 (see issue #1)
- On mod 1.0.2 the carrier's trees, old distance boards, zone signs and sponsor areas no longer float over the new track, and the road, kerbs and
  lines use the generated ground maps (the mod keeps copies of them under hashed names)
- Garages of the 2026, story and MyTeam variants move to the new pit boxes
- The AI timing tables keep the carrier's resolution on long tracks when they would otherwise exceed the size the game loads (300 MB estimate);
  with mod 1.0.0 nothing changes
- The build checks the carrier right after unpacking and names the mod version when it does not fit
- The build warns about carrier layers it has no rule for, so a future mod version does not go unnoticed

## 0.1.2

- Fill gaps now also works for two selected neighbouring points when the lap has no large gap
- Fill gaps stays off until the lap is closed and says why, instead of failing after the click
- Error messages, warnings and build phases now appear in the selected language
- Builds work when the output folder is on a different drive than the program
- Large rings with no tight corner can be built: corners are found from the strongest curvature and long corners take all braking lines
- The check reports a track outside the outer terrain hole and names the game world offset that fixes it

## 0.1.1

- Close/Open lap is back in the toolbar, next to the drawing tools, and lights up while the lap is open
- With fewer than four points the button is greyed out and says why
- A closed lap with fewer than four points can be opened again

## 0.1.0

First public version.

### Editor

- Track editing with control points or segments, height and banking profiles, cross-section per range
- Edge angle beside the road: level, following the track, or a fixed angle, shown live in the cross-section view
- Connected selections become the cross-section range automatically
- Racing line, braking points, corners, sectors, DRS and Straight Mode zones
- Pit lane, grid, environment objects, hills and mountains
- Rule check with messages linked to the map
- Build dialog, quick swap with backup, playtest notes
- German and English interface, built-in help

### Build

- Own ground, racing line and surroundings maps, landscape (grass, desert) and colour tone options
- Garage modules of the carrier track moved to the new pit boxes
- Grid markings as on the original tracks
- Game folder detected automatically on all drives

### Known limitations

See "Known limitations" in the README, above all: pit lane on the right only.
