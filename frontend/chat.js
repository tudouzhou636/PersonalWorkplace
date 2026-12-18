const chatLabels={schedule:'日程',ddl:'学业',notes:'历史随手记',diary:'日记',f1:'F1',tennis:'网球'}
const sessions=reactive({active:'',pending:{},drafts:{},sharing:{},failed:{}})
const chatTime=t=>local(t*1000).replace('T',' ')
app.component('ChatReply',{props:['content'],setup(props){
  const html=ref('')
  onMounted(async()=>{html.value=DOMPurify.sanitize(await api('preview','POST',{body:props.content}))})
  return {html}
},template:'<article v-if="html" v-html="html"></article><div v-else class="plainChat">{{content}}</div>'})

app.component('StudyCard',{props:['turn','cid'],emits:['changed','edit'],setup(props,{emit}){
  const selected=ref(props.turn.confirmed||props.turn.plan.map((x,i)=>i)),saving=ref(false),error=ref('')
  async function confirmPlan(){
    saving.value=true;error.value=''
    try{
      const result=await api('chat/'+props.cid+'/'+props.turn.id+'/confirm','POST',{indexes:selected.value})
      props.turn.confirmed=result
      emit('changed')
    }catch(e){error.value=e.message}finally{saving.value=false}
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
 <p v-if="error" class="red">{{error}}</p>
</div>`})

app.component('WorkspaceChat',{emits:['changed'],setup(props,{expose,emit}){
  const dialog=ref(null),feed=ref(null),input=ref(null),chats=ref([]),turns=ref([]),cfg=ref(false)
  const cid=computed(()=>sessions.active),title=computed(()=>chats.value.find(c=>c.id===cid.value)?.title||'新对话')
  const share=computed({get:()=>!!sessions.sharing[cid.value],set:v=>sessions.sharing[cid.value]=v})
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
    const token=++serial
    sessions.active=id;panel.value='';err.value='';turns.value=[];loading.value=true;limit.value=16
    try{
      const data=await api('chat/'+id)
      if(token!==serial)return
      turns.value=data.turns
      if(data.progress)status.value=data.progress
      await bottom()
    }finally{if(token===serial)loading.value=false}
  }
  async function fresh(){
    filter.value=''
    const c=await api('chat','POST')
    await list();await switchTo(c.id)
    input.value?.focus()
  }
  async function open(newChat=false,text=''){
    if(!dialog.value.open)dialog.value.showModal()
    loading.value=true
    try{
      await list()
      if(newChat||!chats.value.length)await fresh()
      else await switchTo(chats.value.some(c=>c.id===cid.value)?cid.value:chats.value[0].id)
      if(text){
        if(wait.value)draft.value=text
        else await send(text)
      }
      input.value?.focus()
    }catch(e){err.value=e.message}finally{loading.value=false}
  }
  expose({open})
  async function visit(r){
    if(r.kind==='notes'){
      if(r.fullNote!==undefined){delete r.fullNote;return}
      r.fullNote=(await api('notes/'+r.key)).body||'记录为空'
      return
    }
    dialog.value.close()
    if(r.kind==='mail')return go('Mail',r.key)
    if(r.kind==='diary')return go('Journal',{date:r.key})
    return go(r.kind==='schedule'?'Planner':r.kind==='ddl'?'Assignments':'Sports',['f1','tennis'].includes(r.kind)?r.kind:r.key)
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
    err.value='';status.value='正在处理';panel.value=''
    sessions.pending[id]=request;delete sessions.failed[id]
    if(mode==='auto')draft.value=''
    await bottom()
    try{
      const row=await api('chat/'+id,'POST',request)
      if(cid.value===id&&!turns.value.some(t=>t.id===row.id))turns.value.push(row)
      await list()
    }catch(e){sessions.failed[id]={...request,message:e.message}}
    finally{
      delete sessions.pending[id]
      if(cid.value===id){
        await bottom()
        const last=feed.value?.querySelector('.chatTurn:last-child')
        if(last&&last.offsetHeight>feed.value.clientHeight)last.scrollIntoView({block:'start'})
        input.value?.focus()
      }
    }
  }
  function retry(){
    const f=failure.value
    return send(f.text,f.mode,f.options)
  }
  function read(r){return send('阅读「'+r.title+'」的作业要求和附件','read',{assignment_id:r.key})}
  async function choose(mode,options=null){
    if(panel.value===mode&&!options){panel.value='';return}
    panel.value=mode;keyword.value='';kinds.value=[];file.value='';pageNo.value=1
    if(mode==='study')plan.value=options?JSON.parse(JSON.stringify(options)):{days:14,minutes:120,daily:180,block:45,weekends:true,start_at:'09:00',stop_at:'22:00',keyword:''}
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
    if(panel.value==='study')return send('制定 '+plan.value.days+' 天学习计划 · '+plan.value.start_at.slice(0,5)+' 至 '+plan.value.stop_at.slice(0,5),'study',plan.value)
  }
  function key(e){if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send(draft.value)}}
  onMounted(()=>{timer=setInterval(async()=>{
    if(!wait.value||!dialog.value?.open)return
    const id=cid.value
    try{const msg=await api('chat/'+id+'/progress');if(cid.value===id&&msg)status.value=msg}catch{}
  },1500)})
  onUnmounted(()=>clearInterval(timer))
  return {dialog,feed,input,cid,turns,limit,title,share,draft,wait,failure,err,loading,filter,results,editing,editName,rename,remove,visit,switchTo,fresh,send,key,read,retry,choose,runTool,cfg,choices,selected,panel,keyword,kinds,plan,file,pageNo,status,chatTime,chatLabels,sessions,go}
},template:`
<dialog class="chatShell" ref="dialog" @close="panel='';share=false">
<div class="chatGrid">
<div class="threads">
 <button class="primary" @click="fresh"><ico n="SquarePen"/>新对话</button>
 <input placeholder="查找对话" type="search" v-model="filter">
 <div class="threadList">
 <button v-for="c in results" :key="c.id" :class="{active:c.id===cid}" @click="switchTo(c.id)" :title="c.title"><ico :n="sessions.pending[c.id]?'Loader':'MessageSquare'"/><span>{{c.title}}</span></button>
 </div>
 <small>对话保存在本机<br>每个对话独立使用最近 8 轮<br>历史上下文最多 12,000 字符</small>
</div>
<div class="chatMain">
<div class="line chatHead">
 <template v-if="editing===cid&&cid"><input v-model="editName" maxlength="60" @keydown.enter="rename"><button @click="rename">保存</button><button @click="editing=''">取消</button></template>
 <template v-else><b class="grow">{{title}}</b><button title="重命名" @click="editing=cid;editName=title"><ico n="Pencil"/></button>
 <button :disabled="!!wait" title="删除对话" @click="remove"><ico n="Trash2"/></button></template>
 <button title="收起对话" @click="dialog.close()"><ico n="X"/></button>
</div>
<div class="chatFeed" ref="feed" aria-live="polite">
 <div v-if="!turns.length&&!wait&&!failure&&!loading" class="hello">
  <div class="spark"><ico n="Sparkles"/></div><h2>想先做点什么？</h2>
  <p>可以直接提问，也可以使用本地工具。</p>
  <button @click="choose('study')"><ico n="CalendarRange"/>根据日程和 DDL 安排学习</button>
  <button @click="choose('read')"><ico n="BookOpen"/>读一份 Canvas 作业和附件</button>
  <button @click="choose('search')"><ico n="Search"/>在工作台里查找资料</button>
 </div>
 <button v-if="turns.length>limit" @click="limit+=16">显示更早的对话</button>
 <div v-for="r in turns.slice(-limit)" :key="r.id" class="chatTurn">
  <div class="me">{{r.question}}</div>
  <div class="assistantLine"><ico n="Sparkles"/>工作台助手 <small>{{chatTime(r.created).slice(5)}}</small></div>
  <div class="bot">
   <chat-reply v-if="!r.local||r.evidence" :content="r.answer"></chat-reply>
   <div v-else class="plainChat">{{r.answer}}</div>
   <details v-if="r.evidence"><summary>查看本地原文片段</summary><div class="plainChat">{{r.evidence}}</div></details>
   <study-card v-if="r.plan?.length" :turn="r" :cid="cid" @changed="$emit('changed')" @edit="choose('study',$event)"></study-card>
   <button v-else-if="r.settings" @click="choose('study',r.settings)">调整计划</button>
   <div v-if="r.refs?.length" class="chatRefs"><div v-for="x in r.refs" class="line">
     <button @click="visit(x)" class="grow refLink"><small>{{x.kind==='mail'?'邮件':chatLabels[x.kind]}}</small><strong>{{x.title}}</strong><span>{{x.fullNote??x.detail}}</span></button>
     <button v-if="x.kind==='ddl'" :disabled="!!wait" @click="read(x)">读附件</button>
   </div></div>
   <button v-if="r.local&&!r.evidence&&r.refs?.length&&!r.pick&&!r.plan&&turns.indexOf(r)>=turns.length-8&&cfg" class="explain" :disabled="!!wait" @click="share?send('总结这份资料，列出重点和下一步','explain',{turn:r.id}):err='请先勾选下方「允许 AI 阅读检索片段」'">✧ 让 AI 总结</button>
  </div>
 </div>
 <template v-if="wait"><div class="me">{{wait.text}}</div><div class="assistantLine"><ico n="Sparkles"/>{{status}}<span class="thinking">•••</span></div></template>
 <div v-if="failure" class="chatFailure"><div class="me">{{failure.text}}</div><p class="red">{{failure.message}}</p><button @click="retry">重试</button> <button @click="delete sessions.failed[cid]">关闭提示</button></div>
</div>
<div class="chatFoot">
 <div class="line wrap tools"><button v-for="(label,k) in {search:'跨模块检索',read:'读作业',study:'学习计划'}" :class="{active:panel===k}" @click="choose(k)" :disabled="!!wait">{{label}}</button>
 <button @click="send('今日邮件日报','mail_daily')" :disabled="loading||!cid||!!wait">邮件日报</button>
 <div class="grow"></div><label v-if="cfg"><input type="checkbox" v-model="share" :disabled="!!wait">允许 AI 阅读检索片段</label></div>
 <p v-if="err" class="red" @click="err=''">{{err}}</p>
 <form v-if="panel" class="toolBox" @submit.prevent="runTool">
 <template v-if="panel==='search'"><input required v-model="keyword" placeholder="输入课程、球员、项目或日记关键词">
 <div class="line wrap"><label v-for="(v,k) in chatLabels"><input type="checkbox" :value="k" v-model="kinds">{{v}}</label></div></template>
 <template v-if="panel==='read'"><select v-if="choices.length" v-model="selected"><option v-for="a in choices" :value="a.id">{{a.course}} · {{a.title}}</option></select><p v-else>尚无可选作业，请先同步 Canvas。</p>
 <div class="line"><input v-model.trim="file" placeholder="可选 · 指定附件名关键词"><span>起始页</span><input type="number" min="1" max="10000" required v-model="pageNo"></div></template>
 <template v-if="panel==='study'">
 <div class="planGrid"><label>计划天数<input required type="number" min="1" max="60" v-model="plan.days"></label>
 <label>每项分钟<input required type="number" min="15" max="1440" v-model="plan.minutes"></label>
 <label>单段分钟<input required type="number" min="15" max="180" v-model="plan.block"></label>
 <label>每天上限（分）<input required type="number" min="15" max="720" v-model="plan.daily"></label>
 <label>开始<input required type="time" v-model="plan.start_at"></label><label>结束<input required type="time" v-model="plan.stop_at"></label></div>
 <div class="line"><input v-model.trim="plan.keyword" placeholder="可选 · 课程或作业关键词"><label><input type="checkbox" v-model="plan.weekends">包括周末</label></div></template>
 <div class="line"><button type="button" @click="panel=''">取消</button><div class="grow"></div><button class="primary" :disabled="!!wait||(panel==='read'&&!selected)">{{panel==='study'?'生成计划':panel==='read'?'读取作业':'开始检索'}}</button></div></form>
 <div v-else class="line chatInput"><textarea rows="2" v-model="draft" maxlength="5000" @keydown="key" placeholder="输入问题或继续追问，Shift + Enter 换行" ref="input"></textarea>
 <button title="发送消息" class="primary" :disabled="!draft.trim()||!!wait||loading" @click="send(draft)"><ico n="ArrowUp"/></button></div>
 <p v-if="cfg">{{share?'本会话会将提问、近期对话和相关检索片段（含邮件摘要）发送至设置的模型。':'模型接收提问和近期聊天。本地邮件、日记与附件默认不发给模型。'}}</p>
 <p v-else>本地工具可直接使用。<button class="detailsLink" @click="dialog.close();go('SettingsPage')">配置 AI 以使用自然语言对话</button></p>
</div>
</div></div></dialog>`})
