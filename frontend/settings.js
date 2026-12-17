app.component('SettingsPage',{setup(){
  const state=ref(null), pairs=ref([]), names=ref('')
  async function load(data){
    state.value=data||await api('settings')
    pairs.value=Object.entries(state.value.aliases)
    names.value=state.value.config.follows.join('，')
  }
  async function save(checkCanvas=true){
    const changed=state.value.config.canvas_token && state.value.config.canvas_token!=='••••••••'
    const config={...state.value.config,follows:names.value.split(/[,，\n、]/)}
    await load(await api('settings','PUT',{config,aliases:Object.fromEntries(pairs.value)}))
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
  return {state,names,pairs,save,display,sync,syncing}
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
<label>模型名称<input required v-model.trim="state.config.model"></label></div></section>
<section><h2><ico n="Bell"/>同步与提醒</h2>
<button type="button" :disabled="syncing" @click="sync"><ico n="RefreshCw"/>{{syncing?'同步中…':'立即同步所有数据'}}</button>
<p v-for="r in state.sync" :class="{red:!r.ok}">{{r.source}} · {{display(r.at)}} · {{r.info}}</p>
<label>自动刷新间隔（分钟）<input type="number" min="5" max="1440" required v-model="state.config.interval"></label>
<label><input type="checkbox" v-model="state.config.notifications">启用 Windows 通知</label>
<div class="two"><label>DDL 提前（分钟）<input type="number" min="0" max="43200" required v-model="state.config.ddl_minutes"></label>
<label>比赛提前（分钟）<input type="number" min="0" max="1440" required v-model="state.config.sport_minutes"></label></div>
</section>
<section><h2><ico n="Star"/>关注球员</h2><label>中文或英文名，用逗号分隔<textarea v-model="names" rows="3" placeholder="辛纳，郑钦文"></textarea></label>
<p>在体育中心查看「我的关注」，开启通知后可接收赛前提醒。</p></section>
</div>
<section><h2>球员别名 <button type="button" @click="pairs.unshift(['',''])">＋ 添加</button></h2>
<div class="line" v-for="(pair,i) in pairs" :key="i"><input required v-model="pair[0]" placeholder="英文名"><input required v-model="pair[1]" placeholder="中文名"><button type="button" @click="pairs.splice(i,1)" title="删除"><ico n="Trash2"/></button></div></section>
<button class="primary">保存设置</button></form>`})
