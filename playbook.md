# 通用视频下载 → 转录图文笔记 → 借鉴分析（插件：{{PLUGIN_ID}}）

支持 **抖音 / B站 / YouTube 等多平台视频**。允许调用以下插件与工具路径（禁止把 Cookie 或任何凭据写入日志、笔记或工作目录）：

- 统一源拉取脚本：`{{PLUGIN_DIR}}\.venv\Scripts\python.exe -u "{{PLUGIN_DIR}}\scripts\fetch.py"`
- 插件数据目录：`{{PLUGIN_DATA}}`
- 转写与抽帧流水线：同一个 `{{PLUGIN_DIR}}\.venv\Scripts\python.exe` + `{{PLUGIN_DIR}}\skills\media-pipeline\scripts\`（这台若另有 Whisper venv，`transcribe.py` 会按 state.json 自己切过去）
- 大文件目录：`{{PLUGIN_STORAGE}}`（视频在 `video\`，工作目录在 `work\`）
- 开工先跑一次 `& "{{PLUGIN_DIR}}\.venv\Scripts\python.exe" "{{PLUGIN_DIR}}\scripts\config.py"`：几行 `CONTEXT` 说明这台机器用 GPU 还是 CPU 转写、目录在哪；有 `MISSING` 行先照提示补，补不了报 `STATUS: blocked`。CPU 转写比视频本身还慢时先告诉主人大概要多久

## 标准步骤

1. **Layer 0：探测 & 下载单集视频（绝不一口气拉整套合集！）**
   ```powershell
   & "{{PLUGIN_DIR}}\.venv\Scripts\python.exe" -u "{{PLUGIN_DIR}}\scripts\fetch.py" "<视频链接>" --cookies "{{PLUGIN_DATA}}\cookies.json" --outbox ".\.outbox"
   ```
   - **B站合集 / 多 P 规矩**：`fetch.py` 默认只下链接指向的**当前这一集**（`--no-playlist`，最高 720p 兼顾 PPT 清晰度与磁盘体积），同时把合集总集数与各集标题写进同名 `.json`；做完当前这一集后，在回复里告知主人「该合集共 N 集，如需继续做第 2~N 集或整套建书请告知」。
   - **抖音过期扫码**：自动截清晰二维码写入 `.\.outbox\qr.png` + `qr.txt` 发飞书，扫完自动回写 Cookie 续跑；退出码 `5`/`6` 报 `STATUS: blocked`。

2. **Layer 1 & 2：按视频时长分档抽帧 + 本地 Whisper 转写（有卡用 GPU，没有用 CPU）**
   - 建工作目录 `{{PLUGIN_STORAGE}}\work\<YYYY-MM-DD>-<简短英文名>`（不放临时目录）。
   - **短视频（≤20 分钟，如抖音口播/动画）**：带 `--every 15` 抽帧；
   - **长视频（>20 分钟，如 B 站技术课程/讲座）**：**不加 `--every 15`**（避免爆出几百张重复图），仅靠场景变化检测抽 PPT 翻页帧（或 `--every 90` 兜底）。
   - 跑转写：针对技术课传入简短术语表 `--glossary "ARMv8,EL2,Hypervisor,..."`（≤50 词），显著提升专有名词准确率。

3. **Layer 3：结构化图文文章 + 借鉴分析**
   - 长视频按逻辑章节分节（每 15–20 分钟一个大节），挑 4–12 张有信息量的 PPT/代码/架构图放 `<work>\img\`；
   - 顶部注明来源（平台、UP 主/作者、标题、时长、原链接；若属合集注明第几集/共几集）；
   - 若主人要求「分析对我们的借鉴意义」，先调 `xpanel_dossier_list` / `xpanel_recall` 对照在研项目写 `## 对我们的借鉴意义`；
   - 跑 `render.py "<work>\doc.md"` 出本地 `<work>\doc.html`。

4. **Layer 4：同步入库（绝不发飞书文档）**
   - 单集入库 `publish_xpanel.py` 进 `book-claude-ai-c04`（《读过的文章》）；若主人明确要整套合集，可先 `xpanel_book_create` 建书再按集挂章节。
   - 最后用中文简洁回复：笔记标题与 ID、核心要点（3–5 条）、合集目录情况（如有）及借鉴意义。
