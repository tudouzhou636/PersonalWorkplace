app.component('SportsSettings',{emits:['saved','synced'],setup(props,{emit}){
  const state=ref(null),pairs=ref([]),names=ref(''),saving=ref(false),syncing=ref(false)
  function load(data){
    state.value=data
    pairs.value=Object.entries(data.aliases)
    names.value=data.follows.join('，')
  }
  onMounted(async()=>load(await api('sports/settings')))
  async function save(){
    if(saving.value)return
    const aliases=Object.fromEntries(pairs.value.map(([en,zh])=>[en.trim(),zh.trim()]))
    if(Object.keys(aliases).length!==pairs.value.length)return say('同一英文名只能填写一次')
    if(Object.entries(aliases).some(([en,zh])=>!en||!zh))return say('请填写完整的中英文名')
    saving.value=true
    try{
      load(await api('sports/settings','PUT',{aliases,sport_minutes:state.value.sport_minutes,
        follows:names.value.split(/[,，\n、]/)}))
      say('体育设置已保存')
      emit('saved')
    }finally{saving.value=false}
  }
  async function sync(){
    syncing.value=true
    try{
      const result=await api('sports/sync','POST')
      if(result.busy)return say('后台正在同步，请稍后再试')
      state.value.sync=result.sync
      say(result.sync.every(r=>r.ok)?'赛事同步完成':'部分赛事同步失败，请查看同步状态')
      emit('synced')
    }finally{syncing.value=false}
  }
  return {state,pairs,names,save,sync,saving,syncing,display}
},template:`
<form v-if="state" class="sportSettings" @submit.prevent="save">
<div class="line wrap"><h2 class="grow">体育设置</h2>
<button type="button" :disabled="syncing||saving" @click="sync"><ico n="RefreshCw"/>{{syncing?'同步中…':'同步赛事'}}</button>
<button class="primary" :disabled="saving||syncing"><ico n="Check"/>{{saving?'保存中…':'保存设置'}}</button></div>
<div class="two">
<section><h2><ico n="Bell"/>赛前提醒</h2>
<label>比赛提前（分钟）<input type="number" min="0" max="1440" required v-model="state.sport_minutes"></label>
<p>适用于全部 F1 场次和关注球员的网球比赛。填 0 表示准时提醒。</p>
<p v-if="!state.notifications" class="red">通知已关闭，请在「工作台设置」启用 Windows 通知。</p></section>
<section><h2><ico n="Star"/>关注球员</h2>
<label>中文或英文名，用逗号分隔<textarea v-model="names" rows="2" placeholder="辛纳，郑钦文"></textarea></label>
<p>保存后可在「网球 → 我的关注」查看相关比赛。</p></section>
</div>
<section v-if="state.sync.length"><h2>赛事同步状态</h2>
<p v-for="r in state.sync" :key="r.source" :class="{red:!r.ok}">{{r.source}} · {{display(r.at)}} · {{r.info}}</p></section>
<section><div class="line"><h2 class="grow">球员别名</h2><button type="button" @click="pairs.unshift(['',''])"><ico n="Plus"/>添加别名</button></div>
<p>填写英文全名和中文名，保存后即可用中文检索和关注球员。</p>
<div class="line" v-for="(pair,i) in pairs" :key="i"><input required v-model="pair[0]" placeholder="英文名"><input required v-model="pair[1]" placeholder="中文名"><button type="button" @click="pairs.splice(i,1)" title="删除别名"><ico n="Trash2"/></button></div>
</section>
<button class="primary" :disabled="saving||syncing">保存设置</button>
</form>`})

app.component('Sports',{setup(){
  const tab=ref(jump.value==='tennis'?'网球':'F1'),f1=ref({events:[]})
  const query=reactive({preset:'',q:'',tour:'',rank:0,tiers:[],singles:false,main:false,state:''})
  const games=ref([]),total=ref(0),busy=ref(false)
  const upcoming=computed(()=>f1.value.events.find(x=>x.id===f1.value.next))
  let seq=0,timer
  async function search(more=false){
    const ticket=++seq
    busy.value=true
    try{
      const res=await api('sports/tennis?'+new URLSearchParams({...query,offset:more?games.value.length:0}))
      if(ticket!==seq)return
      games.value=more?games.value.concat(res.items):res.items;total.value=res.total
    }finally{if(ticket===seq)busy.value=false}
  }
  watch(query,()=>{seq++;clearTimeout(timer);timer=setTimeout(()=>search().catch(e=>say(e.message)),160)})
  async function reloadSports(){
    f1.value=await api('sports/f1')
    await search()
  }
  let poll
  onMounted(async()=>{
    poll=setInterval(async()=>{
      try{
        if(tab.value==='F1')f1.value=await api('sports/f1')
        else if(tab.value==='网球'&&!busy.value&&games.value.length<=60)await search()
      }catch(e){say(e.message)}
    },60000)
    await reloadSports()
  })
  onUnmounted(()=>{clearTimeout(timer);clearInterval(poll)})
  const states={Scheduled:'未开赛',Live:'进行中',Final:'已完赛',Retired:'退赛',Walkover:'弃权'}
  return {tab,f1,query,games,total,search,reloadSports,display,states,upcoming,busy,countdown}
},template:`
<div class="line"><button v-for="s in ['F1','网球','设置']" :class="{active:s===tab}" @click="tab=s">{{s}}</button><div class="grow"></div><small>北京时间 · Asia/Shanghai</small></div>
<template v-if="tab==='F1'">
<section v-if="upcoming" class="next"><p>下一场 · {{countdown(upcoming.start)}}</p><h2>{{upcoming.race}} · {{upcoming.session}}</h2>{{display(upcoming.start)}}</section>
<section><h2>本赛季赛程</h2><p v-if="!f1.events.length">暂无赛程，可在「设置」中同步赛事。</p>
<div class="line race" :class="{highlight:e.id===f1.next}" v-for="e in f1.events"><b>{{display(e.start)}}</b><span class="grow">{{e.race}}</span>{{e.session}}</div></section></template>
<template v-else-if="tab==='网球'">
<section>
<div class="line wrap"><input class="grow" type="search" v-model="query.q" placeholder="搜索球员 · 中文或英文">
<select v-model="query.tour"><option value="">全部巡回赛</option><option>ATP</option><option>WTA</option></select>
<select v-model="query.rank"><option :value="0">所有轮次</option><option :value="2">16 强及以后</option><option :value="3">八强及以后</option><option :value="4">半决赛起</option><option :value="5">决赛</option></select></div>
<div class="line wrap"><button v-for="(s,k) in {'':'全部比赛',follow:'我的关注',focus:'焦点大战',today:'今日正赛'}" :class="{active:query.preset===k}" @click="query.preset=k">{{s}}</button>
<label><input type="checkbox" v-model="query.singles">隐藏双打</label><label><input type="checkbox" v-model="query.main">隐藏资格赛</label></div>
<div class="line wrap"><label v-for="tier in ['Grand Slam','1000','500','250','其他']"><input type="checkbox" v-model="query.tiers" :value="tier">{{tier==='Grand Slam'?'大满贯':tier}}</label></div>
<p v-if="query.preset==='focus'">正赛八强起，或两边都是前 16 号种子。</p>
</section>
<div class="line"><button v-for="(s,k) in {'':'全部',future:'未开赛 / 进行中',done:'已完赛赛果'}" :class="{active:k===query.state}" @click="query.state=k">{{s}}</button><div class="grow"></div><small>{{total}} 场</small></div>
<section v-if="!games.length" class="empty">{{busy?'正在读取…':'没有匹配的比赛，可调整条件或在设置中同步。'}}</section>
<div class="matchgrid"><section v-for="g in games" :key="g.match_id">
<div class="line"><b>{{g.tour}}</b><span class="grow">{{g.tournament_name}}</span><small :class="{red:g.status==='Live'}">{{states[g.status]}}</small></div>
<p>{{display(g.start_timestamp)}} · {{g.tier}} · {{g.draw==='Singles'?'单打':'双打'}} · {{g.round}}</p>
<div class="line side" v-for="n in [1,2]" :class="{winner:g.winner_side===n}"><span class="grow">{{g['p'+n+'_name']}} <small v-if="g['p'+n+'_seed']">[{{g['p'+n+'_seed']}}]</small> {{g.winner_side===n?'✓':''}}</span>
<span class="score" v-for="s in g.set_scores">{{s[n-1]??'–'}}<sup>{{s[n+1]}}</sup></span></div>
</section></div><button v-if="games.length<total" :disabled="busy" @click="search(true)">加载更多</button></template>
<keep-alive><sports-settings v-if="tab==='设置'" @saved="search()" @synced="reloadSports"/></keep-alive>`})
