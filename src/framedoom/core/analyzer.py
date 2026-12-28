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
# NOTE: these are tuned against REAL 8 GB-card gameplay (RTX 5060 on GTA 6 via
# VODKA), where the game pins VRAM at its budget while GPU util sits ~91-97%.
# Earlier, stricter values (VRAM_CRIT 93, GPU_BUSY 95) missed that case and
# wrongly reported "balanced". These were lowered to match what overlays flag.
VRAM_CRIT = 88.0     # % of *effective* VRAM used -> at the ceiling
VRAM_WARN = 78.0
GPU_HOT = 83.0       # °C
GPU_BUSY = 92.0      # % util -> GPU is the limiter
CPU_BUSY = 88.0      # % util -> CPU is the limiter
SLACK = 70.0         # below this = "has headroom"

# Windows + desktop + background apps reserve VRAM before any game runs. On an
# 8 GB card the usable game budget is typically ~6-6.5 GB (VODKA shows this as
# its "Windows budget"). We estimate the reserve as a fraction of total so the
# VRAM % reflects how full the GAME's budget is, not raw physical VRAM.
VRAM_OS_RESERVE_FRAC = 0.18   # ~1.4 GB on an 8 GB card
VRAM_OS_RESERVE_MIN_GB = 1.0


def _avg(vals: list[float | None]) -> float | None:
    clean = [v for v in vals if v is not None]
    return round(mean(clean), 1) if clean else None


def _effective_vram_pct(vram_used_gb: float | None,
                        vram_total_gb: float | None,
                        raw_pct: float | None) -> float | None:
    """
    How full is the game's USABLE VRAM budget?

    NVML reports TOTAL physical VRAM in use (game + Windows desktop + browser +
    overlays). The game itself only gets a budget of roughly `total - reserve`
    (VODKA calls this the "Windows budget", ~6 GB on an 8 GB card). When total
    used approaches `total`, the game's own budget is effectively maxed even
    though raw used/total looks like only ~90%.

    We express pressure as how close total-used is to the usable budget, so the
    reading rises sharply as the card fills - matching how overlays flag
    "VRAM is full". Falls back to raw % if GB figures are missing.

    Example (real RTX 5060 / GTA 6): used 7.3, total 8.0, reserve ~1.44 ->
    budget 6.56; pressure = 7.3/6.56 ... but capped at 100 and floored at raw,
    giving ~100% (correctly "full") vs the raw 91%.
    """
    if vram_used_gb is None or not vram_total_gb:
        return raw_pct
    reserve = max(VRAM_OS_RESERVE_MIN_GB, vram_total_gb * VRAM_OS_RESERVE_FRAC)
    budget = max(0.5, vram_total_gb - reserve)
    pct = 100.0 * vram_used_gb / budget
    return round(min(100.0, max(pct, raw_pct or 0.0)), 1)


# maps the ML label strings to our Bottleneck enum
_ML_LABEL_TO_ENUM = {
    "BALANCED": Bottleneck.BALANCED,
    "VRAM_LIMITED": Bottleneck.VRAM_LIMITED,
    "GPU_BOUND": Bottleneck.GPU_BOUND,
    "CPU_BOUND": Bottleneck.CPU_BOUND,
    "THERMAL": Bottleneck.THERMAL,
}


def _finalize(diag: Diagnosis, stats: dict, use_ml: bool,
              fps_low: bool = False, fps_fine: bool = False) -> Diagnosis:
    """
    Blend the trained model's opinion AND the live FPS reading into the rule
    verdict's CONFIDENCE (never its fixes - rules own those; they are safe and
    explainable).

    FPS context:
      - A bottleneck verdict + low FPS   -> the symptom confirms the cause: more
                                            confident.
      - A bottleneck verdict + fine FPS  -> load is high but it isn't actually
                                            hurting yet: slightly less certain.

    ML context (if a model is available):
      - agrees with the rule  -> nudge confidence up (toward the model's)
      - disagrees             -> nudge confidence down (we're less certain)
    """
    # FPS adjustment (only meaningful for non-balanced verdicts)
    if diag.bottleneck is not Bottleneck.BALANCED:
        if fps_low:
            diag.confidence = round(min(0.98, diag.confidence + 0.07), 2)
        elif fps_fine:
            diag.confidence = round(diag.confidence * 0.9, 2)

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


def analyze(window: list[Sample], use_ml: bool = True,
            fps: float | None = None) -> Diagnosis:
    """
    Analyze a short window of samples (e.g. the last 5-10 seconds) and return
    a diagnosis. A window (not a single sample) avoids false alarms from
    one-off spikes.

    use_ml: if True and a trained model is available, blend its calibrated
    confidence with the rule verdict. The rules always run and remain the safe
    fallback; the model never overrides a high-severity rule, it only refines
    confidence (and can raise confidence when it agrees).

    fps: optional live frame rate (from PresentMon). When known, it sharpens the
    verdict: a pinned GPU/VRAM WITH low FPS confirms a real bottleneck and raises
    confidence; a low FPS with nothing obviously pinned hints at a CPU/frametime
    limit. FPS is advisory - it never flips a clear hardware verdict on its own.
    """
    if not window:
        return Diagnosis(Bottleneck.UNKNOWN, 0.0,
                         "No data yet.", [], {})

    gpu = _avg([s.gpu_util_pct for s in window])
    raw_vram = _avg([s.vram_pct for s in window])
    cpu = _avg([s.cpu_pct for s in window])
    temp = _avg([s.gpu_temp_c for s in window])
    vram_used = _avg([s.vram_used_gb for s in window])
    vram_total = window[-1].vram_total_gb

    # budget-aware VRAM pressure (accounts for the Windows/OS VRAM reserve)
    vram = _effective_vram_pct(vram_used, vram_total, raw_vram)

    stats = {
        "gpu_util_pct": gpu, "vram_pct": vram, "raw_vram_pct": raw_vram,
        "cpu_pct": cpu, "gpu_temp_c": temp, "vram_used_gb": vram_used,
        "vram_total_gb": vram_total, "fps": fps,
    }

    # FPS context flags used to sharpen verdicts below
    fps_low = fps is not None and fps < 45
    fps_fine = fps is not None and fps >= 55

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
            fixes, stats), stats, use_ml, fps_low, fps_fine)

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
            fixes, stats), stats, use_ml, fps_low, fps_fine)

    # 3) GPU pinned + VRAM high together = VRAM-limited (the classic 8 GB-card
    #    case: the GPU looks busy partly BECAUSE it's thrashing VRAM). Textures
    #    are the real fix here, not resolution. This catches the GTA6/8 GB
    #    scenario that strict thresholds used to misread as "balanced".
    if (gpu is not None and gpu >= GPU_BUSY
            and vram is not None and vram >= VRAM_WARN):
        fixes.append(Fix(
            "Lower texture quality 1 step",
            f"GPU is pinned at {gpu:.0f}% and VRAM is {vram:.0f}% of its usable "
            f"budget ({vram_used:.1f}/{vram_total:.1f} GB total). On an 8 GB "
            "card that combo means the card is VRAM-starved, which also keeps "
            "the GPU busy shuffling memory.",
            "Frees VRAM, cuts stutter, and often lifts average FPS.",
            "high",
        ))
        fixes.append(Fix(
            "Drop upscaling one step (e.g. Quality -> Balanced)",
            "A lower internal render resolution uses less VRAM and less GPU.",
            "More headroom on both the GPU and VRAM.",
            "medium",
        ))
        return _finalize(Diagnosis(
            Bottleneck.VRAM_LIMITED, 0.85,
            f"VRAM-limited: GPU {gpu:.0f}% + VRAM {vram:.0f}% means your 8 GB "
            "budget is the real limit.",
            fixes, stats), stats, use_ml, fps_low, fps_fine)

    # 3b) GPU maxed, VRAM fine -> genuinely GPU-bound (resolution is the fix).
    if gpu is not None and gpu >= GPU_BUSY:
        fixes.append(Fix(
            "Lower resolution or drop DLSS/upscaling a step",
            f"GPU is pinned at {gpu:.0f}% and VRAM has room, so raw GPU power "
            "is the limit.",
            "Fewer pixels to render = higher, smoother FPS.",
            "high",
        ))
        return _finalize(Diagnosis(
            Bottleneck.GPU_BOUND, 0.85,
            f"GPU-bound: GPU at {gpu:.0f}%, it's your limiter.",
            fixes, stats), stats, use_ml, fps_low, fps_fine)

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
            fixes, stats), stats, use_ml, fps_low, fps_fine)

    # 5) Nothing is clearly pinned. If FPS is known AND low, the system is still
    #    struggling (likely a CPU/frametime/engine limit, or a driver cap) -
    #    don't call that "healthy". If FPS is fine or unknown, it's balanced.
    if fps_low:
        fixes.append(Fix(
            "Lower CPU-heavy settings + close background apps",
            f"Only ~{fps:.0f} FPS yet no single part is maxed - the limit is "
            "likely CPU-side work (crowds, traffic, draw distance), a frametime "
            "hitch, or an FPS cap. Trim those and free up the CPU.",
            "Smoother frames and higher lows in busy areas.",
            "high",
        ))
        fixes.append(Fix(
            "Check for a frame-rate cap / V-Sync",
            "A low, flat FPS with spare GPU/CPU often means a cap or V-Sync "
            "limiting you below what the hardware can do.",
            "Removing the cap unlocks the extra frames.",
            "medium",
        ))
        return _finalize(Diagnosis(
            Bottleneck.CPU_BOUND, 0.6,
            f"Low FPS (~{fps:.0f}) with nothing pinned - likely a CPU/frametime "
            "or FPS-cap limit, not your GPU.",
            fixes, stats), stats, use_ml, fps_low, fps_fine)

    msg = "Looks healthy, no single part is bottlenecked."
    if fps is not None:
        msg = f"Looks healthy: ~{fps:.0f} FPS and no single part is bottlenecked."
    if vram is not None and vram >= VRAM_WARN:
        fixes.append(Fix(
            "Watch VRAM in busy scenes",
            f"VRAM is {vram:.0f}% used, fine now but may spike at the ceiling.",
            "Lower textures 1 step if you see stutter in the city.",
            "low",
        ))
    return _finalize(Diagnosis(Bottleneck.BALANCED, 0.6, msg, fixes, stats),
                     stats, use_ml, fps_low, fps_fine)
