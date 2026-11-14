#!/usr/bin/env python3
"""
Dawnland Mod i18n Consensus Builder
Fetches upstream metadata, merges authoritative seed translations,
and generates compressed consensus.json.gz and its MD5 checksum.
"""

import os
import sys
import json
import gzip
import hashlib
import time
import argparse
import urllib.request
import re

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED_FILE = os.path.join(REPO_ROOT, "data", "seed_consensus.json")
CFPA_INFO_URL = "https://raw.githubusercontent.com/CFPAOrg/Minecraft-Mod-Language-Package/main/config/info.json"

def calculate_md5(filepath: str) -> str:
    hasher = hashlib.md5()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()

def main():
    parser = argparse.ArgumentParser(description="Build Dawnland Mod Translation Consensus Package")
    parser.add_argument("--output-dir", default=os.path.join(REPO_ROOT, "dist"), help="Output directory")
    args = parser.parse_args()

    start_time = time.time()
    os.makedirs(args.output_dir, exist_ok=True)

    print("==================================================")
    print("  Dawnland Mod i18n Consensus Builder")
    print("==================================================")

    # 1. Load Seed Consensus
    seed_map = {}
    if os.path.exists(SEED_FILE):
        with open(SEED_FILE, "r", encoding="utf-8") as f:
            seeds = json.load(f)
            for item in seeds:
                raw_modids = item.get("modIds") or item.get("modid") or ""
                modids = [m.strip().lower() for m in raw_modids.split(";") if m.strip()]
                for mid in modids:
                    seed_map[mid] = {
                        "modid": mid,
                        "raw_name": item.get("rawName") or item.get("raw_name") or mid,
                        "zh_name": item.get("zhName") or item.get("zh_name") or "",
                        "zh_short": item.get("zhShortName") or "",
                        "aliases": [a.strip() for a in (item.get("zhAliases") or "").split(";") if a.strip()],
                        "cf_slug": item.get("cfSlug"),
                        "mr_slug": item.get("mrSlug"),
                        "cf_id": item.get("cfId"),
                        "wiki_id": item.get("wikiId"),
                        "confidence": 1.0,
                        "source": "seed"
                    }
        print(f"[1/4] Loaded {len(seed_map)} mod mappings from seed_consensus.json")
    else:
        print(f"[1/4] Warning: {SEED_FILE} not found!")

    # 2. Fetch CFPA official info.json (1450+ mods metadata)
    cfpa_info = {}
    print(f"[2/4] Fetching CFPA upstream metadata from {CFPA_INFO_URL} ...")
    try:
        req = urllib.request.Request(CFPA_INFO_URL, headers={"User-Agent": "Dawnland-i18n-Builder/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            cfpa_info = json.loads(resp.read().decode("utf-8"))
        print(f"      Fetched {len(cfpa_info)} mods from CFPA info.json")
    except Exception as e:
        print(f"      Warning: Failed to fetch CFPA info.json ({e}). Proceeding with seed only.")

    # 3. Merge & Enrich
    consensus_map = dict(seed_map)
    enriched_count = 0

    for slug, info in cfpa_info.items():
        slug_clean = slug.lower()
        modid_cand = slug_clean.replace("-", "_")
        cf_id = info.get("id")
        raw_name = info.get("name", "")

        target = consensus_map.get(modid_cand) or consensus_map.get(slug_clean)
        if target:
            if not target.get("cf_id") and cf_id:
                target["cf_id"] = cf_id
            if not target.get("cf_slug"):
                target["cf_slug"] = slug
            if not target.get("raw_name"):
                target["raw_name"] = raw_name
            enriched_count += 1

    print(f"[3/4] Enriched {enriched_count} mods with official CurseForge metadata")

    # Sort entries by modid
    consensus_list = sorted(consensus_map.values(), key=lambda x: x["modid"])

    # 4. Write Outputs
    print(f"[4/4] Writing output packages to {args.output_dir} ...")
    out_json = os.path.join(args.output_dir, "consensus.json")
    out_gz = os.path.join(args.output_dir, "consensus.json.gz")
    out_md5 = os.path.join(args.output_dir, "consensus.json.gz.md5")

    json_str = json.dumps(consensus_list, ensure_ascii=False, indent=2)
    with open(out_json, "w", encoding="utf-8") as f:
        f.write(json_str)

    with gzip.open(out_gz, "wt", encoding="utf-8") as f:
        f.write(json_str)

    gz_md5 = calculate_md5(out_gz)
    with open(out_md5, "w", encoding="utf-8") as f:
        f.write(f"{gz_md5}\n")

    elapsed = time.time() - start_time
    raw_size_kb = os.path.getsize(out_json) / 1024
    gz_size_kb = os.path.getsize(out_gz) / 1024

    print("==================================================")
    print(f"Build Complete in {elapsed:.2f} seconds!")
    print(f"Total Entries: {len(consensus_list)}")
    print(f"Raw JSON:      {raw_size_kb:.2f} KB -> {out_json}")
    print(f"Gzip (.gz):    {gz_size_kb:.2f} KB -> {out_gz}")
    print(f"MD5 Hash:      {gz_md5} -> {out_md5}")
    print("==================================================")

if __name__ == "__main__":
    main()
