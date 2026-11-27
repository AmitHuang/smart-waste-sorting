# 智能垃圾分拣上位机

基于 PyQt5、OpenCV 和 YOLO 的垃圾分拣上位机。在起始框架上完成视频输入、真实模型推理、二进制通信、分拣状态机和桌面界面，并提供 Windows 可执行程序构建入口。

```text
视频 / 摄像头 → 后台逐帧读取 → Predict/best.pt → 检测结果
                                              ↓
                                           分拣状态机
                                              ↓
                                 TCP 模拟下位机 / 串口适配
                                              ↓
                                  ACK → ACTION_DONE → 计数
```

## 已实现功能

- **视频控制**：导入、开始、暂停、进度显示、跳转、从头播放及输入源切换；处理文件不存在、解码失败与播放结束。
- **摄像头预览**：选择编号后显示实时原始画面，点击“开始”才推理；暂停后仍保持预览。顶部显示摄像头状态，画面标题显示当前输入来源。
- **真实 YOLO 推理**：调用给定 `Predict/best.pt`，解析检测框、类别与置信度，按置信度排序，将模型类别映射到四类垃圾。无目标时返回空结果，未知模型类别给出错误。
- **通信协议**：实现二进制封包与流式拆包，支持半包、粘包、噪声、非法长度、校验错误后的重新同步；全宽日志显示真实收发的英文命令、序号与 TX/RX 原始帧，可拖动分隔条调整高度。
- **分拣控制**：同类目标连续 3 帧后发送指令，等待 ACK 和动作完成；匹配序号的 `ACTION_DONE` 才更新计数。超时使用原序号重发，默认 2 秒、最多重试 2 次。
- **防重复与满载**：动作完成后，连续 3 帧无目标才允许下一次触发；满载时禁止对应类别投放。总计数达到 20 后发送一次压缩动作，压缩完成不增加分类计数。
- **桌面界面**：默认最大化，使用青绿色主色、深色视频区、状态卡片与四色统计；大画面在左，右侧分为结果/统计列和独立日志列，支持拖动调整宽度。
- **后台与退出**：模型加载、视频读取、跳转与推理在工作线程中执行；暂停期间继续处理下位机回复，退出时释放视频、摄像头与连接。

## 项目结构

```text
app/                    Qt 界面、后台线程、YOLO、状态机与通信
  theme.py              界面配色与控件样式
vedio/video_module.py   视频读取、跳转与重播
Predict/best.pt        给定 YOLO 权重
assets/assessment_demo.mp4  识别与分拣闭环演示视频
vedio/dep.mp4          长视频控制验收资源
simulator/             独立 TCP 下位机模拟器
tests/                 原始公开测试：3 个代码文件、10 项测试
PROTOCOL.md            二进制协议说明
TASKS.md               原始任务书与提交要求
verify_runtime.py      额外的真实模型与 TCP 闭环验证脚本
desktop_launcher.py    Windows 桌面入口，自动启动本机模拟下位机
build_exe.ps1          Windows 打包脚本
VALIDATION.md          本机验证结果与未验证项
```

## Windows 本机运行

使用 Python 3.8。在项目根目录打开 PowerShell，首次配置环境：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-local.txt
```

直接启动桌面入口：

```powershell
.\.venv\Scripts\python.exe desktop_launcher.py
```

此入口自动启动仅监听本机的 TCP 模拟下位机，并使用临时端口，模型加载后点击“开始”。

如需分别调试模拟器与界面，在两个终端分别执行：

```powershell
# 终端 1
.\.venv\Scripts\python.exe -m simulator.lower_simulator
```

```powershell
# 终端 2
.\.venv\Scripts\python.exe -m app.main --auto-start
```

也可以用 `--source camera --source-value 0` 指定初始摄像头输入。不加 `--auto-start` 时先预览，点击按钮后识别。
所有命令均应在项目根目录执行。模型和视频使用项目相对路径；桌面入口会自动定位到自身所在目录。

## Windows exe

已有本机打包产物时，双击项目根目录的 `WasteSorting.exe` 即可。无需另开模拟器或安装 Python。

必须保留同目录的 `_internal`、`Predict`、`assets` 和 `vedio`，不能只复制 exe。详细说明见 [EXE使用说明.md](EXE使用说明.md)。

exe、运行库和构建中间文件已被 Git 与 Docker 忽略，因此从 GitHub 克隆后需要自行构建：

```powershell
.\build_exe.ps1 -Python .\.venv\Scripts\python.exe
```

脚本会在本机独立构建环境中安装依赖，并将 exe 和 `_internal` 放到项目根目录。运行日志位于 `logs/desktop.log`。

## Docker 运行

Windows 下先打开 Docker Desktop，再双击项目根目录的 **启动Docker.cmd**。
该入口自动启动 Windows 摄像头桥接和 `docker compose up --build`，保留命令窗口即可。
打开网页后点击“打开摄像头”，本机集成摄像头编号为 0。桥接只在界面请求预览时打开设备，切回视频或退出时释放；客户端异常退出后闲置 15 秒也会释放。

如果手动启动 Docker，先在 Windows 启动桥接：

```powershell
Start-Process .\WasteSorting.exe -ArgumentList '--camera-bridge'
```

没有 exe 时，可在单独终端用已安装运行依赖的 Python 执行 `python -m app.camera_bridge`，并保持该终端打开。
桥接通过本机共享文件令牌授权，`.camera-bridge` 目录已从 Git 和镜像构建上下文排除；令牌只通过运行时只读挂载提供给容器。

保留了普通电脑 CPU 推理的 Docker Compose 配置。安装并启动 Docker 后，在项目根目录执行：

```bash
docker compose up --build
```

浏览器访问：

```text
http://localhost:6080/vnc.html?autoconnect=1&resize=scale
```

Compose 分别启动上位机和 TCP 模拟下位机。结束后执行：

```bash
docker compose down
```

Windows 摄像头通过 `host.docker.internal:8765` 桥接进入容器，视频帧仍由容器内的真实 YOLO 处理。
桥接仅使用 IPv4，避免 Docker 的不可达 IPv6 路径；读取请求有界重试，短暂断网时显示“自动重连中”，恢复后继续原来的开始/暂停模式。
会话因闲置或服务重启失效时自动重新打开；重连期间不使用旧帧推理或触发分拣，仍可切换输入源。
Linux/Nano 直接映射 `/dev/video0` 时应将 `CAMERA_BRIDGE_URL` 设为空；Nano 覆盖配置已关闭 Windows 桥接。
Docker 构建、网页界面和 Windows 摄像头进入容器的链路已在本机验证。Windows exe 演示与 Docker 验收为两种不同运行方式。

## 测试与验证

### 原始公开测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

当前保留原始 3 个测试代码文件，共 **10 项测试**，全部通过；已与未修改原版逐文件校验一致。

| 测试文件 | 数量 | 覆盖内容 |
| --- | ---: | --- |
| `test_protocol.py` | 2 | 逐字节半包；噪声、错误校验与粘包恢复 |
| `test_controller.py` | 3 | 稳定识别与完整分拣周期；超时重试；满载拦截 |
| `test_cv_detector.py` | 5 | 两段视频读取、跳转和重播；拒绝虚构输入源；YOLO API 适配；未知类别 |

公开测试使用可控模型结果验证接口，不加载真实权重。通过公开测试只是最低验收要求，不代表现场边界测试和全部集成场景已通过。

### 真实模型与通信闭环

```powershell
.\.venv\Scripts\python.exe verify_runtime.py
```

这是实现阶段增加的独立运行验证脚本，不属于原始 10 项公开测试。它使用真实权重、完整考核视频、本机 TCP 模拟器及 Qt 后台线程，以离屏方式验证分拣流程。

2026-11-27 本机结果：

- 完整处理 396 帧。
- 有害垃圾 1、其他垃圾 1、可回收垃圾 3、厨余垃圾 1，总计 6 次。
- 上位机计数与模拟器动作计数一致，满载拦截正常，退出后视频资源已释放。
- 美化后的 Windows 打包程序执行 `WasteSorting.exe --self-test`，结果为 `PASS`。

更多说明见 [VALIDATION.md](VALIDATION.md)。

## 操作与限制

通信日志中，`TX | WASTE_RESULT` 仅在发送成功后显示；`RX | ACK`、`RX | ACTION_DONE` 仅在解析收到的真实报文后显示。
日志区右上方的“清空日志”按钮可清除当前显示记录；后续日志继续正常显示，分类统计与通信连接保持不变。
ACK 不增加计数；匹配当前动作的完成报文才显示 `ACTION_DONE accepted` 与 `COUNT=… (+1)`。
错误序号或重复完成报文显示 `IGNORED`，不计数；超时重发显示 `RETRY` 并保留原序号。
点击“开始”播放视频/执行识别，点击“暂停”停止视频播放/识别；摄像头在暂停后继续预览。视频结束后点击“开始”可从头播放。

- 多目标时选择置信度最高的有效目标作为分拣候选；当前没有多物体跟踪，防重复依靠动作状态和连续空帧。
- 打开摄像头会切换为纯预览；暂停视频会停止读取，暂停摄像头识别则继续实时预览。
- 切换输入失败保留原输入，成功后释放旧输入；切换、跳转与重播会清除稳定识别历史，保留在途机械动作。
- 动作进行中禁止重置。允许重置时会清空统计与满载标记，操作前应确认实际桶状态。
- 原协议使用八位序号。给定模拟器在单连接内保存已完成序号，超过 256 个同类命令会产生序号复用歧义；长期运行需进一步约定去重窗口。
- Windows 集成摄像头 0 已实测可用；其他摄像头、Nano GPU 和物理串口仍需在相应设备上验收。

## Jetson Nano 与串口

`Dockerfile.nano` 面向经典 Jetson Nano 的 JetPack 4.x / L4T 32.x：

```bash
cat /etc/nv_tegra_release
docker compose -f compose.yaml -f compose.nano.yaml up --build
```

根据板卡实际设备配置 `/dev/video0`、`/dev/ttyUSB0` 映射。本机串口启动参数示例：

```bash
python -m app.main --transport serial --serial-port /dev/ttyUSB0 --baudrate 9600
```

Windows 下串口名应替换为实际的 `COM` 端口。普通电脑完成考核不要求 Nano 硬件。

## 考核与提交

完整要求见 [TASKS.md](TASKS.md)，协议定义见 [PROTOCOL.md](PROTOCOL.md)。

- 保留原始公开测试，真实调用给定权重，计数只在下位机动作完成后更新。
- 仓库提交源码、测试、说明和构建脚本；不提交虚拟环境、Docker 镜像、exe 运行库或额外的大模型。
- 最终材料包括：3–4 分钟连续运行录屏、设计说明与流程 PPT、可访问的 GitHub 源码仓库链接。
- 录屏需要展示 Docker 启动、真实识别、视频控制、摄像头切换、TX/RX 通信与确认后计数；演示功能必须能从仓库代码复现。
- PPT 建议 6–10 页、16:9，需包含架构、数据流、协议、状态机、UI、部署、测试结果和已知问题，并准备现场代码讲解与问辩。
