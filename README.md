# MHGU Xianjue CrossOver Compatibility

让 MHGURecomp 的先觉 V6.3.3 在 macOS / CrossOver 下接通推演和立体预警的**实验性兼容层源码**。

已在一台 Apple M3 Max 上观察到实际战斗预警；仍出现过推演超时。仓库不是游戏、先觉 MOD 或 Windows PSS 的通用实现，也不是已经跨机器验证的一键整合包。

## 已验证范围

| 项目 | 环境 / 结果 |
| --- | --- |
| 机器 | Apple M3 Max，128 GB 内存 |
| 系统 | macOS 26.7.3；其他版本未验证 |
| CrossOver | 26.3，MSync；实际游戏采用 Vulkan |
| 游戏移植版 | MHGURecomp 0.24.1，指定原始 EXE，不修改校验 |
| MOD | 先觉 V6.3.3，原始组件由使用者自行准备 |
| 成功组合 | 1920×1080、30 FPS、FXAA / FSR / MSAA / HDR 关闭 |
| 战斗 | 单人集会任务，跳狗龙王；使用者确认出现预警 |
| 渲染证据 | 原始层记录 `scene 1920x1080`、`snapshot ready fmt 130` 和多次 `effect frame` |
| 兼容层回归 | 原本地版本 52 项检查通过；公开整理版的重新验证见 [验证记录](docs/VALIDATION.md) |

30 FPS、关闭 FXAA 和有界观测模块同时在场。没有通过逐项隔离实验确定哪一项单独解决显示，因此保留整个成功组合。不要将此表解释为支持所有 Apple Silicon、所有 CrossOver 或所有游戏版本。

## 组成与边界

- **SnapshotRuntime / capture backend**：游戏主动配合，排空客体同步 I/O 后建立真实 COW 客体快照，始终正常恢复源进程。
- **PSS compatibility**：仅在先觉进程内补足三个 PSS 接口和 CPython 所需的进程元数据查询；其余查询保持原路径。不伪造快照、进程权限或游戏校验。
- **ShaderNames**：附加引擎模块适配 shaderc 导入中的辅助标识符，保留原始 EXE 和编译器 DLL。已有缓存的修复仅涉及 OpName，保留备份。
- **Vulkan**：使用本机提供的官方 Windows Vulkan Runtime 加载器、Wine ICD 和原始先觉层。标准登记仅限新建私有容器，正常结束后恢复原值。
- **RenderObserve**：只记录有上限的 Vulkan 元数据，不复制图像或更改 GPU 调用参数；本次成功基线中保留启用。

最多一份客体快照、一个不映射客体内存的空闲接替进程；客体最多 2 GiB、128 块、每块最多 64 MiB、快照保留约两秒。控制器与助手合计预算 256 MiB。监测失败时停用捕获并保留交互游戏，不通过放宽预算或关闭源游戏掩盖问题。

这是版本绑定的进程协作代码，使用 Wine Unix-call 和 macOS Mach 接口。只用于自己明确启动的测试副本，不对其他应用获取 task port。不要用于联机、反作弊环境或任意进程的快照采集。

## 本机准备

目前提供源码构建和显式的本地配置脚本。以下外部文件不在仓库内，均需自行准备：

1. CrossOver 26.3、Xcode Command Line Tools、可执行的 `lld-link`。可用 PATH 中的 LLVM 或本机 Rust 工具链中的 lld-link。
2. 自备的 MHGURecomp 0.24.1 游戏目录，已安装先觉 V6.3.3 的 `engine_modules/XianjueGP` 和 `mods/XianjueGP`。游戏内容、先觉和存档都不会从网上自动获取。
3. 官方 Windows x64 Python **3.12.10 embeddable**，解压到本机目录。
4. 官方 LunarG Vulkan Runtime **1.4.350.0 x64** 的 `vulkan-1.dll`。脚本核对文件 SHA-256；官方包和许可自行保留。

官方入口：[Python 3.12.10](https://www.python.org/downloads/release/python-31210/)、[LunarG SDK / Runtime](https://vulkan.lunarg.com/sdk/home/)、[MHGURecomp](https://github.com/morerokk/MHGURecomp)。

```bash
git clone https://github.com/babynata/mhgu-xianjue-crossover.git
cd mhgu-xianjue-crossover

# 通常自动发现 /Applications 或 ~/Applications 中的 CrossOver。
# 非标准位置才需要设置；请替换示例路径。
export CX_ROOT="/path/to/CrossOver.app/Contents/SharedSupport/CrossOver"
export LLD_LINK="/path/to/lld-link"

# 请先保存并退出源游戏。脚本只接受新的本地目录，拒绝覆盖已有准备结果。
python3 configure.py \
  --game "/path/to/your/0.24.1-with-xianjue" \
  --python-runtime "/path/to/python-3.12.10-embed-amd64/python.exe" \
  --vulkan-loader "/path/to/runtime/x64/vulkan-1.dll"

python3 build_all.py
./run-fixture.command
./run-live.command --smoke
./run-live.command
```

`configure.py` 会复制游戏目录到被 Git 忽略的 `game-copy/`，新建 `private-bottle/`，备份本地 INI，采用成功的低负载组合。需要额外磁盘空间。它不会改源游戏，不会自动导入原容器中的游戏进度，也不会覆盖已存在的本地准备结果。

该脚本是从本机流程整理出的新准备入口，尚未完成从全新机器开始的安装验收。若准备中途失败，保留现场检查原因，在新的 checkout 重试；不要删除自己的源游戏目录。

旧进度需要在游戏退出后自行备份、迁移到独立容器的默认存档位置；不要设置外部 `MHGU_SAVE_DIR`，先觉可能拒绝。默认位置通常为 `private-bottle/drive_c/users/crossover/AppData/Roaming/MHGURecomp/save/`，以实际容器为准。

## 启动、图标与退出

在启动器会话期间保持 `.command` 终端打开。通过游戏菜单正常退出，让源进程、助手和临时 Vulkan 登记正常清理。强行结束控制器可能中断登记恢复。

可选地把完整启动流程放进已有 CrossOver 分组：

```bash
python3 install_icon.py --menu-bottle "your-existing-bottle-name"
```

它只在指定容器的菜单里添加原生命令图标，点击后使用本项目的独立容器。不要将图标直接指向游戏 EXE，否则会漏掉兼容控制器。图标名称为 `Xianjue CrossOver Compatibility`。

## 验证和故障定位

进单人任务，接近大型怪物，让它在近距离攻击。看到面板开关开启、引擎已加载或“已提交渲染”都不等于预警已经可见。

- 先看原始层 `game-copy/engine_modules/XianjueGP/run/xj_depth.log` 是否有场景深度及 effect frame。
- 看 `runs/<session>/status.json`、`pss.log` 和退出后的 `results.json`；本地记录包含路径和进程标识，不要未经筛选直接上传。
- 在先觉面板导出诊断。W11 表示推演持续过慢；R632-9 表示仍在等待三维场景深度。不要通过关闭原始完整性校验解决。
- 发生报错先记录版本和复现步骤。不要反复重启、扩大内存预算或批量修改配置。

本地结果、原始游戏、模组、存档、容器、依赖运行时和个人日志均列入 `.gitignore`。发布前仍需运行 `python3 tools/check_public_tree.py` 检查实际 Git 文件清单。

## 已知限制

- 出现过推演超时、漏提示；首次可见效果不是长期稳定性保证。
- 60 FPS、FXAA 恢复、其他武器/地图/机器和更低内存设备尚未完成验证。
- PSS 只覆盖已登记游戏的固定客体窗口，不提供线程、句柄、任意宿主内存等完整 Windows PSS 语义。
- `configure.py`、便携构建入口和新机器安装流程需要更多验收；已有成功流程不能自动证明整理后的安装脚本完全等价。
- 不提供游戏、MOD、ROM、CrossOver 或任何已配置容器下载。

## 许可与致谢

本项目新增代码采用 [MIT License](LICENSE)。复制的 MHGURecomp 引擎模块接口保留其 MIT 许可，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。CrossOver/Wine、Python、LunarG Runtime、游戏和先觉各自的许可独立适用；它们没有随源码发布。

非 MHGURecomp、先觉、CodeWeavers、Apple 或游戏权利人的官方项目。
