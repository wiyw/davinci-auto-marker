"""davinci-auto-marker: turn audio beats into timeline markers for editing software."""

from ._version import __version__
from .cli import main

__all__ = ["main", "__version__"]
