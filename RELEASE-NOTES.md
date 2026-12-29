# V1.4.0 · 测试 / Pre-release
- 自动检测说话和耳语，候选区间可手动审阅；保留无语言 ASMR 时段。
- 相对路径、设置本地保存、模型按硬件推荐、CPU/NVIDIA CUDA 推理及 NVENC (H.264) 导出选项。
- 首次安装依赖见 README；首次模型下载需要互联网，音视频始终本地处理；不会自动抓取直播。
- 测试：33/33 自动化回归；合成双声道语音 CPU 模型 + FFmpeg 剪切通过；没有针对真实耳语的准确率保证。Windows 原生便携 EXE 启动及物理 CUDA/NVENC 尚未验证；云端 Wine/Xvfb 兼容环境启动失败，不能视为 Windows 测试。先用短素材测试。
- 为避免不确定的第三方再分发权利，公开便携候选版要求用户明确启动一次官方固定依赖下载/校验；不安装全局 Python、CUDA Toolkit 或改系统 PATH。可选 VC++ 运行库若缺失由用户从 Microsoft 官方安装。不是完全离线的一次性发布，首次必须具备联网条件。
- 下载、许可、SHA256 校验说明见 portable README 和 THIRD-PARTY-NOTICES.md。
