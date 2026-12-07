"""Incremental Modrinth project ID & MCIM Chinese summary enrichment cache."""

from __future__ import annotations

import json
import os
import urllib.parse
from typing import Any

from .common import atomic_write_json, fetch_json, normalize_slug, normalize_str, post_json

MODRINTH_PROJECTS_URL = "https://api.modrinth.com/v2/projects"
MCIM_MODRINTH_TRANSLATE_URL = "https://mod.mcimirror.top/translate/modrinth"
MCIM_CURSEFORGE_TRANSLATE_URL = "https://mod.mcimirror.top/translate/curseforge"


def load_enrichment_cache(cache_path: str) -> dict[str, dict[str, Any]]:
    default = {"modrinth": {}, "mcim_mr": {}, "mcim_cf": {}}
    if not os.path.exists(cache_path):
        return default
    try:
        with open(cache_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return default
        return {
            "modrinth": data.get("modrinth") if isinstance(data.get("modrinth"), dict) else {},
            "mcim_mr": data.get("mcim_mr") if isinstance(data.get("mcim_mr"), dict) else {},
            "mcim_cf": data.get("mcim_cf") if isinstance(data.get("mcim_cf"), dict) else {},
        }
    except Exception:
        return default


def refresh_enrichment_cache(
    entries: list[dict[str, Any]],
    cache: dict[str, dict[str, Any]],
    limit: int = 1000,
) -> tuple[int, int]:
    """Incrementally query Modrinth API and MCIM translate API for missing IDs/summaries."""
    mr_cache = cache.setdefault("modrinth", {})
    mcim_mr = cache.setdefault("mcim_mr", {})
    mcim_cf = cache.setdefault("mcim_cf", {})

    # Prioritize entries with mrSlug missing mrProjectId (seeds & high-priority first)
    prioritized = sorted(
        entries,
        key=lambda e: (
            0 if e.get("_is_seed") else 1,
            0 if e.get("category") != "mod" else 1,
            0 if e.get("cfProjectId") else 1,
            int(e.get("wikiId") or 9999999),
        ),
    )

    slugs_to_fetch: list[str] = []
    seen_slugs: set[str] = set()
    for e in prioritized:
        slug = normalize_slug(e.get("mrSlug"))
        if not slug or slug in seen_slugs:
            continue
        if not e.get("mrProjectId") and slug not in mr_cache:
            seen_slugs.add(slug)
            slugs_to_fetch.append(slug)
            if len(slugs_to_fetch) >= limit:
                break

    fetched_mr = 0
    for i in range(0, len(slugs_to_fetch), 80):
        batch = slugs_to_fetch[i : i + 80]
        ids_param = urllib.parse.quote(json.dumps(batch, separators=(",", ":")))
        try:
            items = fetch_json(f"{MODRINTH_PROJECTS_URL}?ids={ids_param}", timeout=20, retries=2)
            found_slugs: set[str] = set()
            if isinstance(items, list):
                for proj in items:
                    if not isinstance(proj, dict):
                        continue
                    s = normalize_slug(proj.get("slug"))
                    pid = normalize_str(proj.get("id"))
                    if s and pid:
                        found_slugs.add(s)
                        mr_cache[s] = {
                            "projectId": pid,
                            "title": normalize_str(proj.get("title")),
                            "downloads": int(proj.get("downloads") or 0),
                        }
                        fetched_mr += 1
            for s in batch:
                if s not in found_slugs and s not in mr_cache:
                    # Mark negative lookup so subsequent builds skip dead slugs
                    mr_cache[s] = {"projectId": ""}
        except Exception as exc:
            print(f"      Warning: Modrinth batch lookup failed: {exc}")

    # Apply newly resolved Modrinth project IDs onto entries before querying MCIM
    apply_enrichment_cache(entries, cache)

    # Fetch MCIM Chinese summaries for Modrinth project IDs
    mr_ids_to_fetch: list[str] = []
    seen_mr_ids: set[str] = set()
    for e in prioritized:
        pid = normalize_str(e.get("mrProjectId"))
        if pid and pid not in seen_mr_ids and pid not in mcim_mr and not e.get("zhSummary"):
            seen_mr_ids.add(pid)
            mr_ids_to_fetch.append(pid)
            if len(mr_ids_to_fetch) >= limit:
                break

    fetched_mcim = 0
    for i in range(0, len(mr_ids_to_fetch), 100):
        batch = mr_ids_to_fetch[i : i + 100]
        try:
            resp = post_json(MCIM_MODRINTH_TRANSLATE_URL, {"project_ids": batch}, timeout=20, retries=2)
            found_ids: set[str] = set()
            if isinstance(resp, list):
                for item in resp:
                    if not isinstance(item, dict):
                        continue
                    pid = normalize_str(item.get("project_id"))
                    tr = normalize_str(item.get("translated"))
                    if pid and tr:
                        found_ids.add(pid)
                        mcim_mr[pid] = tr
                        fetched_mcim += 1
            for pid in batch:
                if pid not in found_ids and pid not in mcim_mr:
                    mcim_mr[pid] = ""
        except Exception as exc:
            print(f"      Warning: MCIM Modrinth translate batch failed: {exc}")

    # Fetch MCIM Chinese summaries for CurseForge project IDs when mr summary is absent
    cf_ids_to_fetch: list[int] = []
    seen_cf_ids: set[int] = set()
    for e in prioritized:
        cf_pid_str = normalize_str(e.get("cfProjectId"))
        if not cf_pid_str or not cf_pid_str.isdigit():
            continue
        if e.get("zhSummary") or (e.get("mrProjectId") and mcim_mr.get(e["mrProjectId"])):
            continue
        if cf_pid_str in mcim_cf:
            continue
        cf_num = int(cf_pid_str)
        if cf_num not in seen_cf_ids:
            seen_cf_ids.add(cf_num)
            cf_ids_to_fetch.append(cf_num)
            if len(cf_ids_to_fetch) >= limit:
                break

    for i in range(0, len(cf_ids_to_fetch), 100):
        batch = cf_ids_to_fetch[i : i + 100]
        try:
            resp = post_json(MCIM_CURSEFORGE_TRANSLATE_URL, {"modids": batch}, timeout=20, retries=2)
            found_cf: set[str] = set()
            if isinstance(resp, list):
                for item in resp:
                    if not isinstance(item, dict):
                        continue
                    mid = str(item.get("modid") or "").strip()
                    tr = normalize_str(item.get("translated"))
                    if mid and tr:
                        found_cf.add(mid)
                        mcim_cf[mid] = tr
                        fetched_mcim += 1
            for mid_num in batch:
                mid_s = str(mid_num)
                if mid_s not in found_cf and mid_s not in mcim_cf:
                    mcim_cf[mid_s] = ""
        except Exception as exc:
            print(f"      Warning: MCIM CurseForge translate batch failed: {exc}")

    return fetched_mr, fetched_mcim


def apply_enrichment_cache(entries: list[dict[str, Any]], cache: dict[str, dict[str, Any]]) -> tuple[int, int]:
    """Populate missing mrProjectId, rawName, and zhSummary from enrichment_cache."""
    mr_cache = cache.get("modrinth", {})
    mcim_mr = cache.get("mcim_mr", {})
    mcim_cf = cache.get("mcim_cf", {})

    mr_applied = 0
    summary_applied = 0
    for e in entries:
        slug = normalize_slug(e.get("mrSlug"))
        if slug and slug in mr_cache:
            cached = mr_cache[slug]
            if isinstance(cached, dict):
                pid = normalize_str(cached.get("projectId"))
                if pid and not e.get("mrProjectId"):
                    e["mrProjectId"] = pid
                    mr_applied += 1
                title = normalize_str(cached.get("title"))
                if title and not e.get("rawName"):
                    e["rawName"] = title

        if not e.get("zhSummary"):
            mr_pid = normalize_str(e.get("mrProjectId"))
            cf_pid = normalize_str(e.get("cfProjectId"))
            summary = ""
            if mr_pid and mcim_mr.get(mr_pid):
                summary = normalize_str(mcim_mr[mr_pid])
            elif cf_pid and mcim_cf.get(cf_pid):
                summary = normalize_str(mcim_cf[cf_pid])
            if summary:
                e["zhSummary"] = summary
                summary_applied += 1

    return mr_applied, summary_applied


def save_enrichment_cache(cache_path: str, cache: dict[str, dict[str, Any]]) -> None:
    atomic_write_json(cache_path, cache, indent=None)
