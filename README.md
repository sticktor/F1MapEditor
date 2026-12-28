# Mapeditor

Windows desktop editor for designing your own race tracks for **F1 25** and building them into installable track packages.

> Unofficial fan project. Not affiliated with, endorsed by or connected to Electronic Arts, Codemasters, Formula One
> Group or the FIA. "F1" and related names are trademarks of their owners. This project contains no game files.

German version: [README.de.md](README.de.md)

If you wanna help fund further development or just say thank you: https://www.paypal.com/paypalme/timroethel

![Main window](Mapeditor/docs/screenshots/hauptansicht_en.png)

## What it does

- Draw a track from control points or straights and bends, and edit height, banking and width
- Trace a track from a map image: a few clicks in driving direction, the editor finds the road in between and checks the lap
- Lay a live satellite or street map under the track in true metres, so the picture does not stretch as you zoom
- Combine and resize tracks: copy and paste points between windows, scale by a factor or to a length, reverse the driving direction
- Load any track of F1 25 as a starting point, or import a circuit made for Assetto Corsa with its real road edges, terrain and scenery
- Compute the racing line, braking points, corners, sectors, DRS and Straight Mode zones
- Edit the cross-section per range: kerbs, grass, run-off, barriers and the edge angle beside the road
- Place the pit lane, grid and environment objects from the game's own catalogue, add hills and mountains
- Let assistants suggest run-off, kerbs, pit lane, DRS zones, grandstands and scenery, with a preview before you apply them
- Import your own 3D models from Blender (glTF) as scenery: see [Own 3D models from Blender](Mapeditor/docs/own_models_blender.md)
- Generate ground, racing line and surroundings textures from the track itself
- Take the asphalt and tyre marks of an F1 25 circuit for the road: see [Track surface and tyre marks](Mapeditor/docs/fahrbahn/README.md)
- Check the track against rules learned from the original circuits
- Build a package for the track installer (deprecated, use Swofty Launcher instead), or swap an installed track directly for testing
- Or build an addon for [Swofty Launcher](https://f1.swofty.net/), with the track's own name in the game's menus

The interface is available in English, German and Korean.

## Requirements

| | Download | Notes |
|---|---|---|
| System | | Windows 10 or 11, 64-bit |
| Game | [F1 25 on Steam](https://store.steampowered.com/app/3059520/F1_25/) | Read only, needed for the catalogue and for building |
| Installer, one of these | **[Swofty Launcher](https://f1.swofty.net/) (recommended)** | Builds as an addon: the track's own name in the menus, no limit of installer slots, install and start from the editor, crash summary after each session. Modded play runs offline and without EA AntiCheat |
| | [EGO GameDatabases Editor](https://apps.sztefek.eu/app/ego-gamedatabases-editor) | Version 1.6.0 or newer, to install a track and activate it once |
| Base package (optional) | [Algarve International Circuit (Portimao) for F1 25](https://www.overtake.gg/downloads/algarve-international-circuit-portimao-for-f1-25.87333/) | `portimao.zip`, **version 1.0.0 or 1.0.2** (1.0.2 is the current download, 1.0.0 is under the mod page's [History tab](https://www.overtake.gg/downloads/algarve-international-circuit-portimao-for-f1-25.87333/history)). **Not included**. Optional: without it the editor builds the base package from a track of your own F1 25 (*Tools → Set up base package …*, every calendar track except Monaco). Choose the base package in the build dialog. Do not unpack the mod |

Drawing and checking a track works without the game. Only building needs the game.

The installer and the Portimão mod are community projects by other authors, please check their pages for terms and updates.
Version 1.0.0 of the mod can crash on AMD graphics cards, which its version 1.0.2 fixes. Tracks built with Mapeditor on 1.0.2 are tested in Time Trial and in Grand Prix with AI pit stops; whether they run on AMD cards is not tested.

## Getting started

1. Download `Mapeditor-<version>-win64.zip` from [Releases](../../releases) and unpack the whole folder.
2. Start `Mapeditor.exe`. Windows may warn about an unknown publisher because the program is not signed.
3. Choose **Project → New from template** or open `werkzeugkasten/strecke/beispiele/teststrecke.json`.
4. Press **F1** for the built-in help.

## Known limitations

- Monaco is a base package only for Monaco itself (*New from template → Game track from F1 25 → Monaco*): the original is kept and only the sections you change are rebuilt. Its town climbs the slope right up to the barriers, so there is no free area for another track. The layout alone can also be built into Silverstone.
- Bridges (a layout that crosses itself, such as Suzuka's figure eight) are tested in Time Trial with the AI driving; driving them yourself and races with a full field are not tested yet.
- Pit lane on the left of the track is tested through Swofty Launcher, not yet through the EGO installer.
- Lighting and garage light maps come from the base package track.
- Very long tracks work, but exceed the size of any original (gates, visibility cells), so the checks show warnings.
- Time Trial and Grand Prix are tested most. Other modes are less tested.
- Swofty Launcher: if you remove a track addon, start a new Grand Prix instead of Continue. A saved session on a track that is gone crashes the game.
- The 26-car option only adds the places to the track. The cars themselves need a grid addon, and tracks of the original game hold 24.
- Laps, fuel, tyres and AI times from the track are tested through Swofty Launcher, not yet through the EGO installer. The tyre choice is an estimate.
- Swofty Launcher: when you drive into the pits yourself (pit assist off), the game shows no gate to your pit crew. Under the EGO installer it did. The cause is not found yet.

## Build from source

Needs [Python 3.10 or newer](https://www.python.org/downloads/).

```powershell
cd Mapeditor
python einrichten.py
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe packaging\bauen.py
```

The tests skip cases that need files which are not part of this repository, such as the game.

## Safety

The editor never writes to the game folder on its own. Only the explicit quick swap does, and it keeps a backup. Install and
start in the launcher hand over to Swofty Launcher, which restores the game folder after each session. Use this offline, back
up your save data and game database first, and use it at your own risk.

## License

Copyright (C) 2026 The Mapeditor authors

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License,
version 3, as published by the Free Software Foundation. It is distributed in the hope that it will be useful, but **without
any warranty**, see [LICENSE](LICENSE). The licence covers this project's code only and grants no rights to the game or its data.

Third-party licences are in `Mapeditor/packaging/lizenzen/`.
