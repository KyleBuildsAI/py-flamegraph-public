# py-flamegraph

AI-assisted prototype &middot; [Download source](https://github.com/KyleBuildsAI/py-flamegraph-public/archive/refs/heads/main.zip)

Run the setup commands from the extracted project folder in a Python virtual environment.

Profile Python scripts and generate interactive flame graph visualizations in HTML.

## Features

- **Two profiling modes**: deterministic (`cProfile`) and event-based (`sys.setprofile` sampling)
- **Interactive HTML output**: self-contained, no external dependencies needed to view
- **Click to zoom** into any subtree of the call graph
- **Search** function names with real-time highlighting
- **Hover** for detailed stats (time, percentage, call count)
- **Color-coded** frames: warm (orange) for user code, cool (blue) for stdlib, gray for third-party
- **Filtering** by code origin (user, stdlib, third-party)
- **Export/import** profile data as JSON for later viewing

## Installation

```bash
pip install -e .
```

## Usage

### Profile a script

```bash
# Basic usage - generates flamegraph.html
py-flamegraph run script.py

# With script arguments and custom output
py-flamegraph run script.py arg1 arg2 -o my_profile.html

# Use sampling mode instead of cProfile
py-flamegraph run script.py --mode sampling

# Save raw profile data for later
py-flamegraph run script.py --save-profile profile.json

# Filter to show only user code
py-flamegraph run script.py --filter user
```

### View saved profile data

```bash
# Render a previously saved profile
py-flamegraph view profile.json -o flamegraph.html

# View with filtering
py-flamegraph view profile.json --filter user,thirdparty
```

### As a Python module

```bash
python -m py_flamegraph run script.py
```

### Programmatic usage

```python
from py_flamegraph.profiler import profile_script
from py_flamegraph.folder import fold_stacks
from py_flamegraph.renderer import render_to_file

# Profile a script
data = profile_script("my_script.py", mode="cprofile")

# Fold stacks and render
folded = fold_stacks(data)
render_to_file(folded, "output.html")
```

## Profiling Modes

| Mode | Method | Overhead | Detail |
|------|--------|----------|--------|
| `cprofile` | `cProfile` (C extension) | Low | Every function call/return, accurate timing |
| `sampling` | `sys.setprofile` | Medium | Call/return events, Python-level visibility |

## How It Works

1. **Profiler** (`profiler.py`): Executes the target script under a profiler, capturing call stacks and timing data into a `ProfileData` object.

2. **Folder** (`folder.py`): Aggregates raw profile data into the folded stack format (`frame;frame;frame count`), classifying each frame by origin.

3. **Renderer** (`renderer.py`): Converts folded stacks into a hierarchical tree and generates a self-contained HTML page with inline SVG-based flame graph visualization.

## Requirements

- Python 3.9+
- typer (CLI framework)
- All profiling uses Python standard library (`cProfile`, `sys.setprofile`)

## License

MIT
