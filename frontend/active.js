app.component('ActiveCenter',{
 setup(){
  const state=ref({}), form=ref({text:'',weekday:6,hour:19,quiet:22,resume:8,limit:3,mail:false,materials:false,memory:false,notify:false})
  const preview=ref(null), draft=ref(null), selected=ref([]), busy=ref(false), excerpt=ref(''), editing=ref(false)
  const example='每周日晚上七点检查下周作业，生成计划让我确认'
  const days='一二三四五六日'
  const flags={mail:'现有邮箱主题与本地待办',memory:'授权学习偏好',materials:'已授权同课资料',notify:'桌面通知（隐藏内容）'}
  const groups=computed(()=>(state.value.items||[]).reduce((g,e)=>{(g[e.kind]??=[]).push(e);return g},{}))
  async function run(fn){
   if(busy.value)return
   busy.value=true
   try{await fn()}catch(e){say(e.message);draft.value=null;excerpt.value=''}finally{busy.value=false}
  }
  async function refresh(reset=false){
   state.value=await api('active')
   if(reset){
    if(state.value.rule)form.value={...state.value.rule}
    else Object.assign(form.value,{text:'',weekday:6,hour:19,quiet:22,resume:8,limit:3,mail:false,materials:false,memory:false,notify:false})
    editing.value=!state.value.enabled
   }
   draft.value=null;excerpt.value=''
  }
  watch(form,()=>preview.value=null,{deep:true})
  let timer
  onMounted(()=>{
   run(()=>refresh(true))
   timer=setInterval(()=>{
    if(!document.hidden&&!editing.value&&!draft.value)run(()=>refresh())
   },60000)
  })
  onUnmounted(()=>clearInterval(timer))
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
   weekly=w;selected.value=[];excerpt.value=''
   draft.value=await post('draft?weekly='+w)
   await nextTick()
   document.querySelector('.activeCenter .acDraft')?.scrollIntoView({block:'start'})
  }
  function log(a){run(async()=>{
   await post('hours',{obj:a.id,estimate:a.manual||null,actual:a.actual===''?null:a.actual})
   await plan(weekly)
  })}
  function confirm(){run(async()=>{
   const res=await post('confirm',{token:draft.value.token,selected:selected.value})
   await refresh();say('已核实日程 #'+res.ids.join('、'))
  })}
  function cite(h){run(async()=>{excerpt.value=(await api('indexes/'+h.id+'/'+h.rev+'/'+h.seq)).excerpt})}
  return {state,form,preview,draft,selected,busy,excerpt,editing,example,days,flags,groups,run,refresh,control,test,respond,plan,log,confirm,cite,display,go}
 },
 template:`<div class="activeCenter">
 <section>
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
 <section v-if="state.report"><h2>本周回顾</h2>
 <b>计划 {{state.report.total}} 项　完成 {{state.report.done}} 项　逾时未完成 {{state.report.late}} 项　截止延期 {{state.report.delayed}} 次</b>
 <p>本周日程按开始日统计，完成标记不代表实际用时。Canvas {{state.report.fresh?display(state.report.fresh):'等待首次同步'}} · 未完成 {{state.report.coverage}} 项，日期未知 {{state.report.missing}} 项</p>
 <p>下周到期 {{state.report.next}} 项 {{state.report.first?' · 建议先安排 '+state.report.first:''}}</p>
 <div class="acRow"><button class="primary" @click="run(()=>plan(false))">检查风险与重排</button><button @click="run(()=>plan(true))">生成下周计划</button></div></section>
 <section class="acDraft" v-if="draft"><h2>未来 14 天 · 分配后缺口 {{draft.total}} 分钟</h2>
 <p>按截止顺序分配共享空档，间隔 10 分钟，截止前留 30 分钟。已完成次数不抵扣预计用时，实际投入请手填累计分钟。每日上限 {{draft.prefs.daily||180}} 分钟，每段最多 {{draft.prefs.block||45}} 分钟，{{draft.prefs.start_at||'09:00'}}–{{draft.prefs.stop_at||'22:00'}}，{{draft.prefs.weekends===false?'跳过周末':'含周末'}}。</p>
 <b v-if="draft.stale">等待有效同步，暂不可确认</b>
 <div v-for="a in draft.risks" class="acSoft"><b>{{a.course}} · {{a.title}} · {{a.due?display(a.due):'日期未知'}}</b>
 <p>{{a.basis}} {{a.estimate}} 分钟 · 剩余 {{a.remaining}} · 有效已排 {{a.arranged}} · 可补 {{a.free}} · 缺口 {{a.gap}} {{a.gap?'（建议核对剩余工作或调整偏好）':'（预计可覆盖）'}} · 完成 {{a.completed}} 段，未知 {{a.unknown}} 段</p>
 <div class="acRow"><label>估计 <input type="number" v-model.number="a.manual"></label><label>实际 <input type="number" v-model.number="a.actual" placeholder="未知"></label><button @click="log(a)">保存并重算</button>
 <button v-for="h in a.refs" @click="cite(h)">{{h.name}} · {{h.locator}}</button></div></div>
 <details v-if="draft.finished.length"><summary>补录已完成或已提交作业的实际分钟</summary>
 <div v-for="a in draft.finished" class="acRow">{{a.course}} · {{a.title}}<input type="number" v-model.number="a.actual" placeholder="未知"><button @click="log(a)">保存并重算</button></div></details>
 <p v-if="excerpt">{{excerpt}}</p>
 <label style="display:block" v-for="(p,i) in draft.plan"><input type="checkbox" v-model="selected" :value="i"> {{p.title}} · {{p.move?'移动 #'+p.move+' '+display(p.old[0])+'–'+display(p.old[1]):'新增'}} → {{display(p.start)}}–{{display(p.end)}}</label>
 <button class="primary" :disabled="busy||!selected.length||draft.stale" @click="confirm">确认选中 {{selected.length}} 项</button></section>
 <section><h2>待查看与可撤销 · {{state.items.length}}</h2><p>静音类别 {{state.mute.join('、')||'无'}}。非邮件采纳只记录决定，日程需另行确认。</p>
 <details v-for="(events,kind) in groups" open><summary>{{kind}} · {{events.length}}</summary>
 <div v-for="e in events" class="acSoft"><small>{{display(e.at)}}</small> {{e.reason}}
 <div class="acRow"><button v-if="e.source==='每周'||e.source==='Canvas'" @click="run(()=>plan(e.source==='每周'))">查看调整</button>
 <button v-else @click="go(e.source==='邮件'?'Mail':e.source==='日程'?'Planner':'WorkspaceChat')">查看来源</button>
 <button v-if="e.status==='已采纳'" @click="respond(e,'undo')">撤销待办</button>
 <template v-else><button @click="respond(e,'accept')">{{kind==='邮件待办'?'设为本地待办':'采纳'}}</button>
 <button @click="respond(e,'later')">一小时后</button><button @click="respond(e,'ignore')">忽略</button><button @click="respond(e,'mute')">静音此类</button></template></div></div></details></section>
 </template>
 <section><details><summary>处理历史 · 最近 30 条</summary><p v-for="e in state.history">{{display(e.at)}} · {{e.source}} · {{e.kind}} · {{e.status}}</p></details></section>
 </div>`
})
