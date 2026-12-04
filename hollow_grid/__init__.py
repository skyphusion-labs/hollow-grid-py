"""A Hollow Grid world server, in Python."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("hollow-grid-py")
except PackageNotFoundError:  # not installed (for example the Python Worker)
    __version__ = "0+unknown"
