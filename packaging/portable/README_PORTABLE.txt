ASMR 自动剪辑助手 V1.4.0 · Windows x64 公开测试版

1. 完整解压到可写目录。Windows 10 22H2 / Windows 11 x64。基础包内置 Python 3.13.17、Tkinter 及许可已明确的依赖；不需要另外安装 Python 或全局 pip。
2. 首次双击 Install-Dependencies.bat，阅读下载清单与第三方条款后输入 YES。程序校验固定官方 wheel / FFmpeg 归档的 SHA256 和大小，仅向工具目录写入文件；不修改系统 PATH 或上传媒体。
3. CPU 版下载 CT2 (约23 MiB) 和 FFmpeg (约89 MiB)；GPU-Setup 版额外下载官方 NVIDIA CUDA/cuDNN 运行库（约1.17 GiB）。不含语音模型；首次识别时另下载所选公开模型。可在全部依赖下载完成后离线处理本地文件。
4. 成功后双击 ASMREditor.exe。诊断：diagnostic.bat。若 Windows 未安装 VC++ x64 运行库且提示缺少 MSVCP140.dll，请通过官方 https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist 安装；此程序不会自动安装。
5. GPU 请使用兼容的 NVIDIA 显卡与最新合适的显示驱动。软件不安装/更改驱动，也不需要完整 CUDA Toolkit。NVENC 视频编码与 CUDA 语音推理是两条独立路径。
6. 仅本地处理，不抓取/上传视频、不含模型、原素材不修改。设置、模型、日志写在程序目录。退出后可移动整个目录。
7. 如果固定 FFmpeg 日更源因上游保留期限被移除，用源码版按 README 安装 FFmpeg；请勿从不可信站点下载。支持主动下载官方固定归档到一个目录，然后在 CMD 中运行 Install-Dependencies.bat --offline-dir "目录"；所有 SHA256 仍被校验。
8. 项目代码 MIT，但第三方依赖/模型另有许可。保留 licenses 和 THIRD-PARTY-NOTICES.md。公开包不二次分发 Intel、NVIDIA、CT2、FFmpeg 或 Microsoft VC++ 安装程序。用户通过官方渠道自行获取。
9. 预发布测试：云端 33/33 测试及 tiny 合成样本 CPU 剪辑测试通过。原生 Windows GUI 启动和物理 GPU 尚未验证；不保证真实耳语识别准确率。建议先短素材测试。

本软件无需登录，首次明确确认的依赖下载和模型下载之外，素材不联网。
