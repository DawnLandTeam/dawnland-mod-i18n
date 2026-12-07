#!/usr/bin/env python3
"""
Offline incremental AI draft translator for uncovered popular Modrinth resources.
Generates low-trust (trustLevel = 1) entries into data/ai_drafts.json so popular
new mods/shaders/resourcepacks/datapacks still get Chinese display names.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from typing import Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from sources.ai_draft_source import load_ai_drafts
from sources.common import (
    TRUST_AI_DRAFT,
    atomic_write_json,
    contains_cjk,
    extract_short_zh_name,
    fetch_json,
    merge_semicolon_tokens,
    normalize_slug,
    normalize_str,
)
from sources.hmcl_source import fetch_hmcl_entries
from sources.pcl_source import fetch_pcl_entries
from sources.seed_source import load_seed_entries

MODRINTH_SEARCH_URL = "https://api.modrinth.com/v2/search"
CATEGORY_TO_MR_TYPE = {
    "mod": "mod",
    "shaderpack": "shader",
    "resourcepack": "resourcepack",
    "datapack": "datapack",
}


def collect_covered_identifiers(data_dir: str, include_upstream: bool = True) -> tuple[set[str], set[str]]:
    """Collect already-covered (category:mr_slug) and (category:mr_project_id) keys."""
    now_ts = int(time.time())
    covered_slugs: set[str] = set()
    covered_pids: set[str] = set()

    records: list[dict[str, Any]] = []
    records.extend(load_seed_entries(data_dir, now_ts))
    records.extend(load_ai_drafts(os.path.join(data_dir, "ai_drafts.json"), now_ts))

    if include_upstream:
        try:
            records.extend(fetch_hmcl_entries(now_ts))
        except Exception as exc:
            print(f"Warning: failed to load HMCL for coverage check: {exc}")
        try:
            records.extend(fetch_pcl_entries(now_ts))
        except Exception as exc:
            print(f"Warning: failed to load PCL for coverage check: {exc}")

    for rec in records:
        cat = normalize_str(rec.get("category") or "mod").lower()
        mr_slug = normalize_slug(rec.get("mrSlug"))
        cf_slug = normalize_slug(rec.get("cfSlug"))
        mr_pid = normalize_str(rec.get("mrProjectId"))
        if mr_slug:
            covered_slugs.add(f"{cat}:{mr_slug}")
        if cf_slug:
            covered_slugs.add(f"{cat}:{cf_slug}")
        if mr_pid:
            covered_pids.add(f"{cat}:{mr_pid}")
    return covered_slugs, covered_pids


def discover_uncovered_candidates(
    covered_slugs: set[str],
    covered_pids: set[str],
    per_category_limit: int = 100,
) -> list[dict[str, str]]:
    """Query Modrinth search sorted by downloads to find popular uncovered items."""
    candidates: list[dict[str, str]] = []
    for category, mr_type in CATEGORY_TO_MR_TYPE.items():
        fetched = 0
        offset = 0
        while fetched < per_category_limit:
            batch_size = min(100, per_category_limit - fetched)
            facets = urllib.parse.quote(json.dumps([[f"project_type:{mr_type}"]]))
            url = f"{MODRINTH_SEARCH_URL}?limit={batch_size}&offset={offset}&index=downloads&facets={facets}"
            data = fetch_json(url, timeout=20, retries=2)
            hits = data.get("hits", [])
            if not hits:
                break
            for hit in hits:
                slug = normalize_slug(hit.get("slug")) or ""
                pid = normalize_str(hit.get("project_id"))
                title = normalize_str(hit.get("title"))
                desc = normalize_str(hit.get("description"))
                if not slug or not title:
                    continue
                if f"{category}:{slug}" in covered_slugs or (pid and f"{category}:{pid}" in covered_pids):
                    continue
                candidates.append(
                    {
                        "category": category,
                        "mrProjectId": pid,
                        "mrSlug": slug,
                        "rawName": title,
                        "description": desc[:160],
                    }
                )
                covered_slugs.add(f"{category}:{slug}")
            fetched += len(hits)
            offset += len(hits)
            if len(hits) < batch_size:
                break
    return candidates


def parse_llm_translation_response(raw_text: str) -> list[dict[str, str]]:
    """Parse JSON array from LLM output, stripping optional markdown code fences."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    data = json.loads(cleaned)
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        data = data["items"]
    if not isinstance(data, list):
        raise ValueError("Expected JSON array from LLM")
    return [item for item in data if isinstance(item, dict)]


def translate_batch_openai(
    batch: list[dict[str, str]],
    *,
    api_key: str,
    base_url: str,
    model: str,
) -> list[dict[str, str]]:
    """Translate a batch of candidate resources via OpenAI-compatible Chat Completions."""
    prompt_items = [
        {
            "category": c["category"],
            "slug": c["mrSlug"],
            "title": c["rawName"],
            "description": c["description"],
        }
        for c in batch
    ]
    system_prompt = (
        "You translate Minecraft mod/shader/resourcepack/datapack titles into concise, natural Simplified Chinese. "
        "Return ONLY a JSON array of objects with keys: slug, zhName, zhShortName, zhAliases. "
        "zhName should follow '中文译名 (Original Name)' unless concise enough; zhShortName must be <= 12 chars without parentheses; "
        "zhAliases semicolon-separated keywords. Every zhName MUST contain Simplified Chinese characters."
    )
    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(prompt_items, ensure_ascii=False)},
        ],
    }
    endpoint = base_url.rstrip("/") + "/chat/completions"
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "Dawnland-i18n-Builder/2.0",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    content = body["choices"][0]["message"]["content"]
    return parse_llm_translation_response(content)


def build_draft_entries(
    candidates: list[dict[str, str]],
    llm_items: list[dict[str, str]],
    now_ts: int,
) -> list[dict[str, Any]]:
    by_slug = {c["mrSlug"]: c for c in candidates}
    results: list[dict[str, Any]] = []
    for item in llm_items:
        slug = normalize_slug(item.get("slug"))
        if not slug or slug not in by_slug:
            continue
        src = by_slug[slug]
        zh_name = normalize_str(item.get("zhName"))
        if not zh_name or not contains_cjk(zh_name):
            continue
        zh_short = normalize_str(item.get("zhShortName")) or extract_short_zh_name(zh_name)
        zh_aliases = merge_semicolon_tokens(item.get("zhAliases"), zh_short, src["rawName"], lower=False)
        results.append(
            {
                "category": src["category"],
                "mrProjectId": src["mrProjectId"] or None,
                "mrSlug": slug,
                "rawName": src["rawName"],
                "zhName": zh_name,
                "zhShortName": zh_short,
                "zhAliases": zh_aliases,
                "trustLevel": TRUST_AI_DRAFT,
                "sourceTag": "ai_draft",
                "updatedAt": now_ts,
            }
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate offline AI translation drafts for uncovered Modrinth projects")
    parser.add_argument("--data-dir", default=os.path.join(REPO_ROOT, "data"))
    parser.add_argument("--per-category-limit", type=int, default=100)
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--max-translate", type=int, default=100)
    parser.add_argument("--dry-run", action="store_true", help="List uncovered candidates without calling any LLM API")
    args = parser.parse_args()

    covered_slugs, covered_pids = collect_covered_identifiers(args.data_dir, include_upstream=True)
    candidates = discover_uncovered_candidates(
        covered_slugs, covered_pids, per_category_limit=args.per_category_limit
    )

    by_cat: dict[str, int] = {}
    for c in candidates:
        by_cat[c["category"]] = by_cat.get(c["category"], 0) + 1
    print(f"Discovered {len(candidates)} uncovered candidates across Modrinth top-{args.per_category_limit}: {by_cat}")

    if args.dry_run:
        for c in candidates[:25]:
            print(f"  [{c['category']}] {c['mrSlug']} ({c['mrProjectId']}): {c['rawName']}")
        return

    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("OPENAI_API_KEY environment variable is required when not using --dry-run")

    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip()

    drafts_path = os.path.join(args.data_dir, "ai_drafts.json")
    existing: list[dict[str, Any]] = []
    if os.path.exists(drafts_path):
        with open(drafts_path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
            if isinstance(loaded, list):
                existing = loaded

    now_ts = int(time.time())
    to_translate = candidates[: args.max_translate]
    added: list[dict[str, Any]] = []
    for i in range(0, len(to_translate), args.batch_size):
        batch = to_translate[i : i + args.batch_size]
        llm_items = translate_batch_openai(batch, api_key=api_key, base_url=base_url, model=model)
        added.extend(build_draft_entries(batch, llm_items, now_ts))

    merged = existing + added
    atomic_write_json(drafts_path, merged, indent=2)
    print(f"Appended {len(added)} AI drafts -> {drafts_path} (total: {len(merged)})")


if __name__ == "__main__":
    main()
