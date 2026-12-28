"""
FrameDoom - lightweight hardware + performance monitor.

Design rule #1: this tool must NOT hurt the performance it measures.
So we:
  - read existing OS / driver counters (NVML, psutil), we never render or
    hook the game,
  - poll on a slow interval (default 1.0s), not per-frame,
  - do zero heavy compute in the hot path.

Typical cost: well under 1-2% of one CPU core, ~0% GPU.

NVML (NVIDIA Management Library) is the same API nvidia-smi uses. We only
read from it, so the overhead is a handful of microseconds per sample.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass

import psutil

try:
    import pynvml  # nvidia-ml-py
    _NVML_AVAILABLE = True
except ImportError:  # pragma: no cover - environment dependent
    _NVML_AVAILABLE = False


@dataclass
class Sample:
    """One point-in-time snapshot of system + GPU state."""
    ts: float                     # unix timestamp
    cpu_pct: float                # overall CPU utilisation %
    ram_used_gb: float
    ram_total_gb: float
    gpu_name: str | None = None
    gpu_util_pct: float | None = None       # GPU core utilisation %
    vram_used_gb: float | None = None
    vram_total_gb: float | None = None
    gpu_temp_c: float | None = None
    gpu_power_w: float | None = None
    gpu_clock_mhz: float | None = None

    @property
    def vram_pct(self) -> float | None:
        if self.vram_used_gb is None or not self.vram_total_gb:
            return None
        return 100.0 * self.vram_used_gb / self.vram_total_gb

    def as_dict(self) -> dict:
        d = asdict(self)
        d["vram_pct"] = self.vram_pct
        return d


class HardwareMonitor:
    """
    Lightweight sampler. Call .sample() on your own cadence, or use
    .stream(interval) to yield samples forever.

    Usage:
        mon = HardwareMonitor()
        s = mon.sample()
        print(s.vram_pct)
        mon.close()
    """

    def __init__(self) -> None:
        self._gb = 1024 ** 3
        self._nvml_ready = False
        self._handle = None
        self._gpu_name: str | None = None

        # prime psutil's cpu_percent (first call returns 0.0)
        psutil.cpu_percent(interval=None)

        if _NVML_AVAILABLE:
            try:
                pynvml.nvmlInit()
                # device 0 = primary GPU; multi-GPU support can come later
                self._handle = pynvml.nvmlDeviceGetHandleByIndex(0)
                name = pynvml.nvmlDeviceGetName(self._handle)
                self._gpu_name = name.decode() if isinstance(name, bytes) else name
                self._nvml_ready = True
            except Exception:
                # no NVIDIA GPU / driver mismatch -> degrade gracefully to
                # CPU/RAM only. FrameDoom still works, just without GPU detail.
                self._nvml_ready = False

    @property
    def has_gpu(self) -> bool:
        return self._nvml_ready

    def sample(self) -> Sample:
        """Grab one cheap snapshot. Non-blocking."""
        vm = psutil.virtual_memory()
        s = Sample(
            ts=time.time(),
            cpu_pct=psutil.cpu_percent(interval=None),
            ram_used_gb=round(vm.used / self._gb, 2),
            ram_total_gb=round(vm.total / self._gb, 2),
            gpu_name=self._gpu_name,
        )

        if self._nvml_ready and self._handle is not None:
            try:
                util = pynvml.nvmlDeviceGetUtilizationRates(self._handle)
                mem = pynvml.nvmlDeviceGetMemoryInfo(self._handle)
                s.gpu_util_pct = float(util.gpu)
                s.vram_used_gb = round(mem.used / self._gb, 2)
                s.vram_total_gb = round(mem.total / self._gb, 2)
                # these can raise on some cards; guard each
                s.gpu_temp_c = _safe(
                    lambda: float(pynvml.nvmlDeviceGetTemperature(
                        self._handle, pynvml.NVML_TEMPERATURE_GPU))
                )
                s.gpu_power_w = _safe(
                    lambda: pynvml.nvmlDeviceGetPowerUsage(self._handle) / 1000.0
                )
                s.gpu_clock_mhz = _safe(
                    lambda: float(pynvml.nvmlDeviceGetClockInfo(
                        self._handle, pynvml.NVML_CLOCK_GRAPHICS))
                )
            except Exception:
                # transient read failure: keep CPU/RAM data, drop GPU this tick
                pass

        return s

    def stream(self, interval: float = 1.0):
        """Yield a Sample every `interval` seconds, forever."""
        while True:
            yield self.sample()
            time.sleep(interval)

    def close(self) -> None:
        if self._nvml_ready:
            try:
                pynvml.nvmlShutdown()
            except Exception:
                pass
            self._nvml_ready = False


def _safe(fn):
    try:
        return fn()
    except Exception:
        return None
