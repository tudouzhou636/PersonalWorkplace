app.component('SettingsPage',{setup(){
  const state=ref(null)
  async function load(data){
    state.value=data||await api('settings')
  }
  async function save(checkCanvas=true){
    const changed=state.value.config.canvas_token && state.value.config.canvas_token!=='••••••••'
    await load(await api('settings/workspace','PUT',state.value.config))
    if(checkCanvas && changed){
      syncing.value=true
      say('设置已保存，正在同步 Canvas…')
      try{say(await api('ddl/sync','POST'))}
      finally{syncing.value=false;state.value.sync=(await api('settings')).sync}
    }else say('设置已保存')
  }
  const syncing=ref(false)
  async function sync(){
    syncing.value=true
    try{
      await save(false)
      const result=await api('sync','POST')
      if(!result.busy)state.value.sync=result.sync
      say(result.busy?'后台正在同步，请稍后查看': '同步结束，请查看各项状态')
    }finally{syncing.value=false}
  }
  onMounted(()=>load())
  return {state,save,display,sync,syncing}
},template:`
<form v-if="state" @submit.prevent="!syncing && save()">
<div class="line"><span class="muted grow">数据目录 · {{state.path}}</span><button class="primary"><ico n="Check"/>保存设置</button></div>
<div class="two">
<section><h2><ico n="GraduationCap"/>Canvas 学业</h2>
<label>Canvas URL<input type="url" required v-model.trim="state.config.canvas_url"></label>
<label>访问令牌<input type="password" autocomplete="off" placeholder="Personal Access Token" v-model.trim="state.config.canvas_token"></label>
<p>密钥保存在本机 config.json 中，请妥善保管数据目录。</p></section>
<section><h2><ico n="Sparkles"/>AI 助手</h2>
<label>Base URL<input type="url" required v-model.trim="state.config.llm_url"></label>
<div class="two"><label>API Key<input type="password" autocomplete="off" v-model.trim="state.config.llm_key"></label>
<label>模型名称<input required v-model.trim="state.config.model"></label></div>
<label><input type="checkbox" v-model="state.config.ai_briefing" aria-describedby="briefingConsent">用此模型生成早间简报并排列优先级</label>
<div id="briefingConsent">
<p>新用户默认在本机整理，与聊天共享分开设置。升级保留原开关，旧版可能已默认勾选，请核对。</p>
<p>勾选并保存后，每日首次生成、手动更新或补做旧版总结时，会向上方模型发送以下资料，<strong>可能产生 API 费用</strong>。</p>
<ul>
<li>昨日日记节选（最多 4,000 字符）、昨日日程与完成状态（最多 40 项）。</li>
<li>昨日邮件的主题、摘要和处理状态（最多 16 封），昨日统计及截止作业（共最多 24 项）。</li>
<li>今日待办及跟进项（共最多 50 项），含日程时间与地点、作业与课程、日记待办和待办邮件摘要。</li>
</ul>
<p>关闭并保存后，新简报和更新仅在本机整理。已发送的资料无法撤回。</p>
</div></section>
</div>
<section><h2><ico n="Bell"/>同步与提醒</h2>
<button type="button" :disabled="syncing" @click="sync"><ico n="RefreshCw"/>{{syncing?'同步中…':'立即同步所有数据'}}</button>
<p v-for="r in state.sync.filter(x=>x.source==='Canvas')"  :class="{red:!r.ok}">{{r.source}} · {{display(r.at)}} · {{r.info}}</p>
<div class="two">
<label>自动刷新间隔（分钟）<input type="number" min="5" max="1440" required v-model="state.config.interval"></label>
<label>DDL 提前（分钟）<input type="number" min="0" max="43200" required v-model="state.config.ddl_minutes"></label></div>
<label><input type="checkbox" v-model="state.config.notifications">启用 Windows 通知</label>
</section></form>`})
