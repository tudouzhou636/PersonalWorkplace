const chatLabels={schedule:'日程',ddl:'学业',notes:'历史随手记',diary:'日记',f1:'F1',tennis:'网球'}
const sessions=reactive({active:'',pending:{},drafts:{},sharing:{},failed:{}})
const chatTime=t=>local(t*1000).replace('T',' ')
const briefingUpdate=ref(null),openBriefing=ref('')
const briefTarget={schedule:'Planner',ddl:'Assignments',mail:'Mail',diary:'Journal'}
function visitBriefEntry(row){
  return go(briefTarget[row.kind],row.kind==='diary'?{date:row.key}:row.key)
}
app.component('BriefContent',{props:['brief'],emits:['visit'],setup(){
  const notices={
    unavailable:'模型暂时无法响应，已显示本地记录。请检查模型连接后点击「更新简报」。',
    invalid:'模型返回的格式无法识别，已显示本地记录。可点击「更新简报」重试。',
    disabled:'本次简报仅在本机整理。需要 AI 总结时，请先在「工作台设置 → AI 助手」核对发送范围，勾选早间简报并保存，再点击「更新简报」。',
    unconfigured:'当前为本地简报。请在工作台设置中配置模型，核对早间简报授权并保存，再点击「更新简报」。'
  }
  return {notices,canVisit:row=>row.kind&&briefTarget[row.kind]!==page.value}
},template:`
<div class="briefContent">
 <div class="briefLead">{{brief.lead}}</div>
 <div v-if="brief.summary" class="briefSummary">
  <div><ico n="Sparkles"/>昨日工作总结 <small>{{brief.model}}</small></div>
  <p>{{brief.summary}}</p>
 </div>
 <div v-else-if="notices[brief.generation]" class="briefFallback">{{notices[brief.generation]}}</div>
 <div class="briefGrid">
  <section v-for="(group,i) in brief.groups" :key="group.name">
   <h3><ico :n="['BookOpen','CalendarDays','ListChecks'][i]"/>{{group.name}}<span v-if="i">{{group.items.length}}</span>
    <small v-if="i===1&&group.items.some(x=>x.priority)">按建议优先级</small></h3>
   <p v-if="!group.items.length">{{group.empty}}</p>
   <component v-for="(entry,j) in group.items" :key="j" :is="canVisit(entry)?'button':'div'" class="briefItem"
              @click="canVisit(entry)&&$emit('visit',entry)">
    <span><small><b v-if="entry.priority" class="briefRank" :data-level="entry.priority">{{entry.priority}}优先级</b>{{entry.label}}</small>
     <strong>{{entry.title}}</strong><span v-if="entry.detail">{{entry.detail}}</span>
     <span v-if="entry.reason" class="briefReason">{{entry.reason}}</span></span>
    <ico v-if="canVisit(entry)" n="ChevronRight"/>
   </component>
  </section>
 </div>
 <small class="briefNote">{{brief.note}}</small>
</div>`})

app.component('MorningBrief',{setup(){
  const box=ref(null),result=ref(null),busy=ref(false),error=ref(''),waiting=ref(false)
  let checked=''
  async function check(refresh=false,reopen=false){
    if(document.hidden||busy.value||new URLSearchParams(location.search).has('selftest'))return
    const day=local(Date.now()).slice(0,10)
    if(!refresh&&!reopen&&checked===day)return
    if(box.value.open&&result.value?.day!==day)box.value.close()
    if(refresh&&result.value?.day!==day)return check()
    busy.value=true;error.value=''
    const progress=setTimeout(()=>{waiting.value=true},500)
    try{
      const data=await api('briefing'+(refresh?'?refresh=true&day='+result.value.day:reopen?'?reopen=true':''),'POST')
      if(data.early){
        if(reopen)say('今日简报将于北京时间 08:00 起提供')
        return
      }
      if(!data.available){checked=data.day;return}
      result.value=data
      briefingUpdate.value=data
      await nextTick()
      if(data.upgraded&&!reopen)say('已更新今天的简报，可在 AI 助手中查看')
      else if(!box.value.open&&!refresh)box.value.showModal()
      checked=data.day
    }catch(e){
      if(box.value.open)error.value=e.message
      else say(reopen?e.message:'简报加载失败，请在 AI 助手中点「今日简报」重试')
    }finally{clearTimeout(progress);waiting.value=false;busy.value=false}
  }
  const activate=()=>check()
  const reopen=()=>check(false,true)
  const interact=()=>{
    const time=local(Date.now())
    if(time.slice(11,13)>='08'&&checked!==time.slice(0,10))activate()
  }
  onMounted(()=>{
    window.checkMorning=activate
    window.addEventListener('open-briefing',reopen)
    document.addEventListener('pointerdown',interact)
    window.addEventListener('focus',activate)
    document.addEventListener('visibilitychange',activate)
    activate()
  })
  watch(page,activate)
  onUnmounted(()=>{
    delete window.checkMorning
    window.removeEventListener('open-briefing',reopen)
    document.removeEventListener('pointerdown',interact)
    window.removeEventListener('focus',activate)
    document.removeEventListener('visibilitychange',activate)
  })
  async function enter(){
    box.value.close()
    openBriefing.value=result.value.chat
    if(page.value!=='WorkspaceChat')await go('WorkspaceChat')
  }
  function visit(row){box.value.close();return visitBriefEntry(row)}
  return {box,result,busy,waiting,error,check,enter,visit}
},template:`
<div v-if="waiting&&!box?.open" class="briefProgress" role="status"><ico n="Sparkles"/>正在生成简报，完成后会保存在 AI 助手中…</div>
<dialog class="morningBox" ref="box" aria-labelledby="morningTitle">
 <template v-if="result">
  <div class="line morningHead"><ico n="Sparkles"/><h2 id="morningTitle">早间简报</h2><small class="grow">AI 助手 · {{result.day}}</small>
   <button title="关闭" @click="box.close()"><ico n="X"/></button></div>
  <brief-content :brief="result.brief" @visit="visit"></brief-content>
  <div v-if="error" role="alert" class="red">{{error}}</div>
  <div class="line morningActions">
   <button :disabled="busy" @click="check(true)"><ico n="RefreshCw"/>{{busy?'更新中…':'更新简报'}}</button>
   <small class="grow">已保存在本机对话中</small>
   <button @click="box.close()">知道了</button><button class="primary" @click="enter">在助手中继续 <ico n="ArrowRight"/></button>
  </div>
 </template>
</dialog>`})
app.component('ChatReply',{props:['content'],setup(props){
  const html=ref('')
  onMounted(async()=>{html.value=DOMPurify.sanitize(await api('preview','POST',{body:props.content}))})
  return {html}
},template:'<article v-if="html" v-html="html"></article><div v-else class="plainChat">{{content}}</div>'})

app.component('StudyCard',{props:['turn','cid'],emits:['changed','edit','refresh'],setup(props,{emit}){
  const selected=ref(props.turn.confirmed||props.turn.plan.map((x,i)=>i)),saving=ref(false),error=ref('')
  async function confirmPlan(){
    saving.value=true;error.value=''
    try{
      const result=await api('chat/'+props.cid+'/'+props.turn.id+'/confirm','POST',{indexes:selected.value,task:props.turn.task})
      props.turn.confirmed=result
      emit('changed')
    }catch(e){
      error.value=e.message
      let confirmed=false
      if(props.turn.task){
        try{
          const saved=await api('tasks/'+props.turn.task+'?cid='+props.cid)
          confirmed=saved.turn===props.turn.id&&saved.receipt?.code==='confirmed'
        }catch{}
      }
      say(confirmed?'已查到确认回执，无需重复提交。':'请核对最新草案和回执，结果未知时请勿重复提交。'+e.message)
      emit('refresh')
    }finally{saving.value=false}
  }
  return {selected,saving,error,confirmPlan,chatTime}
},template:`
<div class="proposal">
 <label v-for="(slot,i) in turn.plan" :key="i"><input type="checkbox" :value="i" v-model="selected" :disabled="saving||!!turn.confirmed">
 <span class="grow"><b>{{slot.title}}</b><small>{{slot.course||slot.category}}{{slot.location?' · '+slot.location:''}} · {{chatTime(slot.start)}} – {{chatTime(slot.end).slice(11)}}{{chatTime(slot.start).slice(0,10)!==chatTime(slot.end).slice(0,10)?' ('+chatTime(slot.end).slice(0,10)+')':''}}</small></span>
 <small>{{Math.round((slot.end-slot.start)/60)}} 分钟</small></label>
 <div class="line wrap"><template v-if="!turn.confirmed">
 <button class="primary" @click="confirmPlan" :disabled="saving||!selected.length">加入日程 · {{selected.length}} 项</button>
 <button v-if="turn.settings" @click="$emit('edit',turn.settings)">调整计划</button>
 <small>未确认前不会写入</small></template>
 <b v-else>✓ 已加入 {{turn.confirmed.length}} 项日程</b></div>
 <small v-if="turn.receipt">确认回执 · {{chatTime(turn.receipt.at)}} · {{turn.receipt.minutes}} 分钟 · 日程 #{{turn.receipt.ids.join('、#')}}</small>
 <p v-if="error" class="red">{{error}}</p>
</div>`})

app.component('WorkspaceChat',{name:'WorkspaceChat',setup(){
  const feed=ref(null),input=ref(null),chats=ref([]),turns=ref([]),cfg=ref(false)
  const prefs=ref(null),editingPrefs=ref(null),prefDialog=ref(null),saving=ref(false),collapsed=ref(false)
  const choicesByKey={
    length:['回复篇幅','简短','适中','详细'],
    layout:['组织方式','自动','先说结论','分点列出','分步说明'],
    tone:['语气','自然','专业','亲切','直接'],
    language:['回复语言','跟随提问','简体中文','English','中英双语']
  }
  function resetPrefs(){
    editingPrefs.value={length:'适中',layout:'自动',tone:'自然',language:'跟随提问',custom:''}
  }
  async function customize(){
    editingPrefs.value={...prefs.value}
    await nextTick()
    prefDialog.value.showModal()
  }
  const prefError=ref('')
  async function savePrefs(){
    if(saving.value)return
    saving.value=true;prefError.value=''
    try{
      prefs.value=await api('chat/preferences','PUT',editingPrefs.value)
      prefDialog.value.close()
      say('已保存偏好，下次 AI 回复生效')
    }catch(e){prefError.value=e.message}finally{saving.value=false}
  }
  async function copyReply(r){
    try{
      const refs=r.brief?[]:(r.refs||[]).map(x=>x.title+'\n'+x.detail)
      await navigator.clipboard.writeText([r.answer,...refs].join('\n\n'))
      say('已复制回复')
    }catch{say('剪贴板不可用，请选中文字复制')}
  }
  const refreshing=ref(false)
  async function updateBrief(r){
    const id=cid.value
    refreshing.value=true
    try{
      const data=await api('briefing?refresh=true&day='+r.brief.day,'POST')
      if(data.chat!==id)return
      const updated=await api('chat/'+id)
      if(cid.value===id)Object.assign(r,updated.turns[0])
      say('已更新今天的早间简报')
    }catch(e){err.value=e.message}finally{refreshing.value=false}
  }
  const cid=computed(()=>sessions.active),title=computed(()=>chats.value.find(c=>c.id===cid.value)?.title||'新对话')
  const share=computed({get:()=>!!sessions.sharing[cid.value],set:v=>{if(!v)revoke();sessions.sharing[cid.value]=v}})
  const memoryCenter=ref(), temporary=ref(false), touched=ref({})
  const jobs=reactive({}),task=computed(()=>jobs[cid.value])
  const scope=ref([]),includeFiles=ref(false),weekly=ref(false)
  const sources={mail:'全部邮箱缓存',ddl:'作业',canvas:'Canvas 在线附件',study:'作业与课表排程',event:'日程草案',schedule:'日程',diary:'日记',notes:'随手记',f1:'F1',tennis:'网球'}
  const states={queued:'排队中',running:'执行中',needs_input:'请选择作业',paused:'已暂停',awaiting_confirmation:'请勾选上方草案',succeeded:'完成',partial:'部分完成',failed:'失败',cancelled:'已取消',interrupted:'上次运行中断'}
  const errors={conflict:'时段冲突，请调整计划',bad_reference:'引用无法核验',rate_limit:'服务限流，请稍后继续',budget:'已达到执行上限',timeout:'调用超时',denied:'超出所选范围',loop:'重复调用无进展',invalid:'工具或参数无效',invalid_output:'模型输出或参数无效',offline:'读取受限，请检查 Canvas 连接',missing:'请核对作业、参数与 Canvas 配置',expired:'授权已过期',upstream:'服务不可用',stale:'配置已变化',internal:'执行错误'}
  const ongoing=j=>j&&['queued','running','needs_input','paused'].includes(j.state)
  function accept(j){
    if(j&&(!jobs[j.chat]||jobs[j.chat].id!==j.id||jobs[j.chat].revision<=j.revision))jobs[j.chat]=j
  }
  const historyList=ref([])
  async function historyTasks(clear=false){
    const id=cid.value
    try{
      if(clear){
        if(!confirm('清除本会话已结束或中断任务的步骤及恢复点？聊天和日程保留。'))return
        await api('chat/'+id+'/clear-checkpoints','POST')
        await switchTo(id)
      }
      const result=await api('chat/'+id+'/history/tasks')
      if(id===cid.value)historyList.value=result
    }catch(e){err.value=e.message}
  }
  async function control(action,choice='',j=task.value){
    try{
      const row=await api('tasks/'+j.id+'/'+action+'?cid='+j.chat,'POST',{revision:j.revision,choice,scope:[...scope.value]})
      historyList.value=[]
      if(['retry','continue'].includes(action)){
        accept(row)
        sessions.pending[j.chat]={text:'继续本地工具',share:false}
        try{await monitor(row)}finally{delete sessions.pending[j.chat]}
        return
      }
      if(action==='replan'){if(cid.value===j.chat)await switchTo(j.chat);return}
      if(jobs[j.chat]?.id===j.id)accept(row)
      if(row.state==='cancelled'&&row.turn&&cid.value===j.chat){
        const t=turns.value.find(x=>x.id===row.turn)
        if(t)t.withdrawn=true
      }
    }catch(e){if(cid.value===j.chat)err.value=e.message}
  }
  function revoke(){
    const r=wait.value
    if(r?.share){r.revoked=true;if(ongoing(task.value))control('cancel')}
    sessions.sharing[cid.value]=false
  }
  async function monitor(j){
    const id=j.chat
    while(ongoing(j)){
      await new Promise(resolve=>setTimeout(resolve,400))
      if(sessions.pending[id]?.revoked){
        await control('cancel','',j)
        break
      }
      j=await api('tasks/'+j.id+'?cid='+id)
      accept(j)
    }
    if(j.turn&&cid.value===id){
      const data=await api('chat/'+id)
      if(cid.value===id)turns.value=data.turns
    }
    await list()
  }
  const draft=computed({get:()=>sessions.drafts[cid.value]||'',set:v=>sessions.drafts[cid.value]=v})
  const wait=computed(()=>sessions.pending[cid.value]),failure=computed(()=>sessions.failed[cid.value])
  const panel=ref(''),filter=ref(''),err=ref(''),choices=ref([]),selected=ref(''),keyword=ref(''),kinds=ref([]),file=ref(''),pageNo=ref(1)
  const status=ref(''),loading=ref(false),editing=ref(''),editName=ref('')
  const plan=ref({}),results=computed(()=>chats.value.filter(c=>c.title.toLowerCase().includes(filter.value.toLowerCase())))
  const limit=ref(16)
  let serial=0,timer
  async function bottom(){await nextTick();if(feed.value)feed.value.scrollTop=feed.value.scrollHeight}
  async function list(){const result=await api('chat');chats.value=result.chats;cfg.value=result.configured}
  async function switchTo(id){
    if(id!==cid.value){revoke();scope.value=[];includeFiles.value=false}
    const token=++serial
    historyList.value=[];sessions.active=id;panel.value='';err.value='';turns.value=[];loading.value=true;limit.value=16
    try{
      const data=await api('chat/'+id)
      if(token!==serial)return
      turns.value=data.turns
      const latest=await api('chat/'+id+'/tasks')
      if(token!==serial)return
      accept(latest)
      if(ongoing(latest)&&!sessions.pending[id]){
        sessions.pending[id]={text:'继续查看任务',share:true}
        monitor(latest).catch(e=>err.value=e.message).finally(()=>delete sessions.pending[id])
      }
      if(data.progress)status.value=data.progress
      if(data.turns.length===1&&data.turns[0].brief){
        await nextTick()
        if(feed.value)feed.value.scrollTop=0
      }else await bottom()
    }finally{if(token===serial)loading.value=false}
  }
  async function fresh(){
    filter.value=''
    const c=await api('chat','POST')
    await list();await switchTo(c.id)
    input.value?.focus()
  }
  let enabled=false
  async function showBrief(){
    const target=openBriefing.value
    openBriefing.value=''
    filter.value=''
    await switchTo(target)
  }
  watch(openBriefing,id=>{if(enabled&&id)return showBrief()})
  watch(briefingUpdate,async data=>{
    if(enabled)await list()
    if(cid.value!==data.chat)return
    const updated=await api('chat/'+data.chat)
    if(cid.value===data.chat&&turns.value[0]?.brief&&updated.turns[0])Object.assign(turns.value[0],updated.turns[0])
  })
  Vue.onActivated(async()=>{
    enabled=true
    loading.value=true
    try{
      await Promise.all([list(),api('chat/preferences').then(p=>prefs.value=p)])
      if(openBriefing.value)await showBrief()
      else if(!chats.value.length)await fresh()
      else if(!chats.value.some(c=>c.id===cid.value))await switchTo(chats.value[0].id)
      if(enabled)input.value?.focus()
    }catch(e){err.value=e.message}finally{loading.value=false}
  })
  Vue.onDeactivated(()=>{
    revoke();scope.value=[];includeFiles.value=false
    enabled=false
    sessions.sharing={}
    prefDialog.value?.close()
    panel.value=''
  })
  async function visit(r){
    if(r.kind==='notes'){
      if(r.fullNote!==undefined){delete r.fullNote;return}
      r.fullNote=(await api('notes/'+r.key)).body||'记录为空'
      return
    }
    if(briefTarget[r.kind])return visitBriefEntry(r)
    return go('Sports',r.kind)
  }
  async function remove(){
    if(!confirm('删除当前对话及本地消息？已经加入的日程会保留。'))return
    const id=cid.value
    await api('chat/'+id,'DELETE');delete sessions.drafts[id];delete sessions.failed[id];delete sessions.sharing[id]
    await list();if(chats.value.length)await switchTo(chats.value[0].id);else await fresh()
  }
  async function rename(){
    if(!editName.value.trim())return
    await api('chat/'+editing.value,'PUT',{title:editName.value});editing.value='';await list()
  }
  async function send(text,mode='auto',options={}){
    if(!text?.trim()||!cid.value||wait.value)return
    const id=cid.value,request={text:text.trim(),mode,options:JSON.parse(JSON.stringify(options)),share:share.value}
    request.temporary=temporary.value
    if(mode==='workflow'){request.mode='study';request.share=false;request.workflow=options.id;request.options={}}
    request.scope=[...scope.value]
    request.request_id=crypto.randomUUID()
    historyList.value=[]
    if(mode==='template'){
      request.mode='auto';request.template=true;request.share=false
      request.attachments=includeFiles.value;request.week=weekly.value
    }
    err.value='';status.value='正在处理';panel.value=''
    sessions.pending[id]=request;delete sessions.failed[id]
    if(mode==='auto')draft.value=''
    await bottom()
    try{
      const j=await api('chat/'+id+'/tasks','POST',request)
      accept(j)
      if(request.share&&(sessions.pending[id]?.revoked||!enabled||cid.value!==id))await control('cancel','',j)
      await monitor(j)
    }catch(e){sessions.failed[id]={...request,message:e.message}}
    finally{
      delete sessions.pending[id]
      if(enabled&&cid.value===id){
        await bottom()
        const last=feed.value?.querySelector('.chatTurn:last-child')
        if(last&&last.offsetHeight>feed.value.clientHeight)last.scrollIntoView({block:'start'})
        input.value?.focus()
      }
    }
  }
  function retry(){
    const f=failure.value
    return send(f.text,f.workflow?'workflow':f.mode,f.workflow?{id:f.workflow}:f.options)
  }
  function read(r){return send('阅读「'+r.title+'」的作业要求和附件','read',{assignment_id:r.key})}
  async function choose(mode,options=null){
    if(panel.value===mode&&!options){panel.value='';return}
    panel.value=mode;keyword.value='';kinds.value=[];file.value='';pageNo.value=1
    touched.value=options?{...options}:{}
    if(mode==='study')plan.value={days:14,minutes:120,daily:180,block:45,weekends:true,start_at:'09:00',stop_at:'22:00',keyword:'',...JSON.parse(JSON.stringify(options||{}))}
    if(mode==='read'){
      selected.value='';choices.value=await api('ddl')
      choices.value.sort((a,b)=>a.submitted-b.submitted)
      selected.value=choices.value.find(x=>!x.submitted&&x.due*1000>Date.now())?.id||choices.value[0]?.id||''
    }
  }
  function runTool(){
    if(panel.value==='search')return send('检索「'+keyword.value.trim()+'」 · '+(kinds.value.map(k=>chatLabels[k]).join('、')||'全部模块'),'search',{keyword:keyword.value.trim(),kinds:kinds.value})
    if(panel.value==='read'){
      const a=choices.value.find(a=>a.id===selected.value)
      if(a)return send('阅读「'+a.title+'」的要求与附件'+(file.value?' · '+file.value:''),'read',{assignment_id:a.id,file_keyword:file.value,page:pageNo.value})
    }
    if(panel.value==='study')return send('制定学习计划','study',Object.fromEntries(Object.entries(plan.value).filter(([k])=>k in touched.value||k==='keyword'||k==='days')))
  }
  function key(e){if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send(draft.value)}}
  const reopenBrief=()=>window.dispatchEvent(new Event('open-briefing'))
  return {memoryCenter,temporary,touched,jobs,historyList,historyTasks,task,states,errors,scope,sources,control,includeFiles,weekly,ongoing,reopenBrief,today,refreshing,updateBrief,prefs,editingPrefs,prefDialog,saving,collapsed,choicesByKey,resetPrefs,customize,savePrefs,prefError,copyReply,feed,input,cid,turns,limit,title,share,draft,wait,failure,err,loading,filter,results,editing,editName,rename,remove,visit,switchTo,fresh,send,key,read,retry,choose,runTool,cfg,choices,selected,panel,keyword,kinds,plan,file,pageNo,status,chatTime,chatLabels,sessions,go}
},template:`
<div class="chatShell">
<div class="chatGrid" :class="{collapsed}">
<div class="threads" v-show="!collapsed">
 <button class="primary" :disabled="loading" @click="fresh"><ico n="SquarePen"/>新对话</button>
 <input placeholder="查找对话" type="search" v-model="filter">
 <div class="threadList">
 <button v-for="c in results" :key="c.id" :class="{active:c.id===cid}" @click="switchTo(c.id)" :title="c.title"><ico :n="sessions.pending[c.id]?'Loader':'MessageSquare'"/><span>{{c.title}}</span></button>
 </div>
 <small>对话保存在本机<br>每个对话独立使用最近 8 轮<br>历史上下文最多 12,000 字符</small>
</div>
<div class="chatMain">
<div class="line chatHead">
 <button :title="collapsed?'展开会话列表':'收起会话列表'" @click="collapsed=!collapsed"><ico n="PanelLeft"/></button>
 <button v-if="collapsed" title="新对话" :disabled="loading" @click="fresh"><ico n="SquarePen"/></button>
 <template v-if="editing===cid&&cid"><input v-model="editName" maxlength="60" @keydown.enter="rename"><button @click="rename">保存</button><button @click="editing=''">取消</button></template>
 <template v-else><b class="grow">{{title}}</b><button title="重命名" @click="editing=cid;editName=title"><ico n="Pencil"/></button>
 <button :disabled="!!wait" title="删除对话" @click="remove"><ico n="Trash2"/></button></template>
 <button class="customize" @click="reopenBrief" title="今日简报"><ico n="Sun"/>今日简报</button>
 <button class="customize" :disabled="!prefs" @click="customize" title="输出偏好"><ico n="SlidersHorizontal"/>输出偏好</button>
</div>
<div class="chatFeed" ref="feed" aria-live="polite">
 <div v-if="!turns.length&&!wait&&!failure&&!loading" class="hello">
  <div class="spark"><ico n="Sparkles"/></div><h2>今天想先做什么？</h2>
  <p v-if="prefs">当前偏好 · {{prefs.language}} · {{prefs.length}} · {{prefs.tone}} · {{prefs.layout==='自动'?'自动排版':prefs.layout}}</p>
  <div class="starterGrid">
   <button @click="choose('study')"><ico n="CalendarRange"/><span>制定学习计划<small>按空闲时间和 DDL 安排</small></span></button>
   <button @click="send('今日邮件日报','mail_daily')"><ico n="Mail"/><span>查看今日邮件<small>汇总重要消息和待办</small></span></button>
   <button @click="choose('read')"><ico n="BookOpen"/><span>阅读 Canvas 作业<small>查看要求和附件内容</small></span></button>
   <button @click="choose('search')"><ico n="Search"/><span>查找工作台资料<small>检索日程、日记和更多内容</small></span></button>
  </div>
 </div>
 <button v-if="turns.length>limit" @click="limit+=16">显示更早的对话</button>
 <div v-for="r in turns.slice(-limit)" :key="r.id" class="chatTurn">
  <div v-if="r.question" class="me">{{r.question}}</div>
  <div class="assistantLine"><ico n="Sparkles"/>AI 助手 <small>{{chatTime(r.created).slice(5)}}</small><button title="复制回复" @click="copyReply(r)"><ico n="Copy"/></button></div>
  <div class="bot">
   <brief-content v-if="r.brief" :brief="r.brief" @visit="visit"></brief-content>
   <chat-reply v-else-if="!r.local||r.evidence" :content="r.answer"></chat-reply>
   <div v-else class="plainChat">{{r.answer}}</div>
   <button v-if="r.brief?.day===today" class="explain" :disabled="refreshing||!!wait" @click="updateBrief(r)">{{refreshing?'更新中…':'更新简报'}}</button>
   <details v-if="r.evidence"><summary>查看本地原文片段</summary><div class="plainChat">{{r.evidence}}</div></details>
   <small v-if="r.withdrawn">草案已撤销或过期</small>
   <button v-if="r.reasons" @click="memoryCenter.open()">使用记忆 · {{r.reasons.join('，')}} · 纠正</button>
   <template v-if="r.confirmed&&r.settings&&!temporary">
    <button @click="memoryCenter.open('workflow/'+r.task)">确认保存学习流程</button>
    <button v-for="id in r.receipt?.ids" @click="memoryCenter.open('episode/'+id)">记录已完成 #{{id}}</button>
   </template>
   <study-card v-if="r.plan?.length&&!r.withdrawn&&!(task?.turn===r.id&&task.state==='cancelled')" :turn="r" :cid="cid" @refresh="switchTo(cid)" @changed="switchTo(cid)" @edit="choose('study',r.private_turn?(r.edit_base||{}):$event)"></study-card>
   <button v-else-if="r.settings" @click="choose('study',r.private_turn?(r.edit_base||{}):r.settings)">调整计划</button>
   <div v-if="!r.brief&&r.refs?.length" class="chatRefs"><div v-for="x in r.refs" class="line">
     <button @click="visit(x)" class="grow refLink"><small>{{x.kind==='mail'?'邮件':chatLabels[x.kind]}}</small><strong>{{x.title}}</strong><span>{{x.fullNote??x.detail}}</span></button>
     <button v-if="x.kind==='ddl'" :disabled="!!wait" @click="read(x)">读附件</button>
   </div></div>
   <button v-if="r.local&&!r.private_turn&&!r.brief?.summary&&!r.evidence&&r.refs?.length&&!r.pick&&!r.plan&&turns.indexOf(r)>=turns.length-8&&cfg" class="explain" :disabled="!!wait" @click="share?send('总结这份资料，列出重点和下一步','explain',{turn:r.id}):err='请先勾选下方「允许 AI 阅读检索片段」'">✧ 让 AI 总结</button>
  </div>
 </div>
 <details class="taskCard" v-if="task" open>
   <summary>任务进度 · {{task.turn&&turns.find(t=>t.id===task.turn)?.confirmed?'已确认':states[task.state]}} · {{task.steps.length}} 步</summary>
   <div v-if="task.receipt">确认回执 · {{chatTime(task.receipt.at)}} · {{task.receipt.minutes}} 分钟 · 日程 #{{task.receipt.ids.join('、#')}}</div>
   <details v-if="task.timeline?.length">
    <summary>状态变化 · {{task.timeline.length}} 条</summary>
    <div v-for="(t,i) in task.timeline" :key="i">{{chatTime(t.at)}} · {{states[t.state]}}</div>
   </details>
   <div v-for="s in task.steps" :key="s.id">
    {{s.id}}. {{s.label}} · {{states[s.state]}} · {{s.ms}} ms
    <small v-if="s.resumes">从此步恢复 {{s.resumes}} 次</small>
    <small v-if="s.skip_reason">{{({verified:'已核验，恢复时跳过',no_model:'恢复时不再调用模型',dependency:'前序未完成，已跳过',cancelled:'用户取消，未执行'})[s.skip_reason]}}</small>
    <small v-if="s.phases">调用 {{s.phases.invoke_ms||0}} ms <span v-if="s.phases.retry_ms!=null">· 退避 {{s.phases.retry_ms}} ms</span> <span v-if="s.phases.verify_ms!=null">· 核验 {{s.phases.verify_ms}} ms</span></small>
    <small>{{s.summary}} {{task.receipt||s.skip_reason?'':s.next}} {{s.at?chatTime(s.at):''}} <span v-if="s.expected">预计 {{s.expected}} / 实排 {{s.minutes}} 分钟</span> · 重试 {{s.retries||0}} 次 <span v-if="s.last_error">（{{errors[s.last_error]||s.last_error}}）</span> <span v-if="s.replans">修正 {{s.replans}} 次</span></small>
   </div>
   <p v-if="task.error" class="red">{{errors[task.error]||task.error}}，请检查后重新发起。</p>
   <div class="line wrap">
    <button @click="historyTasks()">任务记录</button>
    <button v-if="historyList.length" @click="historyTasks(true)" :disabled="!!wait">清理恢复点</button>
    <button v-for="h in historyList" :disabled="!!wait" @click="jobs[cid]=h;historyList=[]">{{chatTime(h.updated)}} · {{states[h.state]}} · {{h.steps.length}} 步</button>
    <template v-if="task.recoverable">
      <span>恢复点 · 第 {{task.cursor}} 步。请在下方重新勾选 {{task.required.map(k=>sources[k]).join('、')}}，继续时不向模型发送资料。</span>
      <button :disabled="!!wait" @click="control(task.state==='interrupted'?'continue':'retry')">{{task.state==='interrupted'?'继续任务':'重试失败部分'}}</button>
      <button @click="control('cancel')">取消任务</button>
    </template>
    <button v-if="task.state==='awaiting_confirmation'&&turns.some(t=>t.id===task.turn&&t.settings&&!t.replanned&&!t.confirmed)" @click="control('replan')">重新规划</button>
    <button v-if="task.state==='running'" @click="control('pause')">暂停</button>
    <button v-if="task.state==='paused'" @click="control('resume')">继续</button>
    <button v-for="x in task.choices" @click="control('input',x.key)">{{x.title}} · {{x.detail}}</button>
    <button v-if="ongoing(task)||(task.state==='awaiting_confirmation'&&!turns.find(t=>t.id===task.turn)?.confirmed)" @click="control('cancel')">取消任务</button>
   </div>
 </details>
 <template v-if="wait"><div class="me">{{wait.text}}</div><div class="assistantLine"><ico n="Sparkles"/>{{status}}<span class="thinking">•••</span></div></template>
 <div v-if="failure" class="chatFailure"><div class="me">{{failure.text}}</div><p class="red">{{failure.message}}</p><button @click="retry">重试</button> <button @click="delete sessions.failed[cid]">关闭提示</button></div>
</div>
<div class="chatFoot">
 <details class="taskOptions"><summary>多步任务 · 自动工具授权（{{scope.length}}）与本地组合</summary>
 <div class="line wrap"><label v-for="(label,k) in sources"><input type="checkbox" v-model="scope" :value="k" :disabled="!!wait">{{label}}</label></div>
 <div class="line wrap"><input v-model="keyword" placeholder="可选 · 关键词"><label><input type="checkbox" v-model="weekly">仅本周</label><label><input type="checkbox" v-model="includeFiles">在线读附件</label>
 <button :disabled="!!wait" @click="send('本地整理重要邮件、作业与学习计划','template',{keyword,minutes:45})">本地查重要邮件、作业并排课</button></div></details>
 <memory-center ref="memoryCenter" :temporary="temporary" @refresh="switchTo(cid)" @run="send('执行已保存流程','workflow',{id:$event})"></memory-center>
 <div class="line wrap tools"><knowledge-chat :key="cid"></knowledge-chat><button @click="memoryCenter.open()">记忆中心</button><label><input type="checkbox" v-model="temporary" :disabled="!!wait">临时对话</label><button v-for="(label,k) in {search:'跨模块检索',read:'读作业',study:'学习计划'}" :class="{active:panel===k}" @click="choose(k)" :disabled="!!wait">{{label}}</button>
 <button @click="send('今日邮件日报','mail_daily')" :disabled="loading||!cid||!!wait">邮件日报</button>
 <div class="grow"></div><label v-if="cfg"><input type="checkbox" v-model="share" :disabled="!!wait&&!share">允许 AI 阅读检索片段</label></div>
 <p v-if="err" class="red" @click="err=''">{{err}}</p>
 <form v-if="panel" class="toolBox" @submit.prevent="runTool">
 <template v-if="panel==='search'"><input required v-model="keyword" placeholder="输入课程、球员、项目或日记关键词">
 <div class="line wrap"><label v-for="(v,k) in chatLabels"><input type="checkbox" :value="k" v-model="kinds">{{v}}</label></div></template>
 <template v-if="panel==='read'"><select v-if="choices.length" v-model="selected"><option v-for="a in choices" :value="a.id">{{a.course}} · {{a.title}}</option></select><p v-else>尚无可选作业，请先同步 Canvas。</p>
 <div class="line"><input v-model.trim="file" placeholder="可选 · 指定附件名关键词"><span>起始页</span><input type="number" min="1" max="10000" required v-model="pageNo"></div></template>
 <template v-if="panel==='study'"><small>未改动项优先使用已开启的偏好。调整时重新读取有效偏好。</small>
 <div class="planGrid"><label>计划天数<input required type="number" min="1" max="60" v-model="plan.days"></label>
 <label>每项分钟<input required type="number" min="15" max="1440" @input="touched.minutes=true" v-model="plan.minutes"></label>
 <label>单段分钟<input required type="number" min="15" max="180" @input="touched.block=true" v-model="plan.block"></label>
 <label>每天上限（分）<input required type="number" min="15" max="720" @input="touched.daily=true" v-model="plan.daily"></label>
 <label>开始<input required type="time" @input="touched.start_at=true" v-model="plan.start_at"></label><label>结束<input required type="time" @input="touched.stop_at=true" v-model="plan.stop_at"></label></div>
 <div class="line"><input v-model.trim="plan.keyword" placeholder="可选 · 课程或作业关键词"><label><input type="checkbox" @input="touched.weekends=true" v-model="plan.weekends">包括周末</label></div></template>
 <div class="line"><button type="button" @click="panel=''">取消</button><div class="grow"></div><button class="primary" :disabled="!!wait||(panel==='read'&&!selected)">{{panel==='study'?'生成计划':panel==='read'?'读取作业':'开始检索'}}</button></div></form>
 <div v-else class="line chatInput"><textarea rows="2" v-model="draft" maxlength="5000" @keydown="key" placeholder="输入问题或继续追问，Shift + Enter 换行" ref="input"></textarea>
 <button title="发送消息" class="primary" :disabled="!draft.trim()||!!wait||loading" @click="send(draft)"><ico n="ArrowUp"/></button></div>
 <p v-if="cfg">{{share?'本会话会将提问、近期对话和相关检索片段（含邮件摘要）发送至设置的模型。':'本次对话仅发送提问和近期聊天。早间简报的数据共享由工作台设置单独控制。'}}</p>
 <p v-else>本地工具可直接使用。<button class="detailsLink" @click="go('SettingsPage')">配置 AI 以使用自然语言对话</button></p>
</div>
</div></div>
<dialog ref="prefDialog" class="prefDialog" aria-labelledby="prefTitle" @close="prefError=''">
<form v-if="editingPrefs" @submit.prevent="savePrefs">
<div class="line"><h2 id="prefTitle" class="grow"><ico n="SlidersHorizontal"/>输出偏好</h2><button type="button" title="关闭" @click="prefDialog.close()"><ico n="X"/></button></div>
<p>适用于所有对话，从下一次 AI 回复开始。单次提问可以另行指定。</p>
<fieldset v-for="(group,k) in choicesByKey" :key="k">
<legend>{{group[0]}}</legend>
<div class="line wrap"><button type="button" v-for="v in group.slice(1)" :class="{active:editingPrefs[k]===v}" :aria-pressed="editingPrefs[k]===v" @click="editingPrefs[k]=v">{{v}}</button></div>
</fieldset>
<label>自定义要求（选填）<textarea rows="3" maxlength="800" placeholder="例如，先列待办和截止时间，解释专业术语时附上英文。" v-model="editingPrefs.custom"></textarea></label>
<p>偏好会发送给已配置的模型，请勿填写密钥或其他敏感信息。资料共享仍需在会话中单独开启。</p>
<p class="red" v-if="prefError">{{prefError}}</p>
<div class="line prefActions"><button type="button" @click="resetPrefs">恢复默认</button><div class="grow"></div><button type="button" @click="prefDialog.close()">取消</button><button class="primary" :disabled="saving">保存偏好</button></div>
</form></dialog>
</div>`})
