# Dawnland Mod i18n (模组译名共识数据库)

Minecraft 模组中文译名共识自动化构建仓库。本项目通过 GitHub Actions 定期聚合上游权威数据（CFPA、Modrinth 及社区黄金种子库），每周全自动生成并发布轻量级、高置信度的 `consensus.json.gz` 模组中英对照字典，为 Dawnland Launcher（及第三方启动器）提供秒级、离线高可用的模组识别服务。

---

## 🌟 架构理念：本地优先 (Local-First) 与静态分发

1. **零后端负担**：启动器无需通过动态 Web API 集中查询与投票，直接通过 CDN / GitHub Release 获取静态字典。
2. **极速体验**：字典仅约 **5 KB ~ 50 KB**（Gzip 压缩），启动器解压后直接在内存中进行纳秒级哈希查找。
3. **分层优先级（严格自顶向下）**：
   - 🥇 **用户本地自定义译名（最高优先级）**：启动器本地私有保存，绝不上传、绝不被覆盖。
   - 🥈 **本仓库共识字典（第二优先级）**：包含社区公认、高置信度的权威中文译名。
   - 🥉 **模组原生英文名 / 文件名（回退兜底）**。

---

## 📁 目录结构

```text
dawnland-mod-i18n/
├── .github/
│   └── workflows/
│       └── build_and_release.yml   # 每周定时自动构建并发布 Release 的工作流
├── data/
│   └── seed_consensus.json         # 核心模组（Create、JEI、AE2 等）基石种子库
├── scripts/
│   └── build_consensus.py          # 纯标准库构建脚本，执行数据清洗、富化、Gzip 与 MD5 生成
├── .gitignore
└── README.md
```

---

## 🚀 本地开发与构建

项目采用纯 Python 3 标准库编写，**无需安装任何额外 pip 依赖**。

### 执行构建
```bash
python scripts/build_consensus.py
```

构建产物将输出在 `dist/` 目录下：
- `dist/consensus.json`：未经压缩的完整 JSON 字典。
- `dist/consensus.json.gz`：Gzip 高压缩格式（仅约 5 KB，启动器下载使用）。
- `dist/consensus.json.gz.md5`：用于启动器轻量检测是否有更新的校验哈希。

---

## 🔄 GitHub Actions 自动发布规范

每周一 UTC 03:00（北京时间 11:00），GitHub Actions 会自动运行构建脚本，并向 `latest` Tag 覆盖发布以下资源：
- `https://github.com/<owner>/dawnland-mod-i18n/releases/download/latest/consensus.json.gz`
- `https://github.com/<owner>/dawnland-mod-i18n/releases/download/latest/consensus.json.gz.md5`

启动器端仅需在启动时或定期比对 `consensus.json.gz.md5`，一致时跳过下载，不一致时一次性静默拉取并更新本地缓存。

---

## 📄 开源许可证

MIT License
