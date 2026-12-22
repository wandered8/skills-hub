# Skill Hub

<img src="assets/icon.png" width="96" height="96" alt="Skill Hub 图标">

本地管理多个 Agent 公共技能（Skill）的 Windows 浏览器工具。

在一个**公共技能库**中维护完整技能包，由支持的客户端直接读取，其他客户端通过 Windows 目录联接（Junction）按需共享；支持整包更新、按客户端忽略比对、选择性共享/收录、批量回滚，以及用户级全局提示词的统一编辑与回滚。程序只在本机回环地址运行，数据全部保存在本机。

> 当前版本：`v1.9.0`（协议版本 `skillhub-local-v13`）；仅支持 Windows。

## 功能特性

- **公共技能库**：启用或切换本地固定盘上的独立目录，逐包复制并核对 SHA-256；默认使用 `~/.agents/skills`。从客户端主库迁入时只迁移已有共享联接的普通技能包，保留各端独有项和外部入口。Codex、Antigravity、OpenCode、DeepSeek Harness 可原生发现公共包，WorkBuddy 国内版和国际版仍按需联接。
- **分发矩阵** 支持按技能和客户端交叉勾选，预览新增、整包替换和跳过的明细。忽略项、暂存项、已共享项及目录冲突项自动跳过。分发保留客户端启用设置，可整批回滚。
- **多客户端共享**：已共享客户端通过目录联接读取同一份公共包，公共库整包更新后各端同时生效。
- **技能启用开关**：查看具体客户端时，每项技能显示当前是否启用；Codex 读写 `~/.codex/config.toml` 的 `[[skills.config]]`，WorkBuddy 国内版/国际版读写各自 `settings.json` 的 `skillOverrides`，停用只写配置、不删除技能文件，支持按批次回滚；其他没有独立启用配置的客户端以技能目录是否存在判断。
- **停用与恢复** 目录型客户端停用独立技能时会保留原包，再次打开开关即可恢复。配置型客户端可以一次完成分发和启用，WorkBuddy 会区分仅手动调用和停用。
- **列表分页**：技能列表默认每页 10 行，底部分页区可用下拉框切换每页 10 / 20 / 50 条，也提供页码按钮与上一页/下一页，翻页保留跨页勾选。
- **客户端主库切换**：可把某个已初始化的客户端（如 Codex）的技能目录设为公共库，其他已共享客户端改为联接该目录；之后只在该客户端中更新技能即可同步给所有已共享端。切换前给出保留/替换/补入/独有/重联预览，整包复制并校验，原主库保留，可按批次回滚。
- **切换保护** 确认切换主库时复核源包与目标内容，遇到同名普通目录或预览后文件变化时停止。若切换中断，可在操作历史恢复未完成的批次。
- **动态客户端展示**：查看条和全局提示词页只显示本机已初始化目录的客户端，未安装的平台不占位；同步弹窗仍会列出未初始化项并标注。
- **整包替换与回滚**：导入/更新先列出文件增删改，再备份并整包替换（不合并旧文件）；所有变更按批次记录，可从最近一批逆序回滚。
- **按客户端忽略比对**：忽略项退出比对和"全部对齐"，不删除文件、不断开联接。
- **本端独有技能**：可选择"加入公共库"（收录并改为共享联接）或仅复制一次给指定客户端。
- **全局提示词**：统一编辑 7 个客户端的用户级提示词，默认按 Markdown 渲染预览，可切回原文编辑；支持多端同步保存、原配置保护与冲突校验。
- **在线检查更新**：页面右上角"检查更新"向 GitHub Releases 查询新版本；下载发行包后核对 SHA-256、固定文件清单与版本号，再替换程序文件并自动重启，只动程序文件，不改公共技能库、客户端目录和操作历史。
- **安全边界**：服务只监听 `127.0.0.1:18761`，页面请求需携带会话令牌，后端校验 Host / Origin / 请求类型；不递归清空联接内文件，不跟随包内链接。

## 支持的客户端

`~` 表示当前 Windows 用户目录，路径由 `hub.py` 的 `CLIENTS` 和 `prompts.py` 的 `location` 确定。

| 客户端 | 技能目录 | 全局提示词 |
|---|---|---|
| WorkBuddy 国内版 | `~/.workbuddy/skills` | `~/.workbuddy/app/app-config.json` 的 `personalization.customPrompt` |
| WorkBuddy 国际版 | `~/.workbuddy-ai/skills` | `~/.workbuddy-ai/app/app-config.json` 的 `personalization.customPrompt` |
| OpenCode | `~/.config/opencode/skills` | `~/.config/opencode/AGENTS.md` |
| DeepSeek Harness | `~/.dsh/skills` | `~/.dsh/AGENTS.md` |
| Antigravity | `~/.gemini/config/skills` | `~/.gemini/GEMINI.md` |
| Codex | `~/.codex/skills` | `~/.codex/AGENTS.md` |
| Claude Code | `~/.claude/skills` | `~/.claude/CLAUDE.md` |

只管理以上客户端的**用户级自定义技能与提示词**；内置技能、插件、项目配置、账号与网络设置不在管理范围。Codex 的 `~/.codex/skills` 下以 `.` 开头的条目（如内置的 `.system`）及项目级 `AGENTS.md` 不参与管理；Claude Code 的 `~/.claude/skills` 若含指向 `~/.agents/skills` 等外部目录的联接，同名项会显示为待替换或本端独有，对齐前会备份原联接并可按批次回滚。技能启用状态：Codex 读取 `~/.codex/config.toml` 的 `[[skills.config]]`，WorkBuddy 读取 `settings.json` 的 `skillOverrides`（`user-invocable-only` / `off` / `name-only` 视为停用）；OpenCode、DeepSeek Harness、Antigravity、Claude Code 以技能目录是否存在为准。

## 快速开始

### 方式一：使用发行版（推荐给普通用户）

1. 从 [Releases](https://github.com/wandered8/skills-hub/releases/latest) 下载 `SkillHub-Windows.zip`（仓库内同步保留一份：[`outputs/SkillHub-Windows.zip`](outputs/SkillHub-Windows.zip)），完整解压到本机固定文件夹，保留整个 `SkillHub` 目录，请勿从压缩包内直接运行。
2. 环境要求：Windows + 完整版 CPython（含 Tcl/Tk、`python.exe`、`pythonw.exe`），最低 3.13（已验证 3.14）。无需安装第三方 Python 包。
3. 双击 `Skill Hub.pyw`，默认浏览器会打开 <http://127.0.0.1:18761/>。若文件被编辑器打开，可右键用 `pythonw.exe` 打开，或使用备用入口 `启动技能管理.cmd`。
4. 关闭标签页后服务继续运行；右上角"重启服务"会重新加载程序并刷新页面，电源按钮停止服务。"检查更新"可在页面内下载并升级到 GitHub 上的新版本，更新完成后自动重启并刷新。默认关闭开机自启。在顶部打开 **开机自启** 并确认后，当前 Windows 用户登录时将静默运行服务，不弹出浏览器。此设置使用当前用户 Run 注册表中的 Skill Hub 项。停止服务不取消自启，关闭自启也不停止当前服务。移动、删除程序或更换 Python 前请先关闭自启。

更完整的操作说明见 [`outputs/SkillHub/使用说明.md`](outputs/SkillHub/使用说明.md)。

### 方式二：直接运行源码

```powershell
python -B -X utf8 '.\outputs\SkillHub\Skill Hub.pyw'
```

只读预览（端口 18762，不写入）：

```powershell
python -B -X utf8 '.\outputs\SkillHub\Skill Hub.pyw' --preview
```

## 项目结构

```text
outputs/
  SkillHub/                  程序源码（Python 标准库 + 原生 HTML/CSS/JS，无前端构建）
    server.py                本机 HTTP 服务、静态文件清单、会话校验、技能快照、重启
    hub.py                   客户端映射、启用配置读写、扫描、联接识别、整包导入/分发、忽略、写锁与历史恢复
    storage.py               公共库位置选择、路径检查、整包复制与校验
    library.py               启用/更换公共库、设为客户端主库、删除范围预览、暂存与批次提交
    transfer.py              目标选择、同名冲突、整包指纹、一次复制或收录共享
    prompts.py               用户级提示词读写、版本摘要、原配置保护与回滚
    update.py                检查 GitHub 发布、下载校验、替换程序文件与失败还原
    index.html / app.js      页面入口、状态、搜索筛选、分页、预览确认、操作历史、服务控制
    library.js / transfer.js / editor.js / update.js   公共库与忽略、按需同步、全局提示词编辑、检查更新
    style.css / editor.css   页面布局与样式
    使用说明.md              用户操作指南
    Skill Hub.pyw            无控制台启动入口
    启动技能管理.cmd          兼容启动入口
  SkillHub-Windows.zip       发行包（仅含 SkillHub 目录下 18 个程序文件）
work/
  test_*.py                  单元测试（文件与业务逻辑、服务交接、HTTP 接口、检查更新）
  *_check.py                 隔离浏览器流程检查（Edge + Node.js）
  clients.cjs / library.cjs / transfer.cjs / adopt.cjs / toggle.cjs / matrix.cjs / pager.cjs / browser.cjs   浏览器自动化脚本
  package_hub.py             按固定清单重建发行 ZIP 并做敏感信息校验
  portable_check.py          解压发行包，在临时用户目录与随机端口验证运行、重启
```

## 开发与测试

在仓库根目录执行。单元测试使用 `work/` 下的临时目录与替身联接，不会修改真实客户端数据；HTTP 与浏览器检查需要允许本机回环连接。

```powershell
# 只读检查（不启动、不切换正式服务）
python -B -X utf8 '.\outputs\SkillHub\Skill Hub.pyw' --check
Get-FileHash -LiteralPath '.\outputs\SkillHub-Windows.zip' -Algorithm SHA256

# 代码回归
python -B -X utf8 -m unittest discover -s work -p 'test_*.py'

# 前端脚本语法检查
Get-ChildItem -Path '.\outputs\SkillHub\*.js' | ForEach-Object {
    node --check $_.FullName
    if ($LASTEXITCODE -ne 0) { throw $_.Name }
}

# 隔离浏览器流程（需本机 Edge 与带 WebSocket 的 Node.js）
python -B -X utf8 work/ui_check.py
python -B -X utf8 work/library_check.py
python -B -X utf8 work/transfer_check.py
python -B -X utf8 work/adopt_check.py
python -B -X utf8 work/toggle_check.py
python -B -X utf8 work/matrix_check.py
python -B -X utf8 work/pager_check.py
```

### 重新打包发行版

```powershell
python -B -X utf8 work/package_hub.py
if ($LASTEXITCODE -ne 0) { throw '打包失败' }
python -B -X utf8 work/portable_check.py
```

`package_hub.py` 会按 `update.py` 的固定清单 `PROGRAM_FILES` 重建 `outputs/SkillHub-Windows.zip`，并校验包内不含个人路径或用户名。新增静态资源时需同步维护 `server.py` 的 `FILES` 与 `update.py` 的 `PROGRAM_FILES`。

## 数据与回滚

用户数据根目录为 `~/AppData/Local/SkillHub`，不依赖数据库：

| 位置 | 用途 |
|---|---|
| `disabled/<客户端>/` | 停用后保留的独立技能原包，请勿清理 |
| `active/location.txt` | 已启用公共目录的位置；盘符离线时不会静默回退到旧主库 |
| `ignored.json` | 分客户端保存的忽略清单 |
| `history/<批次>/record.json` | 恢复记录（同目录保存客户端旧目录、联接或提示词备份） |
| `history/hub.lock` | 跨进程写锁 |
| `<公共目录>/.skillhub/<批次>` | 公共包同盘暂存与归档 |
| `update/stage-*`、`update/backup-*` | 自更新暂存与替换前的程序文件备份 |

备份可能包含明文提示词，请勿公开分享历史目录或提示词内容。

## 已知限制

- 仅支持 Windows，依赖 `_winapi.CreateJunction`、`Path.is_junction`、`msvcrt.locking`、固定盘检查与无窗口启动参数。
- 文件夹选择框依赖 Tcl/Tk；启动所用的 Python 缺少 Tcl/Tk 时程序仍可启动和管理已有目录，但无法选择新文件夹。
- 检查更新需要能访问 `api.github.com` 与 GitHub 下载地址；离线时仅提示失败，不影响本地功能；程序目录需可写。
- 不支持 macOS / Linux、网络盘、自定义客户端路径或多人远程访问。
- 目录联接写入测试目前使用替身，缺少真实 NTFS 联接创建、切换和中断恢复的独立端到端测试。
- 设为客户端主库后，主库目录仍由该客户端和本工具共同使用；请勿同时让两个工具写入同一技能。主库客户端若含指向外部目录的联接，需先处理才能设为公共库。
