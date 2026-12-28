# FrameDoom - Build Status (for Gino, when you're back)

Written for: you (project owner). Quick read of what's done and what's left.

## What FrameDoom is

An AI performance doctor for gamers. Two things it does:

1. **Live Monitor** - watches your PC while a game runs (CPU, GPU, VRAM, temp),
   diagnoses the bottleneck, and tells you exactly what to tweak.
2. **Settings Planner** - you say "I want to play GTA 6 on my RTX 5060, hit 60
   FPS, keep quality" and it gives the closest achievable settings with an
   honest expected-FPS estimate.

Lightweight by design: it reads existing OS/driver counters (NVML + psutil),
polls slowly (1s), never hooks the game. Cost is well under 1-2% of one CPU
core. That was your hard rule and it's respected.

## Done and verified

- **Core engine** (`core/`): monitor, rule-based analyzer, goal planner.
  Tested on your real RTX 5060 (detected correctly, right diagnoses for
  VRAM / GPU / thermal scenarios).
- **ML layer** (`ml/`): synthetic-trained bottleneck classifier that *augments*
  the rules (never blocks them). If sklearn/model is missing, it falls back to
  rules cleanly.
- **Desktop GUI** (`ui/app.py`): a real Tkinter window (stdlib, zero extra
  deps). Two tabs matching the two features above. THIS is what the desktop
  icon opens. No terminal.
- **CLI** still there for power users (`framedoom monitor`, `framedoom plan`).
- **Tests**: 17 passing (smoke + planner + ML). ML tests skip cleanly if numpy/
  sklearn absent, so CI stays green on minimal installs.
- **Lint**: ruff fully clean across the project.
- **CI/CD**: `ci.yml` (lint + test matrix) and `release.yml` (builds the
  windowed .exe and publishes a GitHub Release = your public download link).
- **Packaging**: `pyproject.toml` has both `framedoom` (CLI) and `framedoom-gui`
  (window) entry points. `build_exe.py` builds the GUI .exe locally.

## Left to do (WITH you, when you're back)

1. **Create the GitHub repo + first push.** GitHub username confirmed:
   `Desiigner101`. All repo URLs (pyproject.toml, README) now point to
   `github.com/Desiigner101/FrameDoom`. Ready to push when you say go.
2. **Desktop icon + installer.** The .exe exists via PyInstaller; turning that
   into a Start-menu / desktop shortcut needs a tiny Inno Setup script (I can
   write it). Then double-click -> window opens.
3. **Tag v0.1.0** to trigger the release workflow -> that's the public download
   link anyone can grab.
4. **Test on your GTA 6 via VODKA/LMB** and feed real numbers back so we can
   calibrate the planner's demand scores against measured FPS.
5. Mobile companion (later phase).

## Housekeeping flag

A `.github/modernize/` folder (telemetry scripts from a VS Code extension, NOT
part of FrameDoom) is present. I did NOT run or delete it. I added it to
`.gitignore` so it will never be pushed to your public repo. Delete it whenever
you want - your call.
