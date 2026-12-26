app.component('ActiveCenter',{
 setup(){
  const state=ref({}), form=ref({text:'',weekday:6,hour:19,quiet:22,resume:8,limit:3,mail:false,materials:false,memory:false,notify:false})
  const preview=ref(null), draft=ref(null), selected=ref([]), busy=ref(false), excerpt=ref(''), editing=ref(false)
  const error=ref(''),receipt=ref(),meeting=ref(''),saved=ref(''),panel=ref()
  const entry=jump.value
  let alive=true
  const example='每周日晚上七点检查下周作业，生成计划让我确认'
  const days='一二三四五六日'
  const flags={mail:'现有邮箱主题与本地待办',memory:'授权学习偏好',materials:'已授权同课资料',notify:'桌面通知（隐藏内容）'}
  const groups=computed(()=>(state.value.items||[]).reduce((g,e)=>{(g[e.kind]??=[]).push(e);return g},{}))
  async function run(fn){
   if(busy.value)return
   busy.value=true;error.value='';saved.value=''
   try{await fn()}catch(e){
    if(alive){
     error.value=e.message;draft.value=null;excerpt.value='';selected.value=[]
     await nextTick()
     if(alive)document.querySelector('.activeCenter [role=alert]')?.focus()
    }
   }finally{busy.value=false}
  }
  async function refresh(reset=false){
   state.value=await api('active')
   if(reset){
    if(state.value.rule)form.value={...state.value.rule}
    else Object.assign(form.value,{text:'',weekday:6,hour:19,quiet:22,resume:8,limit:3,mail:false,materials:false,memory:false,notify:false})
    editing.value=!state.value.enabled
   }
   draft.value=null;excerpt.value='';selected.value=[];meeting.value=''
  }
  watch(form,()=>preview.value=null,{deep:true})
  let timer
  onMounted(()=>{
   run(async()=>{
    await refresh(true)
    if(alive&&state.value.enabled&&(demo||entry==='plan'||entry==='hours'))await plan(false)
   })
   timer=setInterval(()=>{
    if(!document.hidden&&!editing.value&&!draft.value&&!error.value)run(()=>refresh())
   },60000)
  })
  onUnmounted(()=>{alive=false;clearInterval(timer);selected.value=[];excerpt.value='';draft.value=null})
  const post=(path,data)=>api('active/'+path,'POST',data)
  function control(action){run(async()=>{
   await post('rule/'+action+(action==='enable'?'?token='+preview.value.token:''))
   preview.value=null
   await refresh(true)
  })}
  function test(){run(async()=>{preview.value=await post('preview',form.value)})}
  function respond(e,a){run(async()=>{await post('item/'+e.key+'/'+a);await refresh()})}
  let weekly=false
  async function plan(w){
   if(!alive)return
   weekly=w;selected.value=[];excerpt.value='';meeting.value=''
   const result=await post('draft?weekly='+w)
   if(!alive)return
   draft.value=result
   await nextTick()
   if(alive)panel.value?.focus()
  }
  function log(a){run(async()=>{
   await post('hours',{obj:a.id,estimate:a.manual||null,actual:a.actual===''?null:a.actual})
   await plan(weekly)
   saved.value=a.title+' · 已保存，累计实际用时 '+(a.actual==null||a.actual===''?'未知':a.actual+' 分钟')
  })}
  function addMeeting(){run(async()=>{
   const result=await api('demo/meeting','POST',{token:draft.value.token})
   meeting.value='临时会议已加入日程 · '+range(result.start,result.end)+'。当前仍是旧方案，可尝试确认以验证冲突保护。'
  })}
  function confirm(){run(async()=>{
   const chosen=selected.value.map(i=>draft.value.plan[i])
   let res
   try{res=await post('confirm',{token:draft.value.token,selected:selected.value})}
   catch(e){
    if(e.status===409)throw Error('日程、作业或授权已变化，旧方案未写入。请重新规划并核对时段。')
    throw Error('未取得确认结果，请回到工作台核对回执和日程。')
   }
   if(!alive)return
   receipt.value={ids:res.ids,chosen}
   draft.value=null;selected.value=[];excerpt.value=''
   await refresh()
   await nextTick()
   if(alive)document.querySelector('.activeCenter .homeReceipt')?.focus()
  })}
  function cite(h){run(async()=>{const item=await api('indexes/'+h.id+'/'+h.rev+'/'+h.seq);if(alive)excerpt.value=h.name+' · '+item.locator+' · '+item.excerpt})}
  function range(a,b){return display(a)+'–'+(dayOf(a)===dayOf(b)?display(b).slice(-5):display(b))}
  return {state,form,preview,draft,selected,busy,excerpt,editing,example,days,flags,groups,run,refresh,control,test,respond,plan,log,confirm,cite,display,go,
          demo,error,receipt,meeting,addMeeting,saved,panel,range}
 },
 template:`<div class="activeCenter">
 <div v-if="error" class="acAlert" role="alert" tabindex="-1">{{error}}
 <button v-if="state.enabled" :disabled="busy" @click="run(()=>plan(false))">重新规划</button></div>
 <div v-if="receipt" class="homeReceipt" tabindex="-1" role="status">
 <div class="grow"><b>确认回执 · 已写入 {{receipt.ids.length}} 项</b>
 <div v-for="(p,i) in receipt.chosen">#{{receipt.ids[i]}} · {{p.title}} · {{range(p.start,p.end)}}</div></div>
 <button @click="go('Home')">返回工作台</button>
 <button :disabled="busy" @click="run(()=>plan(false))">记录实际耗时</button></div>
 <section v-if="!demo">
 <div class="acRow"><h3>本地规则 · {{state.enabled?'运行中':'已关闭'}}</h3>
 <button @click="editing=!editing">{{editing?'收起':'编辑规则'}}</button>
 <button v-if="state.enabled" @click="control('pause')">暂停</button>
 <button v-if="state.rule" @click="control('delete')">删除规则</button>
 <button @click="run(()=>refresh(true))">刷新</button></div>
 <p>仅在工作台运行时检查。使用北京时间，不调用模型。重新启用将清除静音并重建基线。</p>
 <div v-if="editing">
 <input style="width:100%" aria-label="规则文字" v-model.trim="form.text" :placeholder="example">
 <div class="acRow"><button @click="form.text=example">填入示例</button>
 <label>每周 <select :disabled="!!form.text" v-model="form.weekday"><option v-for="(d,i) in days" :value="i">{{d}}</option></select></label>
 <label>整点 <input type="number" :disabled="!!form.text" v-model.number="form.hour"></label>清空文字可用表单</div>
 <div class="acRow"><label v-for="(name,key) in flags"><input type="checkbox" v-model="form[key]">{{name}}</label></div>
 <div class="acRow"><label>免打扰 <input type="number" v-model.number="form.quiet"> 至 <input type="number" v-model.number="form.resume"> 时</label>
 <label>每日最多 <input type="number" v-model.number="form.limit"> 次</label>
 <button class="primary" @click="test">试运行并预览</button></div>
 <div v-if="preview" class="acSoft">
 <b>每周{{days[preview.rule.weekday]}} {{preview.rule.hour}}:00 · 下周未完成作业</b>
 <p>模拟下次触发 {{preview.next}}。同步后检查当前 Canvas、日程与任务变化，每分钟合并检查，通知间隔至少一小时。{{preview.action}}</p>
 <p>免打扰 {{preview.rule.quiet}}–{{preview.rule.resume}} 时 · 上限 {{preview.rule.limit}} · 邮箱编号 {{preview.accounts.join('、')||'无'}}</p>
 <span v-for="(name,key) in flags">{{name}} {{preview.rule[key]?'开':'关'}}　</span>
 <button class="primary" @click="control('enable')">确认启用</button></div></div></section>
 <template v-if="state.enabled">
 <section v-if="state.report&&!demo"><h2>本周回顾</h2>
 <b>计划 {{state.report.total}} 项　完成 {{state.report.done}} 项　逾时未完成 {{state.report.late}} 项　截止延期 {{state.report.delayed}} 次</b>
 <p>本周日程按开始日统计，完成标记不代表实际用时。Canvas {{state.report.fresh?display(state.report.fresh):'等待首次同步'}} · 未完成 {{state.report.coverage}} 项，日期未知 {{state.report.missing}} 项</p>
 <p>下周到期 {{state.report.next}} 项 {{state.report.first?' · 建议先安排 '+state.report.first:''}}</p>
 <div class="acRow"><button class="primary" @click="run(()=>plan(false))">检查风险与重排</button><button @click="run(()=>plan(true))">生成下周计划</button></div></section>
 <section class="acDraft" ref="panel" tabindex="-1" v-if="draft"><h2>未来 14 天 · 当前方案缺口 {{draft.total}} 分钟</h2>
 <p>{{demo?'模拟课程':'Canvas'}} · {{draft.fresh?'更新于 '+display(draft.fresh):'等待同步'}} · 北京时间</p>
 <p v-if="saved" role="status" class="acSaved">{{saved}}</p>
 <p>优先安排临近截止的作业，有缺口时尝试调整顺序。间隔 10 分钟，截止前留 30 分钟。已完成次数不抵扣预计用时，实际投入请手填累计分钟。每日上限 {{draft.prefs.daily||180}} 分钟，每段最多 {{draft.prefs.block||45}} 分钟，{{draft.prefs.start_at||'09:00'}}–{{draft.prefs.stop_at||'22:00'}}，{{draft.prefs.weekends===false?'跳过周末':'含周末'}}。</p>
 <b v-if="draft.stale">等待有效同步，暂不可确认</b>
 <div v-for="a in draft.risks" class="acSoft"><b>{{a.course}} · {{a.title}} · {{a.due?display(a.due):'日期未知'}}</b>
 <p>{{a.basis}} {{a.estimate}} 分钟 · 剩余 {{a.remaining}} · 有效已排 {{a.arranged}} · 可补 {{a.free}} · 缺口 {{a.gap}} {{a.gap?'（建议核对剩余工作或调整偏好）':'（预计可覆盖）'}} · 完成 {{a.completed}} 段，未知 {{a.unknown}} 段</p>
 <div class="acRow"><label>估计（分钟）<input type="number" min="15" max="1440" v-model.number="a.manual"></label><label>实际（分钟）<input type="number" min="0" max="10000" v-model.number="a.actual" placeholder="未知"></label><button :disabled="busy" @click="log(a)">保存并重算</button>
 <button v-for="h in a.refs" @click="cite(h)">{{h.name}} · {{h.locator}}</button>
 <button v-if="demo" @click="go('Knowledge')">查看相关课件页</button></div></div>
 <details v-if="draft.finished.length"><summary>补录已完成或已提交作业的实际分钟</summary>
 <div v-for="a in draft.finished" class="acRow">{{a.course}} · {{a.title}}<input type="number" v-model.number="a.actual" placeholder="未知"><button @click="log(a)">保存并重算</button></div></details>
 <p v-if="excerpt">{{excerpt}}</p>
 <h3 v-if="draft.plan.length">勾选要写入日程的时段</h3><p v-else>当前方案暂无可写入的调整。</p>
 <label class="acChoice" v-for="(p,i) in draft.plan" :key="draft.token+i">
 <input type="checkbox" :disabled="busy" v-model="selected" :value="i">
 <span><b>{{p.title}}</b> · {{p.reason||'新增学习时段'}}<br>
 <template v-if="p.move"><s>{{range(...p.old)}}</s> → </template><strong>{{range(p.start,p.end)}}</strong></span></label>
 <p v-if="meeting" class="acAlert" role="status">{{meeting}}</p>
 <div class="acRow"><button class="primary" :disabled="busy||!selected.length||draft.stale" @click="confirm">确认选中 {{selected.length}} 项</button>
 <button v-if="demo&&draft.plan.length" :disabled="busy||!!meeting" @click="addMeeting">插入临时会议</button>
 <button v-if="demo" :disabled="busy" @click="run(()=>plan(false))">重新规划</button></div>
 <p v-if="demo&&draft.plan.length&&!meeting">可先插入临时会议占用第一段时间，再确认旧方案，检查是否阻止写入。</p></section>
 <section v-if="!demo"><h2>待查看与可撤销 · {{state.items.length}}</h2><p>静音类别 {{state.mute.join('、')||'无'}}。非邮件采纳只记录决定，日程需另行确认。</p>
 <details v-for="(events,kind) in groups" open><summary>{{kind}} · {{events.length}}</summary>
 <div v-for="e in events" class="acSoft"><small>{{display(e.at)}}</small> {{e.reason}}
 <div class="acRow"><button v-if="e.source==='每周'||e.source==='Canvas'" @click="run(()=>plan(e.source==='每周'))">查看调整</button>
 <button v-else @click="go(e.source==='邮件'?'Mail':e.source==='日程'?'Planner':'WorkspaceChat')">查看来源</button>
 <button v-if="e.status==='已采纳'" @click="respond(e,'undo')">撤销待办</button>
 <template v-else><button @click="respond(e,'accept')">{{kind==='邮件待办'?'设为本地待办':'采纳'}}</button>
 <button @click="respond(e,'later')">一小时后</button><button @click="respond(e,'ignore')">忽略</button><button @click="respond(e,'mute')">静音此类</button></template></div></div></details></section>
 </template>
 <section v-if="!demo"><details><summary>处理历史 · 最近 30 条</summary><p v-for="e in state.history">{{display(e.at)}} · {{e.source}} · {{e.kind}} · {{e.status}}</p></details></section>
 </div>`
})
