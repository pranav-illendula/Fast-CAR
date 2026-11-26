"""
Unit and integration tests for OSBlockCache, MemoryPressureAdapter,
and industrial trace parsers (SNIA IOTTA / LibCacheSim).
"""
import tempfile
import unittest
from pathlib import Path

from cache_simulator.traces import stream_industrial_trace
from os_engine import MemoryPressureAdapter, OSBlockCache, OSMemoryMonitor, PAGE_SIZE


class TestOSEngineAndTraces(unittest.TestCase):
    def test_os_block_cache_real_io_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            backing = Path(tmpdir) / "disk.img"
            payload_a = b"A" * PAGE_SIZE
            payload_b = b"B" * PAGE_SIZE
            payload_c = b"C" * PAGE_SIZE

            # Capacity = 2 pages with SIEVE; writing 3 pages forces dirty eviction + fsync
            with OSBlockCache(backing, capacity_pages=2, policy_name="SIEVE") as cache:
                cache.write_block(0, payload_a)
                cache.write_block(1, payload_b)
                cache.write_block(2, payload_c)

                stats = cache.telemetry()
                self.assertEqual(stats["resident_pages"], 2)
                self.assertGreaterEqual(stats["dirty_writebacks"], 1)
                self.assertGreaterEqual(stats["fsync_calls"], 1)

            # Reopen fresh cache on same disk file with Clock2Q+ and verify all blocks persisted
            with OSBlockCache(backing, capacity_pages=10, policy_name="Clock2Q+") as cache2:
                self.assertEqual(cache2.read_block(0), payload_a)
                self.assertEqual(cache2.read_block(1), payload_b)
                self.assertEqual(cache2.read_block(2), payload_c)
                self.assertEqual(cache2.telemetry()["disk_reads"], 3)

    def test_memory_pressure_adapter_shrinks_and_expands(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            backing = Path(tmpdir) / "pressure.img"
            monitor = OSMemoryMonitor()
            snap = monitor.snapshot()
            self.assertGreater(snap["total_ram_gb"], 0.0)
            self.assertGreater(snap["process_rss_mb"], 0.0)

            with OSBlockCache(backing, capacity_pages=16, policy_name="SIEVE") as cache:
                for blk in range(16):
                    cache.write_block(blk, b"X" * 64)

                adapter = MemoryPressureAdapter(
                    cache,
                    min_capacity=4,
                    max_capacity=32,
                    high_pressure_pct=85.0,
                    low_pressure_pct=65.0,
                    monitor=monitor,
                )

                # Simulate high OS memory pressure -> should shrink and flush dirty pages
                ev_shrink = adapter.check_and_adapt(simulated_ram_used_pct=92.0)
                self.assertEqual(ev_shrink["action"], "shrink")
                self.assertLess(ev_shrink["new_capacity"], 16)
                self.assertGreaterEqual(ev_shrink["flushed_dirty_pages"], 1)

                # Simulate low OS memory pressure -> should expand
                ev_expand = adapter.check_and_adapt(simulated_ram_used_pct=40.0)
                self.assertEqual(ev_expand["action"], "expand")
                self.assertGreater(ev_expand["new_capacity"], ev_shrink["new_capacity"])

    def test_industrial_trace_parsers(self):
        msr_lines = [
            "Timestamp,Hostname,DiskNumber,Type,Offset,Size,ResponseTime",
            "128166372002016582,usr,0,Read,8192,8192,15",
            "128166372002020000,usr,0,Write,16384,4096,22",
        ]
        msr_reqs = list(stream_industrial_trace(msr_lines, trace_format="auto"))
        # 8192 bytes at offset 8192 spans blocks 2 and 3; 4096 at 16384 is block 4
        self.assertEqual([r.block_id for r in msr_reqs], [2, 3, 4])
        self.assertEqual([r.is_write for r in msr_reqs], [False, False, True])

        lcs_lines = [
            "1.0, 101, 4096, read",
            "2.0, 102, 1024, write",
        ]
        lcs_reqs = list(stream_industrial_trace(lcs_lines, trace_format="auto"))
        self.assertEqual([r.block_id for r in lcs_reqs], [101, 102])
        self.assertEqual([r.is_write for r in lcs_reqs], [False, True])


if __name__ == "__main__":
    unittest.main()
