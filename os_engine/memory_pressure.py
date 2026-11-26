"""
OS System Telemetry and Adaptive Memory Pressure Integration using psutil.

Monitors host OS physical RAM usage, process RSS/working set, and OS page faults,
and dynamically shrinks or expands an OSBlockCache buffer pool in response to
system memory pressure.
"""
import os
from typing import Any, Dict, Optional

import psutil

from .block_cache import OSBlockCache


class OSMemoryMonitor:
    """Reads live host OS memory and process telemetry via psutil."""

    def __init__(self, pid: Optional[int] = None):
        self._process = psutil.Process(pid or os.getpid())

    def snapshot(self) -> Dict[str, Any]:
        vm = psutil.virtual_memory()
        mem_info = self._process.memory_info()
        page_faults = getattr(mem_info, "num_page_faults", None)
        return {
            "total_ram_gb": round(vm.total / (1024**3), 2),
            "available_ram_gb": round(vm.available / (1024**3), 2),
            "ram_used_percent": float(vm.percent),
            "process_rss_mb": round(mem_info.rss / (1024**2), 2),
            "process_vms_mb": round(mem_info.vms / (1024**2), 2),
            "page_faults": page_faults,
        }


class MemoryPressureAdapter:
    """Dynamically resizes an OSBlockCache based on host OS memory pressure."""

    def __init__(
        self,
        cache: OSBlockCache,
        min_capacity: int = 8,
        max_capacity: int = 512,
        high_pressure_pct: float = 85.0,
        low_pressure_pct: float = 65.0,
        step_fraction: float = 0.25,
        monitor: Optional[OSMemoryMonitor] = None,
    ):
        if min_capacity <= 0 or min_capacity > max_capacity:
            raise ValueError("Invalid min_capacity/max_capacity bounds")
        self.cache = cache
        self.min_capacity = min_capacity
        self.max_capacity = max_capacity
        self.high_pressure_pct = high_pressure_pct
        self.low_pressure_pct = low_pressure_pct
        self.step_fraction = step_fraction
        self.monitor = monitor or OSMemoryMonitor()
        self.history: list = []

    def check_and_adapt(
        self, simulated_ram_used_pct: Optional[float] = None
    ) -> Dict[str, Any]:
        """
        Evaluate OS memory pressure and resize the buffer pool if needed.
        Pass `simulated_ram_used_pct` to test threshold reactions deterministically.
        """
        snap = self.monitor.snapshot()
        ram_pct = (
            float(simulated_ram_used_pct)
            if simulated_ram_used_pct is not None
            else snap["ram_used_percent"]
        )
        old_cap = self.cache.policy.capacity
        new_cap = old_cap
        action = "steady"
        flushed = 0

        if ram_pct >= self.high_pressure_pct and old_cap > self.min_capacity:
            shrink_by = max(1, int(old_cap * self.step_fraction))
            new_cap = max(self.min_capacity, old_cap - shrink_by)
            flushed = self.cache.resize_capacity(new_cap)
            action = "shrink"
        elif ram_pct <= self.low_pressure_pct and old_cap < self.max_capacity:
            grow_by = max(1, int(old_cap * self.step_fraction))
            new_cap = min(self.max_capacity, old_cap + grow_by)
            flushed = self.cache.resize_capacity(new_cap)
            action = "expand"

        event = {
            "action": action,
            "ram_used_percent": ram_pct,
            "old_capacity": old_cap,
            "new_capacity": new_cap,
            "flushed_dirty_pages": flushed,
            "snapshot": snap,
        }
        self.history.append(event)
        return event
