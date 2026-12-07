#!/usr/bin/env python3
"""
Dawnland Mod i18n Consensus Builder
Aggregates curated seeds, HMCL mod.csv, PCL-CE mcmod.buf, CFPA metadata,
Modrinth/MCIM enrichment cache, and optional AI drafts into compact consensus packages.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
import time
from typing import Any, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from sources.ai_draft_source import load_ai_drafts
from sources.cfpa_source import fetch_cfpa_metadata
from sources.common import (
    TRUST_VERIFIED,
    contains_cjk,
    extract_short_zh_name,
    merge_semicolon_tokens,
    normalize_slug,
    normalize_str,
)
from sources.enrichment_source import (
    apply_enrichment_cache,
    load_enrichment_cache,
    refresh_enrichment_cache,
    save_enrichment_cache,
)
from sources.hmcl_source import fetch_hmcl_entries
from sources.pcl_source import fetch_pcl_entries
from sources.seed_source import load_seed_entries


def calculate_md5(filepath: str) -> str:
    hasher = hashlib.md5()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


class ConsensusMerger:
    """Multi-index merger respecting trust precedence and cross-platform identity rules."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self._by_wiki: dict[tuple[str, int], int] = {}
        self._by_cf_pid: dict[tuple[str, str], int] = {}
        self._by_mr_pid: dict[tuple[str, str], int] = {}
        self._by_cf_slug: dict[tuple[str, str], int] = {}
        self._by_mr_slug: dict[tuple[str, str], int] = {}
        self._by_mod_id: dict[tuple[str, str], int] = {}

    def _find_match(self, entry: dict[str, Any]) -> Optional[int]:
        cat = entry["category"]
        wiki_id = int(entry.get("wikiId") or 0)
        cf_pid = normalize_str(entry.get("cfProjectId"))
        mr_pid = normalize_str(entry.get("mrProjectId"))
        cf_slug = normalize_slug(entry.get("cfSlug"))
        mr_slug = normalize_slug(entry.get("mrSlug"))
        mod_ids = [m for m in normalize_str(entry.get("modIds")).split(";") if m]

        def compatible(idx: int) -> bool:
            existing_wiki = int(self.records[idx].get("wikiId") or 0)
            if wiki_id > 0 and existing_wiki > 0 and wiki_id != existing_wiki:
                return False
            return True

        if wiki_id > 0 and (cat, wiki_id) in self._by_wiki:
            return self._by_wiki[(cat, wiki_id)]
        if cf_pid and (cat, cf_pid) in self._by_cf_pid:
            idx = self._by_cf_pid[(cat, cf_pid)]
            if compatible(idx):
                return idx
        if mr_pid and (cat, mr_pid) in self._by_mr_pid:
            idx = self._by_mr_pid[(cat, mr_pid)]
            if compatible(idx):
                return idx
        if cf_slug and (cat, cf_slug) in self._by_cf_slug:
            idx = self._by_cf_slug[(cat, cf_slug)]
            if compatible(idx):
                return idx
        if mr_slug and (cat, mr_slug) in self._by_mr_slug:
            idx = self._by_mr_slug[(cat, mr_slug)]
            if compatible(idx):
                return idx
        for mid in mod_ids:
            if (cat, mid) in self._by_mod_id:
                idx = self._by_mod_id[(cat, mid)]
                if compatible(idx):
                    return idx
        return None

    def _index_record(self, idx: int) -> None:
        rec = self.records[idx]
        cat = rec["category"]
        wiki_id = int(rec.get("wikiId") or 0)
        if wiki_id > 0:
            self._by_wiki.setdefault((cat, wiki_id), idx)
        if rec.get("cfProjectId"):
            self._by_cf_pid.setdefault((cat, rec["cfProjectId"]), idx)
        if rec.get("mrProjectId"):
            self._by_mr_pid.setdefault((cat, rec["mrProjectId"]), idx)
        if rec.get("cfSlug"):
            self._by_cf_slug.setdefault((cat, rec["cfSlug"].lower()), idx)
        if rec.get("mrSlug"):
            self._by_mr_slug.setdefault((cat, rec["mrSlug"].lower()), idx)
        for mid in normalize_str(rec.get("modIds")).split(";"):
            mid_clean = mid.strip().lower()
            if mid_clean:
                self._by_mod_id.setdefault((cat, mid_clean), idx)

    def add_or_merge(self, entry: dict[str, Any]) -> bool:
        """Add entry or merge metadata into an existing entry. Returns True if newly inserted."""
        match_idx = self._find_match(entry)
        if match_idx is None:
            idx = len(self.records)
            self.records.append(dict(entry))
            self._index_record(idx)
            return True

        existing = self.records[match_idx]
        # Always merge missing identifiers and union tokens
        if not existing.get("cfProjectId") and entry.get("cfProjectId"):
            existing["cfProjectId"] = entry["cfProjectId"]
        if not existing.get("mrProjectId") and entry.get("mrProjectId"):
            existing["mrProjectId"] = entry["mrProjectId"]
        if not existing.get("cfSlug") and entry.get("cfSlug"):
            existing["cfSlug"] = entry["cfSlug"]
        if not existing.get("mrSlug") and entry.get("mrSlug"):
            existing["mrSlug"] = entry["mrSlug"]
        if not existing.get("wikiId") and entry.get("wikiId"):
            existing["wikiId"] = entry["wikiId"]
        if not existing.get("rawName") and entry.get("rawName"):
            existing["rawName"] = entry["rawName"]
        if not existing.get("zhSummary") and entry.get("zhSummary"):
            existing["zhSummary"] = entry["zhSummary"]

        existing["modIds"] = merge_semicolon_tokens(existing.get("modIds"), entry.get("modIds"), lower=True)
        existing["zhAliases"] = merge_semicolon_tokens(existing.get("zhAliases"), entry.get("zhAliases"), lower=False)

        # Only upgrade zhName / zhShortName / trustLevel when incoming trustLevel is strictly higher
        if int(entry.get("trustLevel") or 0) > int(existing.get("trustLevel") or 0):
            existing["zhName"] = entry["zhName"]
            existing["zhShortName"] = entry.get("zhShortName") or extract_short_zh_name(entry["zhName"])
            existing["trustLevel"] = entry["trustLevel"]
            existing["sourceTag"] = entry["sourceTag"]
            if entry.get("_is_seed"):
                existing["_is_seed"] = True

        self._index_record(match_idx)
        return False


def enrich_with_cfpa(records: list[dict[str, Any]], cfpa_meta: dict[str, dict[str, str]]) -> int:
    """Backfill cfProjectId and missing rawName from CFPA info.json onto existing entries."""
    enriched = 0
    for rec in records:
        if rec.get("category") != "mod":
            continue
        cf_slug = normalize_slug(rec.get("cfSlug"))
        if not cf_slug or cf_slug not in cfpa_meta:
            continue
        meta = cfpa_meta[cf_slug]
        changed = False
        if not rec.get("cfProjectId") and meta.get("cfProjectId"):
            rec["cfProjectId"] = meta["cfProjectId"]
            changed = True
        if not rec.get("rawName") and meta.get("rawName"):
            rec["rawName"] = meta["rawName"]
            changed = True
        if changed:
            enriched += 1
    return enriched


def validate_entries(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Filter out invalid or English-masquerading-as-Chinese entries."""
    valid: list[dict[str, Any]] = []
    dropped = 0
    for rec in records:
        zh_name = normalize_str(rec.get("zhName"))
        raw_name = normalize_str(rec.get("rawName"))
        is_seed = bool(rec.get("_is_seed"))

        if not zh_name:
            dropped += 1
            continue
        # Reject non-seed entries that carry no Chinese characters (prevents English-as-Chinese pollution)
        if not is_seed and not contains_cjk(zh_name):
            dropped += 1
            continue
        if not is_seed and raw_name and zh_name.lower() == raw_name.lower() and not contains_cjk(zh_name):
            dropped += 1
            continue
        if not (
            rec.get("cfSlug")
            or rec.get("mrSlug")
            or rec.get("cfProjectId")
            or rec.get("mrProjectId")
            or rec.get("modIds")
            or raw_name
        ):
            dropped += 1
            continue

        valid.append(rec)
    return valid, dropped


def compact_record(rec: dict[str, Any]) -> dict[str, Any]:
    """Strip null/empty/default fields while remaining 100% compatible with Rust TranslationEntry."""
    out: dict[str, Any] = {
        "category": rec["category"],
        "zhName": rec["zhName"],
    }
    zh_short = normalize_str(rec.get("zhShortName")) or extract_short_zh_name(rec["zhName"])
    if zh_short and zh_short != rec["zhName"]:
        out["zhShortName"] = zh_short

    for key in ("cfProjectId", "cfSlug", "mrProjectId", "mrSlug", "modIds", "rawName", "zhAliases", "zhSummary"):
        val = normalize_str(rec.get(key))
        if val:
            out[key] = val

    wiki_id = int(rec.get("wikiId") or 0)
    if wiki_id > 0:
        out["wikiId"] = wiki_id

    trust = int(rec.get("trustLevel") or TRUST_VERIFIED)
    if trust != TRUST_VERIFIED:
        out["trustLevel"] = trust

    source_tag = normalize_str(rec.get("sourceTag"))
    if source_tag and source_tag != "consensus":
        out["sourceTag"] = source_tag

    updated_at = int(rec.get("updatedAt") or 0)
    if updated_at > 0:
        out["updatedAt"] = updated_at

    return out


def sort_key(rec: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        rec.get("category", "mod"),
        normalize_str(rec.get("cfSlug")).lower(),
        normalize_str(rec.get("mrSlug")).lower(),
        normalize_str(rec.get("modIds")).lower(),
    )


def build_consensus(
    data_dir: str,
    output_dir: str,
    *,
    skip_hmcl: bool = False,
    skip_pcl: bool = False,
    skip_cfpa: bool = False,
    enrich_online: bool = False,
    enrich_limit: int = 1000,
    min_entries: int = 12000,
    allow_partial: bool = False,
    now_ts: Optional[int] = None,
) -> dict[str, Any]:
    start_time = time.time()
    now_ts = int(now_ts if now_ts is not None else time.time())
    os.makedirs(output_dir, exist_ok=True)

    print("==================================================")
    print("  Dawnland Mod i18n Consensus Builder v2")
    print("==================================================")

    merger = ConsensusMerger()

    # 1. Golden Seeds (highest priority verified consensus)
    seeds = load_seed_entries(data_dir, now_ts)
    seed_inserted = sum(1 for item in seeds if merger.add_or_merge(item))
    print(f"[1/6] Loaded {len(seeds)} curated seed entries ({seed_inserted} unique)")

    # 2. HMCL addon/mod.csv
    hmcl_count = 0
    hmcl_inserted = 0
    if not skip_hmcl:
        try:
            hmcl_entries = fetch_hmcl_entries(now_ts)
            hmcl_count = len(hmcl_entries)
            for item in hmcl_entries:
                if merger.add_or_merge(item):
                    hmcl_inserted += 1
            print(f"[2/6] Fetched {hmcl_count} entries from HMCL mod.csv (+{hmcl_inserted} new)")
        except Exception as exc:
            print(f"[2/6] Warning: HMCL fetch failed ({exc})")
    else:
        print("[2/6] Skipped HMCL mod.csv")

    # 3. PCL-CE mcmod.buf
    pcl_count = 0
    pcl_inserted = 0
    if not skip_pcl:
        try:
            pcl_entries = fetch_pcl_entries(now_ts)
            pcl_count = len(pcl_entries)
            for item in pcl_entries:
                if merger.add_or_merge(item):
                    pcl_inserted += 1
            print(f"[3/6] Decoded {pcl_count} entries from PCL-CE mcmod.buf (+{pcl_inserted} new / cross-slugs enriched)")
        except Exception as exc:
            print(f"[3/6] Warning: PCL-CE mcmod.buf fetch failed ({exc})")
    else:
        print("[3/6] Skipped PCL-CE mcmod.buf")

    # 4. Offline AI drafts (trustLevel = 1, never overwrites verified entries)
    ai_drafts_path = os.path.join(data_dir, "ai_drafts.json")
    ai_entries = load_ai_drafts(ai_drafts_path, now_ts)
    ai_inserted = sum(1 for item in ai_entries if merger.add_or_merge(item))
    print(f"[4/6] Loaded {len(ai_entries)} AI draft entries (+{ai_inserted} uncovered)")

    # 5. CFPA + Modrinth/MCIM Enrichment
    cfpa_enriched = 0
    if not skip_cfpa:
        try:
            cfpa_meta = fetch_cfpa_metadata()
            cfpa_enriched = enrich_with_cfpa(merger.records, cfpa_meta)
            print(f"[5/6] CFPA info.json enriched {cfpa_enriched} entries (metadata only, zero fake zhName)")
        except Exception as exc:
            print(f"[5/6] Warning: CFPA metadata fetch failed ({exc})")
    else:
        print("[5/6] Skipped CFPA metadata enrichment")

    cache_path = os.path.join(data_dir, "enrichment_cache.json")
    enrichment_cache = load_enrichment_cache(cache_path)
    mr_applied, summary_applied = apply_enrichment_cache(merger.records, enrichment_cache)
    if enrich_online:
        fetched_mr, fetched_mcim = refresh_enrichment_cache(
            merger.records, enrichment_cache, limit=enrich_limit
        )
        mr_applied2, summary_applied2 = apply_enrichment_cache(merger.records, enrichment_cache)
        mr_applied += fetched_mr + mr_applied2
        summary_applied += summary_applied2
        save_enrichment_cache(cache_path, enrichment_cache)
        print(
            f"      Online enrichment: +{fetched_mr} mrProjectId, +{fetched_mcim} MCIM summaries "
            f"(applied total: mrProjectId={mr_applied}, zhSummary={summary_applied})"
        )
    else:
        print(f"      Applied cached enrichment: mrProjectId={mr_applied}, zhSummary={summary_applied}")

    # 6. Quality Gate & Compact Packaging
    validated, dropped = validate_entries(merger.records)
    validated.sort(key=sort_key)

    by_category: dict[str, int] = {}
    by_source: dict[str, int] = {}
    summary_count = 0
    cjk_count = 0
    for rec in validated:
        cat = rec["category"]
        src = rec.get("sourceTag") or "consensus"
        by_category[cat] = by_category.get(cat, 0) + 1
        by_source[src] = by_source.get(src, 0) + 1
        if normalize_str(rec.get("zhSummary")):
            summary_count += 1
        if contains_cjk(rec["zhName"]):
            cjk_count += 1

    print(f"[6/6] Quality gate: kept={len(validated)}, dropped={dropped}, withCJK={cjk_count}, withSummary={summary_count}")
    print(f"      By category: {by_category}")
    print(f"      By source:   {by_source}")

    if not allow_partial:
        if not skip_hmcl and len(validated) < min_entries:
            raise RuntimeError(
                f"Quality gate failed: entryCount={len(validated)} < min_entries={min_entries}"
            )
        for required_cat in ("mod", "shaderpack", "resourcepack", "datapack"):
            if by_category.get(required_cat, 0) <= 0:
                raise RuntimeError(
                    f"Quality gate failed: category '{required_cat}' has 0 entries"
                )

    compact_list = [compact_record(rec) for rec in validated]

    out_json = os.path.join(output_dir, "consensus.json")
    out_gz = os.path.join(output_dir, "consensus.json.gz")
    out_md5 = os.path.join(output_dir, "consensus.json.gz.md5")
    out_version = os.path.join(output_dir, "version.json")

    json_str = json.dumps(compact_list, ensure_ascii=False, separators=(",", ":"))
    with open(out_json, "w", encoding="utf-8") as f:
        f.write(json_str)

    gz_bytes = gzip.compress(json_str.encode("utf-8"), compresslevel=9, mtime=0)
    with open(out_gz, "wb") as f:
        f.write(gz_bytes)

    gz_md5 = calculate_md5(out_gz)
    with open(out_md5, "w", encoding="utf-8") as f:
        f.write(f"{gz_md5}\n")

    version_tag = time.strftime("v%Y.%m.%d", time.gmtime(now_ts))
    version_meta = {
        "version": version_tag,
        "entryCount": len(compact_list),
        "updatedAt": now_ts,
        "md5": gz_md5,
        "downloadUrl": "consensus.json.gz",
        "byCategory": by_category,
        "bySource": by_source,
        "summaryCount": summary_count,
    }
    with open(out_version, "w", encoding="utf-8") as f:
        json.dump(version_meta, f, ensure_ascii=False, indent=2)
        f.write("\n")

    elapsed = time.time() - start_time
    raw_size_kb = os.path.getsize(out_json) / 1024
    gz_size_kb = os.path.getsize(out_gz) / 1024

    print("==================================================")
    print(f"Build Complete in {elapsed:.2f}s | Entries: {len(compact_list)}")
    print(f"Raw JSON:   {raw_size_kb:.2f} KB -> {out_json}")
    print(f"Gzip (.gz): {gz_size_kb:.2f} KB -> {out_gz}")
    print(f"MD5 Hash:   {gz_md5}")
    print("==================================================")
    return version_meta


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Dawnland Mod Translation Consensus Package")
    parser.add_argument("--data-dir", default=os.path.join(REPO_ROOT, "data"), help="Input data directory")
    parser.add_argument("--output-dir", default=os.path.join(REPO_ROOT, "dist"), help="Output directory")
    parser.add_argument("--skip-hmcl", action="store_true", help="Skip fetching HMCL mod.csv")
    parser.add_argument("--skip-pcl", action="store_true", help="Skip fetching PCL-CE mcmod.buf")
    parser.add_argument("--skip-cfpa", action="store_true", help="Skip fetching CFPA info.json")
    parser.add_argument("--enrich-online", action="store_true", help="Query Modrinth/MCIM APIs to update enrichment_cache.json")
    parser.add_argument("--enrich-limit", type=int, default=1000, help="Max new items per online enrichment pass")
    parser.add_argument("--min-entries", type=int, default=12000, help="Minimum entries required by quality gate")
    parser.add_argument("--allow-partial", action="store_true", help="Bypass quality gate checks (for offline testing)")
    args = parser.parse_args()

    build_consensus(
        data_dir=args.data_dir,
        output_dir=args.output_dir,
        skip_hmcl=args.skip_hmcl,
        skip_pcl=args.skip_pcl,
        skip_cfpa=args.skip_cfpa,
        enrich_online=args.enrich_online,
        enrich_limit=args.enrich_limit,
        min_entries=args.min_entries,
        allow_partial=args.allow_partial,
    )


if __name__ == "__main__":
    main()
