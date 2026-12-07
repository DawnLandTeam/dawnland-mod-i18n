# Dawnland Mod i18n (模组译名共识数据库)

Minecraft 模组、光影、材质包与数据包中文译名共识自动化构建仓库。通过 GitHub Actions 定期聚合多方权威开源数据，生成轻量级、高置信度的 `consensus.json.gz` 字典，为 Dawnland Launcher 提供离线高可用、分层信任保护的译名识别与中文检索能力。

---

## 🌟 多源聚合与信任分层架构

1. **L1 · Dawnland 分类种子库 (`data/seeds/*.json`) — `trustLevel: 3`**
   - 覆盖核心高频 Mod、Top 光影 (`shaderpack`)、材质包 (`resourcepack`)、数据包 (`datapack`) 及其别名与简称。
2. **L2 · HMCL `addon/mod.csv` (`HMCL-dev/HMCL`) — `trustLevel: 3`**
   - 从 31,600+ 条原始映射中过滤纯英文占位项后，提取 **13,700+** 条社区公认模组中文译名、`wikiId`、双平台 Slug、缩写别名与 `modIds`。
3. **L3 · PCL-CE `mcmod.buf` (`PCL-Community/PCL-CE`) — `trustLevel: 3`**
   - 纯 Python 标准库解码 Gzip+Protobuf，交叉补全缺失的跨平台 `cfSlug` / `mrSlug` 与独有条目。
4. **L4 · CFPA 元数据富化 (`CFPAOrg/Minecraft-Mod-Language-Package`)**
   - 仅利用 `config/info.json` 回填 `cfProjectId` 与规范 `rawName`（**严格禁止将英文名写入 `zhName`**）。
5. **L5 · Modrinth API v2 & MCIM (`mod.mcimirror.top`) 增量缓存 (`data/enrichment_cache.json`)**
   - 批量回填 `mrProjectId` 并拉取中文简介 `zhSummary`。
6. **L6 · 离线 AI 译名草案 (`data/ai_drafts.json`) — `trustLevel: 1`**
   - 针对尚未被 L1–L5 覆盖的热门资源生成低优先级中文草案，客户端内置单调信任保护，可随时被社区/用户译名自动升级。

---

## 📁 目录结构

```text
dawnland-mod-i18n/
├── .github/workflows/build_and_release.yml  # 测试、构建与 Release 发布工作流
├── data/
│   ├── seeds/                               # 分类黄金种子库 (mods/shaderpacks/resourcepacks/datapacks)
│   ├── ai_drafts.json                       # 离线 AI 译名草案 (trustLevel=1)
│   └── enrichment_cache.json                # Modrinth ID & MCIM 中文简介增量缓存
├── scripts/
│   ├── sources/                             # 各数据源独立适配器
│   ├── build_consensus.py                   # 多源归并、质量门禁与紧凑打包主脚本
│   └── generate_ai_drafts.py                # 离线 AI 草案增量生成脚本
├── tests/
│   └── test_build_consensus.py              # 离线单元测试
├── DATA_ATTRIBUTION.md                      # 数据来源与版权声明
└── README.md
```

---

## 🚀 本地开发、测试与构建

全部脚本采用 **Python 3 标准库** 编写，**无需安装额外 pip 依赖**。

### 1. 运行单元测试
```bash
python -m unittest discover -s tests -v
```

### 2. 构建共识字典
```bash
# 使用本地缓存 + 上游静态数据源构建
python scripts/build_consensus.py --output-dir dist

# 同时在线增量刷新 Modrinth ID 与 MCIM 中文简介缓存
python scripts/build_consensus.py --output-dir dist --enrich-online --enrich-limit 1500
```

构建产物输出在 `dist/` 目录：
- `dist/consensus.json`：紧凑格式 JSON 字典（省略空字段以减小体积，与客户端 `#[serde(default)]` 完全兼容）。
- `dist/consensus.json.gz`：Gzip 高压缩字典。
- `dist/consensus.json.gz.md5`：校验哈希。
- `dist/version.json`：包含 `version`、`entryCount`、`md5`、`byCategory`、`bySource`、`summaryCount` 的发布元数据。

### 3. 发现并生成 AI 译名草案（可选）
```bash
# 仅统计当前未覆盖的热门 Modrinth 项目（不调用 LLM）
python scripts/generate_ai_drafts.py --dry-run --per-category-limit 100

# 使用 OpenAI 兼容接口增量补全
export OPENAI_API_KEY="sk-..."
python scripts/generate_ai_drafts.py --per-category-limit 100 --max-translate 60
```

---

## 📄 开源与数据声明

- **脚本与工具代码**：基于 MIT License 开源。
- **聚合字典数据**：原始数据版权归 MC百科 (`mcmod.cn`)、HMCL、PCL-CE、CFPA、Modrinth 及 MCIM 等上游社区与平台所有，详见 [DATA_ATTRIBUTION.md](./DATA_ATTRIBUTION.md)。
