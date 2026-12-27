# 开发进度与接手入口

## 2026-12-27 · v2.7-rc1 候选通过

已汇总 T01–T10。[验收报告](FINAL_ACCEPTANCE.md)记录 197/197 源码回归、合成评测、WAL 升级与恢复、浏览器及原生 WebView2 检查。独立 EXE 与 ZIP 位于 `outputs/agent-releases/v2.7-rc1/`。原项目 dist、个人安装、运行状态和 GitHub 发布未变更。下次从[交接](../HANDOFF.md)核对版本、散列及人工验证范围。

## 2026-12-27 · T10 全局快捷搜索源码通过

Ctrl+K 和页头入口可搜索本机记录，邮件和知识库分别选择。知识库仅词法，按版本定位，在授权失效时清除结果。空结果、输入法事件、延迟响应、离页清理、跨窗口撤权及无模型调用通过。专项 61/61、全量 196/196、脚本 22/22、Agent 场景 10/10。见[测试记录](TEST_PLAN.md)。

工作区 `work/todo-T10-20261227/` 保存 13 个文件的改前副本和哈希。回退先比对后续修改，再按需恢复原件并移出[变更记录](CHANGELOG.md)列出的 4 个新增文件。无需数据库回退。未验证原生桌面与真实输入法，未打包、切换或发布。当前 [todo](../todo.md) 的 T01–T10 均已勾选，暂无下一编号。

## 2026-12-27 · T09 README 首屏通过

[README](../README.md) 新增无账号体验路线、三张 Mermaid 图与排程、检索、Agent 实测对照。历史版本说明后移。Edge 已走通查页、冲突拒绝、重排、确认、记录实际用时和重置。专项 57/57，全量 191/191。[测试记录](TEST_PLAN.md) 区分原报告与复跑耗时。

只调整 6 份文档，原件及改前哈希位于工作区 `work/todo-T09-20261227/`。回退时先比对后续修改，按需还原对应文档。未验证联网安装、真实服务和桌面打包。下一项 [T10](../todo.md) 先核对前端键盘事件和已有跨模块检索的来源授权，保留知识库独立权限。

## 2026-12-27 · T08 两项源码通过

任务进度支持状态轨迹、调用与核验耗时、重试退避、恢复起点及确认回执。超时后强退和并发确认验证通过。专项 48/48，全量由 180/180 增至 191/191，原脚本 22/22。新套件改前 8/10，改后 10/10。未授权日程写入均为 0，P95 从 2063.6 增至 2238.3 毫秒，详见[两版对照](AGENT_BENCHMARK.md)和[验收](TEST_PLAN.md)。

工作区 `work/todo-T08-20261227/` 保留 16 个文件的原件和改前哈希，`reference/` 供复跑旧版。回退先核对后续修改，按清单恢复原件并另行移出[变更记录](CHANGELOG.md)列出的新增文件。数据库按[快照说明](DATABASE_DESIGN.md)单独处理。无真实模型或账号验证，未打包或发布。下一项 [T09](../todo.md) 改写 README 首屏，引用 T05、T06、T08 的实测与局限。

## 2026-12-26 · T07 两项源码通过

作业详情整合原要求、同课证据、关联学习块、预计与实际投入和缺口。引用不再截断到前 100 块，关联不授予模型权限。计时结束按作业累计，手填按总值修正，重启后核对未结束的计时。新增 9 项测试，专项 78/78，全量改前 171/171、改后 180/180，脚本 22/22（已计入全量）。浏览器与模拟旧库验证通过，详见[测试记录](TEST_PLAN.md)。

改前 22 个文件与 `before.sha256` 保存在工作区 `work/todo-T07-20261226/`。回退先保留后续改动，对照改前清单恢复原文件，单独移出 `backend/routers/learning.py` 和 `tests/test_learning.py`。数据库按[一致快照方案](DATABASE_DESIGN.md)另行处理。旧库首次绑定根据配置推定，无法追溯历史账号。未验证真实服务或原生桌面，未构建、安装切换或发布。下一项 [T08](../todo.md) 从已有 Agent 任务记录及崩溃恢复测试开始。

## 2026-12-26 · T06 两项源码通过

固定 60 题和 60 处标注位置。独立测试 30 题中，词法 Recall@5 为 22/30，引用准确率 22/26，无答案误报 2/10，停用或删除探针命中 0/2。采用一次排序和按需生成引用，词法与模拟混合各自与原策略输出一致。FTS5/BM25、RRF 只在评测环境使用。详见[取舍及性能](RETRIEVAL_BENCHMARK.md)。专项 29/29，全量改前 164/164、改后 171/171，Agent 脚本 22/22（已计入全量）。未验证真实模型或桌面。

无 Git。工作区 `work/todo-T06-20261226/` 保存 8 份改前文件、`before.sha256`、开发集结果、`quality.json`、异常首轮 `initial-hot.json` 与复跑 `hot-repeat.json`。回退时先保留后续改动，按改前清单恢复，单独移出[变更记录](CHANGELOG.md)中的四个新文件。无数据库结构变更，未构建或发布。下次从 [T07](../todo.md) 的作业详情入口开始。

## 2026-12-26 · T05 源码完成

[实验报告](STUDY_BENCHMARK.md)记录 240 组对照。96 组可全部排满，原贪心排满 91 组，T02 排满 93 组。T02 总缺口比原贪心少 40 分钟，移动次数相同。只评估排入计划的时间。专项 33/33，全量改前 158/158、改后 164/164，Agent 脚本 22/22（全量子集），见[测试矩阵](TEST_PLAN.md)。

无 Git。工作区 `work/todo-T05-20261226/` 保存 5 份改前文档、`before.sha256` 和完整合成明细 `results.json`。回退时先保留后续改动，按清单恢复文档并单独移出[变更记录](CHANGELOG.md)所列三个新文件。未改运行时或存储，未构建、切换或发布。下一项 [T06](../todo.md) 先建立带证据标注的独立检索评测集。

## 2026-12-26 · T04 源码完成

先写演示隔离与主线用例，再实施独立入口和首页。专项 54/54，全量由改前 154/154 增至 158/158，离线脚本 22/22（全量子集）。无头 Edge 演示和普通临时库均通过。超时测试首轮波动及复验见[测试记录](TEST_PLAN.md)。[变更文件](CHANGELOG.md)和[接口](TOOL_SPECIFICATION.md)已同步。

无 Git，改前 19 个文件、`before.sha256` 和验证脚本在工作区 `work/todo-T04-20261226/`。回退前保留后续改动，对照清单恢复原文件，单独移出新增的 `demo.py`。无表结构迁移。未测真实账号、模型、外部同步或桌面。未构建候选与 ZIP，未切换安装或发布 GitHub。下一项 [T05](../todo.md) 做固定种子的排程对照实验。

## 2026-12-26 · T03 源码完成

新用户仅保存密钥后，首次生成和手动刷新简报的模型调用合计从 2 次降为 0 次。旧配置缺字段按关闭处理，保留已有布尔开关。专项 29/29、全量 147 → 154 项通过，`eval_agent.py` 22/22（全量子集），均退出 0。详见[授权矩阵](TEST_PLAN.md)、[工具契约](TOOL_SPECIFICATION.md)与[变更文件](CHANGELOG.md)。未验证真实服务、计费或原生桌面，未构建或发布。

无 Git，工作区 `work/todo-T03-20261226/` 留存改前 15 个文件和 `before.sha256`。回退先保留后续修改，按清单核对恢复。无库迁移。回退到旧代码时需留意其缺字段默认开启。下一项 [T04](../todo.md) 依赖的 T01、T02 均已通过源码验收。

## 2026-12-26 · T02 源码完成

会前 45 分钟与会后 30 分钟的反例已由 60/75 提高至 75/75。截止优先基线与有限重排共用同一套约束。只统计排入计划的时间，不据此认定作业完成。专项 50/50，全量 135 → 147 项全通过，离线脚本 22/22。详见[测试记录](TEST_PLAN.md)及[变更文件](CHANGELOG.md)。尚未对照最优解，未测真实服务、原生桌面或打包。

无 Git。工作区 `work/todo-T02-20261226/` 保存改前 16 个文件及 `before.sha256`。回退时先核对后续编辑，按清单恢复受影响部分，单独处理新增的 `tests/test_study.py`。无库迁移。下一项 [T03](../todo.md) 先核对新配置和旧配置缺字段时的简报授权。

## 2026-12-26 · T01 源码完成

改前全量 133/133。新增断言在旧代码下复现主题总结和提纲各 5 条误引。修复后 `test_retrieval.py` 10/10，全量 135/135，`eval_agent.py` 22/22（全量子集），`bench_kb.py` 两种缺证据问法均返回 0 条，命令均退出 0。详见[测试记录](TEST_PLAN.md)和[文件变更](CHANGELOG.md)。仅测合成数据与向量替身，未测真实语义质量和桌面，未构建或发布。

无 Git，改前 9 个文件和 SHA-256 在工作区 `work/todo-T01-20261226/`。回退先对照 `before.sha256` 与当前差异，保留后续编辑，按需恢复对应文件，无数据库变更。下次按 [T02](../todo.md) 复现并固化排程反例。

## 2026-12-23 · v2.5 本机发布验收

最终 EXE SHA-256 为 7DB669C4DA2E996F7ECD4954D0A95B28ED55130A9DBC02620794EFB8D0C2EECD。本次结论优先于下方历史候选报告。修复旧 POST /api/agent 的直接写入通道，创建命令只返回 requires_confirmation 与 tasks，核对后由客户端显式调用 /api/agent/import，重复导入同标题同时刻不再新增。普通聊天继续走原有勾选确认。退出时刷新草稿出现异常则保留窗口。改进窄屏聊天布局。

- 全量 132/132 → 133/133，脚本评测 22/22。合成旧库直升、逐版、重入、回退、锁测试通过。M21 同轮超时后在重试中退出 19，重启后未授权 403，重新授权后待确认，详情共 3 次，已完成两项各 1 次，恢复时模型 0 次、日程写入 0 条。
- M52 通知替身入口进程退出 47，跨冷却期重启不重发。采用最多一次通知，极端中断可能漏通知，建议仍留在列表。确认与重放后按对应周核对报告 0 → 1。
- M62 临时数据、暂停调度的原生 WebView2，920×660 窗口，缩放 100% 和 150%，长标题、Tab/Enter、取消与确认、滚动命中、离页关闭共享、本机不可用模型端口的错误提示、关闭隐藏、托盘菜单回调恢复与正常退出通过。打包程序 --self-test 返回 0 和 OK v2.5。
- 验收使用隔离夹具，不代表已测试真实邮件写回、实际服务模型、Windows 通知送达、物理点击托盘图标或所有系统 DPI。未做公网发布。升级保留完整旧版与同一时点数据，切勿用旧版打开新库。

## 历史记录


先读 [HANDOFF](../HANDOFF.md) 和 [AGENTS](../AGENTS.md)。下表按独立对话续写，每次追加实测范围、未通过项、变更文件、回退位置与下一步。版本列为目标，不代表已发布。

|阶段|版本|状态|证据或下一入口|
|---|---|---|---|
|0 架构与交接|基线 v1.9|完成，仅文档|B00 通过，新增八份文件，见[变更](CHANGELOG.md)|
|1 多步执行|v2.0|候选已验证|B00–B03、M11–M15 见测试矩阵|
|2 验证纠错|v2.1|候选已验证|M21–M23 见阶段 2 记录|
|3 长期记忆|v2.2|源码候选已验证|M31–M32，见阶段 3|
|4 RAG|v2.3|本地候选已验证，真实向量待测|依赖 3 的接口，M41–M43|
|5 主动服务|v2.4|本地候选已验证|依赖 1–4，M51–M52|
|6 集成发布|v2.5|部分通过|见 [验收](FINAL_ACCEPTANCE.md)，待补 M62|

## 阶段 0 现场记录

- P 为 W/outputs/personal-workspace，W 与 P 执行 git status --short 均报告非仓库。无法判定此前未提交修改。开工时无项目 AGENTS.md 和 docs 目录。以工作前文件为准，不从 work 复制历史版本。
- README 与 frontend/index.html 标示 v1.9。dist/PersonalWorkspace.exe SHA-256 为 `4A279AB622BFA6E07E27F83FDB7FDF0BA86AD5C480F67E830C1C900A81A64942`，与交接一致。上级便携 ZIP 仅核文件哈希，未验包内条目。未启动或核验运行中实例。build.py 在脚本根 dist 生成同名 onefile/windowed EXE，本轮未构建。
- 从 P 核实 Python 3.12.14。requirements.txt 为范围清单，虚拟环境 importlib.metadata 对 requirements-lock.txt 逐项精确比对，差异为空。含 FastAPI 0.168.0、Pydantic 2.14.4、httpx 0.29.0、APScheduler 3.11.3、pywebview 6.2.1、PyInstaller 6.22.3。未安装依赖。

```powershell
$python = (Resolve-Path ..\..\work\env\Scripts\python.exe).Path
& $python -B -V
& $python -B -m unittest discover -s tests -v
```

六个测试模块 setUp 均在 create 前重定向 cm.DATA，临时目录清理并恢复，使用 TestClient、patch、MockTransport 或假 IMAP。实跑 Ran 49 tests in 5.892s，OK，退出码 0。test_app 13、test_mail 16、test_briefing 7、test_chat 7、test_documents 2、test_submission 4。Canvas 与部分同步故障模拟有预期警告。未做真实联网、GUI、自检、升级或模型评测。

## 代码导航和风险

|入口|已核实行为与缺口|
|---|---|
|main.py run、backend/app.py create/local_only、backend/config_manager.py BASE、backend/database.py init|本机单实例按目录隔离，API 双校验，WAL 无任务表。迁移见[数据库设计](DATABASE_DESIGN.md)|
|frontend/chat.js、backend/routers/chat.py send/route/history/confirm|8 轮、最多一个工具、可另调总结，active 只在内存。share 离页清空不能撤回已发请求|
|backend/agent/library.py search/read_assignment、study.py draft/insert_checked|检索与排程复用。read 可联网，study 关键词可能匹配多项。确认事务不能拆|
|backend/routers/agent.py extract/import_tasks/ask、backend/agent/assistant.py call|日记提取与导入分开。旧 ask 可直接写，禁止接入新工具|
|backend/routers/mail.py report/preview_read/confirm_read、backend/fetchers/mail.py seen_batches|缓存只读与批量令牌分开，保持 DPAPI、原箱回读与 UID 边界|
|backend/routers/briefing.py generate/enrich、backend/scheduler.py start|阶段 0 时简报独立且默认开，后台规则尚未实现。当前源码默认值见 T03|

## 阶段 0 当时的下一对话起点（历史记录）

依[路线](DEVELOPMENT_ROADMAP.md)只做阶段 1。先复跑 B00，新增 tests/test_tasks.py 写[矩阵 M11](TEST_PLAN.md)，首批新增 backend/agent/tools.py、policy.py、runner.py，从 backend/routers/chat.py 提取原六工具分派，保留[旧字段](TOOL_SPECIFICATION.md)。先验证无模型、关闭共享时邮件与作业引用齐全且零写，再接 store.py、数据库、路由和 UI，点选才写。检查[时序与权限](AGENT_ARCHITECTURE.md)。

未决项包括本地模板交互、模型供应商能否执行 token 上限、旧 ask 兼容处置、跨源同名作业消歧。建议先用本地模板、拒绝不明范围、隔离旧入口。预算、保留期和新 API 均待实现验证。无阶段 1 代码或测试成果。

续写格式为「阶段 / 现场版本 / 涉及文件 / 命令与结果 / 已知风险 / 回滚点 / 下一用例」。

## 阶段 1 · v2.0 候选

现场无 Git，依赖锁与 Python 3.12.14 环境精确匹配。源码快照为 work/pw20-20261221213641，逐文件哈希在 manifest.txt。桌面 dist EXE 仍为 v1.9 基线，未切换运行实例。候选与验证报告见 work/agent-releases/v2.0 的独立批次。

新增 backend/agent/{tools,policy,runner,store}.py、backend/routers/tasks.py、tests/test_tasks.py。修改 main.py、backend/{app,database}.py、agent/{study,library}.py、routers/{chat,mail}.py、frontend/chat.js、chat.css、index.html、tests/test_mail.py 和交接文档。原 send 保留，WorkspaceChat 走后台任务。默认自动来源空，手动点击或本地组合单独授权。通过 policy.Limits 调整预算。详见 [工具](TOOL_SPECIFICATION.md) 与 [迁移](DATABASE_DESIGN.md)。

沿用上方 PowerShell 全量命令，改前 49 项、改后 65 项，均 OK，退出 0。候选 build.py 返回 0，隐藏 --self-test 返回 0、首行 OK。另用本机测试解释器加载候选内嵌后端运行 15 项任务测试通过（中断子进程从源码启动），逐项比对内嵌前端。真实页面用隔离服务与无头 Edge 验证。未验证真实账号、模型计费或在线 Canvas。

回退先撤案停用自动工具。要恢复旧代码可从白名单快照取回文件并移出本轮新增文件，保留当前修改备份。升级过的库按数据库方案隔离恢复。不得用旧版直接确认新版撤案。下一阶段可从 M21 开始，优先补授权和来源版本、可恢复检查点、错误分类与回执核对。当前只有内存暂停，重启不续跑。无自动重试、定期清理或真实供应商 token 执行保证。


## 阶段 2 · v2.1 候选

无 Git，开工快照 work/feedback21/manifest.txt 列出 89 个文件及 SHA-256。Python 3.12.14，锁文件逐项匹配，pip check 通过。基线 v2.0 65 项 → 87 项，均退出 0。改动清单见 CHANGELOG，接口见 TOOL_SPECIFICATION，回归与失败恢复记录见 TEST_PLAN。暂停版本竞态已修复。桌面文件仍匹配 v1.9，未切换托盘和正式包。独立批次在 work/agent-releases/v2.1，发布验证以批次报告为准。

无新全局开关。工具范围由聊天勾选，恢复需显式点击，share、ai_briefing 互相独立。只恢复有安全参数的待执行工具，纯模型中断、来源漂移、无剩余预算等需重新发起。检查点不保存完整已读材料，恢复显示步骤摘要，实时远端变化不能靠本地版本发现。确定性验证针对结构化参数，不能证明自然语言意图完全匹配。旧无任务单轮接口仍允许冲突后改选。无真实供应商或原箱、提交测试。回退先停用任务并撤案，保留新修改，按开工清单恢复受影响文件并移出新增文件，旧代码用升级前一致库。下阶段入口为路线 3、M31–M32，尚未实施。

独立暂存 build.py 退出 0，候选 --self-test 退出 0 且首行 OK。用本机 Python 加载 EXE 的 PYZ 后端通过新增 22 项，35 个内嵌前端文件逐字节一致。候选 EXE SHA-256 为 46F6F182442E7B1FEF3C22D089B8CF3994A30E6813BCC8F66CE04A2328F97C59。


## v2.2 阶段 3 候选

现场 v2.1，无 Git，Python 3.12.14，依赖锁匹配，pip check 通过。改前快照 work/memory22/manifest（92 项）。按上方 PowerShell 全量命令 87 → 102 项，均退出 0。范围见 CHANGELOG 和 TEST_PLAN。桌面文件哈希仍匹配 v1.9，未切换实例。回退先关闭读、提取、共享并撤案，保存后续修改，按快照恢复改动并移出新增文件，恢复升级前一致库。

限制包括中文句式有限、无真实计时、多课程混排不套单课规则、模板只覆盖两种成功排程流程、无历史导入或物理擦除。第 4 阶段可从 retrieval.py 的 Hit、权限和删除失效测试接续，勿自动授权。

独立暂存 build.py 退出 0，隐藏运行 --self-test 返回 0 且首行 OK。候选 SHA-256 为 2BE736749E24487F07C13819E2EB05E71052BC0B75FCD9CF9A54FA94AB20A319。内嵌 PYZ 后端 15 项通过（新进程子测从源码启动），36 个内嵌前端文件与源码一致。另以合成 WAL 库在线 backup、升级两次、旧副本隔离恢复及 integrity_check 通过。


## v2.3 阶段 4 候选

源码 v2.3 候选，桌面 dist 哈希仍匹配 v1.9，未替换正式 ZIP 或切换实例。现场无 Git，工作区快照与哈希 work/kb23/manifest（97 项），新增四项见 CHANGELOG。Python 3.12.14，锁匹配。改前 102、改后 110 项全部通过，均退出 0。独立交付见 work/agent-releases/v2.3 新批次，EXE SHA-256 为 BA2FC4061ABE7AEAB91E82DF25A3E569697C5E58958DAEBBC70DAE92562397C1。暂存构建与自检退出 0，首行 OK。核验与局限见 TEST_PLAN。

入口为 frontend/knowledge.js（memory 后、chat 前）、backend/routers/indexes.py 和 agent/indexing.py。默认无来源，明确授权快照，单独授权本机嵌入。未验证真实语义模型，手动替换更新，点击查看提取文字。无自动聊天取材或主动监控。回退先停止导入，停用或撤权，正常退出候选，保留后续更改，将四项新增移出并按清单恢复旧源码。隔离候选库及 WAL/SHM，恢复升级前一致快照，勿直接降库。下一阶段可从路线 5、M51 开始，实际模型评测仍待独立环境。

## 阶段 5 · v2.4 候选

源码与独立候选 v2.4，桌面 dist 仍匹配 v1.9，未切换实例或覆盖正式 ZIP。无 Git。改前白名单 101 项和 SHA-256 在 work/active24/manifest，新增 3 项见 CHANGELOG。基线 110 项，最终 125 项全部通过，退出 0。暂存构建及自检通过，独立交付 work/agent-releases/v2.4/20261222-152831，EXE SHA-256 为 DFB040DADF1061FB4BBB9AAB0290A7F423FAB3E1BE4F1F45CFB64CF58C5A9AE5。界面验收见 TEST_PLAN。

入口 frontend/active.js（knowledge 前）、backend/agent/active.py、tests/test_active.py。主开关默认关，支持单套组合订阅和有限句式，周规则与变更检查一起启用。后台本地计算，不提供后台模型调用，不自动推断偏好。邮件仅匹配主题，学习资料限同课词项，实际投入靠手填。无法判断远端未同步变更，无服务端版本号时按串行成功快照处理，轮询间短暂状态可能漏记。真实依赖未测。可进入阶段 6 集成验证，尚未发布。

回退先暂停规则，保留用户后续改动并正常退出候选。源码按开工清单核对还原，移出三个新增文件。隔离候选库与 WAL/SHM，恢复升级前一致快照，勿直接降库。原桌面无需操作。下文均为历史记录。


## v2.5 集成审查

125 → 132，退出 0。独立候选，未替换桌面。下一步补原生缩放、托盘菜单和旧命令确认。 详见[验收报告](FINAL_ACCEPTANCE.md)。
