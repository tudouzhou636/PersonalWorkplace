# 变更记录

## 2026-12-23 · v2.5 本机发布验收

最终 EXE SHA-256 为 7DB669C4DA2E996F7ECD4954D0A95B28ED55130A9DBC02620794EFB8D0C2EECD。本次结论优先于下方历史候选报告。修复旧 POST /api/agent 的直接写入通道，创建命令只返回 requires_confirmation 与 tasks，核对后由客户端显式调用 /api/agent/import，重复导入同标题同时刻不再新增。普通聊天继续走原有勾选确认。退出时刷新草稿出现异常则保留窗口。改进窄屏聊天布局。

- 全量 132/132 → 133/133，脚本评测 22/22。合成旧库直升、逐版、重入、回退、锁测试通过。M21 同轮超时后在重试中退出 19，重启后未授权 403，重新授权后待确认，详情共 3 次，已完成两项各 1 次，恢复时模型 0 次、日程写入 0 条。
- M52 通知替身入口进程退出 47，跨冷却期重启不重发。采用最多一次通知，极端中断可能漏通知，建议仍留在列表。确认与重放后按对应周核对报告 0 → 1。
- M62 临时数据、暂停调度的原生 WebView2，920×660 窗口，缩放 100% 和 150%，长标题、Tab/Enter、取消与确认、滚动命中、离页关闭共享、本机不可用模型端口的错误提示、关闭隐藏、托盘菜单回调恢复与正常退出通过。打包程序 --self-test 返回 0 和 OK v2.5。
- 验收使用隔离夹具，不代表已测试真实邮件写回、实际服务模型、Windows 通知送达、物理点击托盘图标或所有系统 DPI。未做公网发布。升级保留完整旧版与同一时点数据，切勿用旧版打开新库。

## 历史记录


## 交接基线 v1.9

[原交接](../HANDOFF.md)记录的邮件多选与跨页已读、预览确认及本机或原箱范围已在源码核对。独立 AI 简报、聊天提案确认、日程事务、桌面与源码数据分离均为已有行为。基线复测 49 项通过。未重新发布。

## 阶段 0 · 新增文档，未变更版本

现场无同名文件。新增[项目约定](../AGENTS.md)、[助手架构](AGENT_ARCHITECTURE.md)、[开发路线](DEVELOPMENT_ROADMAP.md)、[数据库设计](DATABASE_DESIGN.md)、[工具规范](TOOL_SPECIFICATION.md)、[验收矩阵](TEST_PLAN.md)、[进度交接](DEVELOPMENT_PROGRESS.md)及本记录。标出旧接口直写风险、权限边界、合成测试与回退方案。未改变业务、依赖、测试、用户数据、README、HANDOFF、EXE 或 ZIP。

## v2.0 阶段 1 候选

增加有来源限制的多步工具执行、本地组合、任务控制、作业消歧、旧确认事务内的提案校验和中断标记。保留 v1.9 的服务集成与独立简报。无依赖变动。详见 [进度](DEVELOPMENT_PROGRESS.md)。

## 后续计划

v2.1 验证纠错 → v2.2 长期记忆 → v2.3 RAG → v2.4 主动服务 → v2.5 集成发布。无发布日期，实际交付后另记。


## v2.1 阶段 2 候选（优先于历史记录）

新增 backend/agent/feedback.py、tests/test_feedback.py、eval_agent.py。更新 database、agent 下 runner/policy/store/study/library、routers 下 tasks/chat/materials、frontend 下 index.html/chat.js/chat.css 及交接和设计文档。提供执行校验、只读退避、参数修正、冲突换案、回执、任务历史及手动恢复。无新依赖，无长期记忆、索引或主动服务。


## v2.2 阶段 3 候选

新增 backend/agent/memory.py、retrieval.py、backend/routers/memories.py、frontend/memory.js、tests/test_memory.py。修改 backend/app.py、database.py、agent 下 runner/store/feedback、routers 下 chat/tasks、frontend 下 chat.js、chat.css 与 index.html，main.py 自检增加组件检查。更新 README、HANDOFF、AGENTS 脚本顺序与设计文档。无新依赖。

## v2.3 阶段 4 · 个人知识库

新增 backend/agent/indexing.py、backend/routers/indexes.py、frontend/knowledge.js 和 tests/test_retrieval.py。扩展 app、database、materials、main 自检和前端导航、样式、聊天入口及脚本顺序。支持合成回归验证的本地词法和可选回环向量、显式更新与版本引用。未替换已安装程序。

## v2.4 阶段 5 · 主动建议

新增 backend/agent/active.py、frontend/active.js、tests/test_active.py。修改 backend 下 app、database、scheduler、agent/study、fetchers/mail、fetchers/canvas，main.py、frontend 下 index.html、app.js、style.css 以及相关文档。新增本地规则、差异建议、静默合并、周报、工时与勾选重排。旧首页、简报与提醒逻辑保留。无新增依赖。


## v2.5 集成审查

新增 tests/test_integration.py、docs/FINAL_ACCEPTANCE.md 和 docs/UPGRADE.md。修正 Host、旧查询误写、日志全文、迁移半完成和脚本顺序记录。加强自检。无依赖变化。 详见[验收报告](FINAL_ACCEPTANCE.md)。
