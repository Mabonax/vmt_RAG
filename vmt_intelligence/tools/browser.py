"""Browser capability interface. No browser is launched without a host adapter."""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class BrowserPage:
    url: str
    title: str
    text: str


class BrowserBackend(Protocol):
    def fetch_text(self, url: str) -> BrowserPage: ...


class BrowserTool:
    def __init__(self, backend: BrowserBackend | None = None, allowed_hosts: set[str] | None = None):
        self.backend, self.allowed_hosts = backend, {h.casefold() for h in (allowed_hosts or set())}

    def fetch_text(self, url: str) -> BrowserPage:
        from urllib.parse import urlparse
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.hostname.casefold() not in self.allowed_hosts:
            raise PermissionError("Only HTTPS URLs on explicitly allowed hosts can be fetched.")
        if self.backend is None:
            raise RuntimeError("No browser backend configured.")
        return self.backend.fetch_text(url)
