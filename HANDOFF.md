# Personal Workspace 开发交接

## 2026-12-27 · T01–T10 整体验收与 Windows v2.7-rc1

**从这里接手。** [本轮验收](docs/FINAL_ACCEPTANCE.md) · [升级与回退](docs/UPGRADE.md) · [任务记录](todo.md)。源码根仍为 `outputs/personal-workspace`。新建的 `version.py` 供构建和自检使用，侧栏另在 `frontend/index.html`，共同由 `tests/test_release.py` 核对。全量 197/197，脚本 22/22（全量子集），Agent 场景 10/10，迁移、浏览器、候选空库与重启、ZIP 解压自检通过。

- **候选文件** 在 `outputs/agent-releases/v2.7-rc1/`。核对包外 `SHA256SUMS.txt` 和包内 `FILES.sha256`。EXE 位于 `dist/PersonalWorkspace.exe`，完整包为 `PersonalWorkspace-Windows-x64-v2.7-rc1.zip`。演示为独立 Python 脚本。
- **现有环境** 保留项目原 dist 的 EXE（与本地 v2.6 构建副本散列相同）及旧 ZIP。未识别个人正在使用的版本，未退出托盘、切换安装、改快捷方式或对外发布。下方的「未打包」仅描述当时状态。
- **复核** 可查看工作区 `work/pw-v2.7-rc1/` 的 `before.sha256`、`after.sha256`、`existing.sha256`、`smoke-results.txt` 及合成评测 JSON。构建副本只作证据。后续若转正式版，先在目标机器核对真实输入法、系统 DPI 与托盘交互，并在同等负载复核 Agent A08 耗时。个人数据升级另行安排。

## 2026-12-27 · T10 源码通过

从 [快捷搜索](README.md#快捷搜索)、[接口契约](docs/TOOL_SPECIFICATION.md) 和 [测试记录](docs/TEST_PLAN.md) 接手。入口位于页头，`frontend/search.js` 在 `start.js` 前注册，`backend/routers/search.py` 区分工作台、邮件与知识库。演示仅查合成作业、日程和独立的知识库。专项 61/61，全量 196/196，浏览器验证通过。未测试原生 WebView2 和真实输入法候选窗，未打包或发布。

[todo.md](todo.md) 当前编号已全部完成。后续按新增需求继续。若进入桌面验收，可优先复核不同输入法下的 Ctrl+K、候选词确认、焦点恢复及窄窗口，沿用独立候选目录与合成数据。

## 2026-12-27 · T09 文档通过

从 [README](README.md) 进入无账号演示、架构与实测对照。两张时序图分别对应主动建议确认冲突、AI 助手中断恢复。演示与图表已在本机 Edge 核对，专项 57/57，全量 191/191，详见[测试记录](docs/TEST_PLAN.md)。无运行代码或数据结构变化，未打包、安装或发布。

下一项为 [T10 全局快捷搜索](todo.md)。先看 `frontend/app.js`、`frontend/start.js`、`backend/agent/library.py` 和知识库授权契约。先写键盘、输入法、撤权、离页与无模型调用验收，再接入 Ctrl+K。

## 2026-12-27 · T08 源码通过

先读 [todo.md](todo.md)、[任务契约](docs/TOOL_SPECIFICATION.md)、[迁移说明](docs/DATABASE_DESIGN.md)和[离线评测](docs/AGENT_BENCHMARK.md)。任务记录现可查阶段耗时、状态、续跑起点、跳过原因和确认回执。专项 48/48、全量 191/191、原脚本 22/22。新增 10 个合成场景全部通过，浏览器丢包后只查回执。两版差异来自可查记录，真实模型质量未测。未构建候选或 ZIP，未切换安装或发布。下一项 T09 改写 README 首屏，补确认冲突、恢复执行时序图。

## 2026-12-26 · T07 源码通过

先看 [todo.md](todo.md)、[学习计时契约](docs/TOOL_SPECIFICATION.md)和[数据库迁移](docs/DATABASE_DESIGN.md)。作业详情与日程管理共用学习面板，演示从「主动建议 → 学习块与计时」进入。计时结束才计入 `active_hours`，手工修正按累计值覆盖。旧库没有逐块身份记录，首次迁移按当时配置补齐可匹配的块。专项 78/78、全量 180/180、脚本 22/22。模拟升级、失败回滚、重入、快照还原和浏览器检查通过，未打包。下一项 T08，先读 `backend/agent/runner.py`、`store.py`、`feedback.py` 与 `tests/test_tasks.py` 的恢复和确认测试。

## 2026-12-26 · T06 源码通过

从源码目录执行 `python -B eval_retrieval.py --split all` 和 `python -B eval_retrieval.py --scale 10000`。见[独立测试、失败题号及性能](docs/RETRIEVAL_BENCHMARK.md)。保留一次排序和按需生成引用。真实向量未测，缩写、概览配额和近似问题误报仍有缺口。专项 29/29，全量 171/171，Agent 脚本 22/22。未打包。下一项 [T07](todo.md) 先核对 `frontend/details.js`、`frontend/knowledge.js` 和 `backend/agent/active.py` 的 `citations`，验证作业详情的引用定位与跨账号边界。

## 2026-12-26 · T05 源码通过

运行 `python -B eval_study.py` 复现实验，追加 `--case S034` 查看同一输入的三份计划。详见[排程对照报告](docs/STUDY_BENCHMARK.md)。专项 33/33、全量 164/164、Agent 脚本 22/22。评测以单日合成实例为限，未更改产品算法或打包。下次从 [T06](todo.md) 开始，先读 `tests/test_retrieval.py` 与 `backend/routers/indexes.py`，设计 60 道检索题及独立测试集，至少覆盖 20 道无答案题。

## 2026-12-26 · T04 源码通过

从源码根目录运行 `python -B demo.py`，在浏览器打开打印的本机地址。见 [README 演示步骤](README.md) 和[测试记录](docs/TEST_PLAN.md)。演示库按北京时间生成，重置仅替换该临时库。工作台预览不生成令牌，进入主动建议后重新核对并勾选。专项 54/54，全量 158/158，脚本 22/22。首轮既有超时用例波动，复跑通过。尚未打包或更新桌面。下一项 [T05](todo.md) 从 `backend/agent/study.py` 的原贪心和有限重排入手，先固定测试实例和小规模参考解。

## 2026-12-26 · T03 源码通过

新版源码中新用户及缺少开关的配置只生成本地简报，保存的布尔值保留。旧 v2.5 可能已自动写入 true，无法判断来源，请在升级前核对。简报与聊天共享分别授权。见[测试记录](docs/TEST_PLAN.md)，专项 29/29，全量 154/154，脚本 22/22。未打包或切换桌面。下一项 [T04](todo.md)，先确认独立演示库初始化和重置均不触及用户目录，再接入首页、主动建议和知识库。

## 2026-12-26 · T02 源码通过

最新入口见 [todo.md](todo.md)。聊天和主动建议共用 `backend/agent/study.py` 的有限重排。保留截止优先基线，具体约束、移动确认及回滚见[架构](docs/AGENT_ARCHITECTURE.md)和[测试记录](docs/TEST_PLAN.md)。专项 50/50，全量 147/147，离线脚本 22/22。源码尚未打包，未切换桌面。下一项 T03，先读 `backend/config_manager.py`、`backend/routers/briefing.py`、`tests/test_briefing.py` 和 `tests/test_integration.py` 中的授权组合用例。

## 2026-12-26 · T01 源码通过

先看 [todo.md](todo.md) 的勾选和交接记录。主题总结在 `backend/routers/indexes.py` 提取主题并筛选，索引格式未改。检索专项 10/10，全量 135/135，模拟脚本 22/22。仅验证隔离源码，未测真实向量和桌面，未构建或切换版本。下一项 T02，先复现空档碎片，再核对聊天与主动重排共用的 `backend/agent/study.py`。

## 2026-12-23 · v2.5 本机发布验收

最终 EXE SHA-256 为 7DB669C4DA2E996F7ECD4954D0A95B28ED55130A9DBC02620794EFB8D0C2EECD。本次结论优先于下方历史候选报告。修复旧 POST /api/agent 的直接写入通道，创建命令只返回 requires_confirmation 与 tasks，核对后由客户端显式调用 /api/agent/import，重复导入同标题同时刻不再新增。普通聊天继续走原有勾选确认。退出时刷新草稿出现异常则保留窗口。改进窄屏聊天布局。

- 全量 132/132 → 133/133，脚本评测 22/22。合成旧库直升、逐版、重入、回退、锁测试通过。M21 同轮超时后在重试中退出 19，重启后未授权 403，重新授权后待确认，详情共 3 次，已完成两项各 1 次，恢复时模型 0 次、日程写入 0 条。
- M52 通知替身入口进程退出 47，跨冷却期重启不重发。采用最多一次通知，极端中断可能漏通知，建议仍留在列表。确认与重放后按对应周核对报告 0 → 1。
- M62 临时数据、暂停调度的原生 WebView2，920×660 窗口，缩放 100% 和 150%，长标题、Tab/Enter、取消与确认、滚动命中、离页关闭共享、本机不可用模型端口的错误提示、关闭隐藏、托盘菜单回调恢复与正常退出通过。打包程序 --self-test 返回 0 和 OK v2.5。
- 验收使用隔离夹具，不代表已测试真实邮件写回、实际服务模型、Windows 通知送达、物理点击托盘图标或所有系统 DPI。未做公网发布。升级保留完整旧版与同一时点数据，切勿用旧版打开新库。

## 历史记录


## 阶段 6 · v2.5 隔离候选，未正式发布

以 [最终验收](docs/FINAL_ACCEPTANCE.md) 为准。改前 125 项，改后 132 项，均退出 0。独立交付在 outputs/agent-releases/v2.5 的新批次。桌面文件哈希仍匹配 v1.9，未切换运行实例。快照 work/final25/manifest 共 104 项。回退时保留后续修改，核对清单，移出 tests/test_integration.py、docs/FINAL_ACCEPTANCE.md、docs/UPGRADE.md，恢复原文件及配套一致旧库。下一步补原生桌面、通知中断与旧写接口确认。下文是历史记录。

## 阶段 5 · v2.4 候选

源码与独立候选 v2.4，桌面 dist 仍匹配 v1.9，未切换实例或覆盖正式 ZIP。无 Git。改前白名单 101 项和 SHA-256 在 work/active24/manifest，新增 3 项见 CHANGELOG。基线 110 项，最终 125 项全部通过，退出 0。暂存构建及自检通过，独立交付 work/agent-releases/v2.4/20261222-152831，EXE SHA-256 为 DFB040DADF1061FB4BBB9AAB0290A7F423FAB3E1BE4F1F45CFB64CF58C5A9AE5。界面验收见 TEST_PLAN。

入口 frontend/active.js（knowledge 前）、backend/agent/active.py、tests/test_active.py。主开关默认关，支持单套组合订阅和有限句式，周规则与变更检查一起启用。后台本地计算，不提供后台模型调用，不自动推断偏好。邮件仅匹配主题，学习资料限同课词项，实际投入靠手填。无法判断远端未同步变更，无服务端版本号时按串行成功快照处理，轮询间短暂状态可能漏记。真实依赖未测。可进入阶段 6 集成验证，尚未发布。

回退先暂停规则，保留用户后续改动并正常退出候选。源码按开工清单核对还原，移出三个新增文件。隔离候选库与 WAL/SHM，恢复升级前一致快照，勿直接降库。原桌面无需操作。下文均为历史记录。

## 阶段 4

源码 v2.3 候选，桌面 dist 哈希仍匹配 v1.9，未替换正式 ZIP 或切换实例。现场无 Git，工作区快照与哈希 work/kb23/manifest（97 项），新增四项见 CHANGELOG。Python 3.12.14，锁匹配。改前 102、改后 110 项全部通过，均退出 0。独立交付见 work/agent-releases/v2.3 新批次，EXE SHA-256 为 BA2FC4061ABE7AEAB91E82DF25A3E569697C5E58958DAEBBC70DAE92562397C1。暂存构建与自检退出 0，首行 OK。核验与局限见 TEST_PLAN。

入口为 frontend/knowledge.js（memory 后、chat 前）、backend/routers/indexes.py 和 agent/indexing.py。默认无来源，明确授权快照，单独授权本机嵌入。未验证真实语义模型，手动替换更新，点击查看提取文字。无自动聊天取材或主动监控。回退先停止导入，停用或撤权，正常退出候选，保留后续更改，将四项新增移出并按清单恢复旧源码。隔离候选库及 WAL/SHM，恢复升级前一致快照，勿直接降库。下一阶段可从路线 5、M51 开始，实际模型评测仍待独立环境。

## 历史记录

**源码 v2.2 候选，桌面历史基线 v1.9。** 本轮未替换 dist、正式 ZIP 或托盘实例。测试从 87 增至 102。独立批次在 work/agent-releases/v2.2，开工清单 work/memory22/manifest。请先看 docs/DEVELOPMENT_PROGRESS.md 阶段 3。以下 v2.1 及 v1.9 均为历史记录。

记忆入口 frontend/memory.js、routers/memories.py、agent/memory.py 与 retrieval.py。默认无权限，无导入。删除、撤权、时效和恢复约定见 docs/DATABASE_DESIGN.md 与 TOOL_SPECIFICATION.md。回退先关闭三个开关、撤案，保留更改，恢复白名单旧源码和升级前一致库，勿让旧版处理新轮次。

**历史源码 v2.1 候选，桌面基线 v1.9。** 先看 [进度与矩阵](docs/DEVELOPMENT_PROGRESS.md)。本次只在 work/agent-releases/v2.1 的独立批次交付，未切换实例、正式 ZIP 或 dist。下文 v1.9 数量和哈希为历史基线。新聊天主入口在 routers/tasks.py，旧 send 兼容，confirm 共同复核。回退先停止新建，撤销未决提案，勿拿旧程序直接处理新库的待确认记录。

**交接基线为 v1.9，历史核对日期为 2026-12-21。** 最近完成了邮件批量标为已读，已打包并在本机重启验证。当前没有遗留的用户功能请求。新对话先看本文件，再按需求查 [README.md](README.md) 和对应源码。README 面向使用者，本文记录开发入口、改动边界和验证方法。

阶段 2 使用 feedback.py 与原 Job 循环，当前全量 87 项。离线评测用 `& $python -B eval_agent.py`。恢复要显式重新选择来源，不恢复模型共享。检查点在 user_version 2，回退须先隔离升级库和 WAL/SHM，取升级前一致备份，不能直接降版本。任务确认冲突后必须看新草案。进度与限制见 docs/DEVELOPMENT_PROGRESS.md。

## 接手先定位

工作区位于 `<WORKSPACE>`。下表以工作区为起点。下文的代码路径以本文件所在的项目根目录为起点。

| 路径 | 用途 |
| --- | --- |
| `outputs/personal-workspace/` | **当前源码**。改这里的 Python、前端和测试。交接时本目录与工作区均未检测到 Git 仓库，改动前留意用户已有修改。 |
| `outputs/personal-workspace/dist/PersonalWorkspace.exe` | 桌面快捷方式此前指向此处。关键问题是正在运行的进程用了哪一版，单改源码不会更新已打包的界面。 |
| `outputs/personal-workspace/dist/data/` | **实际桌面用户数据**。不要清空、覆盖、递归打包或用作测试夹具。 |
| `outputs/personal-workspace/data/` | 源码运行时按需创建，和桌面版分开。源码版空白不代表原数据丢失。 |
| `outputs/PersonalWorkspace-Windows-x64.zip` | 已发版的便携包，含源码、测试、依赖清单和 EXE。交接前核对过 75 个条目，均与同名文件一致，无 `data/`。本交接文档新增于该版本之后。 |
| `work/` | 本机虚拟环境、调试工具、历史构建和截图。`work/batch19/` 等是构建副本，后续改动以当前源码为准。 |

**给新对话的开场白**可直接复制下段，再接具体需求。

> 请先读 `outputs/personal-workspace/HANDOFF.md`，在同目录的现有 Personal Workspace 项目上继续开发。请保留用户数据，用临时数据验证改动。涉及桌面交付时，说明源码、EXE、压缩包、运行中版本分别更新到了哪一步。

## 先跑一次测试

本机已核对 Windows x64、Python 3.12.14、WebView2。以下 PowerShell 从工作区根目录运行。若已在项目目录，跳过第一行。

```powershell
Set-Location .\outputs\personal-workspace
$python = (Resolve-Path ..\..\work\env\Scripts\python.exe).Path
& $python -B -m unittest discover -s tests -v
```

v1.9 历史基线复跑 **49 项全部通过**。测试分别覆盖综合功能 13 项、邮件 16 项、简报 7 项、对话 7 项、文档 2 项、作业提交 4 项。可在命令末尾加 `-p 'test_mail.py'` 等文件名缩小范围。Canvas 失败分支和异常处理测试会打印预期警告，以退出码、失败清单及最终 `OK` 为准。

换机器时按 [README 的源码运行说明](README.md#从源码运行与打包) 在项目根目录建虚拟环境，优先使用 `requirements-lock.txt`。本地前端没有 npm 构建步骤。运行 `& $python -B main.py` 会开真实窗口、启动后台同步并使用源码版数据。仅验证接口时，参考 [测试夹具](tests/test_mail.py)，在 `create()` **之前**将 `config_manager.DATA` 指向临时目录，结束后恢复。使用 `TestClient(create(), headers={'x-workspace': secret})`，其中 `create` 和 `secret` 来自 `backend.app`。

## 改哪里

- [main.py](main.py) 负责单实例、Uvicorn 子线程、PyWebView、系统托盘和定时任务。实例锁按数据目录区分。关闭窗口会隐藏到托盘。托盘「退出」会先尝试保存日记，内存中的聊天草稿可能丢失。
- [backend/app.py](backend/app.py) 的 `create()` 初始化数据库。路由统一挂在 `/api`，资源走 `/ui`。进程只监听 `127.0.0.1` 动态端口。遇到 403，先查请求 Host 和 `X-Workspace` 会话头，保留本地访问限制。
- [frontend/index.html](frontend/index.html) 决定本地脚本加载顺序和侧栏版本号。[app.js](frontend/app.js) 定义 Vue 应用、导航 `tabs`、跨页参数 `go()/jump` 和请求封装 `api()`。组件脚本要在 `start.js` 挂载前注册。助手通过 `keep-alive` 保留会话状态。

下表中前端文件位于 `frontend/`，后端文件位于 `backend/`。

| 功能 | 前端入口 | 后端入口与注意点 |
| --- | --- | --- |
| 首页、提醒 | `home.js` | `routers/dashboard.py`、`scheduler.py` 共用 `events()`。首页未来七天只含日程和 DDL，体育提醒仍依赖该函数。 |
| 日程、日记 | `planner.js`、`office.js` | `routers/schedule.py`、`diary.py`、`office.py`。每周重复会生成独立日程，通过 `weekly_events` 关联。保留单次和本次及以后两种范围。日记用版本校验避免覆盖外部修改，Word/WPS 编辑的是 DOCX 副本。 |
| Canvas | `planner.js` 中的 `Assignments`、`details.js`、`submission.js` | `routers/ddl.py`、`routers/materials.py`、`fetchers/canvas.py`、`fetchers/submissions.py`。本地完成与平台提交分开。真实提交需要用户确认，结果不明时先查原平台，避免重复提交。 |
| AI 对话与学习计划 | `chat.js` | 多轮对话走 `routers/chat.py`，检索和计划见 `agent/library.py`、`agent/study.py`。日记提取另走 `routers/agent.py` 和 `agent/assistant.py`。计划经用户确认才写入日程。 |
| 早间简报 | `chat.js` 的 `MorningBrief`、`BriefContent` | `routers/briefing.py`。北京时间 08:00 起首次打开或恢复触发，`briefings.day` 去重。「今日简报」重看，「更新简报」覆盖原消息。模型失败保留本地记录。 |
| 邮件 | `mail.js`、`mail.css` | `routers/mail.py` 管接口、筛选和确认，`fetchers/mail.py` 管 IMAP、MIME、同步及标记。回归测试见 [test_mail.py](tests/test_mail.py)。 |
| 体育、设置 | `sports.js`、`settings.js` | `routers/sports.py`、`routers/settings.py`、`fetchers/f1.py`、`fetchers/tennis.py`。体育配置在体育中心，保存全局配置时不要覆盖它。 |

## 最近两版邮件改动

1. 打开邮件、读取附件和后台同步用只读连接及 `BODY.PEEK`。单封读信标记走 `PUT /api/mail/messages/{key}/read`。数据库 `unread` 保存最近一次原箱状态，`local_unread` 是可空的本机覆盖。列表、未读计数和助手检索使用 `coalesce(local_unread, unread)`。两者一致时清掉覆盖。
2. 批量操作先调用 `POST /api/mail/read-batch/preview`，再由用户确认，调用 `POST /api/mail/read-batch/confirm/{token}`。预览按账号冻结范围，令牌单次使用、5 分钟过期，进程重启也会失效。空选择不能隐式扩大到全部。
3. 「全选已加载」只选当前已加载的行。「全部标为已读」跨页遵循账号、分类和搜索条件。只有未搜索的收件箱选择同步原箱时，才额外查询服务器未下载的未读邮件。确认后新到的邮件不在目标集合内。
4. 写回要核对账号和 `UIDVALIDITY`，按明确 UID 分批更新，每批最多 200 封。仅增减 `\Seen`，逐批回读核实。保留星标和其他标记。部分失败时只更新已核实的记录。
5. 上一版用模拟邮箱、IMAP 协议测试和无头 Edge 验证过选择、取消、跨页、部分失败与小窗口布局。**没有对用户真实邮件执行批量写入验证**。本机辅助脚本 `../../work/batch19.py` 和 `batch19.js` 使用临时数据、模拟邮箱和 Playwright，界面文案变化后需同步调整选择器。

## 数据和外部服务

- [config_manager.py](backend/config_manager.py) 按 `sys.frozen` 选择数据根目录。打包后以 `sys.executable` 的父目录为准。临时解压目录只供读取静态资源。日记正本是 `data/diary/YYYY-MM-DD.md`。
- [database.py](backend/database.py) 使用 SQLite WAL。表结构变更要在 `init()` 兼顾既有数据库和空库，可参考 `local_unread` 的增列逻辑。时间戳单位为秒，前端 JavaScript 常用毫秒，日期边界统一用北京时间。
- `config.json` 含明文 Canvas 令牌与模型密钥。邮箱凭据受 Windows DPAPI 保护，正文、日记和对话仍属敏感数据。排查问题优先检查状态、计数及脱敏错误，避免把正文、密钥、日志或数据库放进共享文档和发布包。
- 自动 AI 简报由 `ai_briefing` 独立控制。T03 源码新配置默认关闭，旧配置缺字段时关闭，已有布尔值保留。v2.5 默认开启且可能已把 true 写入配置，不能凭文件判断是否手动勾选。开启后可能发送日记节选、邮件摘要、作业、日程和待办。普通聊天的资料共享开关单独生效。验证功能优先模拟模型、邮箱与 Canvas，避免触发真实请求或写入。
- 调度器每 60 秒检查通用同步间隔，每 20 秒检查提醒，邮件每 600 秒同步。早间简报由前台事件触发。排查缺失简报时，先查运行版本、北京时间、当天是否已生成和各数据源同步情况。

## 桌面交付

以下命令在项目根目录使用上文的 `$python`。先复制构建输入到独立目录，避免直接运行根目录的 `build.py` 覆盖正在使用的 EXE。

```powershell
$stage = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("pw-" + [guid]::NewGuid().ToString("N")))
Copy-Item -Path .\backend, .\frontend, .\main.py, .\build.py -Destination $stage.FullName -Recurse
& $python -B (Join-Path $stage.FullName 'build.py')
if ($LASTEXITCODE -ne 0) { throw '打包失败' }
$exe = Join-Path $stage.FullName 'dist\PersonalWorkspace.exe'
$test = Start-Process -FilePath $exe -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
if ($test.ExitCode -ne 0) { throw '自检失败，请检查暂存目录 dist\data 下的日志' }
Get-Content (Join-Path $stage.FullName 'dist\data\self-test.txt') -First 1
Get-FileHash -LiteralPath $exe
```

- 自检会新建同级 `data`，暂停定时任务并抑制早间简报。成功应返回 0 且首行为 `OK` 开头。退出码 2 表示同目录已有实例。`--sync-once` 会实际联网，不能代替自检。
- 交付新版本时同步更新界面版本号、README 和相关测试。先核实快捷方式目标，正常从托盘退出，备份旧程序和完整数据目录。只替换目标 EXE，保留用户数据。启动后检查窗口、版本以及关键操作。仅替换磁盘文件不会更新还在运行的旧进程。
- 发布 ZIP 按明确文件列表生成，含源码、静态资源及许可、测试、依赖清单、说明文档和通过自检的 EXE。排除所有数据目录、日志、缓存和开发环境。检查 ZIP 内的 EXE 与交付文件哈希一致。`../../work/verify_batch19.py` 写死了上一版哈希和文件数，只能作历史参考。新加文件如本交接文档需要显式纳入。
- v1.9 桌面 EXE 的 SHA-256 为 `4A279AB622BFA6E07E27F83FDB7FDF0BA86AD5C480F67E830C1C900A81A64942`。仅用于辨认这次交接时的既有程序。之后重新构建请记录新哈希及验证结果。
