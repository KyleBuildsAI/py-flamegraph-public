"""Typer CLI for py-flamegraph.

Commands:
    run   - Profile a Python script and generate an interactive flame graph HTML.
    view  - Render an existing profile JSON file into a flame graph HTML.
"""

from __future__ import annotations

import json
import os
import sys
from enum import Enum
from typing import Optional

import typer

from py_flamegraph import __version__

app = typer.Typer(
    name="py-flamegraph",
    help="Profile Python scripts and generate interactive flame graph visualizations.",
    add_completion=False,
    no_args_is_help=True,
)


class ProfileMode(str, Enum):
    cprofile = "cprofile"
    sampling = "sampling"


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"py-flamegraph {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Optional[bool] = typer.Option(
        None,
        "--version",
        "-v",
        help="Show version and exit.",
        callback=_version_callback,
        is_eager=True,
    ),
) -> None:
    """py-flamegraph: Python profiler with interactive flame graph output."""


@app.command()
def run(
    script: str = typer.Argument(
        ...,
        help="Path to the Python script to profile.",
    ),
    args: Optional[list[str]] = typer.Argument(
        None,
        help="Arguments to pass to the script.",
    ),
    output: str = typer.Option(
        "flamegraph.html",
        "--output",
        "-o",
        help="Output HTML file path.",
    ),
    mode: ProfileMode = typer.Option(
        ProfileMode.cprofile,
        "--mode",
        "-m",
        help="Profiling mode: cprofile (deterministic) or sampling.",
    ),
    save_profile: Optional[str] = typer.Option(
        None,
        "--save-profile",
        "-s",
        help="Save raw profile data as JSON to this path.",
    ),
    filter_origin: Optional[str] = typer.Option(
        None,
        "--filter",
        "-f",
        help="Filter stacks by origin: user, stdlib, thirdparty (comma-separated).",
    ),
) -> None:
    """Profile a Python script and generate an interactive flame graph HTML."""
    from py_flamegraph.profiler import profile_script
    from py_flamegraph.folder import fold_stacks
    from py_flamegraph.renderer import render_to_file

    if not os.path.isfile(script):
        typer.secho(f"Error: Script not found: {script}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    typer.echo(f"Profiling {script} (mode: {mode.value})...")

    try:
        profile_data = profile_script(script, args or [], mode=mode.value)
    except Exception as e:
        typer.secho(f"Error during profiling: {e}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    typer.echo(f"Collected {len(profile_data.stacks)} stack samples in {profile_data.total_time:.4f}s")

    if save_profile:
        with open(save_profile, "w", encoding="utf-8") as f:
            f.write(profile_data.to_json())
        typer.echo(f"Profile data saved to {save_profile}")

    # Parse origin filter
    origins = None
    if filter_origin:
        valid = {"user", "stdlib", "thirdparty"}
        origins = set()
        for o in filter_origin.split(","):
            o = o.strip().lower()
            if o in valid:
                origins.add(o)  # type: ignore[arg-type]
            else:
                typer.secho(f"Warning: Unknown origin '{o}', ignoring.", fg=typer.colors.YELLOW, err=True)
        if not origins:
            origins = None

    folded = fold_stacks(profile_data, include=origins)
    path = render_to_file(folded, output)

    typer.secho(f"Flame graph written to {path}", fg=typer.colors.GREEN)


@app.command()
def view(
    profile_json: str = typer.Argument(
        ...,
        help="Path to a profile JSON file (from --save-profile).",
    ),
    output: str = typer.Option(
        "flamegraph.html",
        "--output",
        "-o",
        help="Output HTML file path.",
    ),
    filter_origin: Optional[str] = typer.Option(
        None,
        "--filter",
        "-f",
        help="Filter stacks by origin: user, stdlib, thirdparty (comma-separated).",
    ),
) -> None:
    """Render an existing profile JSON file into a flame graph HTML."""
    from py_flamegraph.profiler import ProfileData
    from py_flamegraph.folder import fold_stacks
    from py_flamegraph.renderer import render_to_file

    if not os.path.isfile(profile_json):
        typer.secho(f"Error: File not found: {profile_json}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    try:
        with open(profile_json, "r", encoding="utf-8") as f:
            profile_data = ProfileData.from_json(f.read())
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        typer.secho(f"Error reading profile data: {e}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)

    typer.echo(f"Loaded profile: {len(profile_data.stacks)} stacks, {profile_data.total_time:.4f}s total")

    origins = None
    if filter_origin:
        valid = {"user", "stdlib", "thirdparty"}
        origins = set()
        for o in filter_origin.split(","):
            o = o.strip().lower()
            if o in valid:
                origins.add(o)  # type: ignore[arg-type]
        if not origins:
            origins = None

    folded = fold_stacks(profile_data, include=origins)
    path = render_to_file(folded, output)

    typer.secho(f"Flame graph written to {path}", fg=typer.colors.GREEN)
