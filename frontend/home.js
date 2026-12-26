app.component('Home',{setup(){
  const data=ref({items:[],sync:[],mail:[],todo:0,total:0}),selected=ref(''),filter=ref('')
  const review=computed(()=>data.value.review||{changes:[],moves:[]})
  const canvasTime=computed(()=>review.value.enabled?review.value.fresh:data.value.sync.find(s=>s.source==='Canvas'&&s.ok)?.at)
  const stale=computed(()=>!canvasTime.value||clock.value/1000-canvasTime.value>86400)
  const labels={schedule:'日程',ddl:'学业'}
  const days=computed(()=>Array.from({length:7},(_,i)=>{
    const d=shift(today.value,i)
    return {d,label:i?'周'+'日一二三四五六'[weekday(d)]:'今天',items:data.value.items.filter(e=>
      (dayOf(e.start)===d || (i===0&&dayOf(e.start)<d))&&(!filter.value||filter.value===e.kind))}
  }))
  const visible=computed(()=>days.value.filter(day=>(!selected.value||day.d===selected.value)&&day.items.length))
  const pending=computed(()=>data.value.items.filter(e=>!e.done&&dayOf(e.start)<=today.value))
  const conflicts=computed(()=>{
    const clashes=[]
    let last
    for(const e of data.value.items){
      if(e.done||e.kind!=='schedule'||e.end<=clock.value/1000)continue
      if(last&&last.end>e.start)clashes.push({id:e.id,text:last.title+' 与 '+e.title+' 时间重叠',at:e.start})
      if(!last||e.end>last.end)last=e
    }
    return clashes
  })
  const range=(a,b)=>display(a)+'–'+(dayOf(a)===dayOf(b)?display(b).slice(-5):display(b))
  const greeting=computed(()=>{const h=+local().slice(11,13);return h<6?'夜深了':h<12?'早上好':h<18?'下午好':'晚上好'})
  let alive=true,loading=false
  async function load(){
    if(loading)return
    loading=true
    try{const result=await api('dashboard');if(alive)data.value=result}
    catch(e){if(alive)say(e.message)}
    finally{loading=false}
  }
  function open(e){
    if(e.kind==='ddl')return demo?go('ActiveCenter','plan'):go('Assignments',e.id)
    if(e.kind==='schedule')return go('Planner',e.id)
  }
  let interval
  onMounted(()=>{interval=setInterval(load,20000);return load()})
  onUnmounted(()=>{alive=false;clearInterval(interval)})
  return {data,days,selected,visible,filter,labels,greeting,open,go,display,countdown,today,
          demo,review,canvasTime,stale,pending,conflicts,range}
},template:`
<div class="homePage">
<section class="hero">
<svg viewBox="0 0 580 220" preserveAspectRatio="none" aria-hidden="true">
<circle cx="440" cy="70" r="38" fill="#d6f6c4" opacity=".9"/>
<path d="M0 140 Q85 115 145 128 T345 103 Q445 57 580 76V220H0" fill="#3b897e"/>
<path d="M0 182 Q120 126 225 136 T432 112 Q500 88 580 104V220H0" fill="#247166"/>
<path d="M0 212 Q120 188 266 170 T478 143 Q532 122 580 130V220H0" fill="#14534e"/>
<path d="M316 63q8 -5 16 3q6 -10 14 -8M355 42q6 -2 10 3q5 -8 11 -5" fill="none" stroke="#d0ede6" stroke-width="2"/>
</svg>
<div class="welcome">{{demo?'数据库实验提前到周四':greeting+'，今天有 '+data.todo+' 项待办'}}</div>
<div class="welcomeSub" v-if="demo">周三晚有组会。先核对课件，再检查时间是否够用。</div>
<div class="welcomeSub" v-else>{{today}} · 已完成 {{data.total-data.todo}} / {{data.total}} 项</div>
</section>
<div v-if="review.receipt" class="homeReceipt" role="status"><ico n="CheckCircle2"/>
<div class="grow"><b>日程确认回执 · {{review.receipt.ids.length}} 项</b>
<div>{{display(review.receipt.at)}} · 已写入日程 #{{review.receipt.ids.join('、#')}}</div></div>
<button @click="go('ActiveCenter','hours')">记录实际耗时</button></div>
<div class="homeFocus">
<section class="todayPanel">
<h2><ico n="ListChecks"/>今天要做 <span class="homeCount">{{pending.length}}</span></h2>
<p v-if="!pending.length">今天的日程和到期作业都已处理。</p>
<button v-for="e in pending.slice(0,4)" class="todayItem" @click="open(e)">
<b>{{display(e.start).slice(-5)}}</b><span class="grow">{{e.title}}</span><ico n="ChevronRight"/></button>
<button v-if="pending.length>4" @click="selected=today;filter='';$refs.week.scrollIntoView()">另有 {{pending.length-4}} 项，查看今天</button>
<div v-if="data.ddl" class="nextDue"><small>最近截止 · {{display(data.ddl.due)}}</small>
<b>{{data.ddl.course}} · {{data.ddl.title}}</b>
<p>还剩 {{countdown(data.ddl.due)}}</p></div>
<button v-if="demo" class="sourceLink" @click="go('Knowledge')"><ico n="BookOpen"/>查看相关课件页</button>
<button v-else @click="go('Assignments',data.ddl?.id)">查看学业任务</button>
</section>
<section class="reviewPanel">
<h2><ico n="CalendarClock"/>需要确认</h2>
<p class="sourceStamp">{{demo?'模拟课程':'Canvas'}} · {{canvasTime?'更新于 '+display(canvasTime):'暂无更新时间'}}{{canvasTime&&stale?' · 已过期':''}}</p>
<div v-for="item in review.changes.slice(0,2)" class="homeChange"><b>{{item.kind}}</b> {{item.reason}}</div>
<template v-if="review.moves.length">
<div class="homeMove" v-for="m in review.moves.slice(0,2)">
<b>{{m.title}}</b><span>{{m.reason}}</span>
<div><s>{{range(...m.old)}}</s> → <strong>{{range(m.start,m.end)}}</strong></div></div>
<p v-if="review.moves.length>2">另有 {{review.moves.length-2}} 项待核对</p>
</template>
<template v-else>
<button v-for="c in conflicts.slice(0,2)" class="todayItem" @click="go('Planner',c.id)">{{display(c.at)}} · {{c.text}}</button>
<p v-if="!conflicts.length&&!review.changes.length">{{review.enabled?'暂无需要调整的安排。':'主动建议已关闭。可在规则中选择需要检查的来源。'}}</p>
</template>
<p v-if="review.error">{{review.error}}</p>
<p v-if="review.total!=null">未来 14 天 · 当前方案缺口 {{review.total}} 分钟 · 确认后才写入</p>
<button class="primary" @click="go('ActiveCenter',review.enabled?'plan':null)">{{review.enabled?'核对调整方案':'查看主动建议'}} <ico n="ArrowRight"/></button>
</section>
</div>
<section class="timeline" ref="week"><div class="line wrap"><h2 class="grow">未来 7 天</h2>
<button v-for="(v,k) in labels" :aria-pressed="filter===k" :class="[k,{active:filter===k}]" @click="filter=filter===k?'':k"><i></i>{{v}}</button>
<button class="primary" @click="go('Planner','add')"><ico n="Plus"/>新建日程</button></div>
<div class="strip"><button v-for="day in days" :aria-pressed="selected===day.d" :class="{chosen:selected===day.d,current:day.d===today}" @click="selected=selected===day.d?'':day.d">
{{day.label}} <strong>{{+day.d.slice(-2)}}</strong><div><i v-for="k in [...new Set(day.items.map(e=>e.kind))]" :class="k"></i></div></button></div>
<div v-for="day in visible" class="day"><h3>{{day.label}} · {{day.d.slice(5)}}</h3>
<button v-for="e in day.items" class="line entry" @click="open(e)" :class="e.kind">
<b :class="{muted:e.done}">{{display(e.start).slice(-5)}}</b><span class="badge">{{labels[e.kind]}}</span>
<strong class="grow" :class="{done:e.done}">{{e.title}}</strong><small>{{e.detail}}</small>
<span v-if="e.done" class="done-badge"><ico n="Check"/>已完成</span><ico n="ChevronRight"/></button></div>
<div v-if="!visible.length" class="empty"><ico n="CalendarCheck2"/><h3>{{selected?'这一天':'未来七天'}}暂无{{filter?labels[filter]:''}}安排</h3>
<button v-if="!demo" @click="go('SettingsPage')">设置同步数据</button></div>
</section>
<section v-if="data.mail.length"><h2><ico n="Mail"/>任务相关邮件</h2>
<component :is="demo?'div':'button'" v-for="m in data.mail" class="todayItem" @click="!demo&&go('Mail',m.id)">
<b>{{m.matched?'标题匹配':'邮件待办'}}</b><span class="grow">{{m.subject||'（无主题）'}}</span>
<small>{{m.failed?'同步失败 · ':''}}{{m.synced?'更新于 '+display(m.synced):'更新时间未知'}}</small></component></section>
<div v-if="!demo" class="line wrap"><button @click="go('Journal')"><ico n="BookOpen"/>{{data.written?'继续写日记':'写日记'}}</button>
<button @click="go('Sports')">体育中心</button><button @click="go('Mail')">邮件中心</button></div>
</div>`})
