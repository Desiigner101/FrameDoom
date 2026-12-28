# FrameDoom Roadmap

A realistic 2 to 4 week build plan, broken into four phases. The goal is a polished, portfolio-ready tool with a working ML model, a GUI, and a downloadable Windows release.

---

## Phase 1: Core + rules (DONE)

The foundation, already built and working.

- [x] `HardwareMonitor` with NVML (GPU, VRAM, temp, power, clocks) and psutil (CPU, RAM)
- [x] Graceful fallback to CPU and RAM only when no NVIDIA GPU is present
- [x] Window-based rule analyzer: VRAM-limited, thermal, GPU-bound, CPU-bound, healthy
- [x] Plain-language `Fix` objects with reason, impact and severity
- [x] CLI with `--once`, `--interval` and `--window`

**Outcome:** a usable live performance doctor in the terminal.

---

## Phase 2: ML model + data (week 1 to 2)

Make the advice data-driven.

- [ ] Collect and clean a GPU benchmark dataset (hardware specs, settings, resulting FPS)
- [ ] Build a small logging path from `Sample.as_dict()` for real-session data
- [ ] Train the bottleneck classifier (XGBoost / scikit-learn), using the rule verdict and stats as features
- [ ] Train the FPS-gain predictor to rank fixes by expected payoff
- [ ] Add SHAP explainability for the "why" behind each prediction
- [ ] Wire the model into `analyze()` as a layer above the rules, with a safe fallback
- [ ] Tests for the ML path

**Outcome:** diagnoses tuned on real data, with each fix carrying an estimated FPS gain.

---

## Phase 3: GUI + desktop icon (week 2 to 3)

Make it something you launch, not a terminal command.

- [ ] Simple desktop GUI with live readouts (CPU, GPU, VRAM, temp)
- [ ] Clear, scannable diagnosis panel with ranked fixes
- [ ] Minimal footprint so the GUI itself stays lightweight
- [ ] App icon and basic branding
- [ ] Desktop shortcut on install

**Outcome:** a friendly app a non-technical gamer can open and understand.

---

## Phase 4: Packaging + release + LinkedIn (week 3 to 4)

Ship it and show it.

- [ ] Package as a standalone Windows `.exe` (no Python install needed)
- [ ] Installer that creates the desktop icon
- [ ] Publish to **GitHub Releases** with a download link
- [ ] Finalize README, screenshots and a short demo clip
- [ ] Set up CI (build + tests) and swap in the real badges
- [ ] Write the LinkedIn post: the problem, the build, and the validated-on-real-hardware story

**Outcome:** a downloadable release and a public post ready for internship applications.

---

## Stretch goals (after v1)

- [ ] Multi-GPU support (currently device 0 only)
- [ ] Mobile companion app
- [ ] Per-game profiles and saved history
- [ ] AMD / Intel GPU support alongside NVML

---

## Guiding principles

- Keep it **lightweight**. The tool must never hurt the performance it measures.
- Keep the **rules as a fallback**. The ML layer should make it smarter, never less reliable.
- Keep the advice **plain-language**. The whole point is that a gamer understands exactly what to change and why.
