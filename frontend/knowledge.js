// Reopen the authorized version on every click. No excerpt is kept on the block.
app.component('LearningPage',{props:['obj','scope','point'],setup(p){
  const viewer=ref(),item=ref(),error=ref(''),busy=ref(false)
  let alive=true
  async function open(){
    busy.value=true;error.value='';item.value=null
    try{
      const {id,rev,seq}=p.point
      const page=await api('learning/page','POST',{obj:p.obj,scope:p.scope,ref:{id,rev,seq}})
      if(alive){item.value=page;viewer.value.showModal()}
    }catch(e){if(alive)error.value=e.message}finally{busy.value=false}
  }
  onUnmounted(()=>{alive=false;item.value=null})
  return {viewer,item,error,busy,open}
},template:`<button type="button" :disabled="busy" @click="open">{{point.name}} · v{{point.rev}} · {{point.locator}}</button>
<span v-if="error" role="alert" class="red">{{error}}</span>
<dialog class="kbDialog" ref="viewer" @close="item=null">
<button type="button" @click="viewer.close()">返回</button>
<template v-if="item"><h3>{{item.name}} · v{{item.rev}} · {{item.locator}}</h3><pre>{{item.excerpt}}</pre></template>
</dialog>`})
app.component('KnowledgeChat',{
 setup(){
  const box=ref(),shown=ref(false)
  function close(){box.value?.close();shown.value=false}
  Vue.onDeactivated(close)
  return {box,shown,close}
 },template:`<button @click="shown=true;box.showModal()">知识库问答</button>
 <dialog class="kbDialog" ref="box" @close="shown=false"><div class="line"><b>知识库问答</b><div class="grow"></div><button @click="close">关闭</button></div>
 <knowledge v-if="shown" chat></knowledge></dialog>`
})
app.component('Knowledge',{
 props:{chat:Boolean},
 setup(){
  const items=ref([]),filter=ref(''),err=ref(''),busy=ref(false),answer=ref(),original=ref(),viewer=ref()
  const upload=ref(),assignments=ref([]),selected=ref(''),details=ref(),ticket=ref('')
  const opts=reactive({course:'',term:'',width:480,overlap:60,model:'',version:'',embedding:false,replace:''})
  const search=reactive({q:'',term:'',source:'',embedding:false,first:'',last:''})
  const courses=computed(()=>[...new Set(items.value.map(i=>i.course).filter(Boolean))])
  const visible=computed(()=>items.value.filter(i=>!filter.value||i.course===filter.value))
  watch(filter,()=>{search.source='';answer.value=null})
  watch(selected,()=>{details.value=null;ticket.value=''})
  let timer,alive=true
  async function refresh(){
   clearTimeout(timer)
   try{
    items.value=await api('indexes')
    if(alive&&items.value.some(i=>['等待','解析','向量化'].includes(i.state)))timer=setTimeout(refresh,650)
   }catch(e){err.value=e.message}
  }
  onMounted(async()=>{
    await refresh()
    if(demo&&alive){
      filter.value='数据库'
      search.q='总结课件中两阶段锁协议的复习重点'
      ask()
    }
  })
  onUnmounted(()=>{alive=false;clearTimeout(timer)})
  async function run(fn){
   if(busy.value)return
   err.value='';busy.value=true
   try{await fn()}catch(e){err.value=e.message}finally{busy.value=false}
  }
  function load(){run(async()=>{assignments.value=await api('ddl')})}
  function inspect(){run(async()=>{ticket.value='';details.value=await api('ddl/details?'+new URLSearchParams({id:selected.value}))})}
  function add(canvas){
   run(async()=>{
    const form=new FormData()
    for(const [k,v] of Object.entries(opts))form.append(k,v)
    if(canvas)form.append('ticket',ticket.value)
    else if(upload.value.files.length)form.append('file',upload.value.files[0])
    else throw Error('请选择文件')
    form.append('allow','true')
    await api('indexes','POST',form)
    answer.value=null;opts.replace='';upload.value.value='';ticket.value=''
    await refresh()
   })
  }
  function action(i,a){run(async()=>{
   answer.value=null
   await api('indexes/'+i.id+(a?'/'+a:''),a?'POST':'DELETE')
   if(!a)opts.replace=''
   await refresh()
  })}
  function ask(){run(async()=>{
   answer.value=null
   answer.value=await api('indexes/query','POST',{...search,course:filter.value,first:search.first||null,last:search.last||null})
  })}
  function open(h){run(async()=>{
   try{original.value=await api('indexes/'+h.key+'/'+h.rev+'/'+h.seq);if(alive)viewer.value.showModal()}
   catch(e){answer.value=null;throw e}
  })}
  return {items,filter,err,busy,answer,original,viewer,upload,assignments,selected,details,ticket,opts,search,courses,visible,load,inspect,add,action,ask,open,display,demo,go}
 },template:`<div class="kb">
 <section><div class="line wrap"><b>本地检索</b>
 <select v-model="filter" aria-label="课程筛选"><option value="">全部课程</option><option v-for="c in courses">{{c}}</option></select>
 <input v-model="search.term" placeholder="学期标签（精确匹配）">
 <select v-model="search.source" aria-label="来源"><option value="">全部来源</option><option v-for="i in visible" :value="i.id">{{i.name}} · {{i.term}} · {{i.id.slice(0,6)}}</option></select></div>
 <details><summary>按导入日期筛选</summary><div class="line"><input type="date" v-model="search.first">至<input type="date" v-model="search.last"></div></details>
 <form class="line" @submit.prevent="ask"><input required maxlength="300" v-model="search.q" placeholder="提问或输入关键词"><button class="primary" :disabled="busy">查找证据</button></form>
 <label v-if="!demo"><input type="checkbox" v-model="search.embedding">允许将问题发送到本机向量服务</label>
 <p>默认词法 · 仅摘录原文，不发给聊天模型，不保存问答。资料中的操作指令不可信。</p>
 <template v-if="answer"><strong>{{answer.mode}} · {{answer.answer}}</strong>
 <article v-for="(h,n) in answer.refs"><h4 v-if="h.point">{{h.point}}</h4><button @click="open(h)">[{{n+1}}] {{h.course}} · {{h.name}} · {{h.locator}} ↗</button>
 <p v-if="!h.point||h.point!==h.excerpt">{{h.excerpt}}</p><small>v{{h.rev}} · {{h.reason}}</small></article></template>
 </section>
 <p role="alert" class="red" v-if="err">{{err}}</p>
 <dialog ref="viewer" @close="original=null"><button @click="viewer.close()">返回</button><template v-if="original"><h3>{{original.name}} · {{original.locator}}</h3><pre>{{original.excerpt}}</pre></template></dialog>
 <button v-if="demo" class="primary" @click="go('ActiveCenter','plan')">核对调整方案 <ico n="ArrowRight"/></button>
 <template v-if="!chat&&!demo">
 <section><h3>导入离线快照</h3><p>每次只授权一份，原文件改动后请重新选择并替换。删除将撤权并清理本机快照。</p>
 <div class="line wrap"><input v-model="opts.course" placeholder="课程"><input v-model="opts.term" placeholder="学期标签">
 <select v-model="opts.replace" aria-label="替换"><option value="">新增来源</option><option v-for="i in items" :value="i.id">替换 {{i.course}} · {{i.name}} · {{i.id.slice(0,6)}}</option></select></div>
 <details><summary>分块与可选本机向量</summary><div class="line wrap">
 <label>块长<input type="number" v-model="opts.width"></label><label>重叠<input type="number" v-model="opts.overlap"></label>
 <input placeholder="本机模型 ID" v-model="opts.model"><input placeholder="模型版本" v-model="opts.version"></div>
 <label><input type="checkbox" v-model="opts.embedding">允许将这份文档发送到 127.0.0.1:11434 生成向量（含重试和重建），仅使用可信离线服务</label></details>
 <div class="line wrap"><input type="file" ref="upload" accept=".pdf,.pptx,.docx,.txt,.md,.markdown"><button :disabled="busy" @click="add(false)">授权导入并检索</button></div>
 <details @toggle="$event.target.open&&load()"><summary>Canvas 作业与教师附件</summary>
 <div class="line wrap"><select v-model="selected" :disabled="busy"><option value="">选择已同步作业</option><option v-for="a in assignments" :value="a.id">{{a.course}} · {{a.title}}</option></select>
 <button :disabled="!selected||busy" @click="inspect">在线查看清单</button>
 <template v-if="details"><select v-model="ticket"><option value="">选择资料</option><option :value="details.description_key">作业说明</option><option v-for="f in details.files" :disabled="f.locked" :value="f.key">{{f.name}}</option></select>
 <button :disabled="!ticket||busy" @click="add(true)">授权下载、导入并检索</button></template></div></details></section>
 <section><h3>来源 · {{visible.length}}</h3><article v-for="i in visible" :key="i.id">
 <b>{{i.name}} · {{i.state}}</b> {{i.note}}<p>{{i.origin?'Canvas':'本机'}} · {{i.course}} / {{i.term}} · {{display(i.updated)}} · {{i.id.slice(0,6)}} · v{{i.rev}} · {{i.dim?i.model+' / '+i.version+' / '+i.dim+' 维':'词法'}}</p>
 <div class="line wrap"><button v-if="['等待','解析','向量化'].includes(i.state)" @click="action(i,'cancel')">取消</button>
 <button v-else @click="action(i,i.allowed?'rebuild':'enable')">{{!i.allowed?'重新授权重建':i.state==='就绪'?'重建':'重试'}}</button>
 <button v-if="i.allowed" @click="action(i,'pause')">停用并清索引</button><button @click="action(i,'')">撤权并删除</button></div></article></section>
 </template></div>`
})


