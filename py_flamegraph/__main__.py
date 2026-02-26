"""Allow running py-flamegraph as a module: python -m py_flamegraph."""

from py_flamegraph.cli import app

if __name__ == "__main__":
    app()
