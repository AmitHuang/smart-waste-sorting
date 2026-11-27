# 本机验证记录

日期：2026-11-27。环境：Windows、Python 3.8.20，运行依赖见 requirements-local.txt。

## 原始公开测试

命令：`python -m unittest discover -s tests -v`

当前 tests 目录仅保留原始 3 个测试代码文件，共 **10 项，全部通过**。
已与“真的原版”逐文件 SHA-256 校验一致；tests/README.md 也保持一致。
之前开发阶段新增的测试已按要求删除，当前不再是 23 项或 25 项。

## 真实模型与 TCP 闭环

命令：`python verify_runtime.py`

该脚本为额外运行验证工具，不属于原始公开单元测试。

- CPU 实际加载 Predict/best.pt，完整处理 assessment_demo.mp4 的 396 帧。
- 通过本机 TCP 接收模拟器分片发送的 ACK / ACTION_DONE。
- 有害 1、其他 1、可回收 3、厨余 1，总计 6 次，与模拟器一致。
- 满载拦截、线程退出和视频资源释放通过。

## Windows exe 与界面

根目录 WasteSorting.exe 与 _internal 运行库已重新生成。
美化版 exe 从项目目录外执行 --self-test，完成完整视频闭环，logs/self-test-result.txt 为 PASS。

界面默认最大化；打开摄像头后先预览，开始/暂停控制推理；顶部显示摄像头状态与当前画面来源。
采用青绿色主题、深色视频区、状态卡片与四色分类统计，已检查 1360×900 和 1000×720 离屏渲染；较小窗口右侧支持滚动。

## 未验证项目

- Docker 镜像构建与 noVNC 容器验收。
- 真实摄像头设备、Nano GPU 和物理串口。
- 离屏界面检查不代替实际设备上的人工操作验收。

本目录已有 Git 仓库。本次准备仅更新文件，尚未代为创建第二次提交或推送 GitHub。
