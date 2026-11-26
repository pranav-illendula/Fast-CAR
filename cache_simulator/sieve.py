"""
SIEVE: is simpler than LRU, an efficient turn-key eviction algorithm.

Based on Yazhuo Zhang et al., "SIEVE is Simpler than LRU: an Efficient
Turn-Key Eviction Algorithm for Web Caches" (USENIX NSDI '24).
"""
from dataclasses import dataclass
from typing import Any, Dict, Iterator, Optional, Tuple

from .base import CachePolicy


@dataclass
class _SieveNode:
    page_id: Any
    visited: bool = False
    prev: Optional["_SieveNode"] = None
    next: Optional["_SieveNode"] = None


class SIEVECache(CachePolicy):
    """Single-queue FIFO with a lazy-promotion eviction hand."""

    def __init__(self, capacity: int):
        super().__init__(capacity, name="SIEVE")
        self._nodes: Dict[Any, _SieveNode] = {}
        self._head: Optional[_SieveNode] = None
        self._tail: Optional[_SieveNode] = None
        self._hand: Optional[_SieveNode] = None
        self.last_evicted: Optional[Any] = None

    def _insert_head(self, node: _SieveNode) -> None:
        node.prev = None
        node.next = self._head
        if self._head is not None:
            self._head.prev = node
        self._head = node
        if self._tail is None:
            self._tail = node

    def _remove_node(self, node: _SieveNode) -> None:
        if node.prev is not None:
            node.prev.next = node.next
        else:
            self._head = node.next

        if node.next is not None:
            node.next.prev = node.prev
        else:
            self._tail = node.prev

        node.prev = None
        node.next = None

    def evict_one(self) -> Optional[Any]:
        """Evict a single victim using the SIEVE hand and return its page_id."""
        if not self._nodes:
            return None

        obj = self._hand if self._hand is not None else self._tail
        while obj is not None and obj.visited:
            obj.visited = False
            obj = obj.prev if obj.prev is not None else self._tail

        if obj is None:
            return None

        self._hand = obj.prev
        self._remove_node(obj)
        del self._nodes[obj.page_id]
        self.last_evicted = obj.page_id
        return obj.page_id

    def access(self, page_id: Any) -> bool:
        self.requests += 1
        self.last_evicted = None

        node = self._nodes.get(page_id)
        if node is not None:
            node.visited = True
            self.hits += 1
            return True

        self.misses += 1
        while len(self._nodes) >= self.capacity:
            self.evict_one()

        new_node = _SieveNode(page_id=page_id, visited=False)
        self._insert_head(new_node)
        self._nodes[page_id] = new_node
        return False

    def resize(self, new_capacity: int) -> list:
        """Dynamically resize cache capacity, returning evicted page IDs."""
        if new_capacity <= 0:
            raise ValueError(f"Capacity must be positive, got {new_capacity}")
        self.capacity = new_capacity
        evicted = []
        while len(self._nodes) > self.capacity:
            victim = self.evict_one()
            if victim is None:
                break
            evicted.append(victim)
        return evicted

    def iter_queue(self) -> Iterator[Tuple[Any, bool, bool]]:
        """Yield (page_id, visited, is_hand) from head to tail."""
        curr = self._head
        while curr is not None:
            yield (curr.page_id, curr.visited, curr is self._hand)
            curr = curr.next

    def __contains__(self, page_id: Any) -> bool:
        return page_id in self._nodes

    def __len__(self) -> int:
        return len(self._nodes)
