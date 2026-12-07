"""Loader for Dawnland curated golden seed files (data/seeds/*.json)."""

from __future__ import annotations

import glob
import json
import os
from typing import Any

from .common import (
    TRUST_VERIFIED,
    VALID_CATEGORIES,
    extract_short_zh_name,
    merge_semicolon_tokens,
    normalize_slug,
    normalize_str,
)


def load_seed_entries(data_dir: str, now_ts: int) -> list[dict[str, Any]]:
    """Load curated translation seeds across all categories without dropping empty modIds."""
    seeds_dir = os.path.join(data_dir, "seeds")
    files = sorted(glob.glob(os.path.join(seeds_dir, "*.json")))
    if not files:
        legacy = os.path.join(data_dir, "seed_consensus.json")
        if os.path.exists(legacy):
            files = [legacy]

    entries: list[dict[str, Any]] = []
    for path in files:
        with open(path, "r", encoding="utf-8") as f:
            items = json.load(f)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            category = normalize_str(item.get("category") or "mod").lower()
            if category not in VALID_CATEGORIES:
                category = "mod"

            zh_name = normalize_str(item.get("zhName") or item.get("zh_name"))
            if not zh_name:
                continue

            raw_name = normalize_str(item.get("rawName") or item.get("raw_name"))
            zh_short = normalize_str(item.get("zhShortName") or item.get("zh_short")) or extract_short_zh_name(zh_name)
            mod_ids = merge_semicolon_tokens(item.get("modIds") or item.get("modid"), lower=True)
            cf_slug = normalize_slug(item.get("cfSlug"))
            mr_slug = normalize_slug(item.get("mrSlug"))
            cf_pid = normalize_str(item.get("cfProjectId") or item.get("cfId")) or None
            mr_pid = normalize_str(item.get("mrProjectId")) or None
            wiki_id_raw = item.get("wikiId") or 0
            try:
                wiki_id = int(wiki_id_raw) if int(wiki_id_raw) > 0 else 0
            except (TypeError, ValueError):
                wiki_id = 0

            zh_aliases = merge_semicolon_tokens(
                item.get("zhAliases"),
                zh_short,
                raw_name,
                lower=False,
            )

            entries.append(
                {
                    "category": category,
                    "cfProjectId": cf_pid,
                    "cfSlug": cf_slug,
                    "mrProjectId": mr_pid,
                    "mrSlug": mr_slug,
                    "modIds": mod_ids,
                    "rawName": raw_name,
                    "zhName": zh_name,
                    "zhShortName": zh_short,
                    "zhAliases": zh_aliases,
                    "zhSummary": normalize_str(item.get("zhSummary")),
                    "wikiId": wiki_id,
                    "trustLevel": TRUST_VERIFIED,
                    "sourceTag": "dawnland_seed",
                    "updatedAt": now_ts,
                    "_is_seed": True,
                }
            )
    return entries
