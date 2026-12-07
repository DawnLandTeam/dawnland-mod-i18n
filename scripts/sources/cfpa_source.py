"""Metadata enrichment adapter for CFPA config/info.json (never emits fake English zhName)."""

from __future__ import annotations

from typing import Any

from .common import fetch_json, normalize_slug, normalize_str

CFPA_INFO_URL = "https://raw.githubusercontent.com/CFPAOrg/Minecraft-Mod-Language-Package/main/config/info.json"


def parse_cfpa_metadata(raw_info: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Convert CFPA info.json mapping into lowercase cfSlug -> {cfProjectId, rawName}."""
    result: dict[str, dict[str, str]] = {}
    if not isinstance(raw_info, dict):
        return result
    for slug, info in raw_info.items():
        if not isinstance(info, dict):
            continue
        slug_clean = normalize_slug(slug)
        if not slug_clean:
            continue
        cf_id = info.get("id")
        cf_pid = str(cf_id).strip() if cf_id else ""
        raw_name = normalize_str(info.get("name"))
        if cf_pid or raw_name:
            result[slug_clean] = {
                "cfProjectId": cf_pid,
                "rawName": raw_name,
            }
    return result


def fetch_cfpa_metadata(url: str = CFPA_INFO_URL) -> dict[str, dict[str, str]]:
    data = fetch_json(url, timeout=30, retries=3)
    return parse_cfpa_metadata(data)
