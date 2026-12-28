"""
FrameDoom - goal-based settings planner.

The user says, in effect:
    "I want to play GAME on MY SPECS, hit ~60 FPS average, but keep quality."

FrameDoom answers with the CLOSEST achievable settings profile: which preset,
resolution, upscaling mode and texture level get them nearest their FPS target
while preserving the most visual quality, with an honest expected-FPS estimate
and a note on the tradeoff.

How it estimates (transparent, not a black box):
  - Each GPU maps to a performance score (relative compute power).
  - Each game maps to a demand score (how hard it is to run) at a reference
    quality (ultra, 1080p).
  - Expected FPS = gpu_score / (game_demand * resolution_factor * quality_factor),
    scaled to a realistic FPS range, then penalised if VRAM is exceeded.
  - We search quality profiles from highest to lowest and return the best one
    that meets (or gets closest to) the target.

The scores live in a small, editable knowledge base (data/kb.py-style dicts
below). This is deliberately swappable: later we fit these factors to real
benchmark data (Kaggle GPU benchmark sets) so the estimates get sharper. The
STRUCTURE stays; only the numbers get learned.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# --- knowledge base (editable; later fit to real benchmark data) -----------

# Relative GPU performance score (higher = faster). Rough, 1080p raster.
GPU_SCORES: dict[str, float] = {
    "rtx 5090": 100, "rtx 5080": 82, "rtx 5070 ti": 68, "rtx 5070": 58,
    "rtx 5060 ti": 46, "rtx 5060": 40,
    "rtx 4090": 95, "rtx 4080": 80, "rtx 4070 ti": 66, "rtx 4070": 55,
    "rtx 4060 ti": 44, "rtx 4060": 38,
    "rtx 3080": 62, "rtx 3070": 50, "rtx 3060 ti": 44, "rtx 3060": 34,
    "rtx 2060": 26, "gtx 1660": 22, "gtx 1650": 15,
    "rx 7900 xt": 78, "rx 7800 xt": 62, "rx 6700 xt": 46, "rx 6600": 32,
}

# GPU VRAM in GB (for the VRAM-limit check).
GPU_VRAM: dict[str, float] = {
    "rtx 5090": 32, "rtx 5080": 16, "rtx 5070 ti": 16, "rtx 5070": 12,
    "rtx 5060 ti": 16, "rtx 5060": 8,
    "rtx 4090": 24, "rtx 4080": 16, "rtx 4070 ti": 12, "rtx 4070": 12,
    "rtx 4060 ti": 8, "rtx 4060": 8,
    "rtx 3080": 10, "rtx 3070": 8, "rtx 3060 ti": 8, "rtx 3060": 12,
    "rtx 2060": 6, "gtx 1660": 6, "gtx 1650": 4,
    "rx 7900 xt": 20, "rx 7800 xt": 16, "rx 6700 xt": 12, "rx 6600": 8,
}

# Game demand at ultra/1080p (higher = harder to run) + VRAM hunger at ultra.
GAME_PROFILES: dict[str, dict] = {
    "gta 6":        {"demand": 1.55, "vram_ultra_1080": 9.5},
    "cyberpunk 2077": {"demand": 1.45, "vram_ultra_1080": 8.5},
    "alan wake 2":  {"demand": 1.5, "vram_ultra_1080": 9.0},
    "black myth wukong": {"demand": 1.4, "vram_ultra_1080": 8.0},
    "fortnite":     {"demand": 0.85, "vram_ultra_1080": 5.5},
    "valorant":     {"demand": 0.3, "vram_ultra_1080": 3.0},
    "apex legends": {"demand": 0.7, "vram_ultra_1080": 5.5},
    "dota 2":       {"demand": 0.5, "vram_ultra_1080": 4.0},
    "elden ring":   {"demand": 1.0, "vram_ultra_1080": 7.0},
    "default":      {"demand": 1.0, "vram_ultra_1080": 7.0},
}

RESOLUTIONS = {
    "1080p": {"pixels": 1.0,  "label": "1920x1080"},
    "1440p": {"pixels": 1.78, "label": "2560x1440"},
    "4k":    {"pixels": 4.0,  "label": "3840x2160"},
}

# Quality presets, highest-first. Each: how it scales demand + VRAM, and the
# upscaling it implies. 'quality_score' 0..100 is what we try to preserve.
PRESETS: list[dict] = [
    {"name": "Ultra (native)",      "demand": 1.00, "vram": 1.00, "upscale": "Off/DLAA",       "quality": 100},
    {"name": "Ultra + DLSS Quality", "demand": 0.72, "vram": 0.90, "upscale": "DLSS Quality",   "quality": 92},
    {"name": "High + DLSS Quality",  "demand": 0.60, "vram": 0.80, "upscale": "DLSS Quality",   "quality": 82},
    {"name": "High + DLSS Balanced", "demand": 0.50, "vram": 0.75, "upscale": "DLSS Balanced",  "quality": 74},
    {"name": "Medium + DLSS Balanced", "demand": 0.42, "vram": 0.68, "upscale": "DLSS Balanced", "quality": 64},
    {"name": "Medium + DLSS Performance", "demand": 0.34, "vram": 0.62, "upscale": "DLSS Performance", "quality": 54},
    {"name": "Low + DLSS Performance", "demand": 0.27, "vram": 0.55, "upscale": "DLSS Performance", "quality": 40},
]

# scales raw score ratio -> a realistic FPS number
_FPS_SCALE = 62.0


@dataclass
class PlanOption:
    preset: str
    resolution: str
    upscale: str
    expected_fps: int
    quality_score: int
    vram_needed_gb: float
    vram_ok: bool
    note: str = ""


@dataclass
class Plan:
    game: str
    gpu: str
    gpu_vram_gb: float
    target_fps: int
    recommended: PlanOption | None
    summary: str
    all_options: list[PlanOption] = field(default_factory=list)


def _norm(s: str) -> str:
    return " ".join(s.lower().replace("nvidia", "").replace("geforce", "")
                    .replace("(r)", "").split())


def _lookup_gpu(name: str):
    n = _norm(name)
    for key in GPU_SCORES:
        if key in n:
            return key, GPU_SCORES[key], GPU_VRAM.get(key, 8)
    return None, None, None


def _lookup_game(name: str):
    n = _norm(name)
    for key, prof in GAME_PROFILES.items():
        if key != "default" and key in n:
            return key, prof
    return "default", GAME_PROFILES["default"]


def _estimate_fps(gpu_score, game_demand, res_pixels, preset_demand) -> int:
    effective_demand = game_demand * res_pixels * preset_demand
    fps = _FPS_SCALE * (gpu_score / 40.0) / effective_demand
    return max(5, int(round(fps)))


def plan(game: str, gpu: str, resolution: str = "1080p",
         target_fps: int = 60, prioritize: str = "quality") -> Plan:
    """
    Build a settings plan.

    prioritize: "quality" (keep the most visuals while hitting target) or
                "fps" (overshoot the target for headroom).
    """
    gkey, gpu_score, gpu_vram = _lookup_gpu(gpu)
    game_key, gprof = _lookup_game(game)
    res = RESOLUTIONS.get(resolution.lower(), RESOLUTIONS["1080p"])

    if gpu_score is None:
        return Plan(game, gpu, 0, target_fps, None,
                    f"GPU '{gpu}' not in the database yet. Add it to GPU_SCORES "
                    "to get an estimate.")

    options: list[PlanOption] = []
    for p in PRESETS:
        fps = _estimate_fps(gpu_score, gprof["demand"], res["pixels"], p["demand"])
        vram_needed = round(gprof["vram_ultra_1080"] * res["pixels"] ** 0.5
                            * p["vram"], 1)
        vram_ok = vram_needed <= gpu_vram * 0.92  # leave headroom
        note = ""
        if not vram_ok:
            note = (f"Needs ~{vram_needed} GB VRAM but you have {gpu_vram} GB, "
                    "expect stutter.")
            fps = int(fps * 0.7)  # penalise VRAM overflow
        options.append(PlanOption(
            preset=p["name"], resolution=res["label"], upscale=p["upscale"],
            expected_fps=fps, quality_score=p["quality"],
            vram_needed_gb=vram_needed, vram_ok=vram_ok, note=note))

    # choose: highest-quality option that meets target AND fits VRAM
    meeting = [o for o in options if o.expected_fps >= target_fps and o.vram_ok]
    if prioritize == "fps":
        # prefer most headroom among quality-respecting options
        meeting.sort(key=lambda o: (o.expected_fps, o.quality_score), reverse=True)
    else:
        # keep the most quality among those that hit target
        meeting.sort(key=lambda o: o.quality_score, reverse=True)

    if meeting:
        rec = meeting[0]
        summary = (f"You can hit ~{rec.expected_fps} FPS at '{rec.preset}' "
                   f"({rec.resolution}, {rec.upscale}) while keeping "
                   f"{rec.quality_score}% visual quality. That's your best "
                   "quality-preserving setting for the target.")
    else:
        # nothing hits target+VRAM: return closest (fits VRAM, highest FPS)
        fits = [o for o in options if o.vram_ok] or options
        fits.sort(key=lambda o: o.expected_fps, reverse=True)
        rec = fits[0]
        gap = target_fps - rec.expected_fps
        summary = (f"Your {gkey.upper()} can't fully hit {target_fps} FPS on "
                   f"{game_key} at {res['label']}. Closest realistic setting: "
                   f"'{rec.preset}' (~{rec.expected_fps} FPS, {rec.upscale}). "
                   f"You'd be ~{gap} FPS short of target. Lower resolution to "
                   "1080p or accept ~{} FPS for max quality.".format(rec.expected_fps))

    return Plan(game=game_key, gpu=gkey or gpu, gpu_vram_gb=gpu_vram,
                target_fps=target_fps, recommended=rec, summary=summary,
                all_options=options)
