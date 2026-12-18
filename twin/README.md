# 现场孪生（3D）

The digital twin of the on-site work area, built in the Codex thread 「3D测试这个不错」 (2026-12-12 to 12-17).

| Path | What it is |
|---|---|
| `Twin.html` | Self-contained static scene (snapshot of 2026-12-17). Open it in a browser; no server needed. Notes: `静态场景说明.md`. |
| `positions.csv` | Station and item positions used by the static scene (metres, origin at the window, X forward, Y left). |
| `live/` | 「主场景-实时版」: the same scene that shows the robot dog's live position. Notes: `live/使用说明.md`, rebuild steps: `live/复现.md`. |
| `live/web/` | Built page (`index.html`, `twin.mjs`, `twin.css`, `twin-data.json`). |
| `live/src`, `live/tools`, `live/tests`, `live/remote/server` | Source, build and install tools, tests, and the two server files it adds to the remote-control app. |

The live page reads the robot position from the remote-control app (PhysicalAPP, `GET /v1/connect`, `GET /v1/status`, `fleet.dog.position`), which is not part of this repository. It is display-only: it offers no motion commands.

Left out on purpose: the Blender files (`Twin.blend`), videos, zip bundles, the robot's STL meshes, sensor grids and camera calibration (`inputs/`, `frames/`, `qa/`). They stay with the original delivery on the Mac.

The embedded photos in `Twin.html` and `live/web/twin-data.json` are four frames from the on-site video, used for the 「实拍比对」 view.
