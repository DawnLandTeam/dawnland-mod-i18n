# 数据来源与版权归属声明 (Data Attribution)

`dawnland-mod-i18n` 的构建脚本与工具代码采用 **MIT License** 开源；聚合生成的译名字典数据 (`dist/consensus.json*`、`data/enrichment_cache.json`) 尊重并保留各上游社区数据源的原始版权与署名：

1. **MC百科 (`mcmod.cn`)**
   - HMCL 与 PCL-CE 内置模组译名映射表底层整理自 MC百科社区维护的数据。
   - Copyright © MC百科 (`mcmod.cn`). All Rights Reserved.
2. **HMCL (`HMCL-dev/HMCL`)**
   - 使用来源：`HMCL/src/main/resources/assets/addon/mod.csv`（GPL-3.0）。
   - 原始文件包含约 31,600+ 条模组元数据（过滤无中文译名的纯英文条目后，提供约 13,700+ 条有效中文译名、`wikiId`、CurseForge/Modrinth Slug、常用缩写及 `modId` 映射）。
3. **PCL-CE (`PCL-Community/PCL-CE`)**
   - 使用来源：`PCL.Launcher/Resources/mcmod.buf`（Apache-2.0）。
   - 用于交叉补全缺失的跨平台 `cfSlug` / `mrSlug` 与独有百科条目。
4. **CFPA (`CFPAOrg/Minecraft-Mod-Language-Package`)**
   - 使用来源：`config/info.json`。
   - 仅用于回填 CurseForge `cfProjectId` 与规范英文原名 `rawName`（不生成英文假译名）。
5. **Modrinth API v2 (`api.modrinth.com`) & MCIM (`mod.mcimirror.top`)**
   - Modrinth 提供官方 `mrProjectId` 映射与热门非 Mod 资源发现。
   - MCIM (`mcmod-info-mirror`) 提供模组/光影/材质包中文简介 (`zhSummary`)。
6. **Dawnland 社区黄金种子库与 AI 草案 (`data/seeds/*.json`, `data/ai_drafts.json`)**
   - 由 Dawnland 社区精选校验的高频模组、光影、材质包与数据包中文译名，以及针对长尾未覆盖资源的低信任 AI 草案 (`trustLevel: 1`)。
