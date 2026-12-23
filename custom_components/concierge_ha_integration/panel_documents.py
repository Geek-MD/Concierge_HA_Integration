"""Index cached billing PDFs and read only files belonging to configured services."""
from __future__ import annotations

import os
import logging
import json
import hashlib
from tempfile import NamedTemporaryFile
from pathlib import Path
import re
from stat import S_ISREG
from typing import TypedDict
from urllib.parse import quote, unquote

from .service_detector import normalize_service_id
from .billing import normalize_customer_number

DOCUMENTS_URL = "/api/concierge_ha_integration/documents"
_LOGGER = logging.getLogger(__name__)
_FILENAME = re.compile(
    r"(?P<service>[a-z0-9_-]+)_(?P<month>[0-9]{4}-(?:0[1-9]|1[0-2]))"
    r"(?:_(?P<folio>[a-z0-9.-]+))?(?:__(?P<variant>[a-f0-9]{64}))?\.pdf",
    re.IGNORECASE | re.ASCII,
)


class PanelDocument(TypedDict):
    """A cached document and the information needed to display it."""

    month: str
    folio: str | None
    path: str




def preserve_document(source: Path, directory: Path, name: str) -> str:
    """Never overwrite a different receipt that happens to have the same name."""
    match = _FILENAME.fullmatch(name)
    if match is None:
        raise ValueError("Invalid billing document filename")
    data = source.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF document")
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / name
    stem = target.stem
    if match["variant"]:
        stem = stem[:-(len(match["variant"]) + 2)]
    for candidate in (target, directory / f"{stem}__{hashlib.sha256(data).hexdigest()}.pdf"):
        try:
            with candidate.open("xb") as file:
                file.write(data)
            source_stat = source.stat()
            os.utime(candidate, ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))
            return str(candidate)
        except FileExistsError:
            if read_document(directory, candidate.name, {normalize_service_id(match["service"].lower())}) == data:
                return str(candidate)
    raise OSError("Cannot preserve PDF without replacing an existing document")

def remember_document_customer(directory: Path, name: str, customer: object) -> None:
    """Persist verified ownership without trusting a filename alone for legacy PDFs."""
    number = normalize_customer_number(customer)
    if not number or _FILENAME.fullmatch(name) is None:
        return
    temporary: str | None = None
    try:
        path = directory / name
        if path.is_symlink() or not path.is_file():
            return
        stat = path.stat()
        with NamedTemporaryFile(mode="w", dir=directory, suffix=".tmp", delete=False) as file:
            temporary = file.name
            json.dump({"customer": number, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}, file)
        os.replace(temporary, directory / f"{name}.customer.json")
    except OSError as err:
        _LOGGER.warning("Could not save PDF ownership for %s: %s", name, err)
    finally:
        if temporary:
            try:
                Path(temporary).unlink(missing_ok=True)
            except OSError:
                pass


def _verified_customer(directory: Path, name: str, expected: str) -> bool:
    """Invalidate ownership when a PDF has been replaced or its metadata is unsafe."""
    try:
        path = directory / name
        if path.is_symlink() or not path.is_file():
            return False
        stat = path.stat()
        fd = os.open(directory / f"{name}.customer.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r") as file:
            if not S_ISREG(os.fstat(file.fileno()).st_mode):
                return False
            metadata = json.loads(file.read(4096))
        return (
            isinstance(metadata, dict)
            and metadata.get("customer") == normalize_customer_number(expected)
            and metadata.get("size") == stat.st_size
            and metadata.get("mtime_ns") == stat.st_mtime_ns
        )
    except (OSError, ValueError, UnicodeError):
        return False

def _document_match(
    name: str, slugs: set[str], directory: Path | None = None,
    legacy_accounts: dict[str, tuple[str, str]] | None = None,
) -> tuple[str, re.Match[str]] | None:
    match = _FILENAME.fullmatch(name)
    if match:
        slug = normalize_service_id(match["service"].lower())
        if slug in slugs:
            return slug, match
        if directory is not None and slug in (legacy_accounts or {}):
            target, customer = (legacy_accounts or {})[slug]
            if target in slugs and _verified_customer(directory, name, customer):
                return target, match
    return None


def list_documents(
    directory: Path, slugs: set[str], legacy_accounts: dict[str, tuple[str, str]] | None = None,
) -> dict[str, list[PanelDocument]]:
    """Group regular PDF files by exact service slug and sort newest months first."""
    groups: dict[str, list[PanelDocument]] = {}
    if not slugs:
        return groups
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                matched = _document_match(entry.name, slugs, directory, legacy_accounts)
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
    for slug, docs in groups.items():
        # Copies made during account migration are one receipt, not extra entries.
        unique: dict[tuple[str, str | None, str | None], PanelDocument] = {}
        for doc in docs:
            variant_match = _FILENAME.fullmatch(unquote(doc["path"].rsplit("/", 1)[-1]))
            identity = (doc["month"], doc["folio"], variant_match["variant"] if variant_match else None)
            if identity not in unique or doc["path"].rsplit("/", 1)[-1].startswith(slug + "_"):
                unique[identity] = doc
        groups[slug] = sorted(unique.values(), key=lambda doc: (doc["month"], doc["path"]), reverse=True)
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
            (directory / f"{name}.customer.json").unlink(missing_ok=True)
        except FileNotFoundError:
            continue
        except OSError as err:
            _LOGGER.warning("Could not remove archived PDF %s: %s", name, err)
        else:
            removed += 1
    return removed


def read_document(
    directory: Path, name: str, slugs: set[str], legacy_accounts: dict[str, tuple[str, str]] | None = None,
) -> bytes | None:
    """Return validated PDF bytes without following a symlink in the cache."""
    if _document_match(name, slugs, directory, legacy_accounts) is None:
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
