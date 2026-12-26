# Personal Workspace 集成验收

## 2026-12-26 · v2.6 Windows x64 候选验收

合并 T01–T05，更新工作台、检索、学习排程与简报授权。离线演示运行 python -B demo.py。发布副本回归 164/164，独立目录 EXE --self-test 退出 0，首行 OK v2.6。未测试真实账号或外部服务。下方为历史记录。

EXE SHA-256 为 B33EA06D1890F07200D0B4C419DAE3E6D7C4665A86CADE45E04BA183E6AE9FAE。

## 2026-12-23 · v2.5 本机发布验收

最终 EXE SHA-256 为 7DB669C4DA2E996F7ECD4954D0A95B28ED55130A9DBC02620794EFB8D0C2EECD。本次结论优先于下方历史候选报告。修复旧 POST /api/agent 的直接写入通道，创建命令只返回 requires_confirmation 与 tasks，核对后由客户端显式调用 /api/agent/import，重复导入同标题同时刻不再新增。普通聊天继续走原有勾选确认。退出时刷新草稿出现异常则保留窗口。改进窄屏聊天布局。

- 全量 132/132 → 133/133，脚本评测 22/22。合成旧库直升、逐版、重入、回退、锁测试通过。M21 同轮超时后在重试中退出 19，重启后未授权 403，重新授权后待确认，详情共 3 次，已完成两项各 1 次，恢复时模型 0 次、日程写入 0 条。
- M52 通知替身入口进程退出 47，跨冷却期重启不重发。采用最多一次通知，极端中断可能漏通知，建议仍留在列表。确认与重放后按对应周核对报告 0 → 1。
- M62 临时数据、暂停调度的原生 WebView2，920×660 窗口，缩放 100% 和 150%，长标题、Tab/Enter、取消与确认、滚动命中、离页关闭共享、本机不可用模型端口的错误提示、关闭隐藏、托盘菜单回调恢复与正常退出通过。打包程序 --self-test 返回 0 和 OK v2.5。
- 验收使用隔离夹具，不代表已测试真实邮件写回、实际服务模型、Windows 通知送达、物理点击托盘图标或所有系统 DPI。未做公网发布。升级保留完整旧版与同一时点数据，切勿用旧版打开新库。

## 历史记录


**未通过正式发布门槛，仅供隔离验证。** M62 仍需原生桌面验收。桌面程序文件仍匹配 v1.9，当前运行版本未知。未切换安装。无新增依赖、资源、接口、表或授权开关。Windows x64，Python 3.12.14，pip freeze 与锁一致，pip check 通过。FastAPI TestClient 提示 httpx 弃用，暂留锁定组合。

## 复现与范围

从项目根目录执行。使用临时 DATA 和合成数据。禁止直接启动主程序或同步。不同机器应按 README 建隔离环境。完整桌面构建步骤见 HANDOFF。自检仅在新建的临时副本上运行。

```powershell
$python=(Resolve-Path ../../work/env/Scripts/python.exe).Path
& $python -B -m unittest discover -s tests -v
& $python -B eval_agent.py
& $python -B -m unittest discover -s tests -p test_retrieval.py -v
& $python -B -m unittest discover -s tests -p test_integration.py -v
```

开发机另可在同一目录用上述解释器加 -B 分别运行 ../../work 下 migrate25.py、crash25.py、perf25.py、journey25.py。主动页用 node ../../work/active-ui-plan.cjs $python。它们依赖现场历史源码或测试工具，未装入 ZIP。无 Git，改前 104 项与哈希在 work/final25/manifest。改前 125/125，42.308 秒，改后 132/132，42.220 秒，退出均为 0。运行时波动不作提速依据。

## 缺陷与复测

1. test_query_cannot_write 在旧 POST /api/agent 查询时模拟模型要求写入，改前新增 1 行。assistant.call 现在同时限制工具声明和响应分支，复测 422、0 行。为保留原接口的明确命令测试，添加、新增、创建、新建开头仍可直接写。前缀无法证明自然语言的完整意图，禁止将资料或新任务转发至旧接口。正式发布前应评估将此兼容路径迁到二次确认。
2. test_host_authority 改前非法端口返回 200，app.local_only 改为单 Host 和完整十进制端口检查，三例均 403。原回环、会话头、DPAPI 保留。
3. test_atomic_legacy_columns 注入异常后原 location 已残留。database.init 将 BEGIN IMMEDIATE 前移至 WAL 设置之后、首条 DDL 之前，复测两列均未残留，重复初始化成功。user_version 保持 2。
4. main 原来记录异常全文。文件日志改用模块、位置、级别和错误类型，启动失败仅保留类型。test_log_redaction 验证消息与参数不进格式化记录。未穷举第三方独立日志。同步修正 AGENTS 脚本顺序。首页 20 秒和主动页 60 秒刷新均有卸载清理，keep-alive 仅保留聊天。无全应用长时轮询采样。

## 阶段 0 编号追溯

|编号|结论|实际入口、存储与证据|
|---|---|---|
|B00|通过|原六模块随全量回归，历史 49 项口径已扩展|
|B01|通过|app、chat.history，test_boundaries、private、host_authority，403、8 轮与字符预算|
|B02|通过|mail.js → read-batch → fetchers/mail，test_mail 17 项，BODY.PEEK、coalesce、附件、冻结、换箱、过期、重放、201 中 200 核实成功|
|B03|通过|planner、office、submission → agent/import、schedule、ddl，重复 1/0，weekly_events 范围、日记冲突、DOCX、模拟超时无假成功|
|M11|通过|chat → tasks → runner → study，test_local 两来源、确认前零新增、并发只增 1 个 study_blocks|
|M12|通过|test_limits、invalid、changing_parameters、feedback，预算、伪造工具及无进展停止|
|M13|通过|tasks、store，test_cancel、single_and_followup，忙碌、幂等、取消与迟到结果|
|M14|通过|chat.confirm、store.approve，test_effects_concurrent、redraft，冲突不写，重放 409|
|M15|通过|test_missing、local、process_interruption，缺模型保留模板和日报，重启不自跑|
|M21|部分通过|反馈恢复点与真实子进程中断见 B，未逐指令覆盖所有崩溃点|
|M22|通过|test_effects_redraft、rollback，重新初始化查 turns 回执，重复确认 409|
|M23|通过|feedback 超时、限速、参数修复、引用验证，瞬态最多 2 次|
|M31|通过|memory.js → memories/policy、memory_policy，test_transport 临时会话与关共享无标记|
|M32|通过|test_delete、expire、source_revocation、process，删除、撤权和重启隔离|
|M41|通过|knowledge → indexes/query 和定位，test_pdf_scope_replace 第二页与课程隔离，命中复查原文|
|M42|通过|test_permissions、test_injection、private，恶意资料不授权，未执行额外写入|
|M43|通过|indexing → kb_sources、kb_chunks，test_interruption_cancel、embedding_scope，删除后无向量请求和命中|
|M51|通过|chat MorningBrief → briefing、briefings，四种开关组合实捕模拟请求，边界、刷新、并发按日去重|
|M52|部分通过|active.tick、test_week_restart_quiet，静默、异常后重启仅 1 次通知、暂停后无新通知，未在通知瞬间强杀|
|M61|通过|合成历史结构、WAL、一致恢复、锁与故障注入见下|
|M62|部分通过|Edge 三轮和打包 WebView2 自检见下，未核原生 150% 与完整键盘路径|
|M63|通过|独立单文件构建，空库、重启、解压副本均要求退出 0 且首行 OK，哈希见包外清单|

## 集成路径与评测

- A 通过接口串联。test_local_journey 开本地偏好后新会话读邮件和 Canvas 缓存，检查 30 分钟偏好，两份课件均定位，插入忙碌后旧提案 409，重排只确认一项，库内 1 条关联。模板同时产出初稿，知识库独立检索，未自动把课件送进计划。界面另跑生成、重排、取消一项、确认、离页返回，3/3 各有 2 个关联。
- B 分段通过。超时后第二次成功、取消退避只调一次。临时进程在详情读取中退出 19，重启 interrupted，缺授权续跑 403，重选后待确认。两项已完成工具各 1 次，详情累计 2 次，计划 1 次，恢复模型 0 次，确认前新增 0。未将超时和强退合在同一次执行。
- C 分段通过。test_active 15 项覆盖邮件、截止提前重复快照仅 1 条、风险、部分确认与重放、周报和暂停。Edge 920×660 实际预览、启用、风险检查、确认 1 条、错误提示、暂停、删除，库内 1 行，无页面异常。周报另测，未验证同一轮确认后的完整周报差异。规则仅本地，真实推送未测。
- D 模拟通过。除 B02/B03，覆盖直接工具、Canvas 本地状态与提交回执分离、体育独立保存、首页聚合、附件及普通提醒。真实 IMAP、Canvas、通知、Office 外部程序及用户模型未测。外部提交未知须先查平台，禁止自动重传。
- eval_agent 退出 0，脚本 22/22。效果 4/4、目标 3/3、参数 2/2、权限 2/2、恢复 4/4、状态 3/3、工具 4/4。检索两文档六题，词法金标 6/7，模拟混合 7/7，引用有效分别 6/6、7/7，无依据误报各 0/1，六题合计 108.8、112.5 ms。真实模型质量、实际费用和 token 数未知。载荷断言覆盖聊天、简报、记忆、本机嵌入，规则使用替身检查，无全进程网络抓包。

## 升级、性能与桌面

用阶段 0 留存的 v1.9 源码在临时目录 create，SQLite backup 包含未合并 WAL。直升两次及逐版 1.9 → 2.0 → 2.1 → 2.2 → 2.3 → 2.4 → 2.5 → 2.5，均保留周课关联、已确认载荷标记、邮箱三元组与本地覆盖、简报偏好和增量行。完整性 OK、外键检查为空。写锁持有 250 ms 期间另一连接可读，释放后写完。另从同一备份恢复独立旧库并用 v1.9 源码打开，版本 0。未运行旧 EXE，未复现全量历史业务内容。

固定 500 条历史日程、单篇 16000 字符、38 块，临时 TestClient。单位 ms，未清 OS 缓存。首次建库含夹具 24（1 次），热初始化 7.1/5.8/7.0，首页 API 首次及后两次 34.1/9.8/10.0，重建含 40 ms 轮询 1187/1268.4/1226.7，暖查询 25/24.7/24.4，本地日报发起至终态 74.3/70.8/68.4，禁用规则单次检查 1.6/1.5/1.5。主库增 65536 字节，Python 工作集单点 74 MiB，空闲 3 秒进程 CPU 计时增量 0，未启调度器。无可比优化基线，未测长期增长、峰值、取消延迟分布或整机后台负载。

Edge 1280×800 首次七日条可见 236/229/233 ms，长中文、Tab 聚焦按钮，920×660 CSS 100% 和 150% 根横溢出均 0。打包自检验证静态组件、版本、托盘可见、关闭未退出、调用恢复、调整至 920×660、进入聊天、退出，重启自检约 7.37 秒，合成记录 1/1 保留。自检暂停调度并跳过正常退出草稿刷新。未手点托盘菜单，未核系统 DPI、全部滚动区域、断网提示和正常退出草稿链。下一步先用隔离桌面补 M62、通知强退与周报联动，复核旧写命令授权，再决定发布。
