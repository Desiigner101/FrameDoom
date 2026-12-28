"""
FrameDoom - Windows performance tweak catalog for gamers.

This module is a KNOWLEDGE BASE, not an executor. It describes PC-level tweaks
a gamer can apply to claw back FPS or smooth out frametimes, and it is honest
about every one: each tweak carries a real COST or tradeoff, because a tweak
with no downside usually also has no effect. FrameDoom's whole premise is
trustworthy diagnosis, so we never sell a fix as free.

Why this lives separate from the analyzer:
  - The analyzer decides WHAT is wrong (the bottleneck verdict).
  - This module holds the library of POSSIBLE fixes, independent of any one
    machine, so the web UI can browse the full catalog and the recommender can
    map a verdict to the handful of tweaks that actually target it.

Why commands are stored as strings and never run:
  - Applying a registry or power-plan change is the user's decision, on their
    own machine, at their own risk. FrameDoom shows the exact command so an
    advanced user can copy it knowingly. A command string here is DATA. Nothing
    in this module executes anything, imports subprocess, or touches the system.

No heavy dependencies: stdlib + dataclasses only, so this imports instantly and
can be serialized to JSON for the PyWebView bridge via as_dict / all_as_dicts.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Tweak:
    """
    One performance tweak, described honestly.

    Frozen because the catalog is a constant library, not mutable state: a
    tweak's facts should never change at runtime, and frozen instances are
    safely shareable and hashable.

    Fields:
        id:          stable short slug, used by the recommender and the UI.
        title:       human-readable name shown in the UI.
        category:    grouping bucket ("Power", "Memory", "GPU", "System",
                     "In-Game") so the UI can section the list.
        description: plain-language explanation of what the tweak does.
        benefit:     what the user gains by applying it.
        cost:        the tradeoff or risk. ALWAYS populated: no free lunches.
        difficulty:  "Easy" | "Medium" | "Advanced", how much care it needs.
        applies_when: short note on when this tweak is most relevant, so a user
                     does not blindly apply a fix for a problem they do not have.
        command:     the actual command (PowerShell / registry), as a string,
                     or None when the tweak is a manual in-game / BIOS action.
                     NEVER executed by this module.
        reversible:  True if the change is easy to undo. Flags the few that are
                     not (BIOS toggles) so the UI can warn before suggesting.
    """

    id: str
    title: str
    category: str
    description: str
    benefit: str
    cost: str
    difficulty: str
    applies_when: str
    command: str | None
    reversible: bool


# ---------------------------------------------------------------------------
# The catalog. Research-grounded, kept honest: every entry states a real cost.
# Command strings are examples to copy by hand, not run from here.
# ---------------------------------------------------------------------------

TWEAKS: list[Tweak] = [
    Tweak(
        id="power_plan_high_performance",
        title="Power plan: High / Ultimate Performance",
        category="Power",
        description=(
            "Switch Windows from Balanced to the High Performance power plan "
            "(or the hidden Ultimate Performance plan). This stops Windows "
            "from parking CPU cores and down-clocking the CPU to save energy."
        ),
        benefit=(
            "CPU and GPU hold higher clock speeds and respond faster, which "
            "reduces micro-stutter and input latency in CPU-bound moments."
        ),
        cost=(
            "Higher power draw and more heat, since the CPU rarely idles down. "
            "On a laptop this noticeably shortens battery life and can raise "
            "fan noise and temperatures. Gains on desktops are usually small."
        ),
        difficulty="Easy",
        applies_when="When CPU-bound, or on laptops stuck in power-saving mode.",
        command="powercfg /setactive SCHEME_MIN",
        reversible=True,
    ),
    Tweak(
        id="pagefile_tuning",
        title="Pagefile / virtual memory tuning",
        category="Memory",
        description=(
            "The pagefile is disk space Windows uses as overflow when physical "
            "RAM fills up. The default, system-managed size grows on demand. "
            "You can instead set a fixed custom size (a common starting point "
            "is a minimum equal to your RAM and a maximum of 1.5x your RAM)."
        ),
        benefit=(
            "Prevents hard out-of-memory stutter and crashes when RAM plus the "
            "game's working set overflow, which matters on 8 or 16 GB systems "
            "running modern titles alongside a browser and Discord."
        ),
        cost=(
            "Uses real disk space (several GB or more). It does NOT help if the "
            "real limit is VRAM rather than system RAM, so do not expect FPS "
            "from it on a GPU-bound setup. Setting the maximum too small can "
            "cause games to crash with out-of-memory errors, so prefer "
            "system-managed unless you have a specific reason to pin it."
        ),
        difficulty="Medium",
        applies_when="When system RAM is the limit, not VRAM. Verify RAM use first.",
        command=(
            "SystemPropertiesAdvanced.exe  (Performance > Settings > "
            "Advanced > Virtual memory > Change)"
        ),
        reversible=True,
    ),
    Tweak(
        id="hags",
        title="Hardware-accelerated GPU scheduling (HAGS)",
        category="GPU",
        description=(
            "Lets the GPU manage its own video memory scheduling instead of the "
            "CPU driver doing it. Found under Settings > System > Display > "
            "Graphics > Change default graphics settings, and backed by a "
            "registry value."
        ),
        benefit=(
            "On modern GPUs it can shave a little latency and smooth frametimes, "
            "and it is required for some features like DLSS Frame Generation."
        ),
        cost=(
            "Results are inconsistent: on some CPU and driver combinations it "
            "does nothing, and on a few it makes stutter worse. It needs a "
            "reboot to take effect, and you should A/B test it rather than "
            "assume it helps."
        ),
        difficulty="Medium",
        applies_when="When GPU-bound on a recent GPU. Test before and after.",
        command=(
            'reg add "HKLM\\SYSTEM\\CurrentControlSet\\Control\\GraphicsDrivers" '
            "/v HwSchMode /t REG_DWORD /d 2 /f    (then reboot)"
        ),
        reversible=True,
    ),
    Tweak(
        id="game_mode",
        title="Windows Game Mode: ON",
        category="System",
        description=(
            "A Windows setting (Settings > Gaming > Game Mode) that tells the OS "
            "to prioritize the running game and hold back background work like "
            "Windows Update and driver installs while you play."
        ),
        benefit=(
            "Gives the game's process steadier access to the CPU and GPU, which "
            "can reduce random stutter from background tasks firing mid-session."
        ),
        cost=(
            "Impact is usually small, and on rare setups it has interfered with "
            "background apps or overlays. Low risk, worth leaving on by default."
        ),
        difficulty="Easy",
        applies_when="Always helpful as a safe default, especially when CPU-bound.",
        command=(
            'reg add "HKCU\\Software\\Microsoft\\GameBar" /v AutoGameModeEnabled '
            "/t REG_DWORD /d 1 /f"
        ),
        reversible=True,
    ),
    Tweak(
        id="disable_fullscreen_optimizations",
        title="Exclusive fullscreen / disable fullscreen optimizations",
        category="In-Game",
        description=(
            "Run the game in true exclusive fullscreen rather than borderless "
            "windowed, or turn off Windows 'fullscreen optimizations' on the "
            "game's .exe (right-click > Properties > Compatibility)."
        ),
        benefit=(
            "Gives the game direct control of the display pipeline, which lowers "
            "input latency and improves frame pacing, and lets variable refresh "
            "rate and some low-latency paths work properly."
        ),
        cost=(
            "Alt-tabbing out of exclusive fullscreen is slower and can flicker, "
            "and some overlays, screen capture tools and multi-monitor setups "
            "behave worse or stop drawing on top of the game."
        ),
        difficulty="Easy",
        applies_when="When chasing lower latency and smoother frametimes.",
        command=None,
        reversible=True,
    ),
    Tweak(
        id="nvidia_max_performance",
        title="NVIDIA: Prefer maximum performance + Low Latency Mode",
        category="GPU",
        description=(
            "In the NVIDIA Control Panel (Manage 3D settings), set Power "
            "management mode to 'Prefer maximum performance' and Low Latency "
            "Mode to On or Ultra for the game."
        ),
        benefit=(
            "Stops the GPU from down-clocking during lighter scenes, keeping "
            "clocks and frametimes steady, and Low Latency Mode trims the "
            "render queue to reduce input lag."
        ),
        cost=(
            "Higher idle and in-game power draw and more heat, because the GPU "
            "no longer drops to low-power states. Ultra low latency can slightly "
            "lower peak FPS in exchange for responsiveness."
        ),
        difficulty="Easy",
        applies_when="When GPU-bound, or when clocks bounce and cause stutter.",
        command=None,
        reversible=True,
    ),
    Tweak(
        id="close_background_apps",
        title="Close background apps and trim startup bloat",
        category="System",
        description=(
            "Shut down apps you are not using while gaming (browser tabs, "
            "Discord streams, launchers, RGB and monitoring suites) and disable "
            "unneeded startup entries in Task Manager's Startup tab."
        ),
        benefit=(
            "Frees CPU time and RAM for the game, which helps most on CPU-bound "
            "systems and on machines with 16 GB or less where RAM pressure "
            "causes stutter."
        ),
        cost=(
            "You lose whatever those apps do in the background, such as cloud "
            "file sync, chat notifications, cloud backups or hardware fan "
            "control, until you turn them back on."
        ),
        difficulty="Easy",
        applies_when="When CPU-bound or low on system RAM.",
        command="taskmgr  (Startup tab to disable; close apps manually)",
        reversible=True,
    ),
    Tweak(
        id="fps_cap_below_refresh",
        title="Cap in-game FPS just below monitor refresh",
        category="In-Game",
        description=(
            "Set an in-game or driver FPS limit a few frames below your "
            "monitor's refresh rate, for example 141 on a 144 Hz display. This "
            "pairs with G-Sync or FreeSync to stay inside the variable refresh "
            "window."
        ),
        benefit=(
            "Keeps variable refresh active instead of tearing or falling back "
            "to V-Sync, which gives more consistent frametimes and lower input "
            "lag than running uncapped."
        ),
        cost=(
            "You give up your highest raw FPS numbers on purpose. On a fixed "
            "refresh monitor with no VRR, the smoothing benefit is much smaller."
        ),
        difficulty="Easy",
        applies_when="When GPU-bound, or on any G-Sync / FreeSync display.",
        command=None,
        reversible=True,
    ),
    Tweak(
        id="lower_texture_quality",
        title="Lower texture quality (VRAM-limited systems)",
        category="In-Game",
        description=(
            "Drop the texture quality or texture pool setting one or two steps. "
            "Textures are the single biggest consumer of video memory, so this "
            "is the most direct lever on VRAM-limited cards like 8 GB GPUs."
        ),
        benefit=(
            "Frees VRAM so the game stops swapping assets over the PCIe bus, "
            "which removes the hitching and sudden stutter that a full VRAM "
            "buffer causes. Often the single most effective fix on 8 GB cards."
        ),
        cost=(
            "Textures look softer and less detailed up close. Unlike most "
            "settings, texture quality has little effect on raw FPS when you are "
            "NOT VRAM-limited, so only trade this detail away when VRAM is the "
            "real bottleneck."
        ),
        difficulty="Easy",
        applies_when="When VRAM-limited (VRAM near full). The top fix for 8 GB cards.",
        command=None,
        reversible=True,
    ),
    Tweak(
        id="resizable_bar",
        title="Resizable BAR / Smart Access Memory",
        category="System",
        description=(
            "A BIOS and driver feature that lets the CPU access the full GPU "
            "memory at once instead of in small windows. Enabled in BIOS as "
            "'Re-Size BAR' (NVIDIA) or 'Smart Access Memory' (AMD), usually "
            "alongside 'Above 4G Decoding'."
        ),
        benefit=(
            "On supported CPU, motherboard and GPU combinations it can add a "
            "few percent FPS in some titles at no visual cost."
        ),
        cost=(
            "Requires BIOS support and a BIOS change, which is riskier than a "
            "Windows setting and is harder to reverse mid-session. Results are "
            "mixed: some games gain, some are unchanged, and a few regress "
            "slightly, so benchmark before and after."
        ),
        difficulty="Advanced",
        applies_when="When VRAM-limited or GPU-bound on hardware that supports it.",
        command=None,
        reversible=False,
    ),
]


# ---------------------------------------------------------------------------
# Recommender: map a bottleneck verdict to the tweaks that actually target it.
# ---------------------------------------------------------------------------

# Tweaks that are safe, broadly useful defaults regardless of the verdict.
# We always append these so a user gets at least a couple of universal wins.
_UNIVERSAL_IDS: tuple[str, ...] = ("power_plan_high_performance", "game_mode")

# Verdict -> ordered tweak ids, most relevant first. Keys match the exact
# verdict strings produced by analyzer.py (Verdict enum values), so the two
# modules stay in lockstep. An unknown verdict falls back to the universals.
_VERDICT_MAP: dict[str, tuple[str, ...]] = {
    # 8 GB-card stutter: free VRAM first, then try the bandwidth feature.
    "VRAM-limited": (
        "pagefile_tuning",
        "lower_texture_quality",
        "resizable_bar",
    ),
    # GPU is the limiter: keep it fed and steady, cap to smooth frametimes.
    "GPU-bound": (
        "nvidia_max_performance",
        "hags",
        "fps_cap_below_refresh",
    ),
    # CPU is the limiter: raise clocks and take work off the CPU.
    "CPU-bound": (
        "power_plan_high_performance",
        "close_background_apps",
        "game_mode",
    ),
    # Heat is throttling clocks: the honest note is that performance tweaks
    # add heat, so pair any power tweak with reducing background load.
    "Thermal-throttling": (
        "close_background_apps",
        "power_plan_high_performance",
    ),
    # Nothing is wrong: offer only the safe defaults, no aggressive changes.
    "Balanced / healthy": (),
}


def recommend_tweaks(bottleneck: str) -> list[Tweak]:
    """
    Return the most relevant tweaks for a bottleneck verdict, most relevant
    first, with a couple of universally-good tweaks always included.

    Why this shape: the analyzer hands us a verdict string, and the UI wants a
    short, ordered, de-duplicated shortlist rather than the whole catalog. We
    look the verdict up in _VERDICT_MAP, then append the universal defaults,
    skipping any id already present so no tweak is shown twice and the
    verdict-specific ones keep their priority at the top.

    An unknown or empty verdict degrades gracefully to just the universals,
    so a new analyzer verdict can never crash the UI.
    """
    by_id = {t.id: t for t in TWEAKS}

    ordered_ids: list[str] = []
    for tweak_id in _VERDICT_MAP.get(bottleneck, ()):
        if tweak_id not in ordered_ids:
            ordered_ids.append(tweak_id)
    for tweak_id in _UNIVERSAL_IDS:
        if tweak_id not in ordered_ids:
            ordered_ids.append(tweak_id)

    # Resolve ids to Tweak objects, skipping any id that is not in the catalog
    # (defensive: a typo in the map should drop that entry, not raise).
    return [by_id[tid] for tid in ordered_ids if tid in by_id]


# ---------------------------------------------------------------------------
# Serialization helpers for the PyWebView bridge (Tweak -> plain dict -> JSON).
# ---------------------------------------------------------------------------

def as_dict(tweak: Tweak) -> dict:
    """
    Convert a single Tweak to a plain JSON-serializable dict.

    We spell the fields out by hand rather than use dataclasses.asdict so the
    key set stays an explicit, stable contract for the web UI: adding a field
    to the dataclass will not silently leak into the JSON payload until we
    decide to expose it here.
    """
    return {
        "id": tweak.id,
        "title": tweak.title,
        "category": tweak.category,
        "description": tweak.description,
        "benefit": tweak.benefit,
        "cost": tweak.cost,
        "difficulty": tweak.difficulty,
        "applies_when": tweak.applies_when,
        "command": tweak.command,
        "reversible": tweak.reversible,
    }


def all_as_dicts() -> list[dict]:
    """Serialize the entire catalog, preserving catalog order, for the UI."""
    return [as_dict(t) for t in TWEAKS]
