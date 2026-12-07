"""Pure-stdlib gzip+protobuf decoder for PCL-CE mcmod.buf."""

from __future__ import annotations

import gzip
from typing import Any

from .common import (
    TRUST_VERIFIED,
    extract_paren_raw_name,
    extract_short_zh_name,
    fetch_bytes,
    merge_semicolon_tokens,
    normalize_slug,
    normalize_str,
)

PCL_MCMOD_BUF_URL = "https://raw.githubusercontent.com/PCL-Community/PCL-CE/dev/PCL.Launcher/Resources/mcmod.buf"


def _read_varint(buf: bytes, idx: int) -> tuple[int, int]:
    shift = 0
    val = 0
    while idx < len(buf):
        b = buf[idx]
        idx += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, idx
        shift += 7
    raise ValueError("Truncated protobuf varint")


def _decode_proto_fields(buf: bytes) -> dict[int, list[Any]]:
    idx = 0
    out: dict[int, list[Any]] = {}
    length = len(buf)
    while idx < length:
        tag, idx = _read_varint(buf, idx)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if wire_type == 0:
            val, idx = _read_varint(buf, idx)
            out.setdefault(field_num, []).append(val)
        elif wire_type == 1:
            if idx + 8 > length:
                raise ValueError("Truncated 64-bit protobuf field")
            idx += 8
        elif wire_type == 2:
            size, idx = _read_varint(buf, idx)
            if idx + size > length:
                raise ValueError("Truncated length-delimited protobuf field")
            out.setdefault(field_num, []).append(buf[idx : idx + size])
            idx += size
        elif wire_type == 5:
            if idx + 4 > length:
                raise ValueError("Truncated 32-bit protobuf field")
            idx += 4
        else:
            raise ValueError(f"Unsupported protobuf wire type: {wire_type}")
    return out


def parse_pcl_mcmod_buf(raw_bytes: bytes, now_ts: int) -> list[dict[str, Any]]:
    """Decode PCL-CE mcmod.buf (optionally gzipped) into normalized entries.

    Top-level field 1 (repeated bytes) -> CompDatabaseEntry:
      1: WikiId (varint)
      2: ChineseName (utf-8)
      3: CurseForgeSlug (utf-8)
      4: ModrinthSlug (utf-8)
    """
    payload = gzip.decompress(raw_bytes) if raw_bytes[:2] == b"\x1f\x8b" else raw_bytes
    top = _decode_proto_fields(payload)

    entries: list[dict[str, Any]] = []
    for item_bytes in top.get(1, []):
        if not isinstance(item_bytes, (bytes, bytearray)):
            continue
        fields = _decode_proto_fields(bytes(item_bytes))
        wiki_id = int(fields.get(1, [0])[0]) if fields.get(1) else 0
        zh_full = normalize_str(fields.get(2, [b""])[0].decode("utf-8", errors="replace"))
        cf_slug = normalize_slug(fields.get(3, [b""])[0].decode("utf-8", errors="replace"))
        mr_slug = normalize_slug(fields.get(4, [b""])[0].decode("utf-8", errors="replace"))

        if not zh_full:
            continue
        if not (cf_slug or mr_slug or wiki_id > 0):
            continue

        zh_short = extract_short_zh_name(zh_full)
        raw_name = extract_paren_raw_name(zh_full)
        zh_aliases = merge_semicolon_tokens(zh_short, raw_name, lower=False)

        entries.append(
            {
                "category": "mod",
                "cfProjectId": None,
                "cfSlug": cf_slug,
                "mrProjectId": None,
                "mrSlug": mr_slug,
                "modIds": "",
                "rawName": raw_name,
                "zhName": zh_full,
                "zhShortName": zh_short,
                "zhAliases": zh_aliases,
                "zhSummary": "",
                "wikiId": wiki_id,
                "trustLevel": TRUST_VERIFIED,
                "sourceTag": "pcl_mcmod",
                "updatedAt": now_ts,
            }
        )
    return entries


def fetch_pcl_entries(now_ts: int, url: str = PCL_MCMOD_BUF_URL) -> list[dict[str, Any]]:
    raw = fetch_bytes(url, timeout=30, retries=3)
    return parse_pcl_mcmod_buf(raw, now_ts)
