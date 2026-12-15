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
  let poll
  onMounted(async()=>{
    poll=setInterval(async()=>{
      try{
        if(tab.value==='F1')f1.value=await api('sports/f1')
        else if(!busy.value&&games.value.length<=60)await search()
      }catch(e){say(e.message)}
    },60000)
    f1.value=await api('sports/f1');await search()
  })
  onUnmounted(()=>{clearTimeout(timer);clearInterval(poll)})
  const states={Scheduled:'未开赛',Live:'进行中',Final:'已完赛',Retired:'退赛',Walkover:'弃权'}
  return {tab,f1,query,games,total,search,display,states,upcoming,busy,countdown}
},template:`
<div class="line"><button v-for="s in ['F1','网球']" :class="{active:s===tab}" @click="tab=s">{{s}}</button><div class="grow"></div><small>北京时间 · Asia/Shanghai</small></div>
<template v-if="tab==='F1'">
<section v-if="upcoming" class="next"><p>下一场 · {{countdown(upcoming.start)}}</p><h2>{{upcoming.race}} · {{upcoming.session}}</h2>{{display(upcoming.start)}}</section>
<section><h2>本赛季赛程</h2><p v-if="!f1.events.length">暂无赛程，可前往设置同步。</p>
<div class="line race" :class="{highlight:e.id===f1.next}" v-for="e in f1.events"><b>{{display(e.start)}}</b><span class="grow">{{e.race}}</span>{{e.session}}</div></section></template>
<template v-else>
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
</section></div><button v-if="games.length<total" :disabled="busy" @click="search(true)">加载更多</button></template>`})
