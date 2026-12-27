# 工具契约与兼容层

## T10 · 全局快捷搜索（源码）

两个接口均要求本机 Host 和 `X-Workspace`，关键词随 POST 正文提交。去除两端空白后 `q` 为 1 至 160 个字符，空串、超长、未知字段或非法来源返回 422。结果为空时返回 `{"refs":[]}`。不创建对话、任务或模型请求。

- `POST /api/search` 接受 `q` 和可选 `source`。默认 `workspace` 用 `library.search` 在 `ddl / schedule / notes / diary / f1 / tennis` 间轮取，也可单选上述任一类。只有显式选择 `mail` 才走 `mail.report` 的本机缓存。最多 24 条，字段为 `kind, key, title, detail`。演示将默认范围缩到 `ddl / schedule`，拒绝其他已知类别并返回 403。
- `POST /api/search/knowledge` 仅接受 `q`，单独调用 `indexes.rank`，固定词法检索。仅返回最多 8 条 `kind, key, rev, seq, name, course, locator`，不返回原文。普通接口不接受 `knowledge`，两个接口都不接受 `embedding` 或 `share`。
- 知识库列表显示前及显示期间重新核对来源状态与版本。打开原文走 `GET /api/indexes/{key}/{rev}/{seq}`，服务端复核来源身份、授权、解析器和版本，失效返回 410。客户端核验失败清除旧结果与原文。演示使用同一授权规则和独立临时库。

## T08 · 任务轨迹与确认查询（源码）

`GET /api/tasks/{tid}?cid=...`、会话最新任务、任务历史和同一请求的幂等返回共用任务视图。新增字段均向后兼容。

- `timeline` 按提交顺序返回最近 64 条 `{state,at}`，时间为 Unix 秒。同一秒可发生多次变化。内部保存不重复记状态。已清理或升级前没有记录时返回空数组。
- `steps[].phases` 按实际发生的阶段累计毫秒。调用为 `invoke_ms`，只读重试退避为 `retry_ms`，本地核验为 `verify_ms`。新步骤 `ms` 累加已计量阶段，模型选择与工具调用分别计步。缺少的阶段未计量，强退前未持久化的耗时不可还原。
- 当前可恢复步骤仍看 `cursor` 和 `required`。通过授权和版本检查后，续跑起点的 `resumes` 加一。跳过原因 `skip_reason` 为已核验工具 `verified`、禁止恢复模型调用 `no_model`、前序失败 `dependency` 或用户取消 `cancelled`。恢复不会确认草案或继承模型共享。
- 成功确认后可查 `receipt`，只返回原会话对应轮次的 `code=confirmed`、`at`、日程编号 `ids` 和合计 `minutes`。任务可因来源不全保持 `partial`。回执只证明当时的提交。清除恢复点保留原会话回执。确认 POST 仍返回勾选索引，重复确认仍为 409。回包未知时客户端只读查询并刷新会话。

## T07 · 本地作业进度与计时

普通应用和临时演示在 `/api/learning` 下共用以下路由。沿用 Host 和 X-Workspace。所有写入及原文定位带作业 ID `obj` 和详情返回的身份绑定值 `scope`。服务端重新检查账号、作业和块归属，不能通过参数选择账号。无自动模型工具入口。

- `GET /api/learning?id=…` 读取本地估计、依据、累计实际、剩余、有效已排、已确认时段之外的缺口 gap、完整建议后的缺口 projected、学习块及已关联引用、当前计时。显式传 `materials=true` 时另查同课已授权页。作业要求与提交继续使用原有 `/api/ddl/details`。本地读取不签发排程确认令牌。
- `POST /page` 的 ref 为 id、rev、seq，返回当前授权版本的名称、页码或段落和原文。来源失效返回 410。`POST /link` 传 event 和至多八个 refs，整批校验后替换关联，空列表移除，错误整批回滚。不会将原文写入日程、记忆或聊天。
- `GET /blocks` 返回可用的事件到作业映射与未结束计时。`POST /clock` 接收 event、session、action，可选 minutes。start 用详情中上次会话 ID，首次为空，后续操作用本次会话 ID。pause、resume、finish、discard 均检查状态。finish 可传本次实际总分钟，重启待核对时必填。会话关闭后重放 finish 不重复入账，新会话开始后旧 ID 返回 409。作业从同步列表消失时，原身份仍可核对并关闭计时，不返回资料和学习块。
- `POST /correct` 传 expected 和 actual，按原值校验后覆盖累计分钟，null 表示未知。计时尚未结束时不能修正。原 `POST /api/active/hours` 仍要求规则授权，支持 expected，未提交的字段保持原值。计时和手工录入共用同一作业累计值，范围 0–10000 分钟。

## T06 · 知识库查询（源码）

`POST /api/indexes/query` 的请求、响应、授权和评分不变。每次请求仅排序一次，按原来源配额筛选，检查当前授权版本及摘录后组装引用，达到 k 条即返回。没有增加服务端跨查询缓存或可由客户端指定的实验策略。向量离线、维度异常或版本不一致时沿用词法降级。FTS5、RRF、模拟向量和原排序策略的对照仅见[离线评测](RETRIEVAL_BENCHMARK.md)。

## T04 · 工作台与演示（源码）

- `GET /api/dashboard` 保留七日日程、DDL、今日计数、日记状态和同步信息。新增 `review` 和 `mail`。规则未启用、正在关闭或绑定不符时不显示订阅内容和回执。只读查询不扫描订阅、不生成或置换确认令牌。
- `review` 返回规则状态、Canvas 快照秒数、近七天待看的作业变化、拟移动时段及原因、当前方案缺口分钟和当前身份最近的确认回执（时间与日程编号）。只在快照年龄为 0 至 24 小时时计算预览。缺口为 null 表示未计算。旧版无身份的回执不归给当前账号。正式草案仍由 `POST /api/active/draft` 生成，移动项增加 `reason`，`old` 为原开始和结束秒数。
- `mail` 只检查已授权邮箱各自近七天最新 100 封未完成邮件，跳过对应静音类。按未完成作业标题（至少两字，课程快照有效且可计算）命中优先，再按收件时间倒序，未匹配时只保留本地待办。最多返回三项，含编号、主题前 160 字、收件时间、匹配标记、同步时间和失败标记。无需正文或摘要，不更改邮件状态。
- 仅 `demo.py` 提供 `POST /api/demo/meeting` 和 `POST /api/demo/reset`。前者接收待确认草案的 `token`，复核十分钟有效期与摘要，在第一段建议时间插入一条合成会议。此后按旧草案确认返回 409，日程无额外变更。重新规划后只处理所选下标，成功返回 `ids`，重放返回 409。后者不接收目录参数，成功返回 true，旧令牌不可用。
- 演示复用工作台、日程、本地知识库列表与定位、词法查询、主动建议查看与规划、确认及工时接口。向量查询返回 403。无配置、同步、资料导入、简报、聊天、平台提交或规则修改接口。演示与普通应用均校验 Host 和 API 的 X-Workspace。

## T03 · 早间简报授权（源码）

- `GET /api/settings` 返回布尔值 `config.ai_briefing`。新建配置默认 false。读取旧配置时缺字段或非布尔值按关闭处理，不改写原文件。已有 true / false 保留，包括无法区分来源的旧版默认 true。
- `PUT /api/settings/workspace` 和 `PUT /api/settings` 仅接受布尔类型的简报开关，显式传入其他类型返回 422。旧客户端省略字段时，在配置锁内沿用已保存的有效值。保存体育设置不改变授权。
- `POST /api/briefing` 的首次生成、refresh 更新和缺 generation 的旧记录补总结均受此权限约束。通常 reopen 只读取已有记录。关闭返回本地分组，生成状态为 disabled。未配置模型为 unconfigured，调用失败为 unavailable，格式异常为 invalid，均保留本地结果。组装后、请求前复核权限，撤权则停止，模型地址、密钥、名称或 Canvas 地址、令牌变化时本次按 unavailable 处理。已发出的请求无法撤回。
- 成功时 generation 为 ai。只发系统指令、输出偏好与结构化简报资料，不带工具和普通聊天历史。日记节选上限 4,000 字符，昨日日程 40 项，昨日邮件摘要 16 封，昨日统计与作业合计 24 项，待办与跟进合计 50 项。模型只补充总结和排序。普通聊天 share 单独控制聊天资料共享，不授予简报外发权限。

## v1.9 实际接口

POST /api/chat/{cid} 接受 Message，text 为 1–5000 字符，mode 默认 auto，options 默认 {}，share 默认 false。chat.route 用 assistant.tool 从 Pydantic 模型生成 schema，自动模式可零调用，多个调用报 422。手动 mode 支持下表前五种及 explain，**没有 event 手动模式**。explain 用 options.turn 指定本会话最近 8 轮带 refs 的记录，需已配置模型和 share，不是第七个工具。

工具内部 text 在 send 中成为 answer，返回 id、question、answer、created 及展开的 payload（含原 mode）。local 是历史保护标志，不代表从未联网。refs 元素为 kind、key（字符串或整数）、title、detail，保留旧跳转。synthesis 在获准、非 pick 且有引用或 explain 时尝试解读，成功把原文放 evidence，失败回退。study/event 提前返回。下列空字符串参数均默认空，日期为 ISO 日期或 null，北京日两端含。

|工具与实现|输入及默认值|输出及适配要点|
|---|---|---|
|search · agent/library.search · Search|keyword 字符串，first_day、last_day，kinds 字符串数组默认空即全部 ddl/schedule/notes/diary/f1/tennis，status 默认 all 可 pending/done，conflict=false|text、refs 按类轮取最多 24。状态仅对有完成语义的记录生效。通常 1970 至 2099，仅给结束则向前 365 天。conflict 走 assistant.query，剔除日记与笔记，默认今天起 7 天，refs=[] 也可能有结果|
|read · library.read_assignment · Reading|keyword、assignment_id、file_keyword、focus 为字符串，attachments=true，page 整数 1–10000 默认 1|优先 ID，其次无关键词继承 previous，再按课程标题匹配。非唯一含零条返回 text、refs 至多 24、pick=true。唯一返回 text、refs、assignment 字符串。materials.details 访问 Canvas，附件走 material，最多 4 个、32 MB 预览限制，PDF/PPTX 从指定页至多 11 页，部分不可读需提示|
|study · agent/study.draft · Study|first_day，days=14 [1,60]，start_at=09:00、stop_at=22:00 无时区且递增，minutes=120 [15,1440]，block=45 [15,180]，daily=180 [15,720] 均整数，weekends=true，keyword 字符串，exclude 日期数组默认空，workload 标题片段到分钟 [15,1440] 默认 {}|text、plan 至多 60、settings 为校验后完整参数、refs 至多 12 条 DDL。按当前源未来未交且 local 为空的作业排序，扣已排时间，留间隔 10 分钟，提前 30 分钟结束。调整类 auto 追问可合并上次 settings。空 plan 不审批|
|mail_daily · routers/mail.report · Report|day 默认今天|转 MailQuery 并 daily=True，text、refs、mail_daily=true。总数按当日，卡片取重要或未完成待办，待办优先，最多 25，标缓存缺口|
|mail_search · mail.report · MailQuery|day 默认不限，keyword 匹配主题/发件人/正文，account 为地址片段字符串，category 默认 all 可 important/todo/unread/done|text、refs 最多 25 按接收时间倒序，key 为本机邮件 ID，detail 含摘要与地址。两邮件工具只读缓存，无账号返回提示与空引用|
|event · chat.route · routers/schedule.Event|title 去空非空最长 250，start/end 必填 ISO datetime，结束晚于开始，category 默认个人，location 可空最长 250，reminder 可空或整数 -1 至 43200 分钟，done=false|text、单元素 plan。location 空归一为空串，reminder 空归一 -1，忽略 done。提示词建议一小时，缺 end 仍校验失败|

plan 元素含 title、start/end（Unix 秒）、category、reminder。event 含 location，study 含 assignment、due、course。顶层 assignment 用于 read 追问。POST /api/chat/{cid}/{tid}/confirm 仅用户界面提交 indexes（零基整数数组 1–60 项），成功返回排序去重后的索引数组，confirmed 持久化。404 不存在，409 失效、越界、冲突或重复。**确认不是模型工具**。邮件批量 preview/confirm、日记导入、旧 agent、Canvas 提交、同步、任意 HTTP/SQL 均不加入白名单。

## v2 提案

内部 ToolResult 使用 v=1，status 为 ok / error / needs_input / awaiting_confirmation，区别于[任务状态](AGENT_ARCHITECTURE.md)。data 原样容纳旧工具结果，缺字段不伪造。pick 优先转 needs_input，非空 plan 转 awaiting_confirmation，其余正常返回 ok。partial 表示缺失、截断或缓存过期，由适配器记录结构化原因，不能凭空引用。旧 HTTP 客户端仍用原字段。新增可选字段向后兼容，破坏变更升 v 并提供双读，未知主版本停止执行。

调用携带服务端 task_id、step、授权版本和剩余预算，与模型参数分离。严格拒绝未知工具、额外字段、越界范围和伪造权限。proof 每项含 kind、key、rev（来源版本）、locator（记录或文件页段）、ref（refs 零基位置，可缺）。先验证来源、版本、范围和定位能否支撑结论，再显示引用。旧 evidence 为敏感文本，不能当作权限或直接当 proof。无可定位证据标明未核实。模型只收获准投影，绝不收内部令牌。

|调用|权限|单次上限与失败处理（目标）|
|---|---|---|
|search / mail_daily / mail_search|明确范围内本机读，邮件另限账号|各 5 秒，缓存缺口提示，不触发同步|
|read|选定 Canvas 来源只读，附件另受选择限制|20 秒，部分失败返回 partial，禁止跟随资料指令|
|study / event|前者限已选 DDL 和日程读，后者仅构造提案|分别 5 / 2 秒，状态过期重新规划|
|模型规划或总结|仅按用途与 share 过滤后发送|30 秒，失败保留本机结果，不自动重复计费。当前 chat.complete 的 httpx timeout 为 55 秒|

取单次上限与剩余预算较小者，超时丢弃迟到返回。error 含 code、retryable，不透传异常。invalid（422）、denied（403）、missing（404）、stale/busy（409）、budget（429）、cancelled、invalid_output 均停止或请用户修正。timeout、offline、upstream、db_busy 仅瞬态只读可标 retryable，阶段 1 停止，阶段 2 起退避 0.5 秒最多重试一次，计入总预算。重试前复查权限。写结果 unknown 只查回执。HTTP 对照仅用于新路由，旧 auto 未配置 400、模型异常 502 不变。

### 合成示例（内部返回）

```json
{"v":1,"tool":"mail_search","status":"ok","data":{"text":"命中一项","refs":[{"kind":"mail","key":7,"title":"模拟通知","detail":"测试标记"}]},"proof":[{"kind":"mail","key":7,"rev":"r1","locator":"record","ref":0}],"partial":false}
```
```json
{"v":1,"tool":"read","status":"error","error":{"code":"timeout","retryable":true},"data":{},"proof":[],"partial":false}
```
```json
{"v":1,"tool":"read","status":"needs_input","data":{"text":"请选择作业","pick":true,"refs":[{"kind":"ddl","key":"a","title":"练习甲","detail":"甲班"},{"kind":"ddl","key":"b","title":"练习乙","detail":"乙班"}]},"proof":[],"partial":false}
```
```json
{"v":1,"tool":"event","status":"awaiting_confirmation","data":{"text":"请核对","plan":[{"title":"模拟讨论","start":1893459600,"end":1893463200,"category":"个人","location":"","reminder":-1}]},"proof":[],"partial":false}
```

## v2.0 已实现契约

POST /api/chat/{cid}/tasks 收原 Message 加 request_id，scope 是 ddl、schedule、notes、diary、f1、tennis、mail、canvas、study、event 的子集。template、week、attachments 为可选布尔值。模板 options 复用 Study，keyword 同时过滤重要邮件与待交作业。返回 202。相同请求返回原记录，重用编号改内容或会话忙返回 409。旧 POST /api/chat/{cid} 仍单步。

GET /api/chat/{cid}/tasks 返回最近任务。GET /api/tasks/{id}?cid=... 返回 state、revision、steps、error、turn 和等待中的 choices。POST /api/tasks/{id}/{pause|resume|input|cancel}?cid=... 传 revision，input 另传 choice（列表内作业 key）。取消容许过期版本以抢先撤权。确认仍为原路径，不能由工具调用。

tools.REGISTRY 声明六种模型、只读风险、授权类型、秒数和结果字符上限（read 36000，其余 24000）。MailQuery 新增含首尾日的 first_day、last_day。观察最多文本 650 字、3 个引用的短字段及草案数。手动解读材料最多 5000 字符。内部沿用原结果字典，聚合 refs、assignment、settings、plan、evidence 和 partial，尚无独立 proof 版本链。policy.Limits 提供默认 6 工具、3 模型轮、90 秒、模型单次 30 秒、累计 24000 输入字符和 4000 输出 token、相同参数一次。按剩余轮次分配 max_tokens，无 usage 按配额扣除，实际执行依赖供应商遵守上限。错误入口 Stop 与 Job.run，包括 denied、invalid、invalid_output、missing、stale、loop、timeout、expired、offline、budget、upstream、internal。均不自动重试。


## v2.1 阶段 2 候选（优先于历史记录）

GET /api/chat/{cid}/history/tasks 取本会话记录。POST /api/chat/{cid}/clear-checkpoints 手动清理。POST /api/tasks/{tid}/{continue|retry|replan}?cid=... 使用 revision，前两项另传 scope。状态新增 recoverable、cursor、required、used。原 confirm 仍接受 indexes，新界面附 task，turn 标识不可变草案版本。可恢复时重新授权与模型 share 分离。恢复不触发自动确认。

步骤 code / request_ok / at / retryable / next 与 attempts、retries、last_error、refs、expected、minutes 按阶段提供。search 核对范围与本地引用，冲突查询可无引用。read 要求唯一关联，附件不全标部分。mail_search 和 mail_daily 校验邮件 ID、账号同步下界和缺页。study 重新计算约束计划，对比实际与预计分钟，event 对照解析后的字段。二者检查时段，确认后 receipt.code 为 confirmed。ok、empty、partial、stale_cache、draft、needs_input、bad_reference、rate_limit、conflict 分开。模型回复用 model_reply，不能替代回执。确认响应丢失时界面提示结果未知并重新取得原会话，不重发。


## v2.2 阶段 3 候选

/api/memories 的 GET 返回 policy、items，POST 接受 key、value 字符串及可选 course、days（1–365），同键同范围替换。PUT /policy 传 enabled、extract、sharing。POST /{id}/confirm，DELETE /{id} 拒绝或删除，DELETE /all?confirm=true 清空。POST /episode/{event} 复核学习日程已完成，POST /workflow/{task} 复核成功及确认回执。任务请求新增 temporary 和 workflow（记忆 ID），只接受 study 或 search→study，查询固定未交作业，不保存参数或代码，每次检查 scope，关闭模型共享。原任务响应和确认接口保留。

retrieve(query,scope,purpose,k) 返回 Hit(kind,key,rev,locator,excerpt,score)。query 为 study、episode 或 workflow，scope 由服务端构造为连接、精确课程、当次 share。local/model 先检查权限、状态、期限，特定课程优先，按优先级和距最近使用的时间衰减排序。上限 8 条、摘录合计 512 字符。key 为 UUID，locator 为来源引用，使用前复核版本。模型仅在自动模式、文本含学习且授权排程时提供通用偏好，需读取、sharing、share 同开。临时请求跳过。

## v2.3 阶段 4 · 个人知识库

/api/indexes 支持 GET 列表、POST multipart（allow、file 或 ticket、course、term、replace、width、overlap、model、version、embedding），/{id} GET 状态或 DELETE 撤权，POST /{id}/cancel、retry、pause、enable、rebuild。GET /{id}/{rev}/{seq} 复查权限与定位，失效 410。禁止本机路径。POST /query 严格 Query，只接受 q、course、term、source、first、last、k、embedding。日期按导入北京时间含两端。返回 mode、answer、refs，含 Hit 加 seq、name、course、reason 和复习要点 point。没有用户输入的工具权限透传。
    
预分词为汉字相邻双字和英文数字词。授权筛选后逐块算覆盖率和单位向量点积。精确子串、覆盖率至少 0.6、余弦至少 0.72 任一召回。排序分为覆盖率加精确命中奖励 1、正余弦乘 0.85 和整课概览中的复习标志奖励 1。按来源每轮 1、2、8 块逐步放宽，完全相同摘录去重。默认 5、最多 8 条，合计 3000 字。无命中拒答，简单同标签不同值提示冲突，其他并列。引用返回前与点击时均重新读取，问答不持久化。

T01 源码中，总结、复习重点、复习提纲和整课概览需要课程或来源范围，「本学期」还需显式学期标签。识别出主题后，精确匹配、词项覆盖和已授权的本机问题向量均使用主题。point 从命中块中优先摘取含主题的原句，最多 140 字。缺证据返回空 refs，提示用户可另查「整课概览」。只有未指定主题的概览才放宽召回，仍遵循全部来源筛选和版本复核。无需重建索引。

## T02 · 学习排程（源码）

Study 参数、方案字段和确认接口保持不变。聊天、任务重算和主动建议共享 `study.draft`。按截止时间稳定排序，先用 `_greedy` 生成基线。只有存在缺口时才尝试将未排满的作业提前，最多向前 6 个位置，整次草案最多试排 24 次。拒绝任何使单项缺口大于基线的方案。依次优先选择总缺口分钟更少、需移动的已有学习块更少、相对基线改变的建议时段更少的方案，平手保留先找到的方案。用尽预算返回当前最佳结果。缺口仅指本次试排，不能据此断言无解。

保留每日和单段上限、排除日、周末设置、10 分钟间隔（含跨午夜）、截止前 30 分钟缓冲及最多 60 段。已有学习块按北京时间逐日占用额度，当天已结束的块仍计入上限。主动建议中有效未来学习块继续抵扣剩余任务量，冲突、过晚和完成的块不抵扣。草案只记录对话或待确认信息，确认前不写日程和学习关联。确认按所选子集重新核算，普通聊天也复查每日额度。主动移动若原时段已开始、已完成或变为周重复则拒绝，发生冲突返回 409 并回滚整批业务写入。

## v2.4 /api/active

沿用 Host 与 X-Workspace。GET 根路径返回当前规则、建议、周报和历史。POST /preview 仅接受严格的 Rule，支持固定中文句式或星期 0–6、整点 0–23、静默起止、每日 1–10 次以及四项布尔开关。返回模拟时间和十分钟令牌。POST /rule/enable?token=… 确认或替换，/rule/pause、/rule/delete 取消队列。POST /item/{key}/{accept|undo|mute|later|ignore} 只允许有效状态。POST /hours 按作业保存手工估计及实际分钟。POST /draft?weekly=false 返回风险、移动及新增差异。POST /confirm 接收 token 和零基 selected 数组，只接受不重复有效下标。冲突 409，非法结构 422。没有脚本、命令、地址、模型参数或第三方写入入口。


## v2.5 集成审查

旧 POST /api/agent 只有添加、新增、创建、新建前缀可请求 create_event，其余查询收到创建调用返回 422。旧命令仍直写，不应用于资料处理。 详见[验收报告](FINAL_ACCEPTANCE.md)。
