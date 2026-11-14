# Windows Voice Input Implementation Plan

> 执行者按任务顺序推进并记录证据。技能建议使用 superpowers:subagent-driven-development 或 superpowers:executing-plans；目前未安装这两个技能，不能声称已使用。本文先提交评审，执行方式由用户确认。

**Goal:** 交付 Windows 本地中文实时语音输入客户端，支持离线及可配置在线识别，并验证重点软件兼容性。

**Architecture:** 采用 Python + PySide6 的 Qt 客户端、sherpa-onnx 流式引擎和独立 Windows 输入适配。设备音频与电脑麦克风经过统一会话入口；输入模块与识别模块通过带会话 ID 的事件隔离，便于后续替换为原生输入服务及扩展平台。

**Tech Stack:** Python 3.10、PySide6、sherpa-onnx、Windows API、pytest、PyInstaller；版本在实际安装验证后锁定。以上为开发建议，不是已测试结论。

**Spec:** ../specs/2026-11-14-windows-voice-input-design.md

## Global Constraints

- 第一版 Windows，后续扩展 macOS、Linux；中文原话输入，不做润色、翻译或 AI 对话。
- 文字在说话过程中直接进入其他软件输入框，松手处理尾音，不自动发送或执行。
- 离线模式不上传音频，不默认保存录音或正文。在线服务凭证尚未提供。
- 无硬件协议或样机时，软件测试入口不代表硬件链路已完成。
- 用户已同意继续设计方案；本实施计划仍需评审。

## Review Focus

1. 迟到识别结果：旧会话结果不能污染新会话，任务 1 覆盖。
2. 用户改动目标：切窗或移动光标后不能继续盲目删除/重写，任务 2 覆盖。
3. 终端中的多行/控制字符：不能因识别文字触发命令执行，任务 2 覆盖。
4. 网络/硬件队列溢出：明确报错并结束，不无限积压，任务 4 覆盖。
5. 在线配置失效：离线模式不触发网络，密钥不出现在日志，任务 5 覆盖。

## 文件职责

`src/voice_client/session.py` 管会话和结果事件；`audio.py` 管音频来源；`recognition/offline.py`、`online.py` 管引擎；`input/windows.py` 管系统写入；`devices/server.py` 管设备协议；`ui/main.py` 管界面；`config.py` 管设置；`diagnostics.py` 仅记状态和指标。`tests/` 放自动化测试，`tools/` 放人工验证和基准入口，`docs/validation/` 放证据。`pyproject.toml`、依赖锁定文件、打包配置随对应任务建立。

### Task 1: 有界会话与音频入口

**Files:** 创建 pyproject.toml、src/voice_client/session.py、audio.py、tests/test_session.py。

**Interfaces:** `start() -> str` 返回会话 ID；`push_audio(session_id: str, pcm: bytes) -> None`；`finish(session_id: str) -> None`；`cancel(session_id: str) -> None`；结果含 session_id、text、is_final。内部音频 16 kHz 单声道 PCM16。

- [ ] 编写并运行失败测试：松手后不再接收新音频但可收尾；取消后丢弃结果；新会话拒绝旧结果；奇数字节 PCM 拒绝。
- [ ] 创建隔离虚拟环境与项目依赖，实作状态机及有界缓冲，提供麦克风与 WAV 回放入口。
- [ ] 运行 `python -m pytest tests/test_session.py -v`，所有断言通过；记录设备缺失及格式错误行为。

### Task 2: Windows 输入兼容性验证（优先决策门）

**Files:** 创建 src/voice_client/input/windows.py、tests/test_input_policy.py、tools/input_probe.py、docs/validation/input-matrix.md。

**Interfaces:** `begin_target() -> TargetToken`；`write_update(target: TargetToken, text: str, final: bool) -> InputOutcome`；`abort(target: TargetToken) -> None`。结果区分成功、目标失效、不支持，不能把 API 调用成功等同文字正确上屏。

- [ ] 编写失败测试：目标改变则拒绝写入；终端结果不包含 CR/LF、Tab 或其他控制字符；取消后不能写入。
- [ ] 比较 Unicode 输入、文本服务及必要时的剪贴板适配；用模拟识别更新“今天下午开”到“今天下午开会”验证修正边界。不能安全支持的能力明确记录，不盲目退格。
- [ ] 运行 `python -m pytest tests/test_input_policy.py -v`。
- [ ] 用 probe 在微信、QQ、Word、WPS、浏览器、VS Code、Windows Terminal/PowerShell 与 CLI 输入区记录应用版本、步骤、观察和限制。缺少的软件标记未测试。
- [ ] 若实时回改不能可靠覆盖重点应用，先形成证据与调整建议，再推进该适配实现；不得把短语延迟输入冒充逐字即时输入。

### Task 3: 离线中文流式识别与性能基准

**Files:** 创建 src/voice_client/recognition/offline.py、tools/benchmark_asr.py、tests/test_recognition.py、docs/validation/asr-baseline.md。

**Interfaces:** `OfflineRecognizer(model_dir: Path)`；`accept(pcm: bytes) -> list[RecognitionEvent]`；`finish() -> list[RecognitionEvent]`；`close() -> None`；事件按任务 1 定义。

- [ ] 测试模型缺失提示、静音无伪造结果、尾音收尾和引擎异常传播；先运行确认测试失败。
- [ ] 选择中文流式候选模型，记录来源、许可、大小和校验值；取得可用测试音频后运行 CPU 基准，不假装已测准确率。
- [ ] 运行 `python -m pytest tests/test_recognition.py -v`；基准分别输出加载时间、首字延迟 P50/P95、尾延迟 P50/P95、积压、CPU 与内存。
- [ ] 固定参考文本并计算字错误率，标点单列；安静/噪声/数字/技术名词分组。验证 10 分钟连续口述，比较设计中的建议性能目标。

### Task 4: 设备协议和可模拟接收器

**Files:** 创建 src/voice_client/devices/server.py、tools/device_simulator.py、tests/test_device_protocol.py、docs/device-protocol.md。

**Interfaces:** 网络适配将 start/audio/finish/cancel 映射到任务 1；每次连接关联独立会话，具有配对凭据、音频格式和序列号。具体网络协议由开发定义后交给固件对接；蓝牙配置和传输类型须由硬件资料确认后实现。

- [ ] 测试未配对连接拒绝、乱序或重复结束、无上限报文拒绝、音频队列超限和断连结束；先失败后实现。
- [ ] 实作网络接收器及模拟设备；数据不执行任意命令。记录端口、防火墙及设备所需接口，不擅自改变系统设置。
- [ ] 运行 `python -m pytest tests/test_device_protocol.py -v`，模拟器验证完整会话和断线。
- [ ] 真实设备、Wi-Fi 与蓝牙分别记录联调状态；未确定蓝牙协议时保持明确未完成，不能用网络模拟替代验收。

### Task 5: 在线引擎、设置和隐私

**Files:** 创建 src/voice_client/recognition/online.py、config.py、diagnostics.py、tests/test_online_policy.py。

**Interfaces:** 在线引擎对外复用任务 3 的识别接口；配置包含引擎模式、模型路径、服务地址和凭据引用，密钥通过 Windows 凭据存储保存。

- [ ] 测试离线模式零请求、超时中断、无效凭据可见错误、日志不含音频正文或密钥；先失败再实现。
- [ ] 根据最终服务协议实现流式在线适配；不能把非流式文件接口假装成实时接口。不自动从离线切到上传模式。
- [ ] 运行 `python -m pytest tests/test_online_policy.py -v`；有凭据后执行真实服务集成测试，否则报告仅接口/模拟测试通过。

### Task 6: 客户端与端到端回归

**Files:** 创建 src/voice_client/__main__.py、ui/main.py、tests/test_controller.py、docs/validation/e2e.md。

**Interfaces:** Qt 控制器调用任务 1 的会话，连接任务 2/3/4/5；识别在工作线程运行，通过信号更新界面，不阻塞 UI。

- [ ] 测试收音→收尾→就绪、故障提示、关闭中释放资源及快速重复按键。
- [ ] 实作设备页、识别设置、麦克风测试、状态提示和托盘；是否开机启动由用户主动设置。提示不抢目标焦点。
- [ ] 运行 `python -m pytest -v`；人工验证焦点、断线、录音中改设置、模型加载失败及反复启停。
- [ ] 在任务 2 全部目标软件重复真实语音回归，实际记录已通过/失败/未测试。

### Task 7: 安装交付

**Files:** 创建 packaging/voice-client.spec、docs/user-guide.md、docs/validation/release.md。

- [ ] 用 PyInstaller 打包 Windows x64；模型作为受管理的独立资源，校验后加载。
- [ ] 验证无开发环境启动、中文路径、缺模型、卸载/退出释放和无网络离线运行；明确未有干净机器测试时的证据限制。
- [ ] 更新兼容清单、许可和用户说明，列出真实硬件与在线服务未完成项；仅在测试通过的范围内标记交付。

## 当前检查与执行记录

- 已发现 Python 3.10.11、pip 23.3.1 和 Git；未在 PATH 中发现 CMake、Ninja 或 dotnet。
- 当前仅有设计文档，尚未安装产品依赖、下载模型或执行产品测试。
- 方案覆盖检查已执行：识别、输入、硬件、界面、在线和交付各有任务；真实硬件/在线服务与准确率需要外部测试条件，不作为模拟通过项。
- 后续每个任务完成后更新 docs/project-status.md。用户未授权发布或外部部署。
