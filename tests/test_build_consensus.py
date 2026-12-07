"""Unit tests for Dawnland Mod i18n multi-source consensus pipeline."""

from __future__ import annotations

import gzip
import json
import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from build_consensus import (
    ConsensusMerger,
    build_consensus,
    compact_record,
    enrich_with_cfpa,
    validate_entries,
)
from generate_ai_drafts import build_draft_entries, parse_llm_translation_response
from sources.cfpa_source import parse_cfpa_metadata
from sources.common import TRUST_AI_DRAFT, TRUST_VERIFIED
from sources.enrichment_source import apply_enrichment_cache
from sources.hmcl_source import parse_hmcl_mod_csv
from sources.pcl_source import parse_pcl_mcmod_buf


def _encode_varint(value: int) -> bytes:
    buf = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            buf.append(b | 0x80)
        else:
            buf.append(b)
            break
    return bytes(buf)


def _encode_proto_entry(wiki_id: int, zh_name: str, cf_slug: str = "", mr_slug: str = "") -> bytes:
    inner = bytearray()
    if wiki_id:
        inner.extend(_encode_varint((1 << 3) | 0))
        inner.extend(_encode_varint(wiki_id))
    for field_num, text in ((2, zh_name), (3, cf_slug), (4, mr_slug)):
        if text:
            raw = text.encode("utf-8")
            inner.extend(_encode_varint((field_num << 3) | 2))
            inner.extend(_encode_varint(len(raw)))
            inner.extend(raw)
    outer = bytearray()
    outer.extend(_encode_varint((1 << 3) | 2))
    outer.extend(_encode_varint(len(inner)))
    outer.extend(inner)
    return bytes(outer)


class ConsensusBuilderTests(unittest.TestCase):
    def test_hmcl_csv_parses_quoted_commas_and_short_rows(self) -> None:
        csv_text = (
            "# Header comment\n"
            '2,industrial-craft,industrial-craft,工业时代2,"Industrial Craft 2",IC2,IC2;ic2\n'
            '100,quoted-mod,,"带逗号的名称",\"Mod, With Comma\",,quoted_mod\n'
            "101,short-row,,短行模组\n"
            "102,english-only,,English Only Mod\n"
            "103,bad-row,,\n"
        )
        entries = parse_hmcl_mod_csv(csv_text, now_ts=1000)
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]["wikiId"], 2)
        self.assertEqual(entries[0]["zhShortName"], "工业时代2")
        self.assertEqual(entries[0]["zhName"], "工业时代2 (Industrial Craft 2)")
        self.assertEqual(entries[0]["modIds"], "ic2")
        self.assertIn("IC2", entries[0]["zhAliases"])
        self.assertEqual(entries[1]["rawName"], "Mod, With Comma")
        self.assertEqual(entries[2]["cfSlug"], "short-row")
        self.assertEqual(entries[2]["zhShortName"], "短行模组")

    def test_pcl_protobuf_gzip_decode_and_duplicate_wiki_merge(self) -> None:
        buf = gzip.compress(
            _encode_proto_entry(27301, "回溯 (Rollback)", cf_slug="rollback")
            + _encode_proto_entry(27301, "回溯 (Rollback)", mr_slug="rollback-mod")
            + _encode_proto_entry(29961, "实体模型特性兼容：拾光定影 (EMF Compat: Exposure)", "emf-compat-exposure", "u71mw0ra")
        )
        entries = parse_pcl_mcmod_buf(buf, now_ts=2000)
        self.assertEqual(len(entries), 3)

        merger = ConsensusMerger()
        for e in entries:
            merger.add_or_merge(e)
        self.assertEqual(len(merger.records), 2)
        rollback = next(r for r in merger.records if r["wikiId"] == 27301)
        self.assertEqual(rollback["cfSlug"], "rollback")
        self.assertEqual(rollback["mrSlug"], "rollback-mod")

    def test_cfpa_only_enriches_and_never_creates_fake_zh(self) -> None:
        merger = ConsensusMerger()
        merger.add_or_merge(
            {
                "category": "mod",
                "cfSlug": "absent-by-design",
                "mrSlug": None,
                "cfProjectId": None,
                "mrProjectId": None,
                "modIds": "absent_by_design",
                "rawName": "",
                "zhName": "设计缺席 (Absent by Design)",
                "zhShortName": "设计缺席",
                "zhAliases": "设计缺席",
                "zhSummary": "",
                "wikiId": 1000,
                "trustLevel": TRUST_VERIFIED,
                "sourceTag": "hmcl_mcmod",
                "updatedAt": 100,
            }
        )
        cfpa = parse_cfpa_metadata(
            {
                "absent-by-design": {"id": 305840, "name": "Absent by Design"},
                "untranslated-english-only": {"id": 999999, "name": "Untranslated English Only"},
            }
        )
        enriched = enrich_with_cfpa(merger.records, cfpa)
        self.assertEqual(enriched, 1)
        self.assertEqual(len(merger.records), 1)
        self.assertEqual(merger.records[0]["cfProjectId"], "305840")
        self.assertEqual(merger.records[0]["rawName"], "Absent by Design")

    def test_precedence_seed_over_hmcl_over_ai_draft_and_non_mod_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = os.path.join(tmp, "data")
            seeds_dir = os.path.join(data_dir, "seeds")
            out_dir = os.path.join(tmp, "dist")
            os.makedirs(seeds_dir, exist_ok=True)

            with open(os.path.join(seeds_dir, "mods.json"), "w", encoding="utf-8") as f:
                json.dump(
                    [
                        {
                            "category": "mod",
                            "cfSlug": "create",
                            "mrSlug": "create",
                            "modIds": "create;flywheel",
                            "rawName": "Create",
                            "zhName": "机械动力 (Create)",
                            "zhShortName": "机械动力",
                            "wikiId": 2973,
                        }
                    ],
                    f,
                    ensure_ascii=False,
                )
            with open(os.path.join(seeds_dir, "shaderpacks.json"), "w", encoding="utf-8") as f:
                json.dump(
                    [
                        {
                            "category": "shaderpack",
                            "mrSlug": "photon-shader",
                            "mrProjectId": "lLqFfGNs",
                            "rawName": "Photon Shaders",
                            "zhName": "光子光影 (Photon Shaders)",
                            "zhShortName": "光子光影",
                        }
                    ],
                    f,
                    ensure_ascii=False,
                )
            with open(os.path.join(seeds_dir, "resourcepacks.json"), "w", encoding="utf-8") as f:
                json.dump(
                    [
                        {
                            "category": "resourcepack",
                            "mrSlug": "fresh-animations",
                            "rawName": "Fresh Animations",
                            "zhName": "灵动动画 (Fresh Animations)",
                            "zhShortName": "灵动动画",
                        }
                    ],
                    f,
                    ensure_ascii=False,
                )
            with open(os.path.join(seeds_dir, "datapacks.json"), "w", encoding="utf-8") as f:
                json.dump(
                    [
                        {
                            "category": "datapack",
                            "mrSlug": "terralith",
                            "rawName": "Terralith",
                            "zhName": "Terralith地形拓展",
                            "zhShortName": "Terralith地形拓展",
                        }
                    ],
                    f,
                    ensure_ascii=False,
                )
            with open(os.path.join(data_dir, "ai_drafts.json"), "w", encoding="utf-8") as f:
                json.dump(
                    [
                        {
                            "category": "mod",
                            "mrSlug": "create",
                            "rawName": "Create",
                            "zhName": "机翻创造 (Create)",
                            "zhShortName": "机翻创造",
                        },
                        {
                            "category": "mod",
                            "mrSlug": "brand-new-mod",
                            "mrProjectId": "newMod123",
                            "rawName": "Brand New Mod",
                            "zhName": "全新模组 (Brand New Mod)",
                            "zhShortName": "全新模组",
                        },
                    ],
                    f,
                    ensure_ascii=False,
                )
            with open(os.path.join(data_dir, "enrichment_cache.json"), "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "modrinth": {"create": {"projectId": "LNytGWDc", "title": "Create"}},
                        "mcim_mr": {"LNytGWDc": "一款结合美学与机械自动化的模组。"},
                        "mcim_cf": {},
                    },
                    f,
                    ensure_ascii=False,
                )

            meta = build_consensus(
                data_dir=data_dir,
                output_dir=out_dir,
                skip_hmcl=True,
                skip_pcl=True,
                skip_cfpa=True,
                allow_partial=True,
                now_ts=1700000000,
            )
            self.assertEqual(meta["entryCount"], 5)
            self.assertEqual(meta["byCategory"]["shaderpack"], 1)
            self.assertEqual(meta["byCategory"]["resourcepack"], 1)
            self.assertEqual(meta["byCategory"]["datapack"], 1)
            self.assertEqual(meta["summaryCount"], 1)

            with open(os.path.join(out_dir, "consensus.json"), "r", encoding="utf-8") as f:
                out_entries = json.load(f)

            create_entry = next(e for e in out_entries if e.get("mrSlug") == "create")
            self.assertEqual(create_entry["zhName"], "机械动力 (Create)")
            self.assertEqual(create_entry["mrProjectId"], "LNytGWDc")
            self.assertEqual(create_entry["zhSummary"], "一款结合美学与机械自动化的模组。")
            self.assertNotIn("trustLevel", create_entry)  # defaults to 3 in Rust

            ai_entry = next(e for e in out_entries if e.get("mrSlug") == "brand-new-mod")
            self.assertEqual(ai_entry["trustLevel"], TRUST_AI_DRAFT)
            self.assertEqual(ai_entry["sourceTag"], "ai_draft")

    def test_validate_drops_english_only_non_seed(self) -> None:
        kept, dropped = validate_entries(
            [
                {"category": "mod", "cfSlug": "eng-only", "rawName": "Eng Only", "zhName": "Eng Only"},
                {"category": "mod", "cfSlug": "fabric-api", "rawName": "Fabric API", "zhName": "Fabric API", "_is_seed": True},
            ]
        )
        self.assertEqual(dropped, 1)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["cfSlug"], "fabric-api")

    def test_compact_record_omits_empty_values(self) -> None:
        c = compact_record(
            {
                "category": "shaderpack",
                "cfSlug": None,
                "mrSlug": "bsl-shaders",
                "modIds": "",
                "rawName": "BSL Shaders",
                "zhName": "BSL光影",
                "zhShortName": "BSL光影",
                "zhAliases": "",
                "zhSummary": "",
                "wikiId": 0,
                "trustLevel": 3,
                "sourceTag": "consensus",
                "updatedAt": 12345,
            }
        )
        self.assertEqual(
            c,
            {
                "category": "shaderpack",
                "zhName": "BSL光影",
                "mrSlug": "bsl-shaders",
                "rawName": "BSL Shaders",
                "updatedAt": 12345,
            },
        )

    def test_enrichment_cache_application(self) -> None:
        entries = [
            {"category": "mod", "mrSlug": "sodium", "mrProjectId": None, "cfProjectId": "394468", "rawName": "", "zhSummary": ""}
        ]
        cache = {
            "modrinth": {"sodium": {"projectId": "AANobbMI", "title": "Sodium"}},
            "mcim_mr": {"AANobbMI": "高性能渲染优化模组"},
            "mcim_cf": {},
        }
        mr_applied, sum_applied = apply_enrichment_cache(entries, cache)
        self.assertEqual((mr_applied, sum_applied), (1, 1))
        self.assertEqual(entries[0]["mrProjectId"], "AANobbMI")
        self.assertEqual(entries[0]["zhSummary"], "高性能渲染优化模组")

    def test_ai_draft_parser_and_validator(self) -> None:
        raw_llm = '```json\n[{"slug":"demo-mod","zhName":"演示模组 (Demo Mod)","zhShortName":"演示模组","zhAliases":"演示"},{"slug":"bad-mod","zhName":"English Only"}]\n```'
        parsed = parse_llm_translation_response(raw_llm)
        candidates = [
            {"category": "mod", "mrProjectId": "abc123", "mrSlug": "demo-mod", "rawName": "Demo Mod", "description": ""},
            {"category": "mod", "mrProjectId": "def456", "mrSlug": "bad-mod", "rawName": "Bad Mod", "description": ""},
        ]
        drafts = build_draft_entries(candidates, parsed, now_ts=5000)
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["trustLevel"], TRUST_AI_DRAFT)
        self.assertEqual(drafts[0]["zhName"], "演示模组 (Demo Mod)")


if __name__ == "__main__":
    unittest.main()
