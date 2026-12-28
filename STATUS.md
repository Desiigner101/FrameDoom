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

## UI OVERHAUL DONE (2026-12-28)

Modern redesign shipped + verified live on GTA6:
- Gradient header banner + two-tone accent logo mark
- Metric cards with color-coded mini progress bars (green/amber/red by load)
- Accent (indigo) buttons with hover states, modern tabs, status bar + live dot
- Advanced details: "Show details" toggle -> RAM, VRAM-GB, GPU power, GPU clock,
  and session min/avg/max for CPU/GPU/VRAM/temp
- All 17 tests pass, ruff clean. Looks like a real shipped product. NOT pushed
  to GitHub yet (next push will include this).

## REAL GTA6 TEST RESULTS (2026-12-28) - 3 bugs found

Tested live on GTA6 via VODKA. FrameDoom read the RTX 5060 correctly
(CPU 100%, GPU 95%, VRAM 91%, 58C) BUT misdiagnosed: it said "Balanced /
healthy (48% conf)" while VODKA (ground truth) showed "VRAM is full",
28 FPS, 35ms frame time, 1% low = 16. FrameDoom was WRONG. Why:

1. VRAM BUDGET BUG (confirmed): VODKA shows "Windows budget 6.6GB", game VRAM
   5.9/6.0GB = FULL. FrameDoom read 91% of 8GB (NVML total) and thought there
   was headroom. Must plan/diagnose against the ~6GB usable budget, not 8GB.
2. NO FPS INPUT: FrameDoom diagnoses from CPU/GPU/VRAM/temp only. It never saw
   28 FPS / 35ms. A perf doctor that can't see FPS can't know the game struggles.
   Need an FPS source (PresentMon, or let user type current FPS, or read an
   overlay). This is the #1 gap.
3. CPU 100% + GPU 95% BOTH pinned + low FPS must NOT read "balanced". The
   analyzer thresholds need: if everything maxed AND fps low -> bottlenecked,
   not healthy. The 48% confidence shows the model itself was unsure.

Fix priority: (2) FPS input, then (1) real VRAM budget, then (3) threshold logic.

### FIXED (2026-12-28): bugs #1 and #3
- VRAM budget awareness: new _effective_vram_pct() subtracts the OS/Windows VRAM
  reserve (~18% of total, min 1GB) so pressure reflects the GAME's usable budget.
  Real GTA6 case (7.3/8.0 = 91% raw) now reads 100% effective = "VRAM full",
  matching VODKA exactly.
- Thresholds relaxed to real 8GB gameplay: VRAM_CRIT 93->88, GPU_BUSY 95->92,
  CPU_BUSY 90->88. Added a combined "GPU high + VRAM high = VRAM-limited" case
  (the classic 8GB scenario) that strict thresholds used to misread as balanced.
- Verified: FrameDoom now says "VRAM-limited -> lower texture quality" on the
  exact GTA6 reading, same as VODKA. ML agrees + boosts confidence to 0.95.
- 2 regression tests added (19 total pass), ruff clean.

### PRESENTMON TESTED + WORKS (2026-12-28) - key finding
PresentMon v2.6.1 console (GameTechDev) CAN capture VODKA/GTA6 (Vulkan via DXGI
"Hardware: Independent Flip"). 338 frames in 6s. BUT: naive avg of MsBetweenPresents
gave 57 FPS while VODKA showed ~28. CAUSE: VODKA pairs presents (frame pacing) -
50% of presents are sub-5ms "companion" frames. FIX: filter out gaps < 5ms, then
avg of real-frame gaps = 29.3 FPS = matches VODKA exactly. This filtering is
ESSENTIAL or FrameDoom would report fake doubled FPS. Needs admin (ran via
RunAs, UAC). Tool saved to .tools/presentmon/ (gitignored, bundled later).

### STILL TODO: bug #2 (FPS vision via PresentMon) - NOW BUILDING
Decided: auto-read via Intel PresentMon console app (GameTechDev/PresentMon,
latest Intel PresentMon v2.5.1). Needs admin (ETW), bundles a small MIT .exe.
Must be OPTIONAL (app works without it, same "augments never blocks" rule) with
a manual FPS field fallback. Needs real testing with VODKA/Vulkan before trust.
NOT built yet.

## TODO next session (decided 2026-12-28)

- **VRAM budget auto-detect** (chosen approach): the planner currently checks
  against full 8GB. But Windows + apps reserve ~1.1GB, so real usable VRAM on
  Gino's RTX 5060 is ~6.9GB. Fix: when the Live Monitor is running, capture idle
  VRAM-in-use and subtract it, so the planner plans against REAL free budget.
  Makes GTA6 1440p predictions more honest. (Live Monitor itself is already
  accurate - NVML reports total VRAM in use including the OS reserve.)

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
