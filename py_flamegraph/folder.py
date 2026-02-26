"""Fold call stacks into flame graph format.

Converts ProfileData into the folded stack format used by flame graphs:
    stack_a;stack_b;stack_c count

Supports filtering by code origin (user, stdlib, third-party) and
aggregates timing data per unique stack path.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from typing import Literal

from py_flamegraph.profiler import ProfileData


CodeOrigin = Literal["user", "stdlib", "thirdparty"]

# Paths used to classify frame origins.
_STDLIB_DIR = os.path.dirname(os.__file__)
_SITE_PACKAGES = os.path.join(_STDLIB_DIR, "site-packages")


def classify_frame(label: str) -> CodeOrigin:
    """Classify a frame label as user code, stdlib, or third-party.

    Frame labels have the format 'filename:function'. We inspect the
    filename component to determine the origin.
    """
    if ":" not in label:
        return "user"
    filename_part = label.split(":")[0]

    # C extension calls
    if filename_part == "<c>":
        return "stdlib"

    # Built-in / frozen modules
    if filename_part.startswith("<"):
        return "stdlib"

    # Check against known stdlib paths by looking for common stdlib module names
    stdlib_indicators = [
        "posixpath.py", "genericpath.py", "os.py", "_bootstrap",
        "abc.py", "codecs.py", "io.py", "sre_", "re.py",
        "functools.py", "collections", "typing.py", "enum.py",
        "importlib", "pkgutil.py", "inspect.py", "dis.py",
        "tokenize.py", "linecache.py", "traceback.py", "warnings.py",
        "contextlib.py", "copy.py", "struct.py", "pickle.py",
        "json", "csv.py", "pathlib.py", "argparse.py", "logging",
        "unittest", "pdb.py", "profile.py", "cProfile",
        "runpy.py", "site.py", "stat.py", "_collections_abc.py",
    ]
    for indicator in stdlib_indicators:
        if indicator in filename_part:
            return "stdlib"

    # If filename contains site-packages, it is third-party
    if "site-packages" in filename_part:
        return "thirdparty"

    return "user"


@dataclass
class FoldedStack:
    """A single folded stack entry for flame graph rendering."""

    frames: list[str]
    count: int
    time: float
    origins: list[CodeOrigin]

    @property
    def folded_line(self) -> str:
        """Return the folded format: frame;frame;frame count."""
        return f"{';'.join(self.frames)} {self.count}"


@dataclass
class FoldedData:
    """Collection of folded stacks ready for flame graph rendering."""

    entries: list[FoldedStack] = field(default_factory=list)
    total_time: float = 0.0
    script: str = ""
    mode: str = "cprofile"

    def to_folded_text(self) -> str:
        """Export in standard folded stack format (compatible with flamegraph.pl)."""
        lines = []
        for entry in self.entries:
            lines.append(entry.folded_line)
        return "\n".join(lines)


def fold_stacks(
    profile: ProfileData,
    include: set[CodeOrigin] | None = None,
    min_time: float = 0.0,
) -> FoldedData:
    """Fold profile data into flame graph format.

    Aggregates timing data per unique stack path and classifies each
    frame by code origin.

    Args:
        profile: Raw profiling data from the profiler.
        include: If set, only include stacks containing frames of these
                 origins. None means include all.
        min_time: Minimum cumulative time (seconds) to include a stack.

    Returns:
        FoldedData with aggregated, classified stack entries.
    """
    # Aggregate by unique stack path
    aggregated: dict[tuple[str, ...], tuple[int, float]] = {}

    for stack, count, t in zip(profile.stacks, profile.counts, profile.times):
        key = tuple(stack)
        if key in aggregated:
            old_count, old_time = aggregated[key]
            aggregated[key] = (old_count + count, old_time + t)
        else:
            aggregated[key] = (count, t)

    entries: list[FoldedStack] = []
    for stack_tuple, (count, t) in aggregated.items():
        if t < min_time:
            continue

        frames = list(stack_tuple)
        origins = [classify_frame(f) for f in frames]

        # Filter by origin if requested
        if include is not None:
            origin_set = set(origins)
            if not origin_set.intersection(include):
                continue

        entries.append(FoldedStack(
            frames=frames,
            count=count,
            time=t,
            origins=origins,
        ))

    # Sort by time descending for consistent output
    entries.sort(key=lambda e: e.time, reverse=True)

    return FoldedData(
        entries=entries,
        total_time=profile.total_time,
        script=profile.script,
        mode=profile.mode,
    )


def filter_by_origin(
    folded: FoldedData,
    origins: set[CodeOrigin],
) -> FoldedData:
    """Filter folded data to only include stacks with specified origins.

    Args:
        folded: The folded data to filter.
        origins: Set of origins to keep (e.g., {'user'} for user code only).

    Returns:
        New FoldedData containing only matching entries.
    """
    filtered = []
    for entry in folded.entries:
        origin_set = set(entry.origins)
        if origin_set.intersection(origins):
            filtered.append(entry)

    return FoldedData(
        entries=filtered,
        total_time=folded.total_time,
        script=folded.script,
        mode=folded.mode,
    )
