"""
Clock2Q+: a correlation-window-aware clock replacement policy.

Based on "Clock2Q+: A Simple and Efficient Replacement Algorithm for
Metadata Cache in VMware vSAN" (PVLDB 19(12), 2026).
"""
from collections import OrderedDict
from typing import Any, List, Optional, Set, Tuple

from .base import CachePolicy


class Clock2QCache(CachePolicy):
    def __init__(self, capacity: int):
        super().__init__(capacity, name="Clock2Q+")
        self._update_thresholds(capacity)

        # Ordered dictionaries represent FIFO queues; values are reference bits.
        self.small: OrderedDict[Any, int] = OrderedDict()
        self.main: OrderedDict[Any, int] = OrderedDict()
        self.ghost: OrderedDict[Any, None] = OrderedDict()
        self._correlation_window: OrderedDict[Any, None] = OrderedDict()

        # Dirty-page awareness (PVLDB '26 production Clock2Q+)
        self.dirty_pages: Set[Any] = set()
        self.dirty_evictions: int = 0
        self.clean_evictions: int = 0
        self.evicted_events: List[Tuple[Any, bool]] = []

    def _update_thresholds(self, capacity: int) -> None:
        self.capacity = capacity
        self.small_capacity = max(1, int(capacity * 0.10))
        self.main_capacity = capacity - self.small_capacity
        self.ghost_capacity = max(1, int(capacity * 0.50))
        self.correlation_window = min(
            self.small_capacity,
            int(capacity * 0.05),
        )

    def mark_dirty(self, page_id: Any) -> None:
        """Mark a resident page as dirty (modified in RAM, pending disk flush)."""
        if page_id in self:
            self.dirty_pages.add(page_id)

    def mark_clean(self, page_id: Any) -> None:
        """Mark a page as clean after writeback to backing storage."""
        self.dirty_pages.discard(page_id)

    def is_dirty(self, page_id: Any) -> bool:
        return page_id in self.dirty_pages

    def _remember_ghost(self, page_id: Any) -> None:
        self.ghost.pop(page_id, None)
        self.ghost[page_id] = None
        while len(self.ghost) > self.ghost_capacity:
            self.ghost.popitem(last=False)

    def _add_to_small(self, page_id: Any) -> None:
        self.small[page_id] = 0
        if self.correlation_window:
            self._correlation_window[page_id] = None
            while len(self._correlation_window) > self.correlation_window:
                self._correlation_window.popitem(last=False)

    def _record_eviction(self, page_id: Any) -> None:
        was_dirty = page_id in self.dirty_pages
        if was_dirty:
            self.dirty_pages.discard(page_id)
            self.dirty_evictions += 1
        else:
            self.clean_evictions += 1
        self.evicted_events.append((page_id, was_dirty))
        self._remember_ghost(page_id)

    def _evict_main(self) -> None:
        deferred_dirty: Set[Any] = set()
        while self.main:
            page_id, reference_bit = self.main.popitem(last=False)
            if reference_bit:
                self.main[page_id] = 0
            elif page_id in self.dirty_pages and page_id not in deferred_dirty and len(self.main) > 0:
                # Dirty-page-aware grace: prefer evicting clean unreferenced pages first
                deferred_dirty.add(page_id)
                self.main[page_id] = 0
            else:
                self._record_eviction(page_id)
                return

    def _evict_small(self) -> None:
        page_id, reference_bit = self.small.popitem(last=False)
        self._correlation_window.pop(page_id, None)

        if reference_bit and self.main_capacity:
            if len(self.main) >= self.main_capacity:
                self._evict_main()
            self.main[page_id] = 0
        else:
            self._record_eviction(page_id)

    def _make_room_for_small(self) -> None:
        if len(self.small) >= self.small_capacity:
            self._evict_small()
        if len(self) < self.capacity:
            return
        if self.main:
            self._evict_main()
        elif self.small:
            self._evict_small()

    def _make_room_for_main(self) -> None:
        while len(self) >= self.capacity:
            if self.main:
                self._evict_main()
            elif self.small:
                self._evict_small()
            else:
                break

        while self.main_capacity and len(self.main) >= self.main_capacity:
            self._evict_main()

    def access(self, page_id: Any) -> bool:
        self.requests += 1

        if page_id in self.small:
            if page_id not in self._correlation_window:
                self.small[page_id] = 1
            self.hits += 1
            return True

        if page_id in self.main:
            self.main[page_id] = 1
            self.hits += 1
            return True

        self.misses += 1
        if page_id in self.ghost:
            del self.ghost[page_id]
            if self.main_capacity:
                self._make_room_for_main()
                self.main[page_id] = 0
                return False

        self._make_room_for_small()
        self._add_to_small(page_id)
        return False

    def resize(self, new_capacity: int) -> List[Tuple[Any, bool]]:
        """Dynamically resize cache capacity and return evicted (page_id, was_dirty) pairs."""
        if new_capacity <= 0:
            raise ValueError(f"Capacity must be positive, got {new_capacity}")
        self.evicted_events.clear()
        self._update_thresholds(new_capacity)
        while len(self) > self.capacity:
            if self.small and len(self.small) > self.small_capacity:
                self._evict_small()
            elif self.main:
                self._evict_main()
            elif self.small:
                self._evict_small()
            else:
                break
        while len(self.ghost) > self.ghost_capacity:
            self.ghost.popitem(last=False)
        while len(self._correlation_window) > self.correlation_window:
            self._correlation_window.popitem(last=False)
        return list(self.evicted_events)

    def pop_evicted_events(self) -> List[Tuple[Any, bool]]:
        """Retrieve and clear recorded eviction events since last pop."""
        events = list(self.evicted_events)
        self.evicted_events.clear()
        return events

    def __contains__(self, page_id: Any) -> bool:
        return page_id in self.small or page_id in self.main

    def __len__(self) -> int:
        return len(self.small) + len(self.main)
