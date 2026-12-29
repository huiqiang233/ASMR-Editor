# 第三方组件和许可
本项目原创 Python/Go 代码采用 MIT；第三方依赖、模型、二进制及转载许可文件不受本项目 MIT 许可覆盖。
- Python：PSF；https://www.python.org/downloads/
- faster-whisper：MIT，https://github.com/SYSTRAN/faster-whisper/tree/v1.2.1 。普通源码安装使用原版依赖；便携版的 patch_fw.py 仅将不使用的 PyAV 直接音频解码改为可选延迟导入。原始项目的 MIT 许可保留。
- CTranslate2：MIT；https://github.com/OpenNMT/CTranslate2/tree/v4.9.5 。官方 Windows wheel 内含 Intel 与 NVIDIA 运行库；精确再分发 notice 尚待确认，因此公开候选版不在 ZIP 中重新分发该 wheel，由使用者主动从官方固定版本下载并核验。
- Silero VAD：MIT；https://github.com/snakers4/silero-vad 。
- FFmpeg：GPLv3 BtbN shared build，https://ffmpeg.org/legal.html 。公开包从官方渠道下载、校验，不二次发布 FFmpeg 二进制；licenses/FFmpeg-CORRESPONDING-SOURCE.txt 指向固定源码与构建脚本。自行重新发布 FFmpeg 时需满足对应完整源码义务。
- NVIDIA cuBLAS/CUDA/cuDNN：NVIDIA 专有许可，https://docs.nvidia.com/cuda/archive/12.8.2/eula/index.html ，https://docs.nvidia.com/deeplearning/cudnn/backend/v9.8.0/reference/eula.html 。它们不是 MIT；可选 GPU 通过明确同意的官方依赖安装流程获取。
- Intel OpenMP：Intel developer tools EULA，Wheel 中精确运行库的再分发指定与嵌套 notices 尚待确认，公开 ZIP 不二次分发。
- Microsoft VC++ 运行库：缺失时由使用者从官方页面下载安装，https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist 。
- NumPy、ONNX Runtime、tokenizers、Hugging Face Hub 等见 licenses/DEPENDENCIES.tsv 与安装后二进制包的原始 dist-info 许可文件。模型权重单独适用模型卡及其原始许可，不包含在源码与发布候选 ZIP。
第三方许可证原文存于 licenses/（非本项目版权声明）。不要省略第三方许可/来源声明。
