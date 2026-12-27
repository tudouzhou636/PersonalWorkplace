function countdown(t){
  if(!t)return '无截止时间'
  let m=Math.ceil((t-clock.value/1000)/60)
  return m<=0?'已截止':m>=1440?Math.floor(m/1440)+' 天 '+Math.floor(m%1440/60)+' 小时':m>=60?Math.floor(m/60)+' 小时 '+m%60+' 分钟':m+' 分钟'
}
const dayOf=t=>local(t*1000).slice(0,10)
const at=(date,hour='00:00')=>Date.parse(date+'T'+hour+':00+08:00')
const shift=(d,n)=>local(at(d)+86400000*n).slice(0,10)
const weekday=d=>new Date(d+'T00:00Z').getUTCDay()
app.component('Assignments',{setup(){
  const list=ref([]),filter=ref('待提交'),busy=ref(false)
  async function refresh(sync=false){
    busy.value=true
    try{if(sync)say(await api('ddl/sync','POST'));list.value=await api('ddl')}finally{busy.value=false}
  }
  async function act(id,action){await api('ddl','POST',{id,action});if(action!=='open')await refresh()}
  const state=a=>a.submitted?'已提交':a.local==='ignore'?'已忽略':a.local?'本地完成':'待提交'
  const visible=computed(()=>list.value.filter(a=>filter.value==='全部'||state(a)===filter.value))
  const upload=ref(null),detail=ref(null)
  const focusId=jump.value?.focus
  onMounted(async()=>{
    const target=jump.value
    await refresh()
    if(focusId){
      // A quick search opens the cached row only. Details require a separate click.
      const found=list.value.find(a=>a.id===focusId)
      if(!found)return say('作业已变化，请重新搜索')
      filter.value=state(found)
      await nextTick()
      document.querySelector('.assignment.quickTarget')?.focus()
    }else if(target)detail.value=list.value.find(a=>a.id===target)
  })
  return {visible,act,filter,state,refresh,display,busy,countdown,clock,upload,detail,focusId}
},template:`
<div class="line wrap"><button v-for="s in ['待提交','已提交','本地完成','已忽略','全部']" :class="{active:s===filter}" @click="filter=s">{{s}}</button>
<div class="grow"></div><button :disabled="busy" @click="refresh(true)"><ico n="RefreshCw"/>同步作业</button></div>
<section v-if="!visible.length" class="empty"><ico n="GraduationCap"/><h3>暂无{{filter==='全部'?'':filter}}作业</h3>在工作台设置中填写 Canvas 令牌后同步。</section>
<section v-for="a in visible" :key="a.id" class="line clickable assignment" :class="{quickTarget:a.id===focusId}"
 :tabindex="a.id===focusId?-1:null" @click="detail=a">
<div class="grow"><p>{{a.course}} · {{state(a)}}</p><h3>{{a.title}}</h3>{{a.due?display(a.due):''}} <button class="detailsLink" @click.stop="detail=a">查看详情 ›</button></div>
<b :class="{red:a.due&&a.due*1000-clock<86400000&&state(a)==='待提交'}">{{countdown(a.due)}}</b>
<template v-if="!a.submitted"><button v-if="a.local" @click.stop="act(a.id,'')">恢复</button>
<template v-else><button @click.stop="act(a.id,'done')">本地完成</button><button @click.stop="act(a.id,'ignore')">忽略</button></template></template>
<button :class="{primary:!a.submitted}" :disabled="busy" @click.stop="upload=a"><ico n="Upload"/>{{a.submitted?'重新提交':'提交文件'}}</button></section>
<assignment-details v-if="detail" :assignment="detail" @close="detail=null" @open="act(detail.id,'open')" @submit="upload=detail;detail=null"></assignment-details>
<submission-dialog v-if="upload" :assignment="upload" @close="upload=null" @open="act(upload.id,'open')" @success="refresh()"></submission-dialog>`})

function notebook(type){
  const date=ref(jump.value?.date||today.value), text=ref(''), status=ref('读取中'), ready=ref(false)
  let version='',timer,chain=Promise.resolve(),saved=''
  async function load(d){
    ready.value=false
    let item
    try{item=await api(type+'/'+d)}catch(e){status.value='读取失败';throw e}
    date.value=d;text.value=saved=item.body;version=item.version
    status.value='已载入';ready.value=true
  }
  function save(){
    clearTimeout(timer)
    chain=chain.catch(()=>{}).then(async()=>{
      if(!ready.value||text.value===saved){if(ready.value)status.value='已保存';return}
      const body=text.value
      status.value='保存中…'
      try{
        const item=await api(type+'/'+date.value,'PUT',{body,version})
        version=item.version;saved=body
        status.value=text.value===body?'已保存':'编辑中'
      }catch(e){status.value='保存失败';throw e}
    })
    return chain
  }
  async function select(d){
    if(!d)return
    await save();await load(d)
  }
  function dirty(){
    status.value='编辑中';clearTimeout(timer)
    timer=setTimeout(()=>save().catch(e=>say(e.message)),420)
  }
  function reload(){if(confirm('放弃未保存修改，重新读取文件？')){clearTimeout(timer);return load(date.value)}}
  onMounted(()=>{flush=save;return load(date.value)})
  onUnmounted(()=>{clearTimeout(timer);flush=null})
  function replace(item){
    clearTimeout(timer);text.value=saved=item.body;version=item.version;status.value='已保存'
  }
  return {date,text,status,ready,dirty,select,save,reload,replace,version:()=>version}
}
function encodeEvent(e){
  return {...e,start:local(e.start*1000),end:local(e.end*1000),done:!!e.done}
}
app.component('Planner',{setup(){
  const date=ref(jump.value?.date||today.value), events=ref([]), calendar=ref(true), draft=ref(null)
  const studies=ref({events:{}}),learning=ref(),studyDialog=ref()
  let alive=true
  async function loadStudies(){
    const result=await api('learning/blocks')
    if(alive)studies.value=result
  }
  async function review(obj,event){
    learning.value={obj,event}
    await nextTick()
    if(alive)studyDialog.value.showModal()
  }
  onUnmounted(()=>{alive=false})
  const duration=ref(60),weekly=ref(false),scope=ref('single'),saving=ref(false)
  const firstDay=computed(()=>draft.value?.start.slice(0,10)||'')
  const weekLabel=d=>d?'每周'+'日一二三四五六'[weekday(d)]:'每周'
  const repeatInfo=computed(()=>{
    const d=firstDay.value, until=draft.value?.weekly_until
    if(!d||!until)return '选择截止日期后可预览重复安排。'
    if(until<d)return '截止日期不能早于开始日期'
    const weeks=Math.floor((at(until)-at(d))/604800000)
    if(weeks>=1000)return '单次最多安排 1000 次，请缩短重复范围'
    if(draft.value.series)return weekLabel(d)+' · 已单独删除的周次会跳过'
    return weekLabel(d)+' · 共 '+(weeks+1)+' 次 · 最后一次 '+shift(d,7*weeks)
  })
  const reminders=computed(()=>[...new Set([-1,0,5,15,30,60,1440,draft.value?.reminder??-1])].sort((a,b)=>a-b))
  function select(d){if(d)date.value=d}
  function recalcEnd(minutes=duration.value){
    duration.value=minutes
    const e=draft.value
    if(!e.start||!Number.isInteger(minutes)||minutes<1)return
    const until=Date.parse(e.start+'+08:00')+minutes*60000
    e.end=until<Date.UTC(10000,0,1)-28800000?local(until):''
  }
  function recalcDuration(){
    const {start,end}=draft.value
    const minutes=(Date.parse(end+'+08:00')-Date.parse(start+'+08:00'))/60000
    duration.value=minutes>0?minutes:''
  }
  const month=computed(()=>date.value.slice(0,7))
  const days=computed(()=>{
    const first=month.value+'-01'
    return Array.from({length:42},(_,i)=>shift(first,i-(weekday(first)+6)%7))
  })
  function move(n){
    const first=month.value+'-01'
    return select(n<0?shift(first,-1):shift(first,32).slice(0,7)+'-01')
  }
  const onDay=d=>events.value.filter(e=>dayOf(e.start)<=d&&dayOf(e.end-1)>=d)
  const shown=computed(()=>calendar.value?onDay(date.value):events.value.filter(e=>dayOf(e.end)>=date.value))
  async function fetchEvents(){events.value=await api('schedule');if(alive)await loadStudies()}
  function edit(e){
    scope.value='single'
    weekly.value=!!e?.series
    if(e){draft.value=encodeEvent(e);recalcDuration();return}
    duration.value=60
    const start=date.value===today.value?Math.ceil((Date.now()+60000)/1800000)*1800000:at(date.value,'09:00')
    draft.value={title:'',start:local(start),end:local(start+3600000),category:'个人',location:'',reminder:-1,done:false,weekly_until:''}
  }
  async function commit(item){
    if(saving.value)return
    const editing=!!draft.value, bulk=editing&&item.series&&scope.value==='following'
    const payload={...item,weekly_until:editing&&weekly.value&&(!item.series||bulk)?item.weekly_until:null}
    if(bulk&&!confirm('将按当前设置更新本次及后续日程，超出新截止日期的后续日程将被删除。继续吗？'))return
    saving.value=true
    try{
      await api('schedule'+(item.id?'/'+item.id:'')+(bulk?'?scope=following':''),item.id?'PUT':'POST',payload)
      if(editing){draft.value=null;select(item.start.slice(0,10))}
      await fetchEvents()
    }finally{saving.value=false}
  }
  async function remove(){
    if(saving.value)return
    const bulk=draft.value.series&&scope.value==='following'
    if(!confirm(bulk?'删除本次及之后的全部重复日程？此前的日程会保留。':'仅删除这一次日程？'))return
    saving.value=true
    try{
      await api('schedule/'+draft.value.id+(bulk?'?scope=following':''),'DELETE')
      draft.value=null;await fetchEvents()
    }finally{saving.value=false}
  }
  onMounted(async()=>{
    const target=jump.value
    await fetchEvents()
    if(!alive)return
    if(target==='add')edit()
    else if(target?.study)review(target.study)
    else if(typeof target==='number'){
      const found=events.value.find(e=>e.id===target)
      if(found){select(dayOf(found.start));edit(found)}else say('日程已删除')
    }
  })
  return {date,select,days,month,move,calendar,today,onDay,shown,edit,draft,commit,remove,display,encodeEvent,duration,recalcEnd,recalcDuration,reminders,weekly,scope,firstDay,repeatInfo,weekLabel,saving,
          studies,learning,studyDialog,review,loadStudies,demo,go}
},template:`
<div class="line wrap"><button :class="{active:calendar}" @click="calendar=true">月历</button><button :class="{active:!calendar}" @click="calendar=false">列表</button>
<div><input type="date" aria-label="查看日期" :value="date" @change="select($event.target.value);$event.target.value=date"></div>
<button @click="select(today)">今天</button><div class="grow"></div>
<button class="primary" @click="edit()"><ico n="Plus"/>新建日程</button></div>
<div class="homeReceipt" v-if="studies.open"><span class="grow">学习块 #{{studies.open.event}} · {{studies.open.phase==='review'?'上次计时未结束，待核对':studies.open.phase==='paused'?'已暂停':'正在计时'}}</span>
<button @click="review(studies.open.obj,studies.open.event)">核对计时</button></div>
<dialog ref="studyDialog" class="hwDetails" @close="learning=null">
<template v-if="learning">
<div class="line wrap"><b class="grow">学习块与计时</b><button v-if="!demo" @click="go('Assignments',learning.obj)">作业详情</button><button @click="studyDialog.close()">关闭</button></div>
<learning-panel :key="learning.obj" :obj="learning.obj" :event="learning.event" @changed="loadStudies"></learning-panel>
</template></dialog>
<div class="planning" :class="{split:calendar}">
<section v-if="calendar"><h2><button @click="move(-1)">‹</button>{{month}}<button @click="move(1)">›</button></h2>
<div class="week"><small v-for="n in '一二三四五六日'">{{n}}</small>
<button v-for="d in days" :class="{active:d===date,out:!d.startsWith(month),current:d===today}" @click="select(d)">
{{Number(d.slice(-2))}}<i v-if="onDay(d).length">{{onDay(d).length}}</i></button></div></section>
<section><h2>{{date}}{{calendar?' 的日程':' 起的日程'}}</h2>
<p v-if="!shown.length">暂无安排</p>
<div class="line eventRow" v-for="e in shown" :key="e.id"><input type="checkbox" :aria-label="e.title+' 已完成'" :checked="e.done" @change="commit({...encodeEvent(e),done:!e.done})">
<div class="grow clickable" @click="edit(e)"><h3 :class="{done:e.done}">{{e.title}}</h3><p>{{display(e.start)}} – {{display(e.end)}} · {{e.category}}<span class="repeatFlag" v-if="e.series" :title="'重复至 '+e.weekly_until">↻ {{weekLabel(e.slot)}}</span></p>
<p class="place" v-if="e.location"><ico n="MapPin"/>{{e.location}}</p></div>
<button v-if="studies.events[e.id]" @click="review(studies.events[e.id],e.id)">学习计时</button>
<span v-if="e.done" class="done-badge"><ico n="Check"/>已完成</span><button @click="edit(e)">编辑</button></div></section></div>
<div v-if="draft" class="overlay"><section class="eventDialog" role="dialog" aria-modal="true" aria-labelledby="eventTitle"><form @submit.prevent="commit(draft)">
<h2 id="eventTitle">{{draft.id?'编辑':'新建'}}日程</h2>
<button type="button" v-if="studies.events[draft.id]" @click="review(studies.events[draft.id],draft.id)">学习块与计时</button>
<label>标题<input required v-model="draft.title" maxlength="250"></label>
<div class="two"><label>开始时间<input required type="datetime-local" :value="draft.start" @input="draft.start=$event.target.value;recalcEnd()"></label>
<label>结束时间<input required type="datetime-local" :value="draft.end" @input="draft.end=$event.target.value;recalcDuration()"></label></div>
<div class="line duration"><label for="duration">时长（分钟）</label>
<input id="duration" type="number" min="1" step="1" required :value="duration" @input="recalcEnd($event.target.valueAsNumber||'')">
<button v-for="m in [30,60,90,120]" type="button" :class="{active:duration===m}" @click="recalcEnd(m)">{{m%60?m+' 分钟':m/60+' 小时'}}</button></div>
<p v-if="draft.end&&draft.start&&draft.end<=draft.start" class="red">结束时间需晚于开始时间</p>
<label>地点（选填）<input v-model.trim="draft.location" maxlength="250" placeholder="教室、会议室或线上会议地址"></label>
<div class="two"><label>分类<input required v-model="draft.category"></label><label>提前提醒（选填）<select v-model="draft.reminder"><option v-for="n in reminders" :value="n">{{n===-1?'不提醒':n===0?'准时提醒':n===1440?'提前 1 天':n===60?'提前 1 小时':'提前 '+n+' 分钟'}}</option></select></label></div>
<div class="repeatBox">
<div class="two">
<label v-if="draft.series">更改范围<select v-model="scope"><option value="single">仅本次</option><option value="following">本次及以后</option></select></label>
<label v-else>重复（选填）<select v-model="weekly"><option :value="false">不重复</option><option :value="true">每周重复</option></select></label>
<label v-if="weekly&&(!draft.series||scope==='following')">重复至（含当天）<input type="date" :min="firstDay" required v-model="draft.weekly_until"></label>
<div v-else-if="draft.series" class="seriesInfo">↻ {{weekLabel(draft.slot)}} · 至 {{draft.weekly_until}}</div>
</div>
<p v-if="weekly&&(!draft.series||scope==='following')" class="repeatHint">{{repeatInfo}}</p>
</div>
<label><input type="checkbox" v-model="draft.done">{{weekly?'本次已完成':'已完成'}}</label>
<div class="line"><button type="button" class="red" v-if="draft.id" :disabled="saving" @click="remove">{{scope==='following'?'删除本次及以后':draft.series?'仅删除本次':'删除'}}</button><div class="grow"></div><button type="button" @click="draft=null">取消</button><button class="primary" :disabled="saving">{{scope==='following'?'保存本次及以后':'保存日程'}}</button></div>
</form></section></div>`})

app.component('Journal',{setup(){
  const book=notebook('diary'), preview=ref('')
  let seq=0,timer
  watch(book.text,v=>{
    const i=++seq;clearTimeout(timer)
    timer=setTimeout(async()=>{try{const html=await api('preview','POST',{body:v});if(i===seq)preview.value=html}catch(e){say(e.message)}},120)
  })
  const tasks=ref([]),busy=ref(false)
  watch(book.date,()=>tasks.value=[])
  async function extract(){
    busy.value=true
    try{
      await book.save()
      const day=book.date.value
      const items=await api('agent/extract/'+day,'POST')
      if(day!==book.date.value)return
      tasks.value=items.map(t=>({...t,checked:true}))
      if(!items.length)say('没有提取到待办事项')
    }finally{busy.value=false}
  }
  async function importTasks(){
    const n=await api('agent/import','POST',{tasks:tasks.value.filter(t=>t.checked)})
    say('已导入 '+n+' 项日程，重复项已跳过');tasks.value=[]
  }
  const rich=ref(true),office=ref(false),generation=ref(0)
  function edit(value){book.text.value=value;book.dirty()}
  async function showOffice(){await book.save();office.value=true}
  function loaded(item){book.replace(item);generation.value++;office.value=false;tasks.value=[]}
  async function toggle(value){await book.save();rich.value=value}
  return {...book,preview,today,extract,tasks,busy,importTasks,rich,office,generation,edit,showOffice,loaded,toggle}
},template:`
<div class="line"><div><input type="date" :value="date" @change="$event.target.value?select($event.target.value):null"></div><button @click="select(today)">今天</button>
<div class="grow"></div><small>{{status}}</small><button @click="reload" title="从文件重新载入"><ico n="RefreshCw"/></button><button @click="save">保存</button></div>
<div class="line wrap"><button :class="{active:rich}" @click="toggle(true)"><ico n="FileText"/>文档</button>
<button :class="{active:!rich}" @click="toggle(false)">Markdown</button>
<button :disabled="!ready" @click="showOffice"><ico n="FilePenLine"/>Word / WPS</button><div class="grow"></div>
<button class="primary" :disabled="busy||!text.trim()" @click="extract"><ico n="Sparkles"/>{{busy?'提取中…':'AI 整理日记'}}</button></div>
<p class="journalTip">{{text.length}} 字符 · AI 整理会将本篇日记发给已配置的模型</p>
<office-dialog v-if="office" :day="date" :version="version()" @loaded="loaded" @close="office=false"></office-dialog>
<section v-if="tasks.length"><h2>确认待办</h2>
<div class="line" v-for="t in tasks"><input type="checkbox" v-model="t.checked"><input v-model="t.title"><input type="datetime-local" v-model="t.start"><input type="datetime-local" v-model="t.end"></div>
<button @click="importTasks">导入选中日程</button></section>
<template v-if="rich"><document-editor v-if="ready" :key="date+'-'+generation" :initial="text" @edit="edit"></document-editor></template>
<div v-else class="two"><section><h2>Markdown</h2><textarea class="paper editor" :disabled="!ready" placeholder="# 今天" v-model="text" @input="dirty"></textarea></section>
<section><h2>实时预览</h2><article class="editor" v-html="preview"></article></section></div>`})
