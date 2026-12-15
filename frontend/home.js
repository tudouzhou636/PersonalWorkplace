app.component('Home',{setup(){
  const data=ref({items:[],sync:[],todo:0,total:0}),selected=ref(''),filter=ref('')
  const prompt=ref(''),reply=ref(''),busy=ref(false)
  const labels={schedule:'日程',ddl:'学业',f1:'F1',tennis:'网球'}
  const days=computed(()=>Array.from({length:7},(_,i)=>{
    const d=shift(today.value,i)
    return {d,label:i?'周'+'日一二三四五六'[weekday(d)]:'今天',items:data.value.items.filter(e=>
      (dayOf(e.start)===d || (i===0&&dayOf(e.start)<d))&&(!filter.value||filter.value===e.kind))}
  }))
  const visible=computed(()=>days.value.filter(day=>(!selected.value||day.d===selected.value)&&day.items.length))
  const greeting=computed(()=>{const h=+local().slice(11,13);return h<6?'夜深了':h<12?'早上好':h<18?'下午好':'晚上好'})
  async function load(){data.value=await api('dashboard')}
  async function ask(){
    if(!prompt.value.trim()||busy.value)return
    busy.value=true
    try{reply.value=(await api('agent','POST',{text:prompt.value})).message;prompt.value='';await load()}
    finally{busy.value=false}
  }
  function open(e){
    if(e.kind==='ddl')return api('ddl','POST',{id:e.id,action:'open'})
    if(e.kind==='schedule')return go('Planner',e.id)
    return go('Sports',e.kind)
  }
  let interval
  onMounted(()=>{interval=setInterval(()=>load().catch(e=>say(e.message)),20000);return load()})
  onUnmounted(()=>clearInterval(interval))
  return {data,days,selected,visible,filter,labels,ask,prompt,reply,busy,greeting,open,go,display,countdown,today}
},template:`
<section class="hero">
<svg viewBox="0 0 580 220" preserveAspectRatio="none" aria-hidden="true">
<circle cx="440" cy="70" r="38" fill="#d6f6c4" opacity=".9"/>
<path d="M0 140 Q85 115 145 128 T345 103 Q445 57 580 76V220H0" fill="#3b897e"/>
<path d="M0 182 Q120 126 225 136 T432 112 Q500 88 580 104V220H0" fill="#247166"/>
<path d="M0 212 Q120 188 266 170 T478 143 Q532 122 580 130V220H0" fill="#14534e"/>
<path d="M316 63q8 -5 16 3q6 -10 14 -8M355 42q6 -2 10 3q5 -8 11 -5" fill="none" stroke="#d0ede6" stroke-width="2"/>
</svg>
<div class="welcome">{{greeting}}，今天有 {{data.todo}} 项待办</div>
<form @submit.prevent="ask" class="command"><ico n="Sparkles"/><input v-model="prompt" placeholder="问问助手，或输入「下周三下午 3 点开组会」">
<button class="primary" :disabled="busy||!prompt.trim()" title="发送">{{busy?'处理中':''}}<ico n="ArrowUp"/></button></form>
</section>
<section v-if="reply" class="line"><span class="grow answer">{{reply}}</span><button @click="reply=''">关闭</button></section>
<div class="three summary">
<section @click="go('Planner')"><p><ico n="ListChecks"/>今日待办</p><h2>{{data.todo}} <small>项</small></h2>
<small>已完成 {{data.total-data.todo}} / {{data.total}}</small>
<div class="ring" :style="{'--p':(data.total?(data.total-data.todo)/data.total:0)*360+'deg'}"></div></section>
<section @click="go('Assignments')"><p><ico n="AlarmClock"/>最近 DDL</p><h2 :class="{red:data.ddl&&data.ddl.due-Date.now()/1000<86400}">{{data.ddl?countdown(data.ddl.due):'暂无截止项'}}</h2><small>{{data.ddl?.title||'查看学业任务'}}</small></section>
<section @click="go('Journal')"><p><ico n="BookOpen"/>今日日记</p><h2>{{data.written?'继续写日记':'写一篇日记'}} <ico n="ArrowUpRight"/></h2><small>{{today}}.md</small></section>
</div>
<section class="timeline"><div class="line wrap"><h2 class="grow">未来 7 天</h2>
<button v-for="(v,k) in labels" :class="[k,{active:filter===k}]" @click="filter=filter===k?'':k"><i></i>{{v}}</button>
<button class="primary" @click="go('Planner','add')"><ico n="Plus"/>新建日程</button></div>
<div class="strip"><button v-for="day in days" :class="{chosen:selected===day.d,current:day.d===today}" @click="selected=selected===day.d?'':day.d">
{{day.label}} <strong>{{+day.d.slice(-2)}}</strong><div><i v-for="k in [...new Set(day.items.map(e=>e.kind))]" :class="k"></i></div></button></div>
<div v-for="day in visible" class="day"><h3>{{day.label}} · {{day.d.slice(5)}}</h3>
<div v-for="e in day.items" class="line entry" @click="open(e)" :class="[e.kind,{done:e.done}]"><b>{{display(e.start).slice(-5)}}</b><span class="badge">{{labels[e.kind]}}</span><strong class="grow">{{e.title}}</strong><small>{{e.detail}}</small><ico n="ChevronRight"/></div></div>
<div v-if="!visible.length" class="empty"><ico n="CalendarCheck2"/><h3>{{selected?'这一天':'未来七天'}}暂无{{filter?labels[filter]:''}}安排</h3>可新建日程，或前往<button @click="go('SettingsPage')">设置同步数据</button></div>
</section>`})
