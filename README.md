# DOMI
Domi 是一款配合智能旋钮硬件使用的桌面语音输入工具，支持语音实时转写、离线与在线识别，将语音直接输入当前应用。优先支持 Windows，后续扩展 macOS 和 Linux。

## 当前进度

Windows 0.2.0 开发预览：中文流式离线识别、F8 按住说话、目标输入框增量写入、Qt/普通窗口输入适配、WebSocket 设备接入接口、设置和托盘。新增后台模型预加载、300 毫秒文字稳定窗口、麦克风选择和收音指示、单实例保护及会话性能显示。

在线识别目前为自定义实时网关适配，尚未接入真实云服务；真实硬件、蓝牙、自动标点及各目标软件的完整兼容性仍待验证。详见 [项目状态](docs/project-status.md) 和 [使用说明](docs/user-guide.md)。

## 开发环境

Python 3.10，Windows x64。在项目目录运行：

```powershell
py -3.10 -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements-lock.txt
./.venv/Scripts/python.exe run.py
```

不需要复制旧目录的虚拟环境。`run.py` 会从本项目 `src` 加载代码。

## 离线模型

默认模型：`sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30`。模型已迁移到本地 `models` 目录，该目录不加入 Git。其他开发者可下载：

```powershell
./.venv/Scripts/python.exe tools/download_model.py --model chinese-2025
```

首次识别需要加载模型，后续同模型会话复用权重。模型文件及依赖的商业分发许可应在正式发布前确认。

## 测试与打包

```powershell
./.venv/Scripts/python.exe -m pytest -q
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/build.ps1
```

构建输出为 `releases/0.2.0/DOMI/`，运行 `DOMI.exe`；内部 Python 模块仍为 `voice_client`。

本地模型存在时会执行真实模型回归；缺模型时相应测试会跳过，不代表模型验收通过。
