# 怎么用

## 最简单的用法

在飞书或 xpanel 里把视频链接发给天枢，说一句要做什么，比如：

- 「把这个视频做成笔记 https://www.bilibili.com/video/BV…」
- 「转写这个抖音视频，顺便抓一下评论区」
- 「这个合集接着做第 3 集」

天枢认出链接后会自动用这个插件：先看这台机器和这条链接的情况，再下载、抽帧、转写、写笔记、入库，最后回你笔记标题和要点。

## 设置（「设置」页签）

| 选项 | 作用 | 范围 |
|---|---|---|
| 笔记默认放哪本书 | 填书或章的编号；空着就每次现场挑 | 几台同步 |
| 下载清晰度上限 | 默认 720，讲 PPT 和代码够清楚、又不占盘 | 几台同步 |
| 常用术语 | 逗号分隔的人名、产品名、模块名，帮转写认对专有名词 | 几台同步 |
| 这台用哪个转写模型 | 空着按显卡自动选；也可以填 `medium`、`small` 或本地模型目录 | 只这台 |

## 合集

B 站合集一次只做链接指向的那一集，不会一口气拉二十个小时。做完会告诉你「合集共 N 集，做到第几集」，要继续就说「接着做第 x 集」。

## 抖音要登录时

抖音登录过期，插件会截一张二维码发给你，用抖音扫一下就继续；扫码超时这一单会停下等你。

## 自己在命令行跑

```powershell
$py = "$env:USERPROFILE\.xpanel\plugins\installed\video-notes\.venv\Scripts\python.exe"
$vn = "$env:USERPROFILE\.xpanel\plugins\installed\video-notes"
& $py "$vn\scripts\fetch.py" "<链接>" --status   # 只看情况，不下载
& $py "$vn\scripts\fetch.py" "<链接>"            # 下载这一集
& $py "$vn\scripts\config.py"                    # 这台用 GPU 还是 CPU、目录在哪、缺什么
```

## 出问题时

- 「这台缺 ffmpeg」：装上（`winget install Gyan.FFmpeg`），或在 `~/.xpanel/plugins/data/video-notes/state.json` 写 `{"tools": {"ffmpeg": "<路径>"}}`。
- 第一次转写卡住不动：在国内下模型要镜像，在 `~/.xpanel/node.json` 写 `"mirrors": {"hf": "https://hf-mirror.com"}`。
- 想重下一条已经下过的视频：命令后加 `--force`。
