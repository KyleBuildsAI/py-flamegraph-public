"""Profile a Python script using cProfile or sampling via sys.setprofile.

Collects call stack data and returns a ProfileData object containing
aggregated call stacks with timing information.
"""

from __future__ import annotations

import cProfile
import json
import os
import pstats
import runpy
import sys
import time
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from typing import Any


@dataclass
class StackFrame:
    """A single frame in a call stack."""

    filename: str
    function: str
    lineno: int

    @property
    def label(self) -> str:
        basename = os.path.basename(self.filename)
        return f"{basename}:{self.function}"


@dataclass
class ProfileData:
    """Collected profiling data with call stacks and timing."""

    stacks: list[list[str]] = field(default_factory=list)
    counts: list[int] = field(default_factory=list)
    times: list[float] = field(default_factory=list)
    total_time: float = 0.0
    mode: str = "cprofile"
    script: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "stacks": self.stacks,
            "counts": self.counts,
            "times": self.times,
            "total_time": self.total_time,
            "mode": self.mode,
            "script": self.script,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_json(cls, data: str) -> "ProfileData":
        d = json.loads(data)
        return cls(**d)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ProfileData":
        return cls(**d)


def _classify_file(filename: str) -> str:
    """Classify a filename as 'user', 'stdlib', or 'thirdparty'."""
    if not filename or filename.startswith("<"):
        return "stdlib"
    filename = os.path.abspath(filename)
    stdlib_paths = [os.path.dirname(os.__file__)]
    for sp in stdlib_paths:
        if filename.startswith(sp):
            site_packages = os.path.join(sp, "site-packages")
            if filename.startswith(site_packages):
                return "thirdparty"
            return "stdlib"
    return "user"


def profile_cprofile(script: str, script_args: list[str] | None = None) -> ProfileData:
    """Profile a script using cProfile and extract call stack data.

    Parses cProfile output to reconstruct call hierarchies and timing.
    """
    script_path = os.path.abspath(script)
    if not os.path.isfile(script_path):
        raise FileNotFoundError(f"Script not found: {script}")

    old_argv = sys.argv[:]
    sys.argv = [script_path] + (script_args or [])
    old_path = sys.path[:]
    sys.path.insert(0, os.path.dirname(script_path))

    profiler = cProfile.Profile()
    try:
        profiler.enable()
        runpy.run_path(script_path, run_name="__main__")
        profiler.disable()
    except SystemExit:
        profiler.disable()
    finally:
        sys.argv = old_argv
        sys.path = old_path

    stats = pstats.Stats(profiler, stream=StringIO())
    stats.sort_stats("cumulative")

    stacks: list[list[str]] = []
    counts: list[int] = []
    times: list[float] = []
    total_time = stats.total_tt

    # Extract per-function data from cProfile stats.
    # cProfile gives us caller->callee relationships via stats.stats and
    # stats.all_callees, which we reconstruct into stack paths.
    callee_map: dict[tuple, list[tuple]] = {}
    for func_key, (cc, nc, tt, ct, callers) in stats.stats.items():
        for caller_key in callers:
            callee_map.setdefault(caller_key, []).append(func_key)

    # Build stacks by walking the call tree from root functions.
    roots = []
    all_callees_set = set()
    for func_key in stats.stats:
        _, _, _, _, callers = stats.stats[func_key]
        if not callers:
            roots.append(func_key)
        for caller_key in callers:
            all_callees_set.add(func_key)

    if not roots:
        roots = list(stats.stats.keys())[:1]

    visited_global: set[tuple] = set()

    def _func_label(func_key: tuple) -> str:
        filename, lineno, funcname = func_key
        basename = os.path.basename(filename) if filename else "<unknown>"
        return f"{basename}:{funcname}"

    def _walk(func_key: tuple, current_stack: list[str], depth: int = 0) -> None:
        if depth > 50:
            return
        label = _func_label(func_key)
        current_stack.append(label)

        cc, nc, tt, ct, _ = stats.stats.get(func_key, (0, 0, 0.0, 0.0, {}))
        if tt > 0:
            stacks.append(list(current_stack))
            counts.append(nc)
            times.append(tt)

        children = callee_map.get(func_key, [])
        for child in children:
            if child not in visited_global:
                visited_global.add(child)
                _walk(child, current_stack, depth + 1)
                visited_global.discard(child)

        current_stack.pop()

    for root in roots:
        visited_global.add(root)
        _walk(root, [])
        visited_global.discard(root)

    return ProfileData(
        stacks=stacks,
        counts=counts,
        times=times,
        total_time=total_time,
        mode="cprofile",
        script=script,
    )


class SamplingProfiler:
    """Sampling profiler using sys.setprofile to capture call/return events."""

    def __init__(self) -> None:
        self._call_stack: list[str] = []
        self._stacks: dict[tuple[str, ...], float] = {}
        self._stack_counts: dict[tuple[str, ...], int] = {}
        self._last_time: float = 0.0
        self._total_time: float = 0.0
        self._start_time: float = 0.0

    def _callback(self, frame: Any, event: str, arg: Any) -> None:
        now = time.perf_counter()
        if event in ("call", "c_call"):
            if self._call_stack:
                elapsed = now - self._last_time
                key = tuple(self._call_stack)
                self._stacks[key] = self._stacks.get(key, 0.0) + elapsed
                self._stack_counts[key] = self._stack_counts.get(key, 0) + 1
            if event == "call" and frame is not None:
                filename = os.path.basename(frame.f_code.co_filename or "<unknown>")
                funcname = frame.f_code.co_name
                label = f"{filename}:{funcname}"
            elif event == "c_call" and arg is not None:
                label = f"<c>:{getattr(arg, '__name__', str(arg))}"
            else:
                label = "<unknown>"
            self._call_stack.append(label)
            self._last_time = now
        elif event in ("return", "c_return"):
            if self._call_stack:
                elapsed = now - self._last_time
                key = tuple(self._call_stack)
                self._stacks[key] = self._stacks.get(key, 0.0) + elapsed
                self._stack_counts[key] = self._stack_counts.get(key, 0) + 1
                self._call_stack.pop()
            self._last_time = now

    def start(self) -> None:
        self._start_time = time.perf_counter()
        self._last_time = self._start_time
        sys.setprofile(self._callback)

    def stop(self) -> None:
        sys.setprofile(None)
        self._total_time = time.perf_counter() - self._start_time

    def get_data(self, script: str) -> ProfileData:
        stacks = []
        counts = []
        times = []
        for stack_key, t in self._stacks.items():
            stacks.append(list(stack_key))
            counts.append(self._stack_counts.get(stack_key, 1))
            times.append(t)
        return ProfileData(
            stacks=stacks,
            counts=counts,
            times=times,
            total_time=self._total_time,
            mode="sampling",
            script=script,
        )


def profile_sampling(script: str, script_args: list[str] | None = None) -> ProfileData:
    """Profile a script using sys.setprofile sampling."""
    script_path = os.path.abspath(script)
    if not os.path.isfile(script_path):
        raise FileNotFoundError(f"Script not found: {script}")

    old_argv = sys.argv[:]
    sys.argv = [script_path] + (script_args or [])
    old_path = sys.path[:]
    sys.path.insert(0, os.path.dirname(script_path))

    sampler = SamplingProfiler()
    try:
        sampler.start()
        runpy.run_path(script_path, run_name="__main__")
        sampler.stop()
    except SystemExit:
        sampler.stop()
    finally:
        sys.argv = old_argv
        sys.path = old_path

    return sampler.get_data(script)


def profile_script(
    script: str,
    script_args: list[str] | None = None,
    mode: str = "cprofile",
) -> ProfileData:
    """Profile a Python script using the specified mode.

    Args:
        script: Path to the Python script to profile.
        script_args: Optional arguments to pass to the script.
        mode: Profiling mode - 'cprofile' or 'sampling'.

    Returns:
        ProfileData with collected call stacks and timing.
    """
    if mode == "sampling":
        return profile_sampling(script, script_args)
    return profile_cprofile(script, script_args)
