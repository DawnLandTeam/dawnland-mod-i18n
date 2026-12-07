"""Shared HTTP, text normalization, and token merging helpers (pure stdlib)."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Iterable, Optional

USER_AGENT = "Dawnland-i18n-Builder/2.0 (+https://github.com/DawnLandTeam/dawnland-mod-i18n)"

TRUST_AI_DRAFT = 1
TRUST_AUTHOR_LANG = 2
TRUST_VERIFIED = 3

VALID_CATEGORIES = ("mod", "shaderpack", "resourcepack", "datapack", "save")


def contains_cjk(text: str) -> bool:
    """Return True if text contains at least one CJK Unified Ideograph."""
    for ch in text:
        code = ord(ch)
        if (0x4E00 <= code <= 0x9FFF) or (0x3400 <= code <= 0x4DBF):
            return True
    return False


def extract_short_zh_name(raw_zh: str) -> str:
    """Extract concise Chinese name mirroring Rust extract_short_zh_name."""
    s = raw_zh.strip()
    for sep in (" (", "（", " - "):
        idx = s.find(sep)
        if idx != -1:
            prefix = s[:idx].strip()
            if prefix:
                s = prefix
    return s.strip()


def extract_paren_raw_name(zh_name: str) -> str:
    """Extract trailing parenthetical English title, e.g. '机械动力 (Create)' -> 'Create'."""
    m = re.search(r"\(([^()]+)\)\s*$", zh_name.strip())
    if not m:
        return ""
    candidate = m.group(1).strip()
    if candidate and not contains_cjk(candidate):
        return candidate
    return ""


def normalize_slug(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = value.strip().lower()
    return cleaned or None


def normalize_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def merge_semicolon_tokens(*groups: Any, lower: bool = False) -> str:
    """Merge semicolon-separated token lists preserving insertion order without duplicates."""
    seen: set[str] = set()
    result: list[str] = []
    for group in groups:
        if not group:
            continue
        if isinstance(group, str):
            items: Iterable[str] = group.split(";")
        elif isinstance(group, (list, tuple, set)):
            items = (str(x) for x in group)
        else:
            items = (str(group),)
        for raw in items:
            tok = raw.strip()
            if not tok:
                continue
            key = tok.lower()
            if key in seen:
                continue
            seen.add(key)
            result.append(key if lower else tok)
    return ";".join(result)


def atomic_write_json(path: str, data: Any, indent: Optional[int] = 2) -> None:
    """Write JSON atomically via temp file replacement."""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        if indent is None:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(data, f, ensure_ascii=False, indent=indent)
            f.write("\n")
    os.replace(tmp_path, path)


def fetch_bytes(url: str, timeout: int = 30, retries: int = 3) -> bytes:
    """Fetch raw bytes from URL with exponential backoff retries."""
    last_err: Optional[Exception] = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(1.5 * (2**attempt))
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def fetch_json(url: str, timeout: int = 30, retries: int = 3) -> Any:
    raw = fetch_bytes(url, timeout=timeout, retries=retries)
    return json.loads(raw.decode("utf-8"))


def post_json(url: str, payload: Any, timeout: int = 30, retries: int = 3) -> Any:
    """Send HTTP POST with JSON body and decode JSON response."""
    body = json.dumps(payload).encode("utf-8")
    last_err: Optional[Exception] = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url,
                data=body,
                method="POST",
                headers={
                    "User-Agent": USER_AGENT,
                    "Content-Type": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(1.5 * (2**attempt))
    raise RuntimeError(f"Failed to POST {url}: {last_err}")
