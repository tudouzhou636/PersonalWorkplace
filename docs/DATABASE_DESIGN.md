# SQLite 现状与增量设计

## v1.9 静态核对

仅据 backend/database.py 的 db、init，未打开用户库。workspace.db 启用 WAL，连接 timeout=12，当前未显式启用外键。下列为表与关键列，I 为 INTEGER，T 为 TEXT，B 为 BLOB，PK 主键，U 唯一。时间戳为秒，day 为北京时间日期。

|现表|关键结构及约束|
|---|---|
|ddl / schedule|ddl.id T PK，course/title/url/local/source T，due/submitted I。schedule.id I PK 自增，title/category/location T，start/end/reminder/done I|
|weekly_events / study_blocks|各 event_id I PK，前者 series/slot/weekly_until T，U(series,slot)，后者 assignment T。逻辑关联 schedule，无声明外键|
|notes / f1 / tennis_matches|notes.day T PK、body T。f1.id T PK、start I。tennis_matches.match_id T PK，tennis_start 索引 start_timestamp I。日记正本另存 diary/YYYY-MM-DD.md|
|chats / turns / briefings|chats.id T PK、title T、updated I。turns.id I PK 自增、chat/question/answer/payload T、created I，turns_chat(chat,id)。briefings.day T PK、chat T U，删聊天后保留按日去重语义|
|mail_accounts / mail_messages|均 id I PK 自增。address T NOCASE U、credential B。消息 U(account,validity,uid) 三列 I，received I 降序索引 mail_received，body/snippet T，unread/local_unread/important/todo/done I，local_unread 可空|
|notices / sync|notices.id T PK、sent I。sync.source T PK、at/ok I、info T|

init 用 table_info 兼容补 schedule.location 与 mail_messages.local_unread。计划和 confirmed 在 turns.payload JSON，批量邮件令牌为进程内状态。没有下列任务、记忆或检索表。

## 分期提案，非已执行 SQL

统一约定：除显式复合 PK 外每表 id T PK NOT NULL（随机 ID）。→ 为外键，默认 ON DELETE CASCADE，目标省略列即 id。? 可空，其余 NOT NULL。J 为校验过的 JSON TEXT，X 为普通查询索引。枚举用 CHECK，版本和计数非负。每期仅创建所需表和索引。

|期 / 表|列|唯一性及查询|
|---|---|---|
|1 tasks|chat T→chats，request_id T，state T，revision I，scope J，used J，cancel I，created/updated/expires I，turn I?→turns|U(chat,request_id)，U(turn)，X(state,updated)，按 chat 对 queued/running/needs_input/awaiting_confirmation/interrupted 建部分唯一索引|
|1 steps|task T→tasks，seq/attempt I，tool/state T，args_tag T，refs J，code T?，elapsed_ms I|U(task,seq,attempt)，X(task,state)。只留随机引用、版本和去重标签|
|1 approvals|task T→tasks，turn I→turns，proposal_rev I，digest T，state T，expires I，indexes J?，receipt J?|U(turn)，U(task,proposal_rev)，X(state,expires)。同一任务改案用新 turn，旧审批保留失效标记|
|2 checkpoints|task T→tasks，seq I，schema_ver I，cursor J，source_revs J，policy_rev I，created I|U(task,seq)，按 seq 倒序取最新完整点|
|3 grants|purpose/source_key T，enabled/revision I，expires I?|U(purpose,source_key)，X(enabled,expires)。只存长期本机选择，不持久化聊天 share|
|3 sources|kind/namespace/object_key/rev T，checked I|U(kind,namespace,object_key)，X(namespace,rev)。namespace 区分账号、Canvas 站点或本机，邮件含 validity 和 uid|
|3 memories|fact T，created/expires I，rev I|X(expires)，用户直接输入也建手工来源|
|3 memory_sources|memory T→memories，source T→sources，rev T|PK(memory,source)，X(source,memory)，支持多来源|
|3 turn_sources|turn I→turns，source T→sources，rev/purpose T|PK(turn,source,purpose)，X(source,turn)，供派生历史清理|
|4 documents|source T→sources，source_rev/parser T，state T，updated I|U(source,source_rev,parser)，X(state,updated)|
|4 chunks|doc T→documents，ordinal I，locator/text T|U(doc,ordinal)，locator 为页或字符区间|
|4 index_entries|chunk T→chunks，engine/version T，terms T，vector B?|U(chunk,engine,version)，X(engine,version)。初版按授权文档缩小范围后本地词法评分，向量可省|
|5 events|source T→sources，kind/rev T，occurred I|U(source,kind,rev)，X(occurred)，时间触发使用独立时间来源和窗口版本|
|5 rules|name T，enabled I，predicate/scope J，revision/next_at/cooldown I|X(enabled,next_at)，仅白名单条件|
|5 notifications|rule T→rules，event T→events，window T，state T，due I，sent I?|U(rule,event,window)，X(state,due)。系统通知只展示通用提示|

### 一致性与清除

- request_id 由客户端一次操作生成，重发返回原任务，范围不同拒绝。scope 仅枚举与必要标识，used 记累计预算。参数标签使用进程内随机密钥计算，重启后不能据此恢复参数。检查点仅存已完成序号、模板、结构化安全参数和版本，不足时请用户重新输入。每步结束同事务写 steps、预算与检查点，按 revision 条件更新，抢占失败不执行。外部调用前预扣预算，崩溃不返还。
- 生成提案同事务写 turn、关联任务与 approval。digest 绑定 chat、turn、提案版本和规范计划。旧入口同样核验任务标识，关联丢失即拒绝。确认事务先校验未过期、状态、归属、摘要、授权与选择，再复用 insert_checked，写 confirmed、审批索引、回执和任务终态。响应丢失查原 turn，重复仍 409。撤案保留拒绝标记至 turn 删除。旧客户端降级前须屏蔽未决新提案。
- 每次取用先查授权和源版本。撤权先禁用并增 revision，取消相关任务、清内存和待发通知。删除或变更源先沿反向索引找出受影响记忆、历史与任务，再删除整条相关记忆、清除派生回答和 payload 中片段并作废未决计划，最后删来源，级联清文档、块、向量和事件。已确认日程独立保留。遗忘单条记忆以记忆本身建立派生来源并同样清除。旧轮次无法可靠追溯，保留原聊天删除入口，不自动纳入新用途。文件变化在读取和启动时核对，失配先拒用再重建。索引新版本完成才切换，旧版立即不可查。
- 建议等待 24 小时失效，终态步骤与检查点 7 天清，任务最小回执和审批随 turn，无 turn 终态任务保留 7 天。记忆默认 30 天可提前忘记，文档随来源或撤索引删除，事件与通知保留 30 天，规则停用取消待发。清理后不承诺 WAL、旧快照或已外发副本物理擦除。通知先占唯一记录再发送，发送状态不明不自动重发。

### 迁移和回退演练

仅用临时合成空库、缺列老库和 v1.9 含未检查点 WAL 的库。暂停测试写者，sqlite3.Connection.backup 到独立临时库，核 integrity_check、行数与关键唯一键，禁止单拷活跃主文件。文件型夹具另存同一静止时点。db 每连接事务前 PRAGMA foreign_keys=ON 并验证。先识别旧表和 user_version（未设通常为 0），未知高版本停止写入。

在 init 保留旧补列逻辑，WAL 设置在事务外。新增迁移逐版 BEGIN IMMEDIATE，逐条 execute 建表、索引和必要回填，检查 foreign_key_check、行数、唯一键后同事务更新 user_version，再提交。避免 executescript 隐式提交打断迁移。重复运行无变化，中途故障回滚。优先关新入口保留兼容库。若需旧程序，先停测试进程、清退连接，隔离整套新库及 WAL/SHM，向干净目录恢复升级前一致快照，以旧代码复查读写、确认去重和日程。升级后新增记录需先核对差异，不能静默丢弃。见[验收矩阵](TEST_PLAN.md)。

## v2.0 实际迁移

init 在旧补列后调用 migrate_tasks，BEGIN IMMEDIATE 中 CREATE IF NOT EXISTS、索引、外键检查与 user_version=1。现有表保留。tasks 合并任务、公开步骤 JSON 和审批状态。主键 id，唯一 (chat,request) 与 turn，另存 fingerprint、state、revision、error、updated（秒）、digest。启动把 queued/running/paused/needs_input 改为 interrupted。聊天删除同步删除任务。诊断暂随聊天保留，没有七天定时清理。参数、授权、预算、tool 消息和澄清候选只在执行内存；问题、结果、引用和草案在原 turns。

store.save 同事务绑定提案及 turn。store.approve 在原确认事务检查归属、状态、一天有效期和摘要，insert_checked 与 confirmed 同成败，confirmed 即索引回执。过期在读取与确认时拒绝。无独立审批或检查点表。降级须先处理未决提案，优先保留新版库停用自动工具。使用旧程序须隔离新库，恢复升级前一致快照并核对新增记录，不能直接把旧版指向带撤案记录的新库。


## v2.1 阶段 2 候选（优先于历史记录）

init → migrate_tasks 在既有事务内兼容 user_version 0/1 → 2，tasks 增加 checkpoint BLOB，可空。DPAPI 当前用户保护版本、归属、模式、待执行参数、剩余预算、来源版本和作业引用，原 request 是幂等键。公开步骤 JSON 保留依赖、尝试数与核验摘要。无原始模型报文、授权令牌或正文副本。聊天问题、结果和草案仍在 turns，confirmed 与 receipt 保存索引、时间、分钟和事件 ID。旧 v2.0 摘要兼容，新增摘要覆盖 settings。启动清理七天前终态及中断记录的步骤和恢复点，手动清理按会话，不清理幂等行和待确认项。删除会话删除任务及轮次。日记指纹用路径名、大小与纳秒修改时间，同尺寸且保留时间的外部替换可能漏检。旧程序拒绝 user_version 2，按前述一致快照回退，禁止直接降低版本号。


## v2.2 阶段 3 候选

init 在原 BEGIN IMMEDIATE 中增设 memory_policy 单行和 memories，按 source、rev 建索引。无破坏性升级，任务 user_version 仍为 2。默认三个开关全关。UUID、kind、scope、key、JSON value、source、explicit、state、basis、priority、created/updated/expires/used（秒）、rev。按种类、课程、键、状态唯一。重复续期，值或来源变更递增版本并撤案。候选与已确认可共存，确认替换同项。过期读取时过滤，管理或打开对话时标记。勾选完成仅作自报，actual_minutes 为 null。

无独立缓存、向量或历史重建。删除同项含候选，按轮次 memory 引用清派生回答和参数、撤销待确认任务并禁用恢复。已确认日程、原问题和回执独立保留。管理命令以通用标题入聊天。删聊天按来源删偏好与流程，取消完成后证据失效。无物理擦除保证。回滚用升级前 SQLite backup 一致副本，隔离新库及 WAL/SHM，勿原地降低版本。

## v2.3 阶段 4 · 个人知识库

init 在 migrate_tasks 的 BEGIN IMMEDIATE 内幂等增加 kb_sources 和 kb_chunks 及 kb_scope，沿用任务 user_version 2。来源 UUID 含名称、课程、学期、Canvas 归属摘要及作业标识、导入秒、SHA-256、rev、解析版本、授权、状态、提示、原件、块长与重叠、模型 ID/版本/维度。块主键 (source,seq)，含定位、原文、词项和归一化 float32 BLOB。只读当前授权、解析版本和就绪来源。启动把队列、解析、向量化中的项置中断，须手动重试。换件、重建、取消和停用同步删块递增版本，写回须版本相符且事务整体提交。重复替换同一就绪快照与配置不重算。停用留原件，删除整个来源时同时清块，无独立持久回答缓存或物理擦除保证。Canvas 账号摘要变化或本地作业消失在列表和使用时清除，不在线探测远端撤权。降级隔离新库及 WAL/SHM，恢复升级前一致备份。

## v2.4 主动模块

沿用 WAL、user_version 2 和 migrate_tasks 的 BEGIN IMMEDIATE，幂等创建 active_rule（单行 JSON，预览、开关、身份摘要、基线、通知和周期水位）、active_events（幂等键、来源、账号、稳定对象、类别、前后版本、秒、状态、唤醒及发送标记，按对象和队列建索引）、active_hours（身份与作业联合主键，估计和累计实际分钟）、active_plan（单次令牌、时间、摘要、周筛选）。事件不存邮件正文、主题或知识库摘录。运行检查保留至多 35 天历史，清理已处理记录至 1000 条。计划审批重新读取权限、DDL、日程、估计和证据并比对摘要，失败整体回滚。撤回版本先隔离新库及 WAL/SHM，使用升级前一致快照。


## v2.5 集成审查

BEGIN IMMEDIATE 移至 init 中 WAL 设置之后，旧表、增列、任务迁移和后续模块同事务提交。user_version 仍为 2，勿单调 migrate_tasks。 详见[验收报告](FINAL_ACCEPTANCE.md)。
