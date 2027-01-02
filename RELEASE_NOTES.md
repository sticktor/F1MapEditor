Mapeditor is a Windows editor for designing your own tracks for F1 25.

## New in 1.5.0

Easier first steps, safer work and messages in plain words. Tracks are built the same way as in 1.4.1, so you don't have to build yours again.

### Your work is safer

- **Fixed:** the editor closed without a word when the 3D view moved between the *3D* workspace and its own window. Unsaved work was lost
- **Fixed:** after a crash, the backup of your work was only offered if you started the editor with that project. Now the editor asks at the next start and when you open the project. Tracks you have never saved are backed up every minute too
- **Fixed:** the mouse wheel changed lists and numbers in the right column while you were scrolling, for example the landscape from grass to desert. It no longer touches lists, and number fields only after you have clicked them

### First steps

- **Next steps:** once you close the lap, a line below the map leads you through run-off and kerbs, pit lane and DRS, scenery, the 3D view and the build. The first three open an assistant: you see its suggestion on the map and decide
- **Advanced settings:** new users see only the nine groups of settings most tracks need. One tick in the right column shows the other fourteen, and they also appear when your track needs them. If you already use the editor, you still see everything
- While you draw, the map shows the length so far and how long the lap will be once it is closed
- The first start uses the language of Windows if it is German or Korean, otherwise English
- The build window explains in one sentence what Swofty Launcher does and links to it if it is not installed

### Placing objects

- **Every click places the chosen model**, also in the middle of a wood. It replaces what stands under it. The map marks that in red before you click, and one *Ctrl+Z* brings it back. Tick *Allow overlapping models* to keep everything
- The search of the model catalogue understands common words in English, German and Korean, such as *grandstand*, *tree* or *church*
- New checks for grandstands and buildings that stick through the barrier into the run-off (UM-14) or into each other (UM-15)

### Drawing and editing

- **No more spikes on game tracks and imports:** when you drag a point, the line follows within 60 m. Turn the mouse wheel while dragging to change the distance
- *Sections: width / banking* count from the finish line like everything else. Your sections stay in place, only the numbers look different
- *Scale track* shows what is possible and suggests a length that fits Formula 1
- Impossible values, such as a pit lane 200 m wide, are refused, and the field tells you the allowed range
- The list of points has the same right-click menu as the map, and *Del* works there too
- The height profile no longer turns half a metre into a mountain, and *Smooth* works more gently
- **Fixed:** with a selection across the finish line, the height and banking tools also changed the rest of the lap

### Check, build and 3D view

- **About 100 check messages are rewritten in plain words.** The list names the value, such as "Starting grid only 12 m wide (FIA at least 15 m)", and 28 more messages say what to do
- *Check* says when it has finished. The green "No problems found" only appears once all rules have been checked
- The map shows how long the racing line still takes, and the progress bar of the build covers the whole build
- The build log is in your language. Until now it was German for everyone
- Seen from the car, DRS zones are thin lines at the edges of the road instead of a green track. *Whole track* shows the whole track in any window
- New projects suggest a base package that is already set up. A note tells you if the landscape does not match the land around it
- **Fixed:** *Check* and *Build* disappeared from the toolbar in narrow windows
- **Fixed:** the 3D view kept showing the track of the previous project
- **Fixed:** the filter *Not checked* stayed on in the next project and hid errors

### Smaller changes

- Some names are clearer: *Playtest* is now *Test notes*, *Assist* is *Assistants*, and the build option *Grid* is *Field size*
- Labels on the map stay inside the picture and keep clear of the handles of a selection
- Numbers and dates follow your language everywhere, and the editor opens with the size and position it had when you closed it

## New in 1.4.1

Fixes for the first steps with a new track and for tracks imported from Assetto Corsa.

### Drawing and building

- **Fixed:** *Place mountain* stopped the build on nine base packages from your own game, among them Silverstone, the default. The build now works with mountains on every base package, and the 3D view with *Game look* shows them. Next to water, a mountain slopes down to the shore. Where a base package has no land (the sea around Singapore) or only very coarse land (Bahrain, Mexico, Shanghai), a mountain can be missing or lower than set, and the build tells you which one
- **Fixed:** holes in the ground around the track area on 13 base packages, among them Baku, Mexico and Montréal
- **Fixed:** on a closed lap the *Points* tool put new points in the wrong place, and the road shot across the map. New points now go to the nearest place on the track, you can also drag points with this tool, and *Close lap* switches back to *Select*
- **Fixed:** a width set for a single point changed the whole lap. It now stays local. Tracks you have already saved stay as they are
- **Fixed:** clicking the road now moves the station cursor, as *Start / finish* promised. Before, the finish line could end up in an old place
- **Fixed:** *Raise the upper part* left a bridge too low when the control points were far apart
- The warning about a pit exit too close to a corner now says by how many metres to end the pit lane earlier. The old advice often had no effect

### Import from Assetto Corsa

- **Fixed:** *Size* distorted the layout, up to 9 m off and with half the radius in tight corners. **Import tracks again that you loaded with a size other than 100 %**
- **Fixed:** above 100 %, tufts of grass became trees, real woods could be missing, and a track could lose its own pit lane
- **Fixed:** the pit lane could cross a steep ramp at its entry or exit where the ground beside the road slopes
- The notes of an import open in a window of their own

## New in 1.4.0

**Build your tracks again to get the AI, road and ground fixes. Load imported game tracks again to use *keep the original track* and to get the better side areas.**

### New

- **Keep the original track:** load a track from your F1 25 and choose the same track as the base package. The build then leaves everything you don't change exactly as in the game (terrain, buildings, trees, crowds, lighting, race logic, AI) and rebuilds only the sections you change. The new road joins the original at both ends, and gravel, run-off and barriers beside it stay where there is room. You can also move the start/finish line, reverse the driving direction or change the pit lane: buildings, crowds and terrain stay. The map and the 3D view show the original around your track. Driven in the game on Suzuka, Monaco, Spielberg and Zandvoort; on the other tracks the builds are checked, but not driven yet
- **Import from Assetto Corsa:** *New from template … → Assetto Corsa track* reads a track folder, an archive (.zip, .7z, .rar) or a .kn5 file. It takes over the layout, heights, road edges, banking, pit lane, DRS zones, starting grid, kerbs, run-off, barriers, terrain and the scenery with its textures. *Size* enlarges narrow tracks. Tested in the game with two tracks ([#12](https://github.com/sticktor/F1MapEditor/issues/12))
- **Reverse the driving direction:** *Edit → Reverse driving direction*. The track stays where it is; pit lane, pole side, zones, corner settings and sectors turn with it. One undo step. Tested in the game
- **Move a marked stretch by drag and drop:** next to the round rotate handle there is now a square handle that moves the selected points. You can also drag the yellow line between them
- **New base packages:** Zandvoort, Spielberg and Silverstone in the reverse direction. Monaco can be changed too: load it from the game and it becomes its own base package
- **Fixed height** for environment objects: the object stays at this height, whatever the ground does

### AI and driving

- **Faster AI:** corners now start for the AI where the cars turn in, the racing line is stored as finely as on the game's own tracks, and quick corners get an even arc. On an imported Suzuka the AI is almost 3 s a lap faster and now as fast as on the game's own Suzuka (90.7 s, game: 90.8 s)
- **Banked corners:** cars lost contact with the road where it tilts into a banked corner, and AI cars could slide off. The road now tilts earlier and more gently where cars are fast. On a test oval the AI takes the corners at 240 instead of 175–205 km/h. New checks GE-06 and GE-07
- **Smoother road:** small ridges across the road wherever its tilt changes are gone. They shook the cars in banked corners and on imported tracks such as Zandvoort and Monaco
- **Tight hairpins:** the racing line is never tighter than the cars can steer, which cost the AI seconds in Monaco. On Spa the line stayed a rough draft for the whole lap because of La Source; it is now calculated fully
- **Braking:** the AI braked too late where a fast kink lies in the braking zone of a slow corner, in long corners with two tight parts and on base packages with few braking lines (new check KI-09)
- **Bridges:** the run-up to the first time trial lap could start right at a crossing, and the game shot the car off at 480 km/h. It now starts well clear of it

### Base packages from your own game

- **No more leftovers of the old track:** floating lamps, signs, windows and flags, parked cars, houses, trees and painted logos in the middle of your track are gone. Distant parts of the Las Vegas skyline that were removed by mistake are back
- **Ground:** no more missing squares of ground, no old land above lower parts of your track (Spielberg, Interlagos, Hungaroring, Monza, Shanghai, Singapore, Austin, Zandvoort), no large brown patches in the grass
- **Colours:** the road no longer takes on the colours of the aerial picture (Zandvoort, Shanghai, Baku, Singapore, Las Vegas), gravel is no longer stretched, and Las Vegas has grass instead of asphalt beside the track
- **Road surfaces, artificial grass and red asphalt** now work on every base package. Before, the build stopped on Bahrain, Imola, Madrid, Melbourne and Suzuka. These five keep their own tyre marks
- **Kerb colours** no longer stop the build and now work on 14 base packages. On the others the build log says why the kerbs stay as they are
- **Fixed:** builds with own trees stopped on Losail and Austin, and one set of pit garages stayed at its old place on eight base packages

### More fixes

- **Fixed:** the game could crash while loading when the AI's pit exit joined the track exactly where a corner ends
- **Fixed:** imported game tracks lost gravel traps and paved run-off, and some barriers were at the wrong distance
- **Fixed:** the first metre or two of the white pit exit line had grass under one half
- **Fixed:** small ovals could not be built ("too few corner gates for 15 braking lines")
- **Fixed:** corner numbers in the editor did not match the game on tracks with more than 15 corners
- **Fixed:** *Save as* left own 3D models, the flag and the loading pictures behind in the old folder
- **Fixed:** *Scale track* left corner settings, sector limits, red asphalt, the shape of the pit lane and moved cameras at their old distances
- **Fixed:** a road section over the whole lap had no effect on width or banking
- **Faster builds:** placing the 3,000 objects of an imported track takes about ten seconds instead of minutes, and own models that share a texture store it only once

## New in 1.3.0

- **Assistants:** eight helpers suggest what a track needs, based on its layout and racing line (*Assist* in the toolbar, Ctrl+Shift+G). Choose the settings, look at the *Preview* on the map, untick what you don't want and press *Apply*. Each apply is one undo step, and everything it writes is normal project data you can change by hand. Tested in the game
  - **Run-off and barriers by speed:** gravel, asphalt, barrier distance and TecPro or tyre walls for each corner, as Modern GP, Classic gravel or Street circuit
  - **Kerbs by racing line:** negative, double and sausage kerbs, with lenient, medium or strict track limits
  - **Place the pit lane:** finds and rates straights where pit lane, garages and starting grid fit, and moves the finish line there if you like
  - **DRS and overtaking spots:** rates every braking zone and puts DRS zones before the best ones
  - **Dress the track:** grandstands, buildings, tents and trees in one go, as Street circuit, Parkland, Desert or Coast, with an estimate of the package size
  - **Grandstands at the best spots:** with a view of the start, braking zones and apexes
  - **Fit terrain to track:** blends an imported or painted height map into the height of the track. In the game it mainly shapes the ground from about 30 m beside the track
  - **Tree belt along the track:** with free sightlines
- **Your own work stays:** running an assistant again only replaces entries it wrote itself and you did not change. Your own run-off and kerb values are only replaced when you tick them, and they return when you remove the assistant's entries
- **Banking of the original tracks:** tracks loaded from your F1 25 now take over the banking of the road. Before, AI cars got stuck in Austria's turn 3. To get the banking into an existing project, load the track again. Tested in the game
- **Better AI on tracks with many corners:** the AI could miss a hard braking zone when a track has more than 15 corners. On Singapore the whole field ran into the wall in turn 1. Now every hard braking zone has its own braking line. Tested in the game on Singapore and Jeddah; the tracks of Madrid, Monaco and Spa benefit too
- **Fixed:** gravel beds looked like grass on Silverstone and the other base packages from your own game
- **Fixed:** the *Desert* landscape turned the ground pale green on these base packages. The sand now has the colours of Bahrain
- **Fixed:** the racing line could calculate forever when Windows ran low on memory. It now needs far less memory (1.5 GB instead of 19 GB on a PC with 24 threads)
- **Fixed:** a pit lane beside a very tight corner could make the game crash while loading
- **Fixed:** moving the finish line no longer shifts your DRS and Straight Mode zones, corner settings and sector limits to another part of the track
- Build existing tracks again to get the gravel, desert and AI fixes

## New in 1.2.0

Thanks to **fb41974-lang** for most of this release ([PR #11](https://github.com/sticktor/F1MapEditor/pull/11))!

- **Grandstand crowds:** grandstands of the game tracks you place from the environment catalogue get the seats of their original track and keep them when you move or rotate them (*Look and identity → Grandstand crowd*)
- **Crowd clothing colours** of six game tracks for all crowds (Swofty builds)
- **Wall advertising:** the sponsors of Silverstone, Baku or Monaco repeated on concrete walls, guardrails and catch fences (needs Silverstone in your game folder)
- **Own loading images** for the six loading and preview pictures of the game
- **Catch fence on concrete wall** with an adjustable wall height, and **TecPro or a tyre wall in front of the barrier** at a set distance from the track edge (*Cross-section*). TecPro and tyre walls are now red and white
- **Red asphalt** over the full road width between two points, also across the finish line (*Cross-section → Set red asphalt*). It shares the base package's material slot with artificial grass run-off; the new check FB-03 tells you when both are used
- Tracks without these options build exactly as in 1.1.1. Tested in the game on Silverstone

## New in 1.1.1

- **Fixed:** when Mapeditor started maximised, the Properties column took about half of the window and the map only a third, so placing points was hard. The map now gets its full share again, and layouts saved that way are reset once
- **Racing line:** the note shows how long the calculation has been running; after 10 minutes it stops with a message and an entry in the error log (`%LOCALAPPDATA%\Mapeditor\protokoll\fehler.log`) instead of calculating forever. *Check* starts it again
- **Fixed:** a cross-section entry from 0 to the end of the lap only applied at the start line; it now covers the whole lap
- **Fixed:** a barrier close to the road on the pit side (e.g. a guardrail 1.5 m beside the road, as on a street circuit) could make the game crash while loading; the build now covers the pit exit correctly. Tested in the game
- **Fixed:** after updating, Mapeditor could stop at start with "'ProfileView' object is not callable" when a saved workspace layout had to be recalculated. It now starts normally with any saved layout

## New in 1.1.0

- **Terrain of the original track:** *New from template → game track* with *Import terrain* takes over the hills and valleys of the original (e.g. the valley of Spa or the slopes of Suzuka). The ground of the track area follows a height map; near the track and at the edge of the track area the generated ground stays. Tested in the game with Suzuka and Spa
- **Terrain brush:** in the Environment tab, raise, lower, smooth, flatten or erase the ground with the mouse. Each stroke is one undo step; the map shows the heights with colours and contour lines, the 3D view and the build use them for the ground and the driving physics. Tested in the game
- **Objects of the game tracks:** the environment catalogue now also offers the own objects of all 25 game tracks, about 2,000 of them: the high-rises of Baku, the cathedral of Singapore, the signs of Las Vegas … A source list next to the category filters by track, and buildings come with their windows and signs. They are copied from your own F1 25 when you build; the new check UM-12 notes when many of them make the add-on bigger. Tested in the game
- **Fixed:** a game track loaded from *New from template* could crash the game while loading when its pit lane ran around a tight corner on the pit side (e.g. Spa: pit exit behind La Source). The pit lane now ends before such a corner, and the build says so. 13 of the 25 game tracks get a shorter pit entry or exit. Tested in the game with Spa

## New in 1.0.1

- **Fixed:** extracting a base package from your own game (first build on Spa, Suzuka and the other calendar tracks, or *Tools → Set up base package …*) failed with "Write-protected folder: …\Mapeditor" when Mapeditor was started by double-clicking `Mapeditor.exe`. It now uses a working folder in your local app data
- **Fixed:** open hairpins: with *No barrier* on the inside of a hairpin, the run-off areas of both legs now meet. Before, a 2 m strip and a tongue in front of the apex stayed empty between them. Tested in the game

## New in 1.0.0

- **Bridges and crossings:** a track may now cross itself, like Suzuka's figure eight. The higher part becomes a bridge with deck, barriers, abutments and embankments, and the ground follows both levels. Deck thickness, clearance and the other bridge values can be set for all bridges or for each one. Lap timing is right on tracks that cross themselves (the build keeps sector boundaries away from the crossing, new check BR-05). Suzuka can now be loaded as a game track. Tested in the game with the AI driving under and over the bridge
- **Bridge cameras for replays:** *Calculate cameras automatically* places high cameras at every bridge that show both levels
- **Barrier types:** each section of the cross-section can show its barrier as concrete wall, guardrail, TecPro, tyre wall or catch fence (game models from your own F1 25 along the barrier line). Loading a game track takes over the barrier types of the original
- **Every calendar track as base package from your own game:** build into Silverstone, Spa, Suzuka and every other calendar track except Monaco, extracted once from your F1 25, no download needed (*Tools → Set up base package …*). The Portimão mod is still supported. Spa, Interlagos, Madrid and Shanghai no longer show see-through gravel beds
- **3D view:** *Game look* works on every base package from your own game (Catalunya, Spa, Suzuka …); before it stayed empty on all of them except Silverstone
- **Tight layouts like Monaco no longer crash the game while loading:** the build adds TrackSpace gates in tight corners (new check ZO-06). Monaco itself is offered as "layout only" and built into Silverstone
- **The AI uses the kerbs** like on the game's own tracks (*Racing line → AI uses kerbs*) and is no longer slower than the player in new projects
- **New project dialog:** saving asks for a name and a location (Documents\Mapeditor by default) and creates the folder; *New from template* starts with the game tracks of your F1 25
- **Easier to use:** an overview of all properties with the everyday fields first and fine tuning folded away, a check list that explains each message and offers a button for the fix, check markers on the map, a right-click menu on the map, a *Settings* dialog (Ctrl+,), a searchable help that opens at the part you are working on (F1), and many smaller fixes (see the changelog)

## New in 0.7.1

- **Corners one by one:** the new page *Corners (each)* lists every corner as numbered in the game (T1 …) with its radius, speeds and boards, and lets you set kerbs, gravel bed, distance boards and the AI corner speed for each corner. Click a corner number on the map to jump to it. Not yet tested in the game
- **Bollards that cars can knock over:** set a number of bollards per corner on *Corners (each)*, inside or outside. They are the game's own orange corner bollards (as in Miami or Bahrain), copied read-only from a game track in your game folder when you build. Not yet tested in the game
- **Every property explains itself:** all fields in the Properties table now have a tooltip, and fields with the same name explain what they mean in the chosen category (e.g. the width of the road, the kerbs or the pit lane) (Issue #8)
- **Fixed:** the starting grid is centred on the asphalt, so an asymmetric road at the start no longer stops the preview with *Grid slot lies outside the road*. The build no longer reports grid slots on a wide start straight as off the road (check PH-01 now uses the real road edges instead of a fixed 7.5 m)
- **Fixed:** with a shared carrier, a track with textures copied from your game folder (environment models, bollards, landscape, track surface templates) no longer creates its own 2.6 GB carrier add-on. Those textures now stay in the track add-on

## New in 0.7.0

- **Pit lane with a free distance profile:** shape how far the pit lane lies from the track along its length in a new diagram under Pit lane: drag the points, double-click to add one, right-click to remove it (or type them under *Distance to track along the pit lane*). The pit lane can now split off early, even before the last corner, and run far from the track like at the Red Bull Ring (Issue #8). The new check BO-09 warns where the pit lane would fold on the inside of a corner. Not yet tested in the game
- **Pit speed limit where you want it:** Pit lane → *Speed limit starts after pit entry start* sets where the limit begins, independent of the shape of the pit lane; the end was already adjustable (*Pit speed release line before exit*). Both are draggable on the map, thin lines next to the pit lane show how far: the limit always covers all pit boxes and garages. Check BO-10 says when a line had to be moved. Not yet tested in the game
- **Pit entry and exit lines (PR #9 by [fb41974-lang](https://github.com/fb41974-lang), thank you!):** the white pit entry and exit lines have their own lengths (Pit lane → *Pit entry boundary length*, *Pit speed release line before exit*, *Pit exit boundary length*) with handles on the map, and the pit lane areas follow the painted exit line, so the game no longer warns about crossing it when you leave the pits correctly. The AI keeps pit control until it has merged. Existing tracks: the pit entry starts up to 100 m earlier and the exit line ends up to 90 m later than before, but never closer than 120 m before the next corner (new check BO-08)
- **Smoother pit entry and exit:** the pit line keeps the whole car on the asphalt where the pit lane begins and ends (before, it ran half a car onto the grass), and AI cars heading for the pits move to the pit side of the track gradually up to 200 m before the pit lane instead of crossing the track at the last moment (Issue #8)
- **Faster, safer AI in corners:** every braking line now gets a corner speed factor from the corner radius at that point. Before, the factors were inherited from unrelated Portimão corners, so the AI was too fast in some fast corners (grass, spins) and about a second slower than a player in tight ones (Issue #8)
- **AI uses kerbs** (Racing line → *AI uses kerbs*, e.g. 0.5): the AI's limits reach the white line and kerbs as on the game's tracks; the lap time in the Analysis tab now explains what it is (Issue #8)
- **Starting lights on their gantry:** the carrier's start lights, the start gantry they hang from and the repeaters now stand over your start line instead of being removed (Issue #8)
- **Safety car zone** ends just after your pit exit as on the game's tracks, not at a fixed 474 m (new check ZO-05). Tested in the game: the safety car leaves and enters the pits cleanly and the phase ends only when all cars are behind it
- **Height without overshoot:** points at the same height now give a level stretch and ramps end without a bump. Before, the height followed the curve through the points and could swing up to half a metre above or below them (Issue #8). New projects use it automatically; for existing projects tick *Height without overshoot* under *Centreline: smoothing, transitions*. The new check GE-05 points it out
- **Kerb colours:** choose the colour of the kerb stripes (Kerb → Stripe colour: blue, green, yellow, orange, black or #rrggbb); white stays white (Issue #8)
- **Gravel looks like gravel:** gravel beds no longer show grass and a green tint (Issue #8)
- **No barrier** per range and side (Cross-section tab): an open run-off, e.g. on the inside of a corner where a far-away barrier is impossible; the build now says when it had to bring a barrier closer than you set (Issue #8)
- **Cross-section: only apply changed values** (on by default): Apply writes only the fields you changed, so widths, banking or kerbs set elsewhere in the range stay (Issue #8)
- **Real previews in the catalogue:** models are shown as a small textured, shaded 3D view instead of a one-colour silhouette (Issue #8)
- **Tooltips everywhere:** every button, field and list in the main window and the Build window now explains itself on hover (Issue #8)
- **Fixed:** replay cameras did not disappear from the map when their layer was unticked while a camera group or the Cameras tool was selected
- **Fixed:** the Environment selection on the right was squeezed on smaller screens until its fields overlapped; the right column now scrolls instead. *Segment start* explains why it is empty on control-point tracks (Issue #8)
- **Fixed (since 0.6.0, missing in its notes):** pit garages of box 12 on the grass when the pit lane has fewer than 11 boxes (check BO-07 now raises the count to 11)

## New in 0.6.0

- **3D view:** see your track in 3D without building it. Workspace *3D* (Ctrl+3) shows map and 3D view side by side, *View → 3D view in its own window* (Ctrl+Shift+3) opens it separately. Drive the lap at racing-line speed (Play, onboard, chase and TV cameras), look around with the editor camera (drag to orbit around the point under the mouse, wheel zooms to the mouse, right mouse + W A S D to fly, Home shows the whole track, F focuses), switch layers (racing line by speed, DRS, braking boards, grid, sectors), set the time of day and move, rotate or delete objects directly in 3D (Tab). The 2D map shows where the 3D camera looks
- **Game look:** one button switches the 3D view to the real surfaces of the game (asphalt or the chosen track surface, kerbs with their white end pieces, sausage kerbs, grass and gravel in the chosen landscape, concrete, artificial grass), the outer terrain of the carrier with your mountains and the colours of the build, the carrier's garages, pit perches and braking boards where the build places them, and the game's models of your environment, including trees, bushes and palms with cut-out leaves. Read-only from the carrier package and your game folder, cached locally (about 15 s the first time)
- **Fast 3D view:** a loading indicator instead of an empty view; an already calculated track appears right away, the game look comes from the cache, and hundreds of trees stay smooth
- **Automatic updates:** the editor checks GitHub for new releases (at most once a day, can be switched off), shows the release notes and on request downloads, verifies and installs the new version; after an update the release notes appear once (Help → What's new …, Help → Check for updates …). 0.5.1 does not have it yet, so this update has to be downloaded by hand once
- **Workspaces:** tabs at the left of the toolbar switch between *Track*, *Environment*, *3D*, *Review* and *All* (Ctrl+1 … Ctrl+5), each with its own panels, tabs and splitter sizes; next to them only the tools of the workspace. The *Environment* tool is now called *Place*, project name and save state moved to the status bar. View → Workspace → Reset this workspace restores the default
- **New kerb types** (Cross-section tab, per range and side), tested in the game:
  - **Sausage kerbs:** raised, rounded kerbs behind the kerb with the game's bump physics; height, width, distance, piece length and gap adjustable. New check WU-01 warns when one is within reach of the racing line
  - **Raised kerbs** with sloped edges, **negative kerbs** (a lowered strip with rumble physics) and **double kerbs**, chosen with *Kerb type*
  - Every kerb now starts and ends with the game's white, rounded **end pieces**
  - **Artificial grass** as run-off, with textures copied from your game folder (read-only)
- **Animations from Blender:** object animations in a glTF export (rotating, moving, scaling parts such as wind turbine rotors) play in the game; tick *Play animation* per model. Animated materials for water, scrolling LED text and waving flags (glTF extras or `modelle.json`). New check MO-08. Guide: section 6 of `own_models_blender.md`
- **Environment tools:** place rows of objects along the track (grandstands, fences, flags every x m, facing the track), plant a band between two stations or fill the infield (distance to the track and between objects, mix of species), mark gates and bridges as *Over the track*, put buildings on a *Foundation* on slopes, keep imported models in a **model library** for all projects, and manage installed Swofty add-ons in the clean-up window
- **Visibility corridor** for the build is chosen automatically when there would be too many cells (Build window)
- **Track surface colour:** templates keep only their brightness by default, so asphalt no longer looks green-grey; tick *Keep the template's colour tone* for the original tint
- The download grows from about 150 to about 240 MB unpacked (Qt Quick 3D for the 3D view)
- **Fixed:** greenish/olive track edges (dust colour of the surface template, grass of the macro map bleeding onto the asphalt)
- **Install in launcher (and start)** no longer freezes the Build window while it asks Swofty Launcher for its add-ons; the window shows each step in plain words (installing, game running, reading the session), blocks a second build meanwhile and can cancel the installation

## New in 0.5.1

- **Choose the track surface and the tyre marks:** in the Build window (Advanced) pick the asphalt and the dark tyre-mark strip of an F1 25 circuit, e.g. Abu Dhabi, Silverstone or Losail, with a small preview. The build copies them from your game folder (read-only) into the package; the pit lane stays Portimão. Default is the carrier as before. Tested in the game with the Abu Dhabi surface and the Losail tyre marks; Bahrain, Imola, Madrid, Melbourne and Suzuka supply only the base textures and are untested. Contributed by [Ftoaster](https://github.com/Ftoaster) in PR #7, thank you!

## New in 0.5.0

- **Your own 3D models from Blender:** export a model as glTF (`.glb`), press *Import model …* in the Environment tab, and place it like any other object. The build creates everything the model needs (geometry, levels of detail, materials, textures) and puts it in your package, no game files are used for it. Tested in the game: several materials, textures, three levels of detail and tens of thousands of triangles. Materials with colour, colour texture, normal map, metal/roughness, transparency (glass) and cut-outs (fences, leaves) work, also double-sided faces. Tick *Collision* for an invisible box around a model that cars bounce off. New checks MO-01 to MO-07 and UM-11 (collision box on the road). Step-by-step guide: `Mapeditor/docs/own_models_blender.md` in the source and in the `docs` folder of the ZIP (German short version: `own_models_blender.de.md`); the F1 help names it
- **Building for the EGO GameDatabases Editor / Track Installer is deprecated** and will be removed in a future version. The Build window shows a warning with a button to switch to Swofty Launcher, which is now the default target for projects without a saved choice
- The recommended build profile of the command line tools now also adapts the AI driving data, so the driving aid's braking zones match your corners

## New in 0.4.0

- **See which way objects face:** buildings, tents, big screens and grandstands are drawn as their real footprint with an arrow to their front. Rotate them with the round handle, Ctrl+wheel or R; T (Face the track) turns them towards the track. If the arrow is wrong for a model, Front +90° fixes it for all objects of that model
- **No more floating objects:** the build puts objects on the visible ground, also on slopes, and lowers models that start above their origin (big screens floated up to 2 m). New checks UM-09 and UM-10
- **Own flag in the game menu:** pick any image in the Build window (Flag row)
- **Leftovers of the carrier track follow your track:** garage props, intro cameras, podium and cut-scenes move to your track and pit boxes
- **Korean** as third interface language (View → Language). Contributed by [Ftoaster](https://github.com/Ftoaster) in PR #6, thank you!
- **New check KI-08:** warns about tracks on which the AI never has to brake (e.g. ovals without tight corners); the game hangs about 15 s after the race start on those (issue #5)
- **Shorter pit lanes** on short straights (about 310 m instead of 530 m)
- **Height as colour** (View → Map layers) colours the track by height or gradient; the light theme is gone, the editor is always dark

## New in 0.3.7

- **Straight lines and corners:** Edit → Make corner gives control points a fixed radius (15 m by default); the track runs dead straight between corners and closes the lap without an unwanted bend. Edit → Align to line lines up a row of points exactly
- **Live map under the track** in true metres, satellite or street: Project → Live map. Contributed by [Ftoaster](https://github.com/Ftoaster) in PR #3, thank you!
- **F1 25 found in every Steam library**; otherwise the editor asks for the game folder once and remembers it (Tools → Set F1 25 game folder …)
- **Better checks for ovals and short straights:** warning when the starting grid reaches into a corner (SA-01), pit lane limited to the straight automatically (BO-06), no more false ZO-04 warning at the finish line

## New in 0.3.6

- **Carrier package setup:** if the Portimão mod is missing, the editor asks and guides you: it opens the Overtake download page (a free account is needed; the editor never asks for your login), watches your Downloads folder read-only, checks the finished ZIP and keeps one copy for all projects. Also under Tools → Set up carrier package …

## New in 0.3.5

- **Easier Swofty install:** "Install in launcher" installs the shared carrier (shown as "type: files" in Swofty) together with your track if it is missing. The carrier holds only textures; your track is the other ZIP and needs it
- **swofty.exe remembered** for all projects
- **Clearer Build window:** status card with phase chain and times, the next step as the main button, messages sorted by severity, fields checked while typing, and a compact layout that scrolls instead of growing beyond the screen
- **Build in the background:** hide the Build window while it builds; progress shows in the main window

## New in 0.3.4

- **Smoother zoom:** the mouse wheel zooms around the point under the cursor, at the same pace on every wheel and touchpad

## New in 0.3.3

- **Clean asphalt:** tracks built with world maps no longer show brown-green dirt patches on the road, kerbs and pit lane. Rebuild your track to get the fix

## New in 0.3.2

- **Replays work on your own tracks:** the build moves the carrier's replay, TV and pit stop cameras and their trigger zones to the new track
- **Cameras tool (K):** see which cameras each trigger zone switches to, drag cameras freely and zones along the track, or let the editor calculate them for the current track

## New in 0.3.1

- **Load a track from the game:** New from template lists all F1 25 tracks (read-only). Besides centre line, heights and widths it can take over the pit lane, DRS and Straight Mode zones, the starting grid, kerbs, gravel and barrier distances, and the scenery as environment objects. Packages made from an original track are for your own use only
- **Better fit into the game world:** templates are rotated first and only scaled down if needed; the game world offset is set automatically
- **English first:** the editor now starts in English; German is still available under View → Language

## New in 0.3.0

- **Trace a track from an image:** load a map picture or paste a screenshot, measure the scale on its scale bar, click a few support points in driving direction, and the editor finds the track between them. It only takes over a lap that is complete, does not cross itself and drives no part twice
- **Scale track:** make the whole track larger or smaller by a factor, or bring it to a target length in metres (Edit menu, or the button under Properties → Road)
- **Combine tracks** (since 0.2.2): copy and paste track points between editor windows

**Unofficial fan project, not affiliated with EA, Codemasters, Formula One Group or the FIA. Contains no game files.**

## Download

`Mapeditor-1.5.0-win64.zip`: unpack the whole folder and start `Mapeditor.exe`. The program is not signed, so Windows may
show a warning.

## What you need

- Windows 10 or 11, 64-bit
- [F1 25 on Steam](https://store.steampowered.com/app/3059520/F1_25/), to build packages
- Optional: [Algarve International Circuit (Portimao) for F1 25](https://www.overtake.gg/downloads/algarve-international-circuit-portimao-for-f1-25.87333/) (`portimao.zip`), **version 1.0.0 or 1.0.2**, **not included**, if you want it as base package. Without it the editor builds the base package from a track of your own F1 25
- An installer, one of these:
  - **[Swofty Launcher](https://f1.swofty.net/) (recommended):** own track name in the menus, install and start from the editor. Modded play runs offline and without EA AntiCheat
  - [EGO GameDatabases Editor](https://apps.sztefek.eu/app/ego-gamedatabases-editor) 1.6.0 or newer, to install a track and activate it once

Drawing and checking tracks works without the game.

## Highlights

- Draw tracks from control points or segments, edit height, banking and cross-section
- Racing line, braking points, corners, sectors, DRS and Straight Mode zones
- Environment objects, hills and mountains
- Own ground and surroundings textures generated from your track
- Rule check before building, quick swap with backup for testing

## Known limitations

- Monaco is a base package only for Monaco itself (*New from template → Game track from F1 25 → Monaco*): the original is kept and only the sections you change are rebuilt. Its town climbs the slope right up to the barriers, so there is no free area for another track. The layout alone can also be built into Silverstone.
- Bridges (a layout that crosses itself, such as Suzuka's figure eight) are tested in Time Trial with the AI driving; driving them yourself and races with a full field are not tested yet.
- Pit lane on the left of the track is tested through Swofty Launcher, not yet through the EGO installer.
- Lighting comes from the carrier track.
- Version 1.0.0 of the Portimão mod can crash on AMD graphics cards, which its version 1.0.2 fixes. Tracks built on 1.0.2 are tested in Time Trial and in Grand Prix with AI pit stops. Whether they run on AMD cards is not tested.
- Swofty Launcher: if you remove a track addon, start a new Grand Prix instead of Continue. A saved session on a track that is gone crashes the game.
- The 26-car option only adds the places to the track. The cars themselves need a grid addon, and tracks of the original game hold 24.
- Laps, fuel, tyres and AI times from the track are tested through Swofty Launcher, not yet through the EGO installer. The tyre choice is an estimate.
- Swofty Launcher: when you drive into the pits yourself (pit assist off), the game shows no gate to your pit crew. Under the EGO installer it did. The cause is not found yet.

Use offline and at your own risk. Back up your save data and game database first.

## Licence

GPL-3.0-only for this project's code, see `LICENSE`. The source code of this release is in this repository at tag `v1.5.0`.
