# 通用视频下载 → 转录图文笔记 → 借鉴分析（插件：{{PLUGIN_ID}}）

支持 **抖音 / B站 / YouTube 等多平台视频**。允许调用以下插件与工具路径（禁止把 Cookie 或任何凭据写入日志、笔记或工作目录）：

- 统一源拉取脚本：`{{PLUGIN_DIR}}\.venv\Scripts\python.exe -u "{{PLUGIN_DIR}}\scripts\fetch.py"`
- 插件数据目录：`{{PLUGIN_DATA}}`（`history.jsonl` 是这台做过的每一步）
- 转写与抽帧流水线：同一个 `{{PLUGIN_DIR}}\.venv\Scripts\python.exe` + `{{PLUGIN_DIR}}\skills\media-pipeline\scripts\`（这台若另有 Whisper venv，`transcribe.py` 会按 state.json 自己切过去）
- 大文件目录：`{{PLUGIN_STORAGE}}`（视频在 `video\`，工作目录在 `work\`）
- 主人设的选项：默认书 `{{option.book}}`（空 = 现场选）、清晰度上限 `{{option.maxHeight}}`、常用术语 `{{option.glossary}}`

## 第一步：先看上下文（不下载）

```powershell
& "{{PLUGIN_DIR}}\.venv\Scripts\python.exe" -u "{{PLUGIN_DIR}}\scripts\fetch.py" "<视频链接>" --status
```

几行 `CONTEXT` 就是全部上下文，照着做，不用再读文件或探测：
- `machine`：GPU 还是 CPU 转写、ffmpeg 在不在、大文件盘还剩多少。`ffmpeg=MISSING` 报 `STATUS: blocked`；`asr=cpu` 且视频很长时先告诉主人大概要多久（CPU 约是视频时长的一半）。
- `history`：这条链接是不是合集、合集做到第几集（`done p1 publish (note …)`）、这一集下过没有。
- `notes already in xpanel`：别的机器已经写过这条视频的笔记 → 先问主人要不要重做，不要直接再写一遍。
- `next`：接下来要做的步骤。

## 标准步骤

1. **Layer 0：下载单集视频（绝不一口气拉整套合集！）**
   ```powershell
   & "{{PLUGIN_DIR}}\.venv\Scripts\python.exe" -u "{{PLUGIN_DIR}}\scripts\fetch.py" "<视频链接>" --outbox ".\.outbox"
   ```
   - 这台下过、文件还在的会立刻回已有路径（`cached=history`），不重下；真要重下加 `--force`。
   - **B站合集 / 多 P 规矩**：只下链接指向的**当前这一集**（`--no-playlist`，清晰度上限按选项），合集总集数与各集标题写进同名 `.json`；做完当前这一集后，按 `CONTEXT history` 告知主人「该合集共 N 集，已做第 x 集，如需继续请告知」。
   - **抖音过期扫码**：自动截清晰二维码写入 `.\.outbox\qr.png` + `qr.txt` 发飞书，扫完自动回写 Cookie 续跑；退出码 `5`/`6` 报 `STATUS: blocked`。

2. **Layer 1 & 2：按视频时长分档抽帧 + 本地 Whisper 转写（有卡用 GPU，没有用 CPU）**
   - 建工作目录 `{{PLUGIN_STORAGE}}\work\<YYYY-MM-DD>-<简短英文名>`（不放临时目录）。
   - **短视频（≤20 分钟，如抖音口播/动画）**：带 `--every 15` 抽帧；
   - **长视频（>20 分钟，如 B 站技术课程/讲座）**：**不加 `--every 15`**（避免爆出几百张重复图），仅靠场景变化检测抽 PPT 翻页帧（或 `--every 90` 兜底）。
   - 跑转写：针对技术课传入简短术语表 `--glossary "ARMv8,EL2,Hypervisor,..."`（≤50 词），显著提升专有名词准确率；不传就用主人设的常用术语。

3. **Layer 3：结构化图文文章 + 借鉴分析**
   - 长视频按逻辑章节分节（每 15–20 分钟一个大节），挑 4–12 张有信息量的 PPT/代码/架构图放 `<work>\img\`；
   - 顶部注明来源（平台、UP 主/作者、标题、时长、原链接；若属合集注明第几集/共几集）；
   - 若主人要求「分析对我们的借鉴意义」，先调 `xpanel_dossier_list` / `xpanel_recall` 对照在研项目写 `## 对我们的借鉴意义`；
   - 跑 `render.py "<work>\doc.md"` 出本地 `<work>\doc.html`。

4. **Layer 4：同步入库（绝不发飞书文档）**
   - 放哪：默认书 `{{option.book}}` 有值就放那里（是书的编号就用 `xpanel_book_toc` 挑章）；空着就用 `xpanel_book_place` 现场选。若主人明确要整套合集，可先 `xpanel_book_create` 建书再按集挂章节。
   - 入库一定带 `--src <CONTEXT history 里的视频编号>`（合集再加 `--page <第几集>`）：笔记打上 `src:<编号>` 标签，别的机器就知道这条写过了，合集进度也记上：
     ```powershell
     & "{{PLUGIN_DIR}}\.venv\Scripts\python.exe" "{{PLUGIN_DIR}}\skills\media-pipeline\scripts\publish_xpanel.py" "<work>\doc.md" --id <笔记编号> --parent <章编号> --src <视频编号> [--page N]
     ```
   - 最后用中文简洁回复：笔记标题与 ID、核心要点（3–5 条）、合集目录情况（如有）及借鉴意义。
