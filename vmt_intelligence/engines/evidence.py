"""Source-level locators for provenance-bearing multimodal evidence chunks."""
from __future__ import annotations

import re

_TIMESTAMP = re.compile(
    r"\[(?P<start>(?:\d{2}:)?\d{2}:\d{2}\.\d{3})"
    r"(?:[–-](?P<end>(?:\d{2}:)?\d{2}:\d{2}\.\d{3}))?\]"
)
_MEDIA_TYPE = re.compile(r"^- Media type: (image|audio|video)\s*$", re.M)
_FILENAME = re.compile(r"^- Original filename: (.+?)\s*$", re.M)
_SHA256 = re.compile(r"^- Original SHA-256: ([a-fA-F0-9]{64})\s*$", re.M)


def _seconds(value: str | None) -> float | None:
    if value is None:
        return None
    parts = value.split(":")
    if len(parts) == 2:
        minutes, seconds = parts
        return round(int(minutes) * 60 + float(seconds), 3)
    hours, minutes, seconds = parts
    return round(int(hours) * 3600 + int(minutes) * 60 + float(seconds), 3)


def evidence_locator(source: str, text: str) -> dict:
    """Return safe citation metadata without treating model text as authority."""
    result = {"evidence_type": "multimodal" if source.endswith("-evidence.md") else "document"}
    if result["evidence_type"] == "document":
        return result
    media = _MEDIA_TYPE.search(text)
    filename = _FILENAME.search(text)
    digest = _SHA256.search(text)
    if media:
        result["media_type"] = media.group(1)
    if filename:
        result["original_filename"] = filename.group(1).strip()[:240]
    if digest:
        result["original_sha256"] = digest.group(1).lower()
    stamps = _TIMESTAMP.findall(text)
    if stamps:
        ranges = []
        for start, end in stamps:
            item = {"start_seconds": _seconds(start)}
            if end:
                item["end_seconds"] = _seconds(end)
            ranges.append(item)
        result["timestamp_ranges_seconds"] = ranges
        result["timestamp_start_seconds"] = ranges[0]["start_seconds"]
        if "end_seconds" in ranges[0]:
            result["timestamp_end_seconds"] = ranges[0]["end_seconds"]
    return result
