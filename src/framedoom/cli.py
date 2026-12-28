"""
FrameDoom CLI - AI performance doctor for gamers.

Two modes:

  LIVE MONITOR (watch your PC while a game runs, get live advice):
      python -m framedoom.cli monitor
      python -m framedoom.cli monitor --once
      python -m framedoom.cli monitor --interval 2.0 --window 8

  GOAL-BASED PLANNER (before you launch: "what settings hit my goal?"):
      python -m framedoom.cli plan --game "GTA 6" --gpu "RTX 5060" --fps 60
      python -m framedoom.cli plan --game "Cyberpunk 2077" --gpu "RTX 4070" \
          --res 1440p --fps 60 --prioritize quality

Lightweight by design: slow polling, no game hooks, reads existing counters.
Backwards-compatible: running with no subcommand defaults to live monitor.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import deque

from .core import HardwareMonitor, analyze, plan


# --- shared formatting ------------------------------------------------------
def _fmt_sample(s) -> str:
    gpu = f"{s.gpu_util_pct:4.0f}%" if s.gpu_util_pct is not None else "  n/a"
    vram = (f"{s.vram_used_gb:.1f}/{s.vram_total_gb:.1f}GB "
            f"({s.vram_pct:.0f}%)") if s.vram_pct is not None else "n/a"
    temp = f"{s.gpu_temp_c:.0f}C" if s.gpu_temp_c is not None else "n/a"
    return f"CPU {s.cpu_pct:4.0f}% | GPU {gpu} | VRAM {vram} | {temp}"


def _print_diagnosis(d) -> None:
    print("\n" + "=" * 60)
    print(f"  DIAGNOSIS: {d.bottleneck.value}  "
          f"(confidence {d.confidence*100:.0f}%)")
    print(f"  {d.summary}")
    if d.fixes:
        print("  " + "-" * 56)
        print("  What to tweak:")
        for i, fix in enumerate(d.fixes, 1):
            tag = {"high": "!!", "medium": "! ", "low": "  "}.get(fix.severity, "  ")
            print(f"   {tag} {i}. {fix.title}")
            print(f"        why:    {fix.reason}")
            print(f"        effect: {fix.impact}")
    print("=" * 60)


# --- live monitor mode ------------------------------------------------------
def run_monitor(args) -> int:
    mon = HardwareMonitor()
    print(f"FrameDoom v0.1  |  GPU: "
          f"{mon._gpu_name or 'none detected (CPU/RAM only)'}")
    print("Reading live counters... (Ctrl+C to stop)\n")

    window = deque(maxlen=args.window)
    try:
        if args.once:
            for _ in range(args.window):
                window.append(mon.sample())
                time.sleep(args.interval)
            _print_diagnosis(analyze(list(window)))
            return 0

        tick = 0
        while True:
            s = mon.sample()
            window.append(s)
            print(f"  {_fmt_sample(s)}")
            tick += 1
            if tick >= args.window and tick % args.window == 0:
                _print_diagnosis(analyze(list(window)))
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0
    finally:
        mon.close()


# --- goal-based planner mode ------------------------------------------------
def run_plan(args) -> int:
    pl = plan(game=args.game, gpu=args.gpu, resolution=args.res,
              target_fps=args.fps, prioritize=args.prioritize)

    print("\n" + "=" * 64)
    print(f"  FrameDoom PLAN  |  {pl.game.upper()}  on  {pl.gpu.upper()}")
    print(f"  Goal: ~{pl.target_fps} FPS, prioritise {args.prioritize}, "
          f"at {args.res}")
    print("=" * 64)
    print(f"\n  {pl.summary}\n")

    if pl.recommended:
        r = pl.recommended
        print("  >>> RECOMMENDED SETTINGS <<<")
        print(f"      Preset     : {r.preset}")
        print(f"      Resolution : {r.resolution}")
        print(f"      Upscaling  : {r.upscale}")
        print(f"      Expected   : ~{r.expected_fps} FPS")
        print(f"      Quality    : {r.quality_score}% of max visuals")
        print(f"      VRAM       : ~{r.vram_needed_gb} GB needed "
              f"(you have {pl.gpu_vram_gb} GB)"
              + ("" if r.vram_ok else "  [WARNING: over your VRAM!]"))

    print("\n  Full breakdown (all quality profiles):")
    print("  " + "-" * 60)
    print(f"  {'profile':30s} {'FPS':>5s} {'qual':>5s} {'VRAM':>7s}  fits?")
    for o in pl.all_options:
        fits = "yes" if o.vram_ok else "NO"
        print(f"  {o.preset:30s} {o.expected_fps:>5d} {o.quality_score:>4d}% "
              f"{o.vram_needed_gb:>5.1f}GB  {fits}")
    print("  " + "-" * 60)
    print("  Note: estimates are modelled; verify live with "
          "'framedoom monitor' while playing.")
    print("=" * 64)
    return 0


# --- entry point ------------------------------------------------------------
def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="framedoom",
        description="FrameDoom, AI performance doctor for gamers.")
    sub = p.add_subparsers(dest="command")

    # monitor
    m = sub.add_parser("monitor", help="live PC monitoring + advice")
    m.add_argument("--interval", type=float, default=1.0)
    m.add_argument("--window", type=int, default=6)
    m.add_argument("--once", action="store_true")
    m.set_defaults(func=run_monitor)

    # plan
    pl = sub.add_parser("plan", help="goal-based settings recommendation")
    pl.add_argument("--game", required=True, help='e.g. "GTA 6"')
    pl.add_argument("--gpu", required=True, help='e.g. "RTX 5060"')
    pl.add_argument("--res", default="1080p",
                    choices=["1080p", "1440p", "4k"])
    pl.add_argument("--fps", type=int, default=60, help="target FPS")
    pl.add_argument("--prioritize", default="quality",
                    choices=["quality", "fps"])
    pl.set_defaults(func=run_plan)

    args = p.parse_args(argv)

    # default to monitor if no subcommand (backwards compatible)
    if args.command is None:
        m_args = argparse.Namespace(interval=1.0, window=6, once=False)
        return run_monitor(m_args)

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
