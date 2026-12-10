"""Root-confined filesystem access for explicitly registered agent tools."""
from pathlib import Path


class FilesystemTool:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise NotADirectoryError(self.root)

    def _resolve(self, relative: str | Path) -> Path:
        candidate = (self.root / relative).resolve(strict=True)
        if not candidate.is_relative_to(self.root):
            raise PermissionError("Path is outside the configured filesystem root.")
        return candidate

    def list(self, relative: str | Path = ".") -> list[str]:
        directory = self._resolve(relative)
        if not directory.is_dir():
            raise NotADirectoryError(directory)
        return sorted(p.name for p in directory.iterdir())

    def read_text(self, relative: str | Path, max_bytes: int = 1_000_000) -> str:
        path = self._resolve(relative)
        if not path.is_file():
            raise IsADirectoryError(path)
        if path.stat().st_size > max_bytes:
            raise ValueError("File exceeds the configured read limit.")
        return path.read_text(encoding="utf-8")
