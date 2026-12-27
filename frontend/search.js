// Mounted once, outside the cached chat view. Each query owns its requests and timers.
app.component('QuickSearch',{setup(){
  const box=ref(),input=ref(),query=ref(''),source=ref('workspace')
  const results=ref([]),active=ref(0),preview=ref(null),message=ref(''),busy=ref(false)
  const labels={workspace:'工作台',ddl:'作业',schedule:'日程'}
  if(!demo)Object.assign(labels,{diary:'日记',notes:'随手记',f1:'F1',tennis:'网球',mail:'邮件缓存'})
  labels.knowledge='知识库'
  const icons={ddl:'GraduationCap',schedule:'CalendarDays',diary:'BookOpen',notes:'NotebookPen',
    f1:'Trophy',tennis:'Trophy',mail:'Mail',knowledge:'BookOpen'}
  const hint=computed(()=>{
    if(source.value==='knowledge')return '只查已授权且就绪的资料。打开原文时复核版本。'
    if(source.value==='mail')return '只查已添加邮箱的本地缓存，不同步邮件。'
    if(source.value==='workspace')return demo?'搜索演示作业和日程。知识库请单独选择。':'搜索作业、日程、日记、随手记和体育。邮件与知识库请单独选择。'
    return '只查本地'+labels[source.value]+'，不联网、不调用模型。'
  })
  let debounce,poll,request,composing=false
  function clear(){
    clearTimeout(debounce);clearTimeout(poll)
    request?.abort()
    results.value=[];active.value=0;preview.value=null;message.value='';busy.value=false
  }
  function close(){
    clear()
    composing=false;query.value='';source.value='workspace'
    box.value?.close()
  }
  function cancel(){
    if(composing)return
    if(preview.value){preview.value=null;input.value.focus()}
    else close()
  }
  function open(){
    if(box.value.open){input.value.focus();input.value.select();return}
    if(document.querySelector('dialog[open], [aria-modal="true"], .overlay'))return
    box.value.showModal()
    input.value.focus()
  }
  function shortcut(e){
    if(e.isComposing||e.keyCode===229||composing||!e.ctrlKey||e.altKey||e.shiftKey||e.metaKey||e.key.toLowerCase()!=='k')return
    e.preventDefault();e.stopPropagation()
    if(!e.repeat)open()
  }
  function invalidate(){
    clear()
    message.value='资料已变化或无法核验，请重新搜索。'
    input.value.focus()
  }
  async function validate(signal,items){
    // Another window can pause, replace or revoke a source during a preview.
    const docs=await api('indexes','GET',undefined,signal)
    if(signal.aborted)return false
    const allowed=new Map(docs.filter(d=>d.allowed&&d.state==='就绪').map(d=>[d.id,d.rev]))
    if(items.some(r=>allowed.get(r.key)!==r.rev)){
      invalidate()
      return false
    }
    poll=setTimeout(async()=>{
      try{await validate(signal,items)}catch{if(!signal.aborted)invalidate()}
    },2000)
    return true
  }
  async function find(q,scope,signal){
    try{
      const kb=scope==='knowledge'
      const data=await api(kb?'search/knowledge':'search','POST',kb?{q}:{q,source:scope},signal)
      if(signal.aborted)return
      if(kb&&data.refs.length&&!await validate(signal,data.refs))return
      if(signal.aborted)return
      results.value=data.refs
      if(!results.value.length)message.value=kb?'没有找到匹配的已授权资料，请更换关键词或在知识库中核对来源。':'没有找到匹配项，请更换关键词或来源。'
    }catch{
      if(!signal.aborted)message.value='搜索失败，请稍后重试。'
    }finally{if(!signal.aborted)busy.value=false}
  }
  function update(){
    clear()
    const q=query.value.trim(),scope=source.value
    if(composing||!q||!box.value.open)return
    request=new AbortController()
    const {signal}=request
    busy.value=true
    debounce=setTimeout(()=>find(q,scope,signal),220)
  }
  function compose(start,e){
    composing=start
    query.value=e.target.value
    update()
  }
  async function choose(row){
    if(!row||busy.value||composing)return
    const {kind,key}=row
    if(kind==='knowledge'||kind==='notes'||(demo&&kind==='ddl')){
      const {signal}=request
      busy.value=true
      try{
        let body=row.detail
        if(kind==='knowledge')body=(await api('indexes/'+encodeURIComponent(key)+'/'+row.rev+'/'+row.seq,'GET',undefined,signal)).excerpt
        if(kind==='notes')body=(await api('notes/'+encodeURIComponent(key),'GET',undefined,signal)).body
        if(signal.aborted)return
        preview.value={title:row.name||row.title,locator:row.locator,body}
        input.value.focus()
      }catch{if(!signal.aborted)invalidate()}
      finally{if(!signal.aborted)busy.value=false}
      return
    }
    const target={schedule:'Planner',ddl:'Assignments',diary:'Journal',mail:'Mail',f1:'Sports',tennis:'Sports'}[kind]
    const payload=kind==='diary'?{date:key}:kind==='ddl'?{focus:key}:target==='Sports'?kind:key
    close()
    await go(target,payload)
  }
  function keys(e){
    if(e.isComposing||e.keyCode===229||composing)return
    if(e.key==='Escape'){
      e.preventDefault()
      cancel()
      return
    }
    const n=results.value.length
    if(!n||preview.value||busy.value)return
    if(e.key==='Enter'){
      e.preventDefault()
      if(!e.repeat)choose(results.value[active.value])
    }else if(e.key==='ArrowDown'||e.key==='ArrowUp'){
      e.preventDefault()
      active.value=(active.value+(e.key==='ArrowDown'?1:-1)+n)%n
      document.getElementById('quick-hit-'+active.value)?.scrollIntoView({block:'nearest'})
    }
  }
  function visibility(){if(document.hidden)close()}
  watch(page,close,{flush:'sync'})
  onMounted(()=>{
    window.addEventListener('keydown',shortcut,true)
    window.addEventListener('pagehide',close)
    document.addEventListener('visibilitychange',visibility)
  })
  onUnmounted(()=>{
    window.removeEventListener('keydown',shortcut,true)
    window.removeEventListener('pagehide',close)
    document.removeEventListener('visibilitychange',visibility)
    close()
  })
  return {box,input,query,source,results,active,preview,message,busy,labels,icons,hint,open,close,cancel,choose,keys,update,compose}
},template:`
<button class="quickTrigger" aria-haspopup="dialog" aria-keyshortcuts="Control+k" title="快捷搜索 (Ctrl+K)" @click="open">
 <ico n="Search"/>快捷搜索 <kbd>Ctrl+K</kbd>
</button>
<dialog ref="box" class="quickBox" aria-label="快捷搜索" @cancel.prevent="cancel" @click.self="close">
 <div class="quickInner">
  <div class="quickBar">
   <ico n="Search"/>
   <input ref="input" autofocus type="text" maxlength="160" autocomplete="off" spellcheck="false"
    role="combobox" aria-label="搜索关键词" aria-controls="quick-hits" :aria-expanded="!!results.length&&!preview"
    :aria-activedescendant="results.length&&!preview?'quick-hit-'+active:undefined"
    placeholder="输入关键词" :value="query" @input="query=$event.target.value;update()"
    @compositionstart="compose(true,$event)" @compositionend="compose(false,$event)" @keydown="keys">
   <select aria-label="搜索来源" v-model="source" @change="update">
    <option v-for="(label,key) in labels" :value="key">{{label}}</option>
   </select>
   <button aria-label="关闭搜索" @click="close"><ico n="X"/></button>
  </div>
  <p class="quickHint">{{hint}}</p>
  <div role="status" aria-live="polite" class="quickStatus" v-if="!preview&&(busy||message||results.length)">
   {{busy?'正在读取…':message||('显示 '+results.length+' 条结果')}}
  </div>
  <div v-if="preview" class="quickPreview">
   <button @click="cancel"><ico n="ArrowLeft"/>返回结果</button>
   <h3>{{preview.title}} {{preview.locator}}</h3><pre>{{preview.body}}</pre>
  </div>
  <div id="quick-hits" role="listbox" aria-label="搜索结果" v-show="!preview" :aria-busy="busy" class="quickList">
   <div v-for="(r,i) in results" :key="i" :id="'quick-hit-'+i" role="option" :aria-selected="active===i"
    @mousedown.prevent @click="active=i;choose(r)">
    <ico :n="icons[r.kind]"/>
    <div><b>{{r.name||r.title}}</b>
     <small v-if="r.kind==='knowledge'">{{r.course}} · v{{r.rev}} · {{r.locator}}</small>
     <small v-else>{{r.detail}}</small>
    </div><span>{{labels[r.kind]}}</span>
   </div>
  </div>
  <div class="quickKeys"><span v-if="!preview"><kbd>↑</kbd> <kbd>↓</kbd> 选择　<kbd>Enter</kbd> 打开</span>
   <span><kbd>Esc</kbd> {{preview?'返回':'关闭'}}</span></div>
 </div>
</dialog>`})
