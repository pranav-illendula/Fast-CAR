"""
Streaming industrial storage trace parsers for SNIA IOTTA (MSR Cambridge)
and LibCacheSim formats.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, List, Optional, Union


@dataclass(frozen=True)
class TraceRequest:
    timestamp: float
    block_id: int
    is_write: bool = False
    size_bytes: int = 4096


def _expand_byte_range(
    timestamp: float,
    offset: int,
    size: int,
    is_write: bool,
    block_size: int,
) -> List[TraceRequest]:
    if size <= 0:
        return [TraceRequest(timestamp=timestamp, block_id=offset // block_size, is_write=is_write, size_bytes=block_size)]
    start_block = offset // block_size
    end_block = (offset + size - 1) // block_size
    return [
        TraceRequest(
            timestamp=timestamp,
            block_id=blk,
            is_write=is_write,
            size_bytes=block_size,
        )
        for blk in range(start_block, end_block + 1)
    ]


def detect_trace_format(sample_lines: Iterable[str]) -> str:
    """Auto-detect trace format ('msr', 'libcachesim', or 'simple')."""
    for raw in sample_lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lower = line.lower()
        if "timestamp" in lower and ("disknumber" in lower or "hostname" in lower):
            return "msr"
        if "timestamp" in lower and ("obj_id" in lower or "op" in lower):
            return "libcachesim"
        comma_parts = [p.strip() for p in line.split(",")]
        if len(comma_parts) >= 6 and comma_parts[3].lower() in {"read", "write", "r", "w"}:
            return "msr"
        parts = line.replace(",", " ").split()
        if len(parts) >= 3:
            return "libcachesim"
        return "simple"
    return "simple"


def parse_trace_line(
    line: str,
    trace_format: str = "auto",
    block_size: int = 4096,
) -> List[TraceRequest]:
    """Parse a single non-header trace line into one or more 4KB TraceRequests."""
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return []

    if trace_format == "auto":
        trace_format = detect_trace_format([stripped])

    if trace_format == "msr":
        parts = [p.strip() for p in stripped.split(",")]
        if len(parts) < 6:
            raise ValueError(f"Invalid MSR Cambridge trace line: {line!r}")
        if parts[0].lower() == "timestamp":
            return []
        timestamp = float(parts[0])
        op = parts[3].lower()
        is_write = op in {"write", "w"}
        offset = int(parts[4])
        size = int(parts[5])
        return _expand_byte_range(timestamp, offset, size, is_write, block_size)

    if trace_format == "libcachesim":
        parts = stripped.replace(",", " ").split()
        if parts[0].lower() in {"timestamp", "time"}:
            return []
        if len(parts) < 3:
            raise ValueError(f"Invalid LibCacheSim trace line: {line!r}")
        timestamp = float(parts[0])
        obj_id = int(parts[1])
        size = int(parts[2])
        op = parts[3].lower() if len(parts) >= 4 else "read"
        is_write = op in {"write", "set", "put", "w", "2"}
        return [
            TraceRequest(
                timestamp=timestamp,
                block_id=obj_id,
                is_write=is_write,
                size_bytes=size,
            )
        ]

    # Simple page_id per line (or timestamp, page_id)
    parts = stripped.replace(",", " ").split()
    if parts[0].lower() in {"page", "page_id", "lba", "block_id"}:
        return []
    page_id = int(parts[0]) if len(parts) == 1 else int(parts[1])
    return [TraceRequest(timestamp=0.0, block_id=page_id, is_write=False, size_bytes=block_size)]


def stream_industrial_trace(
    source: Union[str, Path, Iterable[str]],
    trace_format: str = "auto",
    block_size: int = 4096,
    max_requests: Optional[int] = None,
) -> Iterator[TraceRequest]:
    """
    Lazily stream TraceRequest items from a file path or line iterable.
    """
    if isinstance(source, (str, Path)):
        with open(source, "r", encoding="utf-8") as fh:
            yield from _stream_lines(fh, trace_format, block_size, max_requests)
    else:
        yield from _stream_lines(source, trace_format, block_size, max_requests)


def _stream_lines(
    lines: Iterable[str],
    trace_format: str,
    block_size: int,
    max_requests: Optional[int],
) -> Iterator[TraceRequest]:
    resolved_format = trace_format
    buffered: List[str] = []
    emitted = 0

    for raw in lines:
        if resolved_format == "auto":
            buffered.append(raw)
            if not raw.strip() or raw.strip().startswith("#"):
                continue
            resolved_format = detect_trace_format(buffered)
            for item in buffered:
                for req in parse_trace_line(item, resolved_format, block_size):
                    yield req
                    emitted += 1
                    if max_requests is not None and emitted >= max_requests:
                        return
            buffered.clear()
            continue

        for req in parse_trace_line(raw, resolved_format, block_size):
            yield req
            emitted += 1
            if max_requests is not None and emitted >= max_requests:
                return
