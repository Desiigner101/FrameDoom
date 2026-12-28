# Changelog

All notable changes to FrameDoom are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and FrameDoom uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
(MAJOR.MINOR.PATCH).

## [Unreleased]

Changes landed on `main` that are not yet in a tagged release.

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

[Unreleased]: https://github.com/Desiigner101/FrameDoom/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/Desiigner101/FrameDoom/releases/tag/v0.1.1
[0.1.0]: https://github.com/Desiigner101/FrameDoom/releases/tag/v0.1.0
