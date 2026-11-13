"""Choice of the adapter of the current system: Windows, or POSIX (Linux and macOS)."""
import functools
import os

from ...ports import Platform


@functools.cache
def current() -> Platform:
    if os.name == "nt":
        from .windows import Windows
        return Windows()
    from .posix import Posix
    return Posix()
