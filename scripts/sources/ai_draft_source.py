"""Loader for offline AI-generated translation drafts (trustLevel = 1)."""

from __future__ import annotations

import json
import os
from typing import Any

from .common import (
    TRUST_AI_DRAFT,
    VALID_CATEGORIES,
    contains_cjk,
    extract_short_zh_name,
    merge_semicolon_tokens,
    normalize_slug,
    normalize_str,
)


def load_ai_drafts(drafts_path: str, now_ts: int) -> list[dict[str, Any]]:
    """Load validated AI translation drafts from data/ai_drafts.json."""
    if not os.path.exists(drafts_path):
        return []
    with open(drafts_path, "r", encoding="utf-8") as f:
        items = json.load(f)
    if not isinstance(items, list):
        return []

    entries: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        category = normalize_str(item.get("category") or "mod").lower()
        if category not in VALID_CATEGORIES:
            continue
        zh_name = normalize_str(item.get("zhName"))
        if not zh_name or not contains_cjk(zh_name):
            continue

        cf_slug = normalize_slug(item.get("cfSlug"))
        mr_slug = normalize_slug(item.get("mrSlug"))
        cf_pid = normalize_str(item.get("cfProjectId")) or None
        mr_pid = normalize_str(item.get("mrProjectId")) or None
        mod_ids = merge_semicolon_tokens(item.get("modIds"), lower=True)
        raw_name = normalize_str(item.get("rawName"))

        if not (cf_slug or mr_slug or cf_pid or mr_pid or mod_ids):
            continue

        zh_short = normalize_str(item.get("zhShortName")) or extract_short_zh_name(zh_name)
        zh_aliases = merge_semicolon_tokens(item.get("zhAliases"), zh_short, raw_name, lower=False)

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
                "wikiId": 0,
                "trustLevel": TRUST_AI_DRAFT,
                "sourceTag": "ai_draft",
                "updatedAt": int(item.get("updatedAt") or now_ts),
            }
        )
    return entries
