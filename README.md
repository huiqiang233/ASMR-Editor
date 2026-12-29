# ASMR 自动剪辑助手 V1.4.0

**测试版 / Pre-release** · Windows x64。项目原创代码 MIT；依赖与模型各自适用其许可证。见 [第三方许可](THIRD-PARTY-NOTICES.md) 和 [发布说明](RELEASE-NOTES.md)。

### GitHub 使用方式

- 源码：下载仓库后双击 setup.bat，再双击 start.bat；也可使用 GitHub Releases 便携候选版。
- 便携候选版：解压至可写目录，运行 Install-Dependencies.bat，阅读提示并确认从官方固定来源下载所缺依赖，成功后双击 ASMREditor.exe。首次选模型需要联网下载对应公开权重。
- 不传任何账户、音频、视频、设置或缓存；不对素材做任何联网操作。
- 未经过 Windows 原生便携启动测试，请先使用短素材验证。

Windows 本地桌面工具：自动发现说话/耳语时段，提供候选时间线，删除这些时间段的**音频和对应画面**，保留其他原始 ASMR 声音。不是把人声从混合音频中分离（同一时刻讲话和敲击都存在时，两者会一起被剪掉）。只处理用户手动下载好的本地素材；不关注直播状态、不抓取或下载直播回放、不登录网站、不上传任何音视频、不修改源文件。首次识别联网只下载公开模型权重。

## 更新现有安装（已下载模型无需重新下载）

先退出旧版程序。将本压缩包里的 ASMR-Editor-V1 文件夹内容合并到现有工具目录，只覆盖同名源码、启动脚本和说明文件。**保留 models、.venv、bin、已有剪辑计划和素材**。不要先删除原目录，不必重新运行 setup.bat。已下载的大模型（例如 large-v3）继续从同一 models/whisper 缓存读取。从 V1.3.0 更新至 V1.4.0 只需覆盖 gui.py、runtime_support.py、README.md、TEST-RESULTS.txt，并新增 test_v140.py；更早版可以合并完整包。不要覆盖 settings.json（若已有）。

## V1.4.0 新增

既有模型下拉列表按本机显卡显存、内存及所选设备动态标注一个 `（推荐）`。例如有 12GiB 显存的 RTX 5070 在 auto/CUDA 模式可优先标记 large-v3；CPU 模式更重视内存和时间，通常标记 small/base。模型推荐只是经验起步建议：显存较足可对比 large-v3（偏质量）与 turbo（偏速度），内存/显存较弱先试小模型。实际占用随运行库、音频、其他程序而变，尤其不保证 ASMR 耳语准确率。多 GPU 无法确定默认卡时按保守容量估计；查询失败时用轻量建议。推荐标注**不会替你切换所选模型/设备，也不改已保存参数**；用户主动从下拉中选择才会更新。硬件查询用 Windows 物理内存 API、NVIDIA nvidia-smi 短超时等，在后台完成，不会下载模型或执行推理。

参考模型大小与相对速度（非本站程序实测显存要求）：https://github.com/openai/whisper#available-models-and-languages 和 https://github.com/SYSTRAN/faster-whisper 。

## V1.3.0 新增（保留功能）

- 导出策略 `auto（安全分组）` 默认将小间隔的相邻保留段合并为较长编码批次，减少重复打开源视频、seek 和 NVENC 初始化。每组采用同一视频解码路径：按原来的 CFR 帧网格精确选择保留帧，重新连续编号；音频单独按采样序号裁切、保留源采样率/声道、每个边界分别淡化，再合并。未保留段不出现在输出，不使用不准确的关键帧 stream copy。
- 有界分组仅处理相邻间隔 ≤10秒、跨度 ≤150秒、最多6段、保留时长比例 ≥66%且保守音频分支预算 ≤384 MiB 的组；长间隔或开销风险较大的组保持传统逐段。某组失败则只清除该组临时文件，改按原逐段策略使用同一编码器重试；显式 NVENC 不自动改成 CPU，auto 编码器在 NVENC 最终失败时仍安全改 CPU。可在 GUI 选择“传统逐段（兼容 / 对比）”以对比旧算法或处理个别特殊素材。NVENC P5/CQ19、CPU fast/CRF19默认画质均不变。当前未盲目强制开启 NVDEC，因为已有 CPU 滤镜和显存传输会影响实际速度。
- 导出也可以安全中断：点击“中断导出”或关闭窗口时确认取消，程序停止当前 FFmpeg、清理自己创建的中间文件、保留原素材/计划/已有文件。最终成品音画校验通过才发布，发布为同卷完整文件操作；若恰好提交完成则正常报告成品，不误报已取消。ETA 以实际输出媒体时间为基准，不将待丢弃的源时长当成输出进度。
- **实际云 CPU A/B（不是 RTX 5070 的 NVENC 基准）**：960×540/30fps 60秒合成测试视频，30保留段、约45秒输出、可变短间隔，逐段30批12.058秒，有界分组5批8.035秒，1.50×（耗时约减少33.4%）。1350帧、48kHz双声道、视频/音频时长差0.001秒以内，源哈希不变。不同素材/间隔/驱动的实际提升可能不同，长间隔不保证更快。可运行 `benchmark_v130.py --encoder cpu` 或 `--encoder nvenc` 对比，本测试仅生成合成画面和非音乐测试音，不读取用户素材。

## V1.2.0 新增（保留功能）

- 切换剪除/保留、删除、编辑、全选疑似后按实际时间区间而非旧行号重新选中。若候选合并，保留重叠最多的当前行；移除行则选邻近时间；多选合并去重。尽量保持原来的滚动时间位置，而不是跳回列表开头。
- 视频导出编码器可选 auto / CPU libx264 / NVIDIA NVENC。auto 默认先检查 FFmpeg 是否支持 h264_nvenc 并实际编码专门生成的 0.2 秒黑画面验证硬件；失败说明原因并回退 CPU。实际 NVENC 切段若失败则清理整个中间尝试、从头用 CPU 编码；不会混用两种编码器，也不会提前生成未验证成品。显式 NVENC 模式失败则停止，不自动回退。WAV 不用视频编码器。
- 导出时基于 FFmpeg 实际输出媒体时戳显示进度、当前阶段滚动 ETA 和真实编码器；分段编码的估计不含最终合并，进入合并后重新估时。估时不采用片段数量（长短差异大）。导出选择和口腔音开关会随原有设置自动保存。
- **保留口腔音（实验）**独立开关、默认关闭，开启后优先自动剪掉具有高置信语言证据的 ASR 词；VAD-only、哈姆/嗯啊等疑似口腔音、弱文本/非语言候选仍保留在灰色复核列表，不直接丢掉。在极严格档也以该独立策略为优先。由于真实耳语可能恰好被识别成弱文本，这个模式会漏掉部分讲话，建议先试听一小段并在需要时手动选灰色区间。强语言与口腔音同时出现仍可能随缓冲一起被剪。没有开启时，原四档覆盖策略不变。

## V1.1.0 新增（保留功能）

- 实时预计剩余时间及预计完成时间：只用已完成识别窗口实际耗时滚动估计。抽取、下载、首次窗口完成前不虚构预测；CUDA/CPU 切换时重新积累样本。某窗口超出估计时等它完成重新计算，取消后停止估时。
- CPU 和 CUDA 选择项自动显示实际硬件名称（Windows 读取处理器名称、nvidia-smi 短超时查询显卡），探测失败使用通用 CPU/CUDA；auto 明示优先 CUDA、失败转 CPU。
- 模型、严格度、设备、语言、前后缓冲、淡化参数自动保存至本工具 settings.json，下次启动恢复。只存参数，不记录素材路径；配置损坏自动用默认值，失效字段单独回退。
- 极严格识别、全选疑似/撤销全选。已有候选可以直接全选，无需重新运行模型；撤销恢复全选前的手工编辑和原选择。如继续手工修改、重新加载或识别，旧的全选撤销失效，以免覆盖新编辑。
- 选中区间优先：候选列表将重叠选中区间合并，灰色如果与选中部分覆盖则只保留未被覆盖的部分。旧 JSON 计划加载后自动规范化，保存与导出仍使用原有选中区间的 union；单纯规范化不改变本来要剪掉的时间。

## 1. 初次安装

1. 已有标准版 CPython 3.13 x64（例如 3.13.9）即可直接使用；也兼容 3.12/3.11 x64，无需为了本工具另装 Python。若没有支持版本，再自行从 https://www.python.org/downloads/windows/ 安装。setup.bat 会优先查找现有 3.13，其次 3.12、3.11；先检查 PATH 中的实际 python.exe，再从旧 py launcher/新 Python install manager 的 -0p 列表读取完整解释器路径，直接用该 python.exe 创建环境，不调用 -3.13-64 这类 runtime tag，也不会自动安装系统 Python。
2. 安装 FFmpeg Windows 完整版：https://ffmpeg.org/download.html#build-windows 。需要 ffmpeg.exe、ffprobe.exe；试听还需要 ffplay.exe。可以将这三个可执行文件放在本工具的 **bin** 文件夹中，或使用已经位于 PATH 的 FFmpeg。需支持 libx264、AAC；不建议使用精简版。无需修改系统环境变量（若用 bin）。
3. 解压本压缩包到可写目录，双击 **setup.bat** 安装依赖到同一文件夹下的 .venv，成功后双击 **start.bat**。如果旧版 setup.bat 曾提示 No runtime installed that matches 3.12，或 No runtime installed that matches 3.13-64，请使用这一修订版重新运行。如果自动检测仍不成功，在工具目录打开 CMD（命令提示符），运行 `python -c "import sys; print(sys.executable)"` 或 `py -0p` 查找实际 Python 可执行文件路径，然后运行 `setup.bat "C:\完整路径\python.exe"`（换成实际路径，保留引号）。原先尚未完成的 .venv 若损坏，可按提示仅重命名该工具的 .venv 再安装。首次用 AI 识别时自动下载模型，需联网，后续使用已有缓存可以离线。
4. 如果 Python、FFmpeg 已有，无需重新安装。代码、缓存、启动脚本均相对工具目录定位；移动目录后若 Python 虚拟环境不可用，删除工具目录里的 .venv 后重新运行 setup.bat（模型缓存不用删）。本包不包含 Windows Python、FFmpeg 和模型二进制，因此不是即解即用的单文件 EXE。没有修改现有电脑上的任何应用。

## 2. 使用流程

- **选择音视频文件**：MP4/MKV/FLV 等本地回放，或 WAV/MP3/M4A/FLAC 等音频。支持单/双声道，不自动将 5.1 等多声道降混。
- 选择识别模型、严格度，语言用 auto 自动识别，或中文 zh、日文 ja、英文 en。先用 **small / balanced / auto** 进行一次 3–5 分钟真实素材测试。tiny 是快速功能测试模型，small 是更适合首轮的候选；medium/large-v3/turbo 可用于效果对比，不承诺更大模型一定更适合耳语。
- 点击“开始识别”。窗口显示加载、逐窗口识别进度及实际 CPU/CUDA 设备；auto 回退 CPU 时持续显示原因。点击“中断识别”请求取消：抽取 PCM 可立即停止，原生模型推理或正在下载文件需等待当前不可中断调用返回，之后不进入下一窗口、清理分析临时文件并重新启用设备选择；取消不会删除下载好的模型、原素材或前一份候选计划。不要把“已请求取消”当成已结束。识别时关闭窗口也可选择取消，等清理完成才关闭；导出也可使用“中断导出”，等待实际停止和临时文件清理。
- 列表中“是”默认剪除；“否”（灰色）是待复核候选。双击切换，试听选中（前后各 0.5s），编辑/新增区间或移除选中。若需要彻底无语言讲话，建议复核耳语、说话起始/结束边界、左右耳和混语片段。
- 点击“导出成品 + CSV”，选择新文件名。视频输出 MP4（H.264 + AAC 320kbps，按所选编码器）；音频输出 WAV（PCM 24bit，超大文件使用 RF64），保留原音频采样率和单/双声道。另导出 UTF-8 BOM 时间映射 CSV，可直接用 Excel 打开，列有原起止和输出起止时间。
- 可以保存 JSON 剪辑计划，下次只需重新选同一源文件并加载计划。不必重复识别。如源文件大小或修改时间不同，会拒绝错配。
- 不覆盖原始素材和已有成品；如果删光了所有可保留内容，会提示调整计划。导出前还会自动剔除小于 0.10 秒的残余碎片。允许全程无候选时完整保留素材。
- 前缓冲默认 0.40 秒、后缓冲 0.25 秒；音量保持原始，不使用语音分离降噪。仅在剪切边缘短暂淡化（默认 25ms，不重叠，不缩短视频），可调整。
- 输出 MP4 重新编码，按源视频平均帧率生成恒定帧率，端点向外对齐帧；VFR、初始轨道偏移较大、文件损坏的特殊素材可能需要先校正。不是无损视频复制。原始音频空间感保留，但 AAC 为有损编码；追求音频无额外有损压缩时使用音频源导出 WAV。

## 3. 四档识别

| 档位 | 说明 |
| --- | --- |
| conservative | 保守，尽量少误剪环境声 |
| balanced | 初始推荐，识别明显讲话，也保留可复核低置信候选 |
| strict | 更积极发现可能的语音，相应更容易误剪呼吸、摩擦、敲击 |
| extreme | 极严格：将已发现的所有 ASR 候选和疑似 VAD 区间均设为剪除，宁可误剪；可能误剪非语言声音，仍建议复核 |

Silero VAD（faster-whisper 内置 ONNX 模型）检测每路的疑似说话，Whisper 对每路独立进行 25 秒窗口/20 秒步长识别；不以 VAD 作为 Whisper 硬门槛，避免轻声耳语未进入识别器。输出使用原声道和采样率，16kHz 仅用于分析。候选置信分是启发式，不是准确率。清脆触发音、风声、呼吸、极弱耳语可能误识别；真实 ASMR 需试听和阈值校准；可选保留口腔音实验策略不是专门训练的口腔音分类模型。普通模式并不专门删除呼吸、咂嘴、笑声等非语言动作；模型仍可能将它们误判为语言声。极严格会将这些可疑区间也选中，因此更容易误剪。

## 4. GPU / CPU

### 视频导出 NVENC

识别用的 CUDA 与视频编码 NVENC 是两种不同功能：识别在 RTX 5070 成功不代表 FFmpeg 的 NVENC 必然可用。选择 auto 或显式 NVIDIA NVENC 会自行进行无用户素材的小型试编码。auto 如果不可用会明确显示实际 CPU libx264 及报错原因。NVENC 使用 H.264、p5、质量目标 CQ19，CPU 使用 H.264 CRF19；两种编码质量指标并非严格等价，视频都不是无损编码。解码、裁剪、淡化、音频合并/重编码仍在 CPU 或 FFmpeg 常规流程，速度取决于视频分辨率、切段数量及磁盘，不保证固定倍数。导出时可通过“中断导出”安全取消，不建议强制杀死整个工作进程。程序在音画时长、声道、采样率校验通过后才原子发布完整新文件。

- 实际 NVENC 独立诊断（仅生成黑画面）：在工具目录 CMD 运行 `.venv\Scripts\python.exe -c "import editor; print(editor.probe_nvenc(editor.binpath('ffmpeg')))"`，返回 True 才说明测试编码成功。
- 官方 FFmpeg/NVIDIA 参考：https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html 。
- NVENC 不需要另行安装 CUDA Toolkit；通常需要支持 NVENC 的 FFmpeg 构建和兼容的 NVIDIA 驱动。若探测失败，先记录实际错误，不盲目安装额外库。

### 语音识别 CUDA

auto 先试 CUDA float16，失败会自动切到 CPU int8，并保留实际异常文本；手动 cuda 则严格使用 GPU，失败会显示原始错误而不是回退。CTranslate2 4.9.5 包含 CUDA12 的 Blackwell targets（4.9.1 起），且 4.5.0 起使用 cuDNN9。RTX 5070 的 CUDA 推理需支持新显卡的 NVIDIA 驱动、CUDA12 运行库和 cuDNN9。Windows CUDA GPU 尚未在云环境实机验证；CPU 是安全回退。切割/视频重新编码在 CPU 上执行。

### CUDA 缺失 DLL 的本地修复
若显示 `Library cublas64_12.dll is not found or cannot be loaded`，说明 CUDA 计算运行库（cuBLAS）缺失或加载失败，不代表没有 GPU。下载 large-v3 成功、甚至模型加载 GPU 成功也不能代替第一次实际推理验证。

工具已支持以下本地 DLL 搜索路径（只改变本程序进程的 PATH 和 Python DLL 路径，不改系统 PATH/环境变量）：
- 工具下 `bin/cuda/`（可保留官方压缩包中的 bin 子目录）。
- 本工具 .venv 中 NVIDIA Python wheel 的 `nvidia/cublas/bin`、`nvidia/cudnn/bin`、`nvidia/cuda_runtime/bin` 子目录及其中实际 DLL 目录。

可选择运行 **install-gpu.bat**，仅在本工具 .venv 中安装经过 Windows x64 CPython 3.13.9 依赖解析验证的三款官方 NVIDIA wheel，不安装全局 CUDA Toolkit，不修改既有模型。可能需约 1 GB 或更多网络/磁盘空间。或在工具目录 CMD 自行执行（需先安装基础依赖）：

```
.venv\Scripts\python.exe -m pip install --only-binary=:all: nvidia-cublas-cu12==12.8.4.1 nvidia-cuda-runtime-cu12==12.8.90 nvidia-cudnn-cu12==9.8.0.87
```

安装后关闭旧版程序，运行 **gpu-check.bat**（默认只用已缓存 large-v3，不下载新模型），检查 DLL 加载、CUDA 设备数量、缓存模型 float16 加载以及合成静音的实际推理。看到 PASS 才表示该测试实际在 GPU 推理成功，不只是显卡数量为 1。显卡驱动由用户维护；如果提示 CUDA 错误或内存不足，先记录原始报错。不要从未知网站下载单个 DLL；如果已有合适的官方 NVIDIA DLL，也可将其放入本工具的 bin/cuda。官方参考：
- CTranslate2 Blackwell targets / CUDNN9 版本记录：https://github.com/OpenNMT/CTranslate2/blob/master/CHANGELOG.md
- Faster Whisper GPU requirements：https://github.com/SYSTRAN/faster-whisper#gpu
- NVIDIA cuDNN Windows 官方 ZIP/wheel：https://docs.nvidia.com/deeplearning/cudnn/installation/latest/windows.html
- NVIDIA cuDNN 9.8 硬件和驱动兼容：https://docs.nvidia.com/deeplearning/cudnn/backend/v9.8.0/reference/support-matrix.html

模型缓存默认位于 models/whisper，第一次下载需互联网，成功后优先本地读取。设置 HF_HUB_OFFLINE=1 可禁止网络模型下载（已缓存时仍可用）。分析数据只写本机临时文件，结束后清理，模型下载仅取公开模型文件。参考：
- https://github.com/SYSTRAN/faster-whisper
- https://github.com/snakers4/silero-vad
- https://ffmpeg.org/ffmpeg-filters.html
- https://ffmpeg.org/ffmpeg-formats.html

长回放按窗口映射到磁盘分析，不一次性把所有 PCM 音频载入内存。16kHz 双声道浮点临时分析数据约 0.43 GiB/小时；导出还需要中间分段、成品等空间，请保证系统临时目录和输出目录有足够剩余。耗时取决于模型、设备、总时长、分辨率和切段数量。

## 5. 命令行与批处理（可选）

在本目录打开 PowerShell 或 CMD。先 setup.bat。

```
.venv\Scripts\python.exe editor.py analyze "D:\video\raw.mp4" "clip.plan.json" --model small --preset balanced --device auto
.venv\Scripts\python.exe editor.py export "D:\video\raw.mp4" "clip.plan.json" "D:\video\no_talking.mp4"
```

批处理示例（默认只生成剪辑计划；加 --apply 则立即剪除默认选中的候选，不建议初次使用就直接批量套参数）：

```
.venv\Scripts\python.exe editor.py batch "D:\exports" "D:\video\a.mp4" "D:\video\b.mp4" --device auto --model small
.venv\Scripts\python.exe editor.py batch "D:\exports2" "D:\video\a.mp4" "D:\video\b.mp4" --device auto --apply
```

## 6. 验证范围

云电脑 Linux CPU 实测：6 项功能测试，以及真实多语言 tiny 模型（faster-whisper 1.2.1 + Silero ONNX）对 12 秒原创合成左右声道测试语音与点击噪声的模型+导出测试；见 TEST-RESULTS.txt。源文件哈希不变，中文文件路径正常，48kHz 双声道保留，视频与音频轨时长差 <0.05s。本次没有访问用户 Windows 或真实直播回放，所以 GUI 在实际 Windows 上的显示/启动、RTX 5070 CUDA、数小时回放性能、真实 ASMR 耳语识别准确性尚待实机测试。Linux 云环境无显示服务，GUI 进行了源码语法验证而非实机交互验证。安装脚本修订：Windows x64 CPython 3.13.9 的 pip 二进制 wheel 全依赖干运行解析已通过；实际 Windows 安装未在用户电脑上执行。

测试命令：`.venv\Scripts\python.exe -m unittest -v test_editor.py`；可选 `.venv\Scripts\python.exe test_model.py`（需 FFmpeg libflite；此为合成测试用，不是运行工具的必需组件）。

## 7. 构建便携公开版

见 [打包构建说明](packaging/portable/BUILD.md)。
