"""
FrameDoom - bottleneck analyzer (Advisor mode).

Turns a window of Samples into a diagnosis + plain-language fixes, focused on
GPU/VRAM since that's what hurts most gamers (especially 8 GB cards).

This is the RULE-BASED baseline, it encodes the exact reasoning a human tuner
uses (the same logic used to fix a real RTX 5060 / 8 GB GTA 6 setup):

    - VRAM near the ceiling          -> stutter; lower textures / upscaling
    - GPU ~99% while CPU has slack   -> GPU-bound; lower resolution / DLSS mode
    - CPU maxed while GPU has slack   -> CPU-bound; lower crowd/draw-distance
    - GPU very hot                    -> thermal throttle; airflow / limit FPS

Later, an ML model (ml/) refines the thresholds and predicts the *expected FPS
gain* of each fix, learned from real benchmark data. The rules stay as a safe
fallback and as features for the model.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from statistics import mean

from .monitor import Sample


class Bottleneck(str, Enum):
    VRAM_LIMITED = "VRAM-limited"
    GPU_BOUND = "GPU-bound"
    CPU_BOUND = "CPU-bound"
    THERMAL = "Thermal-throttling"
    BALANCED = "Balanced / healthy"
    UNKNOWN = "Unknown"


@dataclass
class Fix:
    title: str          # short action, e.g. "Lower texture quality 1 step"
    reason: str         # why, in plain language
    impact: str         # rough expected effect
    severity: str       # "high" | "medium" | "low"


@dataclass
class Diagnosis:
    bottleneck: Bottleneck
    confidence: float          # 0..1 (rules give a coarse estimate)
    summary: str               # one-line plain-language verdict
    fixes: list[Fix]
    stats: dict                # the averaged numbers the verdict was based on


# --- tunable thresholds (later learned/validated by the ML model) ----------
VRAM_CRIT = 93.0     # % of VRAM used -> treat as "at the ceiling"
VRAM_WARN = 85.0
GPU_HOT = 83.0       # °C
GPU_BUSY = 95.0      # % util -> GPU is the limiter
CPU_BUSY = 90.0      # % util -> CPU is the limiter
SLACK = 70.0         # below this = "has headroom"


def _avg(vals: list[float | None]) -> float | None:
    clean = [v for v in vals if v is not None]
    return round(mean(clean), 1) if clean else None


# maps the ML label strings to our Bottleneck enum
_ML_LABEL_TO_ENUM = {
    "BALANCED": Bottleneck.BALANCED,
    "VRAM_LIMITED": Bottleneck.VRAM_LIMITED,
    "GPU_BOUND": Bottleneck.GPU_BOUND,
    "CPU_BOUND": Bottleneck.CPU_BOUND,
    "THERMAL": Bottleneck.THERMAL,
}


def _finalize(diag: Diagnosis, stats: dict, use_ml: bool) -> Diagnosis:
    """
    Optionally blend the trained model's opinion into the rule verdict.
    The model never changes WHICH fixes we give (rules own that, they are
    safe and explainable). It only adjusts the confidence number:
      - agrees with the rule  -> nudge confidence up (toward the model's)
      - disagrees             -> nudge confidence down (we're less certain)
    If no model is available, returns the rule diagnosis unchanged.
    """
    if not use_ml:
        return diag
    try:
        from ..ml.infer import predict_bottleneck
    except Exception:
        return diag
    pred = predict_bottleneck(stats)
    if not pred:
        return diag

    ml_enum = _ML_LABEL_TO_ENUM.get(pred["bottleneck"])
    ml_conf = float(pred.get("confidence", 0.0))
    if ml_enum == diag.bottleneck:
        # agreement: blend, leaning toward the higher of the two
        blended = round(0.5 * diag.confidence + 0.5 * ml_conf, 2)
        diag.confidence = max(diag.confidence, blended)
    else:
        # disagreement: we keep the rule verdict (safe) but lower confidence
        diag.confidence = round(diag.confidence * 0.8, 2)
    return diag


def analyze(window: list[Sample], use_ml: bool = True) -> Diagnosis:
    """
    Analyze a short window of samples (e.g. the last 5-10 seconds) and return
    a diagnosis. A window (not a single sample) avoids false alarms from
    one-off spikes.

    use_ml: if True and a trained model is available, blend its calibrated
    confidence with the rule verdict. The rules always run and remain the safe
    fallback; the model never overrides a high-severity rule, it only refines
    confidence (and can raise confidence when it agrees).
    """
    if not window:
        return Diagnosis(Bottleneck.UNKNOWN, 0.0,
                         "No data yet.", [], {})

    gpu = _avg([s.gpu_util_pct for s in window])
    vram = _avg([s.vram_pct for s in window])
    cpu = _avg([s.cpu_pct for s in window])
    temp = _avg([s.gpu_temp_c for s in window])
    vram_used = _avg([s.vram_used_gb for s in window])
    vram_total = window[-1].vram_total_gb

    stats = {
        "gpu_util_pct": gpu, "vram_pct": vram, "cpu_pct": cpu,
        "gpu_temp_c": temp, "vram_used_gb": vram_used,
        "vram_total_gb": vram_total,
    }

    fixes: list[Fix] = []

    # 1) VRAM at the ceiling is the #1 stutter cause on 8 GB cards.
    if vram is not None and vram >= VRAM_CRIT:
        fixes.append(Fix(
            "Lower texture quality 1 step",
            f"VRAM is {vram:.0f}% full ({vram_used:.1f}/{vram_total:.1f} GB), "
            "basically at the ceiling. Overflow spills into slow system RAM, "
            "which causes stutter.",
            "Frees ~0.5-1 GB VRAM, removes most stutter.",
            "high",
        ))
        fixes.append(Fix(
            "Drop upscaling one step (e.g. Quality -> Balanced)",
            "A lower internal render resolution uses noticeably less VRAM.",
            "Frees VRAM and adds FPS for a small sharpness cost.",
            "medium",
        ))
        return _finalize(Diagnosis(
            Bottleneck.VRAM_LIMITED, 0.9,
            f"VRAM-limited: {vram:.0f}% full is choking your frames.",
            fixes, stats), stats, use_ml)

    # 2) Thermal throttle.
    if temp is not None and temp >= GPU_HOT:
        fixes.append(Fix(
            "Improve GPU cooling / cap FPS",
            f"GPU is {temp:.0f}°C, hot enough to throttle clocks and drop FPS.",
            "Lower temps restore full clocks; capping FPS reduces heat.",
            "high",
        ))
        return _finalize(Diagnosis(
            Bottleneck.THERMAL, 0.8,
            f"Thermal: GPU at {temp:.0f}°C may be throttling.",
            fixes, stats), stats, use_ml)

    # 3) GPU-bound (GPU maxed, CPU has slack).
    if gpu is not None and gpu >= GPU_BUSY and (cpu is None or cpu < SLACK):
        fixes.append(Fix(
            "Lower resolution or drop DLSS/upscaling a step",
            f"GPU is pinned at {gpu:.0f}% while the CPU has headroom, the GPU "
            "is the limit.",
            "Fewer pixels to render = higher, smoother FPS.",
            "high",
        ))
        if vram is not None and vram >= VRAM_WARN:
            fixes.append(Fix(
                "Also lower texture quality 1 step",
                f"VRAM is {vram:.0f}% used, trimming it adds headroom too.",
                "Extra smoothness in busy scenes.",
                "medium",
            ))
        return _finalize(Diagnosis(
            Bottleneck.GPU_BOUND, 0.85,
            f"GPU-bound: GPU at {gpu:.0f}%, it's your limiter.",
            fixes, stats), stats, use_ml)

    # 4) CPU-bound (CPU maxed, GPU has slack).
    if cpu is not None and cpu >= CPU_BUSY and (gpu is None or gpu < SLACK):
        fixes.append(Fix(
            "Lower CPU-heavy settings (crowd/traffic/draw distance)",
            f"CPU is at {cpu:.0f}% while the GPU has headroom, the CPU is the "
            "limit. These settings are simulated on the CPU.",
            "Relieves the CPU, raises FPS in busy areas.",
            "high",
        ))
        fixes.append(Fix(
            "Close background apps",
            "Browsers, Discord, overlays and wallpaper apps steal CPU time.",
            "Gives the game more CPU, fewer dips.",
            "medium",
        ))
        return _finalize(Diagnosis(
            Bottleneck.CPU_BOUND, 0.8,
            f"CPU-bound: CPU at {cpu:.0f}%, it's your limiter.",
            fixes, stats), stats, use_ml)

    # 5) Nothing pinned, system looks healthy.
    msg = "Looks healthy, no single part is bottlenecked."
    if vram is not None and vram >= VRAM_WARN:
        fixes.append(Fix(
            "Watch VRAM in busy scenes",
            f"VRAM is {vram:.0f}% used, fine now but may spike at the ceiling.",
            "Lower textures 1 step if you see stutter in the city.",
            "low",
        ))
    return _finalize(Diagnosis(Bottleneck.BALANCED, 0.6, msg, fixes, stats),
                     stats, use_ml)
