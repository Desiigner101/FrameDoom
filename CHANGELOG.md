# Changelog

All notable changes to FrameDoom are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and FrameDoom uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
(MAJOR.MINOR.PATCH).

## [Unreleased]

Changes landed on `main` that are not yet in a tagged release.

## [0.2.0] - 2026-12-28

A new look and the start of personal, on-device machine learning. FrameDoom now
runs in a modern native window, learns from your own gameplay, and tells you
exactly what to tweak, with the honest cost of each change.

### Added
- **New web-based UI.** The app now opens in a clean native window (Windows
  WebView2) with four tabs: Live Monitor, PC Tweaks, AI / Learning, and Settings
  Planner. An animated loading screen shows while the engine starts. The classic
  view still ships as an automatic fallback.
- **Personal ML (on-device).** Every monitored session is logged locally and, once
  you have enough clean gameplay data (150 real-gameplay samples), FrameDoom can
  train a model of how YOUR frame rate responds to load and predict the FPS gain
  of each fix on YOUR machine. The AI / Learning tab shows your progress toward
  unlocking it. Nothing is uploaded; your data stays on your PC.
- **PC tweak advisor with costs.** The PC Tweaks tab lists concrete Windows and
  driver changes (power plan, pagefile, Hardware-Accelerated GPU Scheduling, Game
  Mode, fullscreen optimizations, NVIDIA power mode, and more), each with its real
  trade-off spelled out, so you know what a tweak costs before you apply it.
  FrameDoom never changes your settings for you; it tells you what to change.
- **Floating overlay for the web UI.** A compact, always-on-top HUD (FPS, CPU,
  GPU, VRAM, temp, and the live verdict) you can summon over your game. It now
  uses a global F5 hotkey, so it toggles even while the game is focused, and
  there is an Overlay button in Live Monitor too.

### Changed
- Live FPS now resists stutter better and reports a steadier, more accurate number
  (trimmed median of real frame times), carried forward and refined from 0.1.2.
- Metric cards show concrete live readings (for example VRAM used / total in GB)
  instead of vague words.

### Notes
- The ML model is per user: it only unlocks after you have collected enough clean
  gameplay data on your own PC. Fresh installs start in a "collecting data" state
  by design. Keep playing with monitoring on to fill the counter.

## [0.1.2] - 2026-12-28

Live FPS now works out of the box and reads accurately. (In 0.1.1 FPS showed
blank unless you manually ran the app as administrator, and when it did show, a
single stutter could drag the number far below the real frame rate.)

### Added
- Admin by default: the app now requests administrator rights at launch (one UAC
  prompt), so live FPS works on first run with no manual "Run as administrator".
- Regression tests for the FPS math (companion-frame filtering and stutter
  resistance), so these fixes can't silently break again.

### Fixed
- **Blank FPS**: PresentMon needs elevation to read frame timing via ETW. Without
  admin it produced no data and FPS stayed `--`. The app now elevates itself.
- **Inaccurate / jumpy FPS**: the reading used a plain average, so one texture-
  streaming hitch (common while VRAM-limited) tanked it (e.g. showing 9 FPS when
  the real rate was ~26). FPS now uses a trimmed median of real frame times, so
  it stays steady and matches external frame counters.

## [0.1.1] - 2026-12-28

The first working public release. (v0.1.0 crashed on launch; see Fixed.)

### Added
- **F5 mini overlay**: a frameless, always-on-top diagnostics HUD at the top of
  the screen (like VODKA's). Shows the live verdict plus FPS, CPU, GPU, VRAM and
  GPU-temp chips, color-coded by load. Draggable. Only toggles while monitoring.
- **ML telemetry logging**: every monitored second is saved to a local dataset
  (CPU/GPU/VRAM/temp, measured FPS, game, rule verdict). Builds the real training
  data behind FrameDoom's ML. Stays local; nothing is uploaded. A counter in the
  status bar shows how many data points have been collected.
- **In-app updater**: a "Check for updates" link in the lower-left checks GitHub
  Releases, shows the release notes, and can download + apply a new version.
- **App icon**: a frame-rate pulse mark in the app's indigo/violet palette, on
  both the window and the .exe.
- **Live FPS** via bundled Intel PresentMon (optional; needs admin). Filters
  frame-paced "companion" presents so FPS matches reality, not a doubled number.

### Changed
- Budget-aware VRAM diagnosis: accounts for the Windows/OS VRAM reserve, so an
  8 GB card at its game budget reads as "full" (matching VODKA) instead of a
  misleading ~90%.
- Relaxed thresholds + a combined "GPU high + VRAM high = VRAM-limited" case for
  the classic 8 GB-card scenario.

### Fixed
- Packaged .exe crashed on launch with "attempted relative import with no known
  parent package". Fixed with an absolute-import launcher (`run_framedoom.py`).

## [0.1.0] - 2026-12-28

Initial release. **Known issue: the .exe crashed on launch** (fixed in 0.1.1).

### Added
- Core engine: hardware monitor (NVML + psutil), rule-based bottleneck analyzer,
  goal-based settings planner.
- ML bottleneck classifier (synthetic-trained baseline).
- Tkinter desktop GUI (Live Monitor + Settings Planner).
- CI/CD: lint + test matrix, tagged release builds a Windows .exe.

[Unreleased]: https://github.com/Desiigner101/FrameDoom/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/Desiigner101/FrameDoom/releases/tag/v0.2.0
[0.1.2]: https://github.com/Desiigner101/FrameDoom/releases/tag/v0.1.2
[0.1.1]: https://github.com/Desiigner101/FrameDoom/releases/tag/v0.1.1
[0.1.0]: https://github.com/Desiigner101/FrameDoom/releases/tag/v0.1.0
