# 单机助手架构

## 2026-12-26 · T04 离线演示与首页

`demo.py` 独立启动 FastAPI，绑定随机端口的 127.0.0.1。生命周期内创建临时目录，按请求用 ContextVar 指定配置、SQLite 和日记状态的根目录，退出请求时恢复。普通工作台继续使用原 DATA。重置与请求处理共用一把异步锁，先完成新库初始化再切换并清理原演示目录。普通路由没有切换目录的入口。演示不启动桌面主程序、同步线程和提醒。

示例按北京时间选最近的周三，周三 17 点起改用下一周。合成的课程变更通过原有事件逻辑生成，两段学习块各 45 分钟，分别与组会重叠、晚于新截止时间。课件预置页码与词项，运行时沿用知识库检索和引用定位。工作台只读预览复用主动重排计算并跳过课件引用查询。进入主动建议后生成带引用的正式草案，显式勾选确认时再校验快照并在事务内写入。离页清除未确认的选择和摘录。

## 2026-12-26 · T02 排程与确认

聊天和主动建议共用 `study.draft`，传入的日程和作业快照保持只读。先计算按截止时间排序的基线，再用相同的空档、每日额度和作业需求试排。每次只调整作业处理顺序，按确定的次数限制搜索，保证相同快照和时钟下 `feedback.verify` 与主动确认能复算相同方案。详见[工具契约](TOOL_SPECIFICATION.md)。

主动重排仅把过晚或冲突、未完成且尚未开始的独立学习块作为移动候选。试排保留原时段占用，仅在安排对应替代段时返还原块的每日额度。确认时按勾选项复查旧时段、当前时间、完成和周重复状态，事务内暂时腾出要移动的时段，再与新增项一起复核每日上限、间隔和截止。选择子集后若额度不足，整批回滚。普通聊天和任务确认均复查当日额度，原有凭证、回执和冲突后重选规则保持不变。

## v1.9 现场调用图

```mermaid
flowchart TD
 M[main.py run 单实例] --> V[PyWebView 与托盘]
 M --> U[Uvicorn 子线程 127.0.0.1 动态端口]
 V --> J[index.html / app.js api]
 J --> U --> A[backend/app.py local_only / create]
 A --> C[routers/chat.py send → route]
 C --> L[agent/library.py 与 study.py / routers/mail.py]
 C --> H[complete 与 synthesis]
 A --> D[routers/agent.py → assistant.call]
 A --> B[routers/briefing.py deliver → generate]
 B --> H
 M --> S[scheduler.start]
 S --> F[fetchers 与提醒]
 F --> Q[SQLite WAL 与本地文件]
 L --> Q
 L --> R[materials → Canvas]
```

以下路径省略 backend/。app.create 调 database.init。local_only 校验 Host（127.0.0.1、localhost、testserver）及 /api 的 X-Workspace，/ui 提供静态文件。config_manager.BASE 按 frozen 选择 EXE 同级或项目根，互斥锁按 DATA 区分。邮箱 credential 用 Windows DPAPI，模型与 Canvas 密钥仍在本地明文配置，数据库也不能当作加密存储。

- frontend/chat.js 按会话暂存 sharing，onDeactivated 清空，发送时取快照，轮询 progress。chat.send 用 guard/active 拒绝同会话并发发送和忙时删除，finally 清理。读取最近 8 轮，history 从新到旧取约 12000 字符再按时间还原。关闭 share 时跳过简报、本地回答占位、非 auto 问句泛化。auto 用户文字、普通回复和输出偏好仍可能发送，已有计划或作业的存在也可提示模型。离页不能追回在途请求。
- route 将固定日报短语转本地。其余 auto 需配置模型，可直接回答或选一个工具，多调用 422。手动模式直接执行。获准且有引用等条件满足时 synthesis 可再调一次模型，失败保留本地结果。没有连续工具循环。结果写 turns，字段见[工具规范](TOOL_SPECIFICATION.md)。
- planner.js 调 agent.extract → assistant.call(body,day)，显式整理发送本篇日记全文，最多 30 条候选。勾选后 import_tasks 按标题和开始秒去重。另有旧 POST /api/agent → ask → call(text) 的 create_event 可直接 add，隔离此入口，禁作新编排的执行或降级路径。
- chat.js confirmPlan → chat.confirm 用 BEGIN IMMEDIATE 读取原 turn，去重并校验 indexes，拒绝已 confirmed，study.insert_checked 复核开始时间、冲突、来源、待交状态和截止，写 schedule、必要的 study_blocks 与 confirmed 同事务，任一失败全部回滚。部分勾选也消费整份建议。删除对话保留已加入日程。schedule.update/delete 保留周重复单次与后续范围。
- mail.preview_read / confirm_read 冻结账号、筛选和 UID，空选择不扩大，令牌单次、5 分钟、重启失效。仅未搜索收件箱的全量原箱操作补查未缓存未读。fetchers/mail.seen_batches 核 UIDVALIDITY，每批至多 200，仅改 Seen，逐批回读，只更新核实项。读信用 BODY.PEEK，未读按 coalesce(local_unread,unread)。Canvas 本地完成和平台提交分离，结果未知先查回执。
- MorningBrief 打开或恢复触发，北京时间 08:00 起按 briefings.day 去重，重看复用，更新覆盖首轮，旧记录可一次补总结。compose/enrich 受独立 ai_briefing 控制。T03 源码默认关闭，保留以往保存的布尔值。先生成本地分组，授权且模型已配置时组装有限载荷，在调用前重读设置，撤权或模型、Canvas 连接配置发生变化则保留本地结果。详见[简报契约](TOOL_SPECIFICATION.md)。scheduler.start 每 60 秒检查同步、20 秒提醒、600 秒邮件同步，reminders 用 notices 去重。关窗隐藏，托盘退出才结束，现有 jobs.shutdown(wait=False)、worker.join(4) 不保障任务恢复。

## 目标图与最小切口（均为提案）

```mermaid
flowchart LR
 UI[chat.js] --> API[chat 路由 / tasks 路由]
 API --> O[runner 有界循环]
 O --> P[policy 用途及来源校验]
 P --> T[tools 白名单适配]
 P --> G[受限模型网关]
 T --> L[原有 search / read / report / draft]
 T --> K[retrieval 统一接口]
 K --> N[记忆库]
 K --> I[文档索引]
 O --> DB[store 步骤与检查点]
 UI --> C[原确认路由]
 C --> W[insert_checked 与审批事务]
 S[scheduler] --> E[规则事件与通知]
 E --> P
```

仅抽取 route 中的工具分派，保留旧 send、history 与卡片。模型只建议单步名称、参数或总结。runner 按用户实际范围限制来源、工具和预算，policy 每次读、外发、展示、提交前复核。算法负责日期、排序、冲突、证据定位与写前重验。模型、偏好、历史、附件、工具返回均为不可信数据，不可改变权限、生成确认或触发任意 URL。规则只可用独立授权的只读子集。简报保持原路径，三者互不继承授权。

### 合成时序（目标）

```mermaid
sequenceDiagram
 actor U as 用户
 participant C as chat.js
 participant R as runner 与 policy
 participant T as 只读工具
 participant D as SQLite
 U->>C: 查实验通知和待交作业并安排学习，关闭共享
 C->>R: 本地模板，关键词实验，限定邮件和 DDL、日程
 R->>T: mail_search
 T-->>R: 本机邮件引用
 R->>T: search 限定 ddl pending
 T-->>R: 候选与截止
 alt 多义或邮件日期冲突
 R-->>C: needs_input，展示来源请用户选择
 C->>R: 用户选定范围后重新核对
 end
 R->>T: study，按核准关键词规划
 T-->>R: draft 的 plan 与 settings
 R->>D: 保存 turn 与待确认记录
 R-->>C: awaiting_confirmation 与引用
 U->>C: 勾选并确认
 C->>D: 经 chat.confirm 同事务复核写入
 D-->>C: 已确认索引或 409 全部回滚
```

关闭 share 的跨源任务走显式本地模板和结构化参数，零模型请求，不把上一工具的输出带去问下一步。仅在本机按用户关键词和作业 ID 关联，邮件不能改 DDL。现有 Study 仅关键词筛选，若实际匹配超出选定 ID，停止并澄清，待增加内部 ID 过滤后才缩小执行。无模型也可用模板，无法解析时展示选择器。read 仍可能请求 Canvas，须明确选择该来源，离线跳过并标不完整。普通 auto 沿用上述文字发送边界。

### 生命周期与资源（建议默认值）

queued → running → succeeded / needs_input / awaiting_confirmation / failed / cancelled。needs_input 经用户补参回 queued，awaiting_confirmation 只经确认事务到 succeeded，冲突转 needs_input 并废弃旧提案。等待态可取消或过期（24 小时转 cancelled）。运行中取消设标志，下一步前、返回后和提交前检查，丢弃迟到结果。确认与取消同库串行，已提交只报告事实。旧确认路由也必须识别任务关联，避免绕过。

每会话最多一活跃任务，与 send 共用互斥，跨会话最多两个工作线程，队列上限 16，满返回 429。短事务抢占 revision，网络期间不持锁。单任务最多 6 次工具尝试、3 次模型请求、累计运行 90 秒、模型输入合计 24000 字符、输出合计 4000 token，等待用户不计运行时，恢复不重置预算。供应商无可靠限额时禁用该任务的模型分支。相同规范参数与来源版本无进展重复即停，预算耗尽 failed，保留可验证部分。错误见[工具规范](TOOL_SPECIFICATION.md)。

隐藏窗口不等于退出。退出停止接单，发取消信号，限定 4 秒收尾，不依赖强杀线程，阻塞 I/O 配截止时间。崩溃遗留 running 启动转 interrupted。阶段 1 仅展示中断和手动新建，阶段 2 起按[检查点](DATABASE_DESIGN.md)复核版本、授权和回执，用户续跑后仅重放安全读，写入未知先查账，禁止自动补写。

### 数据流与撤销（新增能力默认关）

|数据|本机保存|外发与删除|
|---|---|---|
|来源与摘要|原库或日记文件为权威，展示卡和摘要随 turns，步骤只存定位与版本|普通聊天资料须当次 share，简报仅按原独立范围。删来源使新派生物失效并清除，历史副本见数据库方案|
|长期记忆|逐条预览同意后保存最小事实、出处与期限，读写分权|模型使用须另开记忆外发且 share 开，撤销即停用，可逐条或全部遗忘|
|文档、分块、向量|逐来源同意索引，本地优先词法，可选本地向量，检索另授权|禁止远程嵌入。片段外发须 RAG 外发与 share 同开，撤索引清块、向量和缓存|
|事件与日志|规则单独选择来源，通知默认仅类型与数量。日志只存随机任务号、状态码、计数、耗时，建议 7 天轮换|不外发，不存正文、密钥、提示、原始请求或思维链。删除任务清关联诊断，已发外部内容不可承诺撤回|

授权按会话、用途、来源、有效期取交集，派生结果继承全部限制。撤销递增授权版本，清内存、停后续发送，旧历史无法识别来源时禁止用于新增用途。跨进程不恢复 share。

## v2.0 候选实际行为（优先于以上提案）

WorkspaceChat 使用 tasks.start，旧 send 和新任务共享 chat.active 互斥与 tools.execute。自动工具默认无来源，用户展开多步任务逐项选择。邮箱授权为全部本地账号，Canvas 在线阅读包含附件，学习计划隐含读当前课程作业和课表。手动模式、模板依据用户点击确定固定范围。分享仅用于当前会话任务的模型观察，独立于简报。系统提示附偏好，历史仅取普通非资料对话最后三轮。非共享模式不回传观察，只执行首轮动作列表。共享时按 tool_call_id 追加受限 tool 消息，模型可根据实际命中继续选参。每批按顺序依赖前一步，不并行读取。

queued → running ↔ paused，running → needs_input → running。结束为 succeeded、partial、failed、cancelled 或 awaiting_confirmation。后者可撤销或通过原确认事务到 succeeded / partial，冲突回滚并允许重新勾选。退出调用 shutdown 停止接单并取消活动项。非正常启动中断态为 interrupted，不能续跑。默认 16 个活动名额、同时最多两个调用，调度线程与调用线程分离。暂停在调用边界生效，已经开始的 I/O 可能继续，结果须过取消和截止检查。共享时状态轮询续租 15 秒，切页或撤共享主动取消，非共享暂停或选作业最多等待一天。已发送内容无法撤回。

下一阶段从 runner.Job.run / finish、policy.Stop、store.approve 接入验证与纠错。当前不自动重试、不恢复内存游标，不做长期记忆、索引或规则。


## v2.1 阶段 2 候选（优先于历史记录）

沿用 tasks.start → runner.Job.run → action → feedback.verify → observe → store.save → chat.confirm。模型只提供规划或回复，模型回复不证明写入。调用前扣预算，步骤结束将公开进度与加密恢复点同事务保存。错误参数只允许一次模型格式修正，未知工具和拒权直接停止。临时只读错误至少等待 0.5 秒，尊重 Retry-After，最多再调用一次，暂停、取消、截止和总次数仍生效。共享失效不再进入模型。正常关闭与异常重启均不主动续跑。恢复重新要求相同 scope，不恢复 share 或模型上下文，只接续剩余的已验证工具参数。来源指纹变更需新建，未完成网络读可能重新请求。停止重复调用仍依靠参数去重和累计预算。
 
任务确认使用 BEGIN IMMEDIATE 和保存点。检查有效期、会话、任务、唯一 turn、摘要、索引、当前时间、作业状态、截止、每日上限及忙碌间隔，回读新增日程和学习关联后同事务保存回执。取消与确认按 SQLite 写锁先后生效。任务冲突回滚选择范围、废止旧 turn，同事务至多生成一份限定原作业的新案。无时段或再次冲突停止。旧无任务的 send 保留冲突后改选语义。原邮箱和平台写入不接入循环，结果不明只核对原平台。


## v2.2 阶段 3 候选

短期上下文来自 Job 的范围、步骤、选中项、预算与已有任务记录。最近 8 轮用于本地追问，任务模型最多取 history 过滤后 6 条消息。private_turn 排除在模型历史、材料解读和检查点之外。调整表单以 edit_base 中用户提供的原始字段为起点，重新查有效偏好。assistant_preferences.json 只管表达。

长期层使用规范化学习键、用户勾选完成的学习日程及成功任务步骤签名。只有用户的当前输入经有限规则解析，模型、附件、工具及历史不参与提取。显式表单优先，模型填值通过当轮文字线索区分，存在歧义时用表单。晚间与最早时间取较晚者，冲突要求取舍。多课程混排只用通用值。每项时长映射 minutes 和有限标题 workload。仍走 Study、draft、feedback.verify 和确认事务。

## v2.3 阶段 4 · 个人知识库

Knowledge 与聊天弹窗共用 api 和原文卡片。手动 LOCAL_TOOLS 注册只读 knowledge，使用 Spec 与 retrieval.Hit。与自动任务、模型 schemas、explain、turns、记忆和简报隔离。只有专用接口接受向量许可，资料一律按纯文本显示，模型无工具调用或编造引用机会。关闭弹窗或离页释放结果。当前不支持任何对话模型外发。
    
用户上传或通过 materials 短期凭据下载，原件只进 SQLite。后台一个 daemon 消费至多八个在途来源，逐份启动可终止的解析子进程（25 秒，Office 解压上限 40 MiB、2000 条），不用 Office、宏、文内链接。Canvas 下载在请求线程内。按批最多 16 块请求向量，超时 3 秒，批间总预算 90 秒。取消或撤权使版本作废，解析轮询与批间检查停工，已发请求不能撤回。冻结程序沿用 freeze_support。

## v2.4 主动服务

agent/active.py 在已有 APScheduler 中每分钟合并执行一次，单实例、进程锁和 SQLite 写事务串行化。退出先停止接收，等待检查边界。Canvas 和邮件成功写缓存后提交差异，首次各自建基线，手动旧页不推进水位。UIDVALIDITY 切换重新建基线。只在完整 Canvas 同步替换快照。日程扫描过去 7 天至未来 14 天，任务取最近 100 条。周规则休眠后补最近一次，同类建议分组。每次每邮箱检查至多 50 个新 UID，积压保留 60 项，7 天失效。通知合并、按北京日限额、间隔一小时，先记发送再提示，失败入历史，未知不重试。

周触发和作业变化本地计算，持久化摘要，查看和确认重新计算。读取 retrieval 的 active 学习偏好，同课已授权就绪资料前 100 块按标题词匹配一条定位，点开沿用 indexes 复查。无模型、无自动写业务、无推测偏好入库。按单项估计、授权用时、同课至少三条已完成自报投入中位数、默认 120 分钟依次取值。已完成段不等于实际分钟。复用 study.draft 共用空档、日上限、十分钟间隔和三十分钟缓冲。优先移动过晚或冲突的未来独立学习段，保守保留原占用，可能低估空档。调用 check_limits、insert_checked 同事务核实，回写仅记普通日程变动，不会递归批准。


## v2.5 集成审查

旧 ask 仅对明确新增前缀提供创建工具，禁止编排器调用。主进程文件日志只记录状态元数据。 详见[验收报告](FINAL_ACCEPTANCE.md)。
