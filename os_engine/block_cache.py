"""
Real OS Page Buffer Cache backed by physical disk files and 4KB page frames.

Unlike pure simulation, OSBlockCache allocates real 4096-byte memory buffers,
executes OS-level file reads/writes via os.open/os.lseek/os.read/os.write,
tracks dirty pages, and performs real os.fsync() writebacks upon eviction
or flush.
"""
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Set, Union

from cache_simulator import (
    ARCCache,
    CARCache,
    CARTCache,
    Clock2QCache,
    ClockCache,
    LRUCache,
    S3FIFOCache,
    SIEVECache,
)

PAGE_SIZE = 4096  # Standard OS 4KB page frame size

_OS_OPEN_FLAGS = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)

_POLICY_MAP = {
    "LRU": LRUCache,
    "CLOCK": ClockCache,
    "ARC": ARCCache,
    "CAR": CARCache,
    "CART": CARTCache,
    "S3-FIFO": S3FIFOCache,
    "Clock2Q+": Clock2QCache,
    "SIEVE": SIEVECache,
}


def _policy_resident_keys(policy: Any) -> Set[Any]:
    """Extract the current resident page IDs from any CachePolicy instance."""
    if isinstance(policy, LRUCache):
        return set(policy._cache)
    if isinstance(policy, ClockCache):
        return set(policy._page_to_index)
    if isinstance(policy, (ARCCache, CARCache, CARTCache)):
        return set(policy.T1) | set(policy.T2)
    if isinstance(policy, (Clock2QCache, S3FIFOCache)):
        return set(policy.small) | set(policy.main)
    if isinstance(policy, SIEVECache):
        return set(policy._nodes)
    raise TypeError(f"Unsupported cache policy: {type(policy).__name__}")


class OSBlockCache:
    """Thread-safe 4KB OS page buffer pool with dirty writeback and fsync."""

    def __init__(
        self,
        backing_file: Union[str, Path],
        capacity_pages: int = 64,
        policy_name: str = "Clock2Q+",
        flush_interval_s: float = 0.0,
    ):
        if capacity_pages <= 0:
            raise ValueError(f"capacity_pages must be positive, got {capacity_pages}")
        if policy_name not in _POLICY_MAP:
            raise ValueError(
                f"Unknown policy {policy_name!r}. Choose from {list(_POLICY_MAP)}"
            )

        self.backing_file = Path(backing_file)
        self.backing_file.parent.mkdir(parents=True, exist_ok=True)
        self.policy_name = policy_name
        self.policy = _POLICY_MAP[policy_name](capacity_pages)

        self._lock = threading.RLock()
        self._fd: Optional[int] = os.open(str(self.backing_file), _OS_OPEN_FLAGS, 0o666)
        self._frames: Dict[int, bytearray] = {}
        self._dirty: Set[int] = set()

        # Real OS I/O telemetry
        self.disk_reads: int = 0
        self.disk_writes: int = 0
        self.dirty_writebacks: int = 0
        self.fsync_calls: int = 0
        self.logical_writes: int = 0
        self._read_latencies_ms: Deque[float] = deque(maxlen=500)
        self._write_latencies_ms: Deque[float] = deque(maxlen=500)
        self._flush_latencies_ms: Deque[float] = deque(maxlen=200)
        self.recent_io_events: Deque[Dict[str, Any]] = deque(maxlen=200)

        # Optional background dirty-page flusher daemon (like Linux pdflush/kswapd)
        self._stop_event = threading.Event()
        self._flusher_thread: Optional[threading.Thread] = None
        if flush_interval_s > 0.0:
            self._flusher_thread = threading.Thread(
                target=self._background_flush_loop,
                args=(flush_interval_s,),
                daemon=True,
                name="OSBlockCache-Flusher",
            )
            self._flusher_thread.start()

    def _background_flush_loop(self, interval_s: float) -> None:
        while not self._stop_event.wait(interval_s):
            try:
                self.flush()
            except OSError:
                break

    def _read_page_from_disk(self, block_id: int) -> bytearray:
        if self._fd is None:
            raise RuntimeError("OSBlockCache is closed")
        os.lseek(self._fd, block_id * PAGE_SIZE, os.SEEK_SET)
        raw = os.read(self._fd, PAGE_SIZE)
        self.disk_reads += 1
        frame = bytearray(PAGE_SIZE)
        if raw:
            frame[: len(raw)] = raw
        return frame

    def _write_page_to_disk(self, block_id: int, frame: bytearray, sync: bool = True) -> None:
        if self._fd is None:
            raise RuntimeError("OSBlockCache is closed")
        t0 = time.perf_counter()
        os.lseek(self._fd, block_id * PAGE_SIZE, os.SEEK_SET)
        os.write(self._fd, bytes(frame))
        self.disk_writes += 1
        if sync:
            os.fsync(self._fd)
            self.fsync_calls += 1
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self._flush_latencies_ms.append(elapsed_ms)

    def _reconcile_evictions(self) -> int:
        """Flush and drop any frames no longer resident in the replacement policy."""
        resident = _policy_resident_keys(self.policy)
        evicted_ids = [bid for bid in list(self._frames) if bid not in resident]
        flushed = 0
        for victim_id in evicted_ids:
            frame = self._frames.pop(victim_id)
            if victim_id in self._dirty:
                self._write_page_to_disk(victim_id, frame, sync=True)
                self._dirty.discard(victim_id)
                self.dirty_writebacks += 1
                flushed += 1
                self.recent_io_events.append(
                    {
                        "op": "EVICT_WRITEBACK",
                        "block_id": victim_id,
                        "dirty": True,
                        "timestamp": time.time(),
                    }
                )
            else:
                self.recent_io_events.append(
                    {
                        "op": "EVICT_CLEAN",
                        "block_id": victim_id,
                        "dirty": False,
                        "timestamp": time.time(),
                    }
                )
        return flushed

    def read_block(self, block_id: int) -> bytes:
        """Read a 4KB block via the OS buffer pool (loads from disk on miss)."""
        if block_id < 0:
            raise ValueError(f"block_id must be non-negative, got {block_id}")

        with self._lock:
            t0 = time.perf_counter()
            is_hit = self.policy.access(block_id)
            self._reconcile_evictions()

            if is_hit and block_id in self._frames:
                data = bytes(self._frames[block_id])
            else:
                frame = self._read_page_from_disk(block_id)
                self._frames[block_id] = frame
                data = bytes(frame)

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self._read_latencies_ms.append(elapsed_ms)
            self.recent_io_events.append(
                {
                    "op": "READ",
                    "block_id": block_id,
                    "hit": is_hit,
                    "latency_ms": round(elapsed_ms, 4),
                    "timestamp": time.time(),
                }
            )
            return data

    def write_block(
        self, block_id: int, data: bytes, offset_in_page: int = 0
    ) -> None:
        """Write bytes into a 4KB block in RAM and mark the page dirty."""
        if block_id < 0:
            raise ValueError(f"block_id must be non-negative, got {block_id}")
        if offset_in_page < 0 or offset_in_page + len(data) > PAGE_SIZE:
            raise ValueError(
                f"Write of {len(data)} bytes at offset {offset_in_page} exceeds PAGE_SIZE={PAGE_SIZE}"
            )

        with self._lock:
            t0 = time.perf_counter()
            self.logical_writes += 1
            is_hit = self.policy.access(block_id)
            self._reconcile_evictions()

            if block_id not in self._frames:
                if offset_in_page == 0 and len(data) == PAGE_SIZE:
                    frame = bytearray(PAGE_SIZE)
                else:
                    frame = self._read_page_from_disk(block_id)
                self._frames[block_id] = frame
            else:
                frame = self._frames[block_id]

            frame[offset_in_page : offset_in_page + len(data)] = data
            self._dirty.add(block_id)
            if hasattr(self.policy, "mark_dirty"):
                self.policy.mark_dirty(block_id)

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self._write_latencies_ms.append(elapsed_ms)
            self.recent_io_events.append(
                {
                    "op": "WRITE",
                    "block_id": block_id,
                    "hit": is_hit,
                    "latency_ms": round(elapsed_ms, 4),
                    "timestamp": time.time(),
                }
            )

    def flush(self) -> int:
        """Flush all dirty pages to the backing file and issue a single os.fsync()."""
        with self._lock:
            if self._fd is None or not self._dirty:
                return 0
            dirty_ids = sorted(self._dirty)
            t0 = time.perf_counter()
            for bid in dirty_ids:
                frame = self._frames.get(bid)
                if frame is not None:
                    self._write_page_to_disk(bid, frame, sync=False)
                if hasattr(self.policy, "mark_clean"):
                    self.policy.mark_clean(bid)
            os.fsync(self._fd)
            self.fsync_calls += 1
            self._dirty.clear()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self._flush_latencies_ms.append(elapsed_ms)
            return len(dirty_ids)

    def resize_capacity(self, new_capacity: int) -> int:
        """
        Resize buffer pool capacity dynamically (e.g. under OS memory pressure).
        Returns number of dirty pages flushed during shrink.
        """
        if new_capacity <= 0:
            raise ValueError(f"new_capacity must be positive, got {new_capacity}")

        with self._lock:
            if hasattr(self.policy, "resize"):
                self.policy.resize(new_capacity)
                return self._reconcile_evictions()

            # Fallback for policies without a native resize(): rebuild with kept pages
            old_keys = list(self._frames.keys())
            new_policy = _POLICY_MAP[self.policy_name](new_capacity)
            new_policy.hits = self.policy.hits
            new_policy.misses = self.policy.misses
            new_policy.requests = self.policy.requests
            self.policy = new_policy
            keep_count = min(len(old_keys), new_capacity)
            for bid in old_keys[-keep_count:]:
                self.policy.access(bid)
            # Restore stats to before replay
            self.policy.hits = new_policy.hits - keep_count
            self.policy.misses = new_policy.misses
            self.policy.requests = new_policy.requests - keep_count
            return self._reconcile_evictions()

    def telemetry(self) -> Dict[str, Any]:
        """Return live OS buffer pool and disk I/O telemetry."""
        with self._lock:
            avg_read_ms = (
                sum(self._read_latencies_ms) / len(self._read_latencies_ms)
                if self._read_latencies_ms
                else 0.0
            )
            avg_write_ms = (
                sum(self._write_latencies_ms) / len(self._write_latencies_ms)
                if self._write_latencies_ms
                else 0.0
            )
            avg_flush_ms = (
                sum(self._flush_latencies_ms) / len(self._flush_latencies_ms)
                if self._flush_latencies_ms
                else 0.0
            )
            waf = (
                self.disk_writes / self.logical_writes
                if self.logical_writes > 0
                else 0.0
            )
            return {
                "policy": self.policy_name,
                "backing_file": str(self.backing_file),
                "capacity_pages": self.policy.capacity,
                "resident_pages": len(self._frames),
                "resident_bytes": len(self._frames) * PAGE_SIZE,
                "dirty_pages": len(self._dirty),
                "requests": self.policy.requests,
                "hits": self.policy.hits,
                "misses": self.policy.misses,
                "hit_ratio": self.policy.hit_ratio,
                "disk_reads": self.disk_reads,
                "disk_writes": self.disk_writes,
                "dirty_writebacks": self.dirty_writebacks,
                "fsync_calls": self.fsync_calls,
                "logical_writes": self.logical_writes,
                "write_amplification": round(waf, 3),
                "avg_read_latency_ms": round(avg_read_ms, 4),
                "avg_write_latency_ms": round(avg_write_ms, 4),
                "avg_flush_latency_ms": round(avg_flush_ms, 4),
                "recent_io_events": list(self.recent_io_events),
            }

    def close(self) -> None:
        self._stop_event.set()
        if self._flusher_thread is not None and self._flusher_thread.is_alive():
            self._flusher_thread.join(timeout=2.0)
        with self._lock:
            if self._fd is not None:
                try:
                    self.flush()
                finally:
                    os.close(self._fd)
                    self._fd = None

    def __enter__(self) -> "OSBlockCache":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
