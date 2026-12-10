"""Fail-closed command capability. Plug in a real isolated executor explicitly."""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


class SandboxBackend(Protocol):
    def run(self, argv: list[str], timeout: int) -> CommandResult: ...


class SandboxTool:
    def __init__(self, backend: SandboxBackend | None = None, allowed_executables: set[str] | None = None):
        self.backend, self.allowed = backend, set(allowed_executables or set())

    def run(self, argv: list[str], timeout: int = 10) -> CommandResult:
        if not argv or argv[0] not in self.allowed:
            raise PermissionError("Executable is not allowlisted.")
        if any("\x00" in arg for arg in argv) or timeout < 1 or timeout > 60:
            raise ValueError("Invalid command or timeout.")
        if self.backend is None:
            raise RuntimeError("No isolated sandbox backend configured; host subprocess execution is disabled.")
        return self.backend.run(argv, timeout)
