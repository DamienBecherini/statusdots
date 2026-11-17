"""Interfaces (ports) between the core and what depends on the installation.

A port is only created from two real uses. The others will come with the steps of the split.
"""
from typing import Protocol, runtime_checkable


class MissingCapability(ValueError):
    """The system cannot do this operation (for example a scheduled task outside Windows). Message shown as is."""


@runtime_checkable
class Check(Protocol):
    """Measurement of a module. Raises `Unavailable` when the source cannot be read now: the engine then keeps the
    last values, which will age. `ctx`: registry.Context."""

    def check(self, params: dict, ctx) -> list: ...


@runtime_checkable
class Secrets(Protocol):
    """Reading of a secret by its name or its reference (env:, file:, sops:). The tokens.py module is the adapter."""

    def read(self, name: str, p: dict | None = None) -> str | None: ...


@runtime_checkable
class Platform(Protocol):
    """What depends on the system. An operation that is impossible here raises MissingCapability."""

    def listeners(self, port: int) -> list[dict]:
        """Processes listening on the port: [{"pid", "address", "name"}]."""

    def finish_tree(self, pid: int) -> None:
        """Stops a process and its descendants."""

    def choose_folder(self, initial: str = "") -> str | None:
        """Folder picker; None when cancelled."""

    def open_folder(self, path) -> None: ...

    def trash(self, paths: list[str]) -> None:
        """Sends files to the Recycle Bin; OSError or MissingCapability when they did not go there."""

    def launch_task(self, name: str) -> None: ...

    def state_task(self, name: str) -> dict:
        """{"state" ("Running" while it runs), "result" (code of the last run)}."""


@runtime_checkable
class ServiceManaged(Protocol):
    """Program started, stopped and followed from the page. `state`, `start` and `stop` return the same dictionary:
    {"id", "name", "state" (stopped | starting | ready | error), "url", "message", "log", "busy", "activity",
    "remaining_work_s", "idle"}."""

    id: str

    def state(self) -> dict: ...

    def start(self) -> dict: ...

    def stop(self) -> dict: ...
