# 重制大屏孪生演示

场景为虚构厂区。片中巡检路线、四足步态、机械臂与输送线状态由脚本设定。第六幕另列产品已有的本地协议验收回执，两者没有数据连接。

在仓库根目录运行以下命令。渲染需要 Python、MuJoCo 3.10、NumPy、Pillow、支持离屏渲染的 OpenGL 环境和 ffmpeg。字体默认使用 macOS 的 Arial Unicode，可通过 TWIN_FONT 指定支持中文的 TrueType 字体。本机已使用 wonderduck-rl 项目的 .venv/bin/python 渲染。输出为 artifacts 下的 720p 镜头和 JPG 预览。

    python promo/digital_twin/render.py frames
    python promo/digital_twin/render.py tour
    python promo/digital_twin/render.py station
    python promo/digital_twin/embed.py

导出整片需要 Playwright Python、Chrome、Pillow、ffmpeg 和 ffprobe。本机使用 Miniconda 的 Python。检查会遍历八幕并测试自动回环、暂停和离线播放。

    python tests/showcase_browser.py
    python promo/digital_twin/export.py

完整离线页面为 docs/physical-ai-os-showcase.html，完整视频为 artifacts/physical-ai-os-showcase.mp4。
