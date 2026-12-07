# Trails

Records where the robot drove during each clean and shows it on the Map view: the last clean, a 30 day heat map, and an 8 second replay.

## Recording (`dustboard/features/trails.py`)

- Listens to the robot's `position`, `phase` and `mission_end` events. It never talks to the robot or the cloud.
- One recording per mission (`sn._mission_id`, or `cleanMissionStatus.missionId`). A point is kept only when the robot moved at least
  0.15 m since the last one, at most 5000 per mission. Positions are metres in the map's frame.
- Saved as `<home>/trails/<mission id>.json` (mode 600, atomic write): `{"mission_id", "map_id", "started", "ended", "points": [[x, y], ...]}`,
  coordinates rounded to 2 decimals. Written when the mission ends and at most every 60 s while it runs. The 60 newest files are kept.
- A mission that ends mid-way (recharge) and then runs again keeps recording into the same file.
- Mission ids are only used for file names when they are letters, digits, `-`, `_`, `.` (no leading dot, no `..`). Anything else is not recorded,
  and the API refuses such ids.
- Errors are logged and the robot loop carries on.

### map_id

The robot's reported state (`sn.state`) has no "active map" field that we know of: the map id is in the command we send and in mission history,
not in the shadows. `map_id` is therefore taken from `p2map_id` in `cleanMissionStatus` / `lastCommand` / the top level of `sn.state` when it is one of the
known `p2maps`, and is otherwise `null`. Until a source for it exists most recordings have `map_id: null`.

## API (behind the login)

- `GET /api/trails` newest first: `[{id, started, ended, points, map_id}]`.
- `GET /api/trails/{id}` the full recording.
- `GET /api/trails/heat?map=<id>&days=30` `{"cell": 0.25, "trails": n, "cells": [[cellx, celly, count], ...]}`. A cell covers
  `cellx*cell .. (cellx+1)*cell` metres (floor division), `count` is the number of recorded points in it. With `map=` only recordings of that map are
  used, so recordings with an unknown `map_id` appear only when no map filter is given.

## Browser (`dustboard/static/features/trails.js`)

Draws into `<g id="trailLayer" pointer-events="none">` through `Dustboard.onMapRender`, above the room shapes and below the labels, so rooms stay clickable.
A control in the Map view's footer picks Off, Last clean or Heat 30 d; Replay animates the last clean over about 8 seconds (stops on re-render or when the
control changes; with `prefers-reduced-motion` the full path is drawn at once). "Last clean" shows the newest recording whose `map_id` is the shown map
or unknown.
