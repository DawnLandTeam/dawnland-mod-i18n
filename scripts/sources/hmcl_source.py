"""Parser for HMCL addon/mod.csv (31,600+ MCMOD-backed mod entries)."""

from __future__ import annotations

import csv
import io
from typing import Any

from .common import (
    TRUST_VERIFIED,
    contains_cjk,
    fetch_bytes,
    merge_semicolon_tokens,
    normalize_slug,
    normalize_str,
)

HMCL_MOD_CSV_URL = "https://raw.githubusercontent.com/HMCL-dev/HMCL/main/HMCL/src/main/resources/assets/addon/mod.csv"


def parse_hmcl_mod_csv(text: str, now_ts: int) -> list[dict[str, Any]]:
    """Parse HMCL mod.csv text into normalized TranslationEntry dicts.

    Columns: wiki_id, cf_slug, mr_slug, zh_name, en_name, abbr, mod_ids
    """
    filtered_lines = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    reader = csv.reader(io.StringIO("\n".join(filtered_lines)))

    entries: list[dict[str, Any]] = []
    for row in reader:
        if len(row) < 4:
            continue
        wiki_raw = normalize_str(row[0])
        try:
            wiki_id = int(wiki_raw) if wiki_raw else 0
        except ValueError:
            wiki_id = 0

        cf_slug = normalize_slug(row[1]) if len(row) > 1 else None
        mr_slug = normalize_slug(row[2]) if len(row) > 2 else None
        zh_short = normalize_str(row[3]) if len(row) > 3 else ""
        raw_name = normalize_str(row[4]) if len(row) > 4 else ""
        abbr = normalize_str(row[5]) if len(row) > 5 else ""
        mod_ids_raw = row[6] if len(row) > 6 else ""
        mod_ids = merge_semicolon_tokens(mod_ids_raw, lower=True)

        if not zh_short or not contains_cjk(zh_short):
            continue
        if not (cf_slug or mr_slug or mod_ids or raw_name or wiki_id > 0):
            continue

        if raw_name and raw_name.lower() not in zh_short.lower():
            zh_name = f"{zh_short} ({raw_name})"
        else:
            zh_name = zh_short

        zh_aliases = merge_semicolon_tokens(zh_short, abbr, raw_name, lower=False)

        entries.append(
            {
                "category": "mod",
                "cfProjectId": None,
                "cfSlug": cf_slug,
                "mrProjectId": None,
                "mrSlug": mr_slug,
                "modIds": mod_ids,
                "rawName": raw_name,
                "zhName": zh_name,
                "zhShortName": zh_short,
                "zhAliases": zh_aliases,
                "zhSummary": "",
                "wikiId": wiki_id,
                "trustLevel": TRUST_VERIFIED,
                "sourceTag": "hmcl_mcmod",
                "updatedAt": now_ts,
            }
        )
    return entries


def fetch_hmcl_entries(now_ts: int, url: str = HMCL_MOD_CSV_URL) -> list[dict[str, Any]]:
    raw = fetch_bytes(url, timeout=30, retries=3).decode("utf-8", errors="replace")
    return parse_hmcl_mod_csv(raw, now_ts)
