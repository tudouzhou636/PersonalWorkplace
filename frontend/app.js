const {ref,reactive,watch,computed,onMounted,onUnmounted,h,nextTick}=Vue
const demo=document.documentElement.hasAttribute('data-demo')
const tabs=reactive({Home:['LayoutDashboard','工作台'],WorkspaceChat:['Sparkles','AI 助手'],ActiveCenter:['CalendarDays','主动建议'],Knowledge:['BookOpen','知识库'],Assignments:['GraduationCap','学业 DDL'],Planner:['CalendarDays','日程管理'],Journal:['BookOpen','我的日记'],Mail:['Mail','邮件中心'],Sports:['Trophy','体育中心'],SettingsPage:['Settings','工作台设置']})
if(demo){
  document.title='离线演示 · Personal Workspace'
  for(const key of Object.keys(tabs))if(!['Home','ActiveCenter','Knowledge','Planner'].includes(key))delete tabs[key]
}
const toast=ref(''), clock=ref(Date.now()), page=ref('Home'), jump=ref(null)
setInterval(()=>clock.value=Date.now(),15000)
let timeout
function say(message){
  toast.value=message
  clearTimeout(timeout)
  timeout=setTimeout(()=>toast.value='',4600)
}
async function api(path,method='GET',body,signal){
  const multipart=body instanceof FormData
  const headers={'X-Workspace':document.querySelector('meta[name=session]').content}
  if(!multipart)headers['Content-Type']='application/json'
  const r=await fetch('/api/'+path,{method,headers,body:multipart?body:JSON.stringify(body),signal})
  if(!r.ok)throw Object.assign(new Error((await r.json().catch(()=>({}))).detail||'操作失败，请检查本地服务'),{status:r.status})
  return r.json()
}
function local(ms=clock.value){return new Date(ms+28800000).toISOString().slice(0,16)}
const today=computed(()=>local().slice(0,10))
function display(t){return local(t*1000).slice(5).replace('T',' ')}
let flush=null
window.saveBeforeExit=async()=>{
  window.exitReady=null
  try{
    if(flush)await flush()
    window.exitReady=true
  }catch(e){say(e.message);window.exitReady=false}
}
const visitNumber=ref(0)
const viewKey=computed(()=>page.value==='WorkspaceChat'?page.value:page.value+':'+visitNumber.value)
async function go(k,payload=null){
  if(!Object.hasOwn(tabs,k))return
  if(flush)await flush()
  // A second target in the same module must also run its mount-time navigation.
  if(page.value===k&&payload!==null)visitNumber.value++
  jump.value=payload;page.value=k
  if(demo)toast.value=''
  await nextTick()
  window.scrollTo(0,0)
  document.querySelector('main header h1')?.focus({preventScroll:true})
}
const app=Vue.createApp({setup(){
  const dateText=computed(()=>new Date(clock.value).toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'long',day:'numeric',weekday:'long'}))
  const resetting=ref(false),resetBox=ref()
  async function resetDemo(){
    if(!demo||resetting.value)return
    resetting.value=true
    try{await api('demo/reset','POST');location.reload()}
    catch(e){resetting.value=false;resetBox.value.close();say(e.message)}
  }
  return {tabs,page,viewKey,go,toast,dateText,demo,resetBox,resetDemo,resetting}
}})
app.config.errorHandler=e=>{console.error(e);say(e.message)}
app.component('ico',{props:['n'],setup(p){return ()=>{
  const [tag,attrs,children]=lucide[p.n]||lucide.Circle
  return h(tag,{...attrs,width:19,height:19},children.map(([name,a])=>h(name,a)))
}}})
