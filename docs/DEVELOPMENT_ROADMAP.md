# 开发路线

仅阶段 0 为文档交接。以下版本均为目标。沿用 Python、FastAPI、SQLite WAL、Vue 本地脚本与单进程桌面架构，不新增服务、消息队列、远端向量库或重写客户端。下文 agent/、routers/ 以 backend/ 为基准，其余以 P 为基准。每期先跑全量回归，再按[矩阵](TEST_PLAN.md)验收。新入口默认关闭，失败先停入口，按[数据库方案](DATABASE_DESIGN.md)回退。旧聊天和独立简报始终可用。

## 1 · v2.0 多步执行

已形成候选，以下为原目标。实际采用顺序多调用、内存续跑和合并任务表，差异见进度与契约。

- 依赖阶段 0。先用 M11 打通显式本地模板，再接受限模型单步建议。新增 agent/tools.py、policy.py、runner.py、store.py、routers/tasks.py、tests/test_tasks.py。改 routers/chat.py 抽取分派，backend/app.py 注册，backend/database.py 增表，frontend/chat.js 加进度、取消与澄清，main.py 接退出信号。
- 提案接口以 /api 为前缀。POST /chat/{cid}/tasks 传 request_id、模板或问题、用户选择的 scope 和 share，返回 202 与 id/state/revision。GET /tasks/{id} 返回状态、公开步骤与 turn，POST /tasks/{id}/input 补选，POST /tasks/{id}/cancel 取消。变更请求校验会话归属和 revision。关闭共享或离页时撤销在途任务授权并取消，服务端用短租约防掉线续发。仅沿用原 confirm。保留旧单轮响应。
- 实现[有界状态机](AGENT_ARCHITECTURE.md)、[六工具适配](TOOL_SPECIFICATION.md)、预算、并发互斥、授权复核与原子提案。中断仅可见，不自动恢复、不建记忆或索引。M11–M15 全过，旧测试无回退。回滚关闭任务入口、取消未决项并保留确认防护。

## 2 · v2.1 验证纠错

下列为原目标。实际文件为 agent/feedback.py、tests/test_feedback.py 和 eval_agent.py。暂停继续仍用 resume，中断后用 continue，需再次传 scope。详见进度和测试记录。

- 依赖 1 的步骤与回执。新增 agent/verify.py、recovery.py、tests/test_recovery.py，扩展 runner、store、database.py、routers/tasks.py 和 frontend/chat.js。GET 状态增加错误码和可恢复性，POST /tasks/{id}/resume 携 revision 和新授权。
- 核查 schema、来源、引用与时段。只对参数可修复错误给一次受限修正机会，不能扩大范围。按检查点处理断电、超时、版本漂移和响应丢失。安全读有限重试，未知写只对账。无自主写入或无限反思。M21–M23 通过；回滚禁 resume 和纠错，保留中断提示及回执。

## 3 · v2.2 长期记忆

- 依赖 2 的版本验证。新增 agent/retrieval.py、memory.py、routers/memories.py、tests/test_memory.py，扩展 policy、database.py、frontend/settings.js 和 chat.js。定义 retrieve(query, scope, purpose, k) → Hit(kind,key,rev,locator,excerpt,score)，scope 仅服务端构造，先过滤再排序。
- /api/memories 支持 GET 列表、POST 用户确认保存、DELETE /{id} 遗忘。独立授权保存、召回、外发，提供来源预览、过期、纠错和撤销。禁止从历史静默学习，不建文档索引。M31–M32 通过；回滚禁记忆提供器，保留查看清除入口。

## 4 · v2.3 RAG

- 依赖 3 的 Hit 与来源治理，不要求开启记忆。新增 agent/indexing.py、routers/indexes.py、tests/test_retrieval.py，复用 library.parse_file、retrieval、policy，扩展 database.py、frontend/settings.js、chat.js。POST /api/indexes 仅收用户选定来源标识，GET /api/indexes/{id} 看状态，DELETE 同路径清除。
- 本地分块、词法召回、增量替换、来源页段定位和无依据拒答。索引、检索、外发分别授权，可选本地向量。禁止全盘扫描、远程嵌入和文档触发工具。M41–M43 通过；回滚停索引任务、卸载提供器，保留原 search/read。

## 5 · v2.4 主动服务

- 依赖 1–4 的预算、验证、授权及检索接口，关闭任一提供器仍可运行基础规则。实际入口 agent/active.py、frontend/active.js、tests/test_active.py，API 见 TOOL_SPECIFICATION。
- 显式订阅、时窗、冷却、静默、事件去重、失败可见、停用清待发。只在本机提醒，用户点开再建任务，不复用 share 或 ai_briefing，不触发同步、模型或业务写入。M51–M52 通过；回滚停新 job，保留 notices 和 MorningBrief。

## 6 · v2.5 集成发布

- 依赖 1–5 全部回归。检查 main.py、build.py、frontend/index.html、requirements*.txt、README.md、HANDOFF.md、tests/ 和 docs/。冻结兼容响应、迁移版本和发布清单，若有新资源只显式加项。完成小窗、离线、升级回退、候选自检和包内哈希比对。
- M61–M63 通过，记录候选版本、哈希、限制和运行状态。不扩展能力，不自动替换用户安装。失败撤下候选，保留上一已验版本与一致快照。


## v2.2 阶段 3 候选

完成 SQLite 提供器和记忆中心。开关置于聊天内的独立组件，权限复用任务 scope 与本地策略表。阶段 4 从 retrieval.Hit 与 M41 开始，尚未实现资料索引。

## v2.3 阶段 4 · 个人知识库

已交付手动快照与摘录问答候选。入口为独立知识库页及助手弹窗，默认不向任何模型发送。M41–M43 见测试记录。后续仅在新阶段授权后从 M51 开始。

## 阶段 5 落地说明

以实际交付的 /api/active 与独立建议页为准。组合规则支持重编预览与替换，后台不联网。M51–M52 结果和局限见 TEST_PLAN。后续入口为阶段 6 集成验证，本轮未执行。


## v2.5 集成审查

阶段 6 交付隔离候选。M62 未全验，暂缓切换。 详见[验收报告](FINAL_ACCEPTANCE.md)。
