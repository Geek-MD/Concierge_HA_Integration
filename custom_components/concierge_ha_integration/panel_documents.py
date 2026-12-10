"""Index cached billing PDFs and read only files belonging to configured services."""
from __future__ import annotations

import os
import logging
from pathlib import Path
import re
from stat import S_ISREG
from typing import TypedDict
from urllib.parse import quote

from .service_detector import normalize_service_id

DOCUMENTS_URL = "/api/concierge_ha_integration/documents"
_LOGGER = logging.getLogger(__name__)
_FILENAME = re.compile(
    r"(?P<service>[a-z0-9_-]+)_(?P<month>[0-9]{4}-(?:0[1-9]|1[0-2]))"
    r"(?:_(?P<folio>[a-z0-9.-]+))?\.pdf",
    re.IGNORECASE | re.ASCII,
)


class PanelDocument(TypedDict):
    """A cached document and the information needed to display it."""

    month: str
    folio: str | None
    path: str


def _document_match(name: str, slugs: set[str]) -> tuple[str, re.Match[str]] | None:
    match = _FILENAME.fullmatch(name)
    if match:
        slug = normalize_service_id(match["service"].lower())
        if slug in slugs:
            return slug, match
    return None


def list_documents(directory: Path, slugs: set[str]) -> dict[str, list[PanelDocument]]:
    """Group regular PDF files by exact service slug and sort newest months first."""
    groups: dict[str, list[PanelDocument]] = {}
    if not slugs:
        return groups
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                matched = _document_match(entry.name, slugs)
                if matched is None or not entry.is_file(follow_symlinks=False):
                    continue
                slug, match = matched
                groups.setdefault(slug, []).append({
                    "month": match["month"],
                    "folio": match["folio"],
                    "path": f"{DOCUMENTS_URL}/{quote(entry.name, safe='')}",
                })
    except OSError:
        return groups
    for docs in groups.values():
        docs.sort(key=lambda doc: (doc["month"], doc["path"]), reverse=True)
    return groups


def prune_service_documents(directory: Path, slug: str, limit: int) -> int:
    """Keep only the newest billing PDFs for one service, independent of other services."""
    if not slug or limit < 1:
        return 0
    candidates: list[tuple[str, int, str]] = []
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                matched = _document_match(entry.name, {slug})
                if matched is None or not entry.is_file(follow_symlinks=False):
                    continue
                try:
                    modified = entry.stat(follow_symlinks=False).st_mtime_ns
                except OSError:
                    continue
                candidates.append((matched[1]["month"], modified, entry.name))
    except FileNotFoundError:
        return 0
    except OSError as err:
        _LOGGER.warning("Could not list PDF archive for service %s: %s", slug, err)
        return 0

    removed = 0
    for _, _, name in sorted(candidates, reverse=True)[limit:]:
        try:
            (directory / name).unlink()
        except FileNotFoundError:
            continue
        except OSError as err:
            _LOGGER.warning("Could not remove archived PDF %s: %s", name, err)
        else:
            removed += 1
    return removed


def read_document(directory: Path, name: str, slugs: set[str]) -> bytes | None:
    """Return validated PDF bytes without following a symlink in the cache."""
    if _document_match(name, slugs) is None:
        return None
    try:
        fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as file:
            if not S_ISREG(os.fstat(file.fileno()).st_mode):
                return None
            header = file.read(5)
            return header + file.read() if header == b"%PDF-" else None
    except OSError:
        return None
