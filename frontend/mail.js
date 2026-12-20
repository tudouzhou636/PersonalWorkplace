const mailGuides={
  qq:{name:'QQ 邮箱',label:'QQ 邮箱授权码',steps:[
    '登录 QQ 邮箱网页版，点右上角头像，进入「设置 → 账号与安全 → 安全设置」。',
    '开启包含 IMAP 的服务，点「生成授权码」，按提示完成身份验证。',
    '复制 16 位授权码，粘贴到左侧授权码栏。请勿填写 QQ 登录密码。'
  ],tip:'更改 QQ 密码后需重新生成授权码。'},
  sjtu:{name:'交大邮箱',label:'交大邮箱密码或客户端授权码',steps:[
    '登录交大邮箱网页版，确认邮箱地址以 @sjtu.edu.cn 结尾。',
    '在设置中检查客户端收信权限。如有 IMAP 开关，请开启并保存。若已可收信，直接进行下一步。',
    '填写完整邮箱地址和交大邮箱密码。若学校要求单独的客户端授权码，请用该授权码。'
  ],tip:'服务器为 mail.sjtu.edu.cn，SSL 端口 993。用户名默认使用完整邮箱地址。'},
  gmail:{name:'Gmail',label:'Google 应用专用密码',steps:[
    '个人 Gmail 已默认开启 IMAP。在 Google 账号的「安全性」中开启两步验证。',
    '打开下方「生成应用专用密码」，输入应用名称 Personal Workspace，点「创建」。',
    '复制 16 位应用专用密码，粘贴到左侧。请勿填写 Google 登录密码。'
  ],tip:'若账号没有此选项，可能受组织策略或安全设置限制。当前版本不支持 OAuth 登录。'},
  netease:{name:'网易 163 / 126',label:'网易客户端授权码',steps:[
    '登录网易邮箱网页版，点「设置 → POP3/SMTP/IMAP」。',
    '开启 IMAP 服务，点「新增授权密码」，按提示完成验证。',
    '按服务页提供的参数填写 IMAP 服务器和 SSL 端口，再粘贴客户端授权码。'
  ],tip:'163 和 126 的服务器不同，请核对邮箱后缀和官方参数。'},
  outlook:{name:'Outlook',label:'授权码或密码',steps:[
    '登录 Outlook.com，在「设置 → 邮件」中打开「转发和 IMAP」。',
    '允许设备和应用使用 IMAP，然后保存设置。',
    'Outlook.com 要求 OAuth 2.0，当前版本暂不能绑定此类账号。请先使用网页版收信。'
  ],tip:'仅开启 IMAP 无法完成 OAuth 授权，请勿在这里填写微软账号密码。'},
  other:{name:'其他邮箱',label:'授权码或密码',steps:[
    '登录网页版邮箱，在「设置」中查找「客户端」「第三方应用」或「IMAP」。',
    '开启 IMAP，按服务商提示获取客户端授权码或应用专用密码。',
    '按照官方说明填写 IMAP 收件服务器和 SSL 端口（通常为 993），输入凭据后点「验证并保存」。'
  ],tip:'只支持 SSL/TLS 加密的 IMAP 密码登录。若找不到开关，请联系邮箱管理员。'}
}
const guideDomains={'qq.com':'qq','sjtu.edu.cn':'sjtu','sjtu.edu.com':'sjtu','gmail.com':'gmail',
  '163.com':'netease','126.com':'netease','outlook.com':'outlook','hotmail.com':'outlook','live.com':'outlook'}
app.component('Mail',{setup(){
  const accounts=ref([]),hosts=ref({}),account=ref(0),folder=ref('all'),q=ref('')
  const items=ref([]),total=ref(0),message=ref(null),digest=ref(null),busy=ref(false),loading=ref(true)
  const form=ref(null),err=ref(''),connecting=ref(false),background=ref(false)
  const updating=ref(false)
  const checks=ref([]),batchBox=ref(null),batch=ref(null)
  const allLoaded=computed(()=>items.value.length>0&&items.value.every(m=>checks.value.includes(m.id)))
  function toggleLoaded(){
    checks.value=allLoaded.value?[]:items.value.map(m=>m.id)
  }
  const folders={all:['Inbox','收件箱'],today:['CalendarDays','今日收到'],unread:['Mail','本机未读'],server_unread:['Cloud','原箱未读'],important:['Star','重要邮件'],todo:['ListChecks','待办邮件'],done:['Check','已处理']}
  const current=computed(()=>accounts.value.find(a=>a.id===account.value))
  const preset=computed(()=>hosts.value[form.value?.address.split('@').pop().toLowerCase()])
  const domain=computed(()=>form.value?.address.split('@').pop().toLowerCase())
  const provider=computed(()=>Object.hasOwn(guideDomains,domain.value)?guideDomains[domain.value]:'other')
  const guideKey=ref('qq'),guide=computed(()=>mailGuides[guideKey.value])
  watch(domain,()=>{if(form.value?.address.includes('@'))guideKey.value=provider.value})
  async function openHelp(key){await api('mail/guide/'+key,'POST')}
  let serial=0,reader=0,timer,poll
  async function info(){
    const data=await api('mail/accounts')
    accounts.value=data.accounts;hosts.value=data.hosts;background.value=data.busy
  }
  async function list(more=false){
    const token=++serial
    loading.value=true
    try{
      const data=await api('mail/messages?'+new URLSearchParams({account:account.value,folder:folder.value,q:q.value,offset:more?items.value.length:0}))
      if(token!==serial)return
      items.value=more?items.value.concat(data.items):data.items
      if(!more)checks.value=checks.value.filter(id=>data.items.some(m=>m.id===id))
      total.value=data.total
    }finally{if(token===serial)loading.value=false}
  }
  function navigate(id,kind){
    checks.value=[]
    account.value=id;folder.value=kind;reader++;message.value=null;digest.value=null
    q.value='';items.value=[];clearTimeout(timer);return list()
  }
  function search(){
    checks.value=[];loading.value=true
    clearTimeout(timer);serial++;reader++;message.value=null;digest.value=null
    timer=setTimeout(()=>list().catch(e=>say(e.message)),200)
  }
  const original=ref(null),reading=ref(false),file=ref(null),viewer=ref(null)
  async function loadFull(){
    const id=message.value.id,token=reader
    reading.value=true
    try{
      const data=await api('mail/messages/'+id+'/full','POST')
      if(token===reader&&message.value?.id===id)original.value=data
    }finally{reading.value=false}
  }
  function preview(f){file.value=f;viewer.value.showModal()}
  async function read(id){
    const token=++reader
    const data=await api('mail/messages/'+id)
    if(token===reader){digest.value=null;original.value=null;message.value=data}
  }
  async function report(){
    const token=++reader
    const data=await api('mail/report')
    if(token===reader){digest.value=data;message.value=null}
  }
  async function mark(field){
    const m=message.value
    const data=await api('mail/messages/'+m.id,'PUT',{field,value:!m[field]})
    if(message.value?.id===m.id)message.value=data
    await list()
  }
  async function changeRead(scope){
    const m=message.value
    if(!m||updating.value)return
    const remote=scope==='server',read=!!(remote?m.server_unread:m.unread)
    const state=read?'已读':'未读'
    if(remote&&!confirm('确认将这封邮件在原邮箱和工作台都标为'+state+'？\n\n'+m.address+'\n'+m.subject+'\n\n其他设备同步后也会看到此变化。'))return
    updating.value=true
    try{
      const data=await api('mail/messages/'+m.id+'/read','PUT',{scope,read})
      if(message.value?.id===m.id)message.value=data
      await Promise.all([info(),list()])
      say(remote?'原邮箱和工作台均已标为'+state:'工作台已标为'+state+'，原邮箱未改动')
    }catch(e){say(e.message)}finally{updating.value=false}
  }
  async function openBatch(){
    const target=checks.value.length?'selected':'matching'
    batch.value={target,ids:[...checks.value],account:account.value,folder:folder.value,q:q.value.trim(),
      scope:'local',waiting:false,saving:false,plan:null,error:'',result:null}
    await nextTick()
    batchBox.value.showModal()
    await previewBatch('local')
  }
  async function previewBatch(scope){
    const b=batch.value
    b.scope=scope;b.waiting=true;b.plan=null;b.error=''
    try{
      const {target,ids,account,folder,q}=b
      b.plan=await api('mail/read-batch/preview','POST',{scope,target,ids,account,folder,q})
    }catch(e){b.error=e.message}finally{b.waiting=false}
  }
  async function confirmBatch(){
    const b=batch.value
    if(!b?.plan?.token||b.saving||b.result)return
    b.saving=true;updating.value=true;b.error=''
    try{
      b.result=await api('mail/read-batch/confirm/'+b.plan.token,'POST')
      checks.value=[]
      await Promise.all([info(),list()])
      if(message.value)await read(message.value.id).catch(()=>message.value=null)
      if(!b.result.failed&&!b.plan.accounts.some(a=>a.error)){
        batchBox.value.close()
        say((b.scope==='server'?'已同步到原邮箱':'仅本机')+' · '+b.result.total+' 封已标为已读')
      }
    }catch(e){b.error=e.message}finally{updating.value=false;b.saving=false}
  }
  async function refresh(older=false){
    if(busy.value)return
    busy.value=true
    const id=account.value
    try{
      await api('mail/sync?account='+id+'&older='+older,'POST')
      await info();await list()
      if(digest.value)await report()
      if(message.value)await read(message.value.id).catch(()=>message.value=null)
      say(accounts.value.some(a=>(!id||a.id===id)&&a.error)?'部分邮箱同步失败，请查看账号提示':'邮箱已同步')
    }finally{busy.value=false}
  }
  function manage(a){
    err.value=''
    guideKey.value='qq'
    form.value={id:a?.id,address:a?.address||'',host:a?.host||'',port:a?.port||993,username:a?.username||'',password:''}
  }
  async function connect(){
    connecting.value=true;err.value=''
    let id
    try{
      id=await api('mail/accounts','POST',form.value)
      await info()
      await navigate(id,'all')
      form.value=null
    }catch(e){err.value=e.message;return}finally{connecting.value=false}
    await refresh()
  }
  async function remove(){
    if(!confirm('移除此邮箱并清除本机收件箱缓存与标记？原邮箱和已有对话记录会保留。'))return
    await api('mail/accounts/'+form.value.id,'DELETE')
    form.value=null;await info();await navigate(0,'all')
  }
  onMounted(async()=>{
    await info();await list()
    if(typeof jump.value==='number')await read(jump.value)
    poll=setInterval(async()=>{
      if(busy.value||updating.value||form.value||batch.value||checks.value.length)return
      try{
        const before=JSON.stringify(accounts.value)
        await info()
        if(before!==JSON.stringify(accounts.value)){
          await list()
          if(digest.value)await report()
          const selected=message.value
          if(selected){
            const newer=await api('mail/messages/'+selected.id).catch(()=>null)
            if(message.value===selected&&!updating.value)message.value=newer
          }
        }
      }catch(e){say(e.message)}
    },15000)
  })
  onUnmounted(()=>{clearInterval(poll);clearTimeout(timer)})
  return {checks,batchBox,batch,allLoaded,toggleLoaded,openBatch,previewBatch,confirmBatch,
    updating,changeRead,original,reading,file,viewer,loadFull,preview,previewType,accounts,account,folder,folders,items,message,digest,q,current,total,loading,form,connecting,err,busy,background,
    preset,domain,provider,guideKey,guide,mailGuides,openHelp,search,list,read,report,mark,navigate,refresh,manage,connect,remove,display,local}
},template:`
<div class="line wrap mailToolbar">
<small class="grow">打开邮件不会自动标为已读 · 仅在确认后更改原邮箱</small>
<button @click="report"><ico n="ListChecks"/>今日邮件日报</button>
<button :disabled="!accounts.length||busy||background||updating" @click="refresh()"><ico n="RefreshCw"/>{{busy||background?'同步中…':current?'同步此账号':'全部同步'}}</button>
</div>
<div class="mailGrid">
<nav class="mailNav">
<div class="line"><b class="grow">邮箱账号</b><button title="添加邮箱" @click="manage()"><ico n="Plus"/></button></div>
<button :class="{active:!account}" @click="navigate(0,'all')"><ico n="Layers"/>全部账号</button>
<div v-for="a in accounts" :key="a.id" class="mailAcct">
<button :title="a.address" :class="{active:a.id===account}" @click="navigate(a.id,'all')"><span class="grow">{{a.address}}</span><small v-if="a.unread" title="本机未读">{{a.unread}}</small></button>
<button title="管理账号" @click="manage(a)"><ico n="Settings"/></button></div>
<button v-if="!accounts.length" class="addMail" @click="manage()">＋ 添加邮箱</button>
<hr><b>邮件分类</b>
<button v-for="(f,k) in folders" :class="{active:folder===k}" @click="navigate(account,k)"><ico :n="f[0]"/>{{f[1]}}</button>
<hr><small>每 10 分钟自动收取</small>
<small v-if="current&&current.synced">上次同步 {{display(current.synced)}}</small>
<div v-for="a in accounts.filter(a=>a.error&&(!account||a.id===account))" class="red mailErr">{{a.address}} · {{a.error}}</div>
</nav>
<div class="mailList">
<div class="mailSearch"><input type="search" placeholder="搜索主题、发件人或正文" v-model="q" @input="search">
<div class="line"><b class="grow">{{folders[folder][1]}}</b><small>{{total}} 封</small></div>
<div class="batchBar" v-if="accounts.length">
 <label><input type="checkbox" :checked="allLoaded" :indeterminate="!!checks.length&&!allLoaded" :disabled="!items.length||loading" @change="toggleLoaded" aria-label="全选已加载的邮件">{{checks.length?'已选 '+checks.length:'全选已加载'}}</label>
 <button v-if="checks.length" class="clearChecks" @click="checks=[]" title="取消选择"><ico n="X"/></button>
 <button class="markBatch" :disabled="loading||busy||updating" @click="openBatch">{{checks.length?'标为已读':'全部标为已读'}}</button>
</div></div>
<div class="mailRows">
<div class="mailRow" v-for="m in items" :key="m.id" :class="{checked:checks.includes(m.id),selected:message?.id===m.id}">
<label><input type="checkbox" v-model="checks" :value="m.id" :aria-label="'选择邮件 '+m.subject" :disabled="updating||loading"></label>
<button @click="read(m.id)">
<div class="line"><i v-if="m.unread" title="本机未读"></i><strong class="grow" :title="m.sender">{{m.sender.split(' <')[0]}}</strong><small>{{display(m.received)}}</small></div>
<div class="subject"><span v-if="m.important" class="mailStar">★ </span>{{m.subject}}</div>
<small class="snippet">{{m.snippet}}</small>
<span v-if="m.todo" class="mailTag" :class="{handled:m.done}">{{m.done?'已处理':'待办'}}</span>
<span v-if="m.unread!==m.server_unread" class="mailTag localFlag">{{m.unread?'仅本机未读':'仅本机已读'}}</span></button></div>
<p v-if="!items.length" class="empty">{{loading?'正在读取…':accounts.length?'暂无匹配邮件':'尚未添加邮箱'}}</p>
<button v-if="items.length<total" @click="list(true)" :disabled="loading">加载更多</button>
<button v-else-if="current?.more" :disabled="busy||background" @click="refresh(true)">同步更早的邮件（剩余 {{current.more}}）</button>
</div></div>
<div class="mailReader">
<template v-if="digest"><small>全部账号 · 北京时间</small><h2>今日邮件日报</h2>
<p class="mailSummary">{{digest.text}}</p>
<button class="digestItem" v-for="r in digest.refs" @click="read(r.key)"><b>{{r.title}}</b><small>{{r.detail}}</small></button>
<p>本机按主题和正文线索筛选，可在阅读区调整标记。</p></template>
<template v-else-if="message">
<div class="line wrap mailActions" :inert="updating">
<button :class="{active:message.important}" @click="mark('important')"><ico n="Star"/>{{message.important?'已标重要':'标为重要'}}</button>
<button :class="{active:message.todo}" @click="mark('todo')">{{message.todo?'移出待办':'加入待办'}}</button>
<button v-if="message.todo" @click="mark('done')">{{message.done?'恢复待办':'标为已处理'}}</button></div>
<h2>{{message.subject}}</h2><b>{{message.sender}}</b>
<p>收件账号 · {{message.address}}</p>
<p>{{local(message.received*1000).replace('T',' ')}}</p>
<div class="readActions" :aria-busy="updating">
 <div><small>{{message.unread?'本机未读':'本机已读'}}</small>
 <button :disabled="updating" @click="changeRead('local')" title="仅更改工作台，不会写入原邮箱">
 <ico :n="message.unread?'MailOpen':'Mail'"/>本机标为{{message.unread?'已读':'未读'}}</button></div>
 <div><small>{{message.server_unread?'原箱未读':'原箱已读'}}</small>
 <button :disabled="updating||busy||background" @click="changeRead('server')" title="确认后同步修改原邮箱和工作台">
 <ico n="Cloud"/>原邮箱标为{{message.server_unread?'已读':'未读'}}</button></div>
</div>
<p v-if="updating" role="status">正在更新读信状态…</p>
<div class="mailNotice">
<template v-if="!original"><p v-if="message.truncated">本地缓存只包含部分正文。</p>
<button :disabled="reading" @click="loadFull">{{reading?'正在只读获取…':'读取全文与附件'}}</button></template>
<template v-else><b>附件 · {{original.files.length}}</b>
<div class="line" v-for="f in original.files" :key="f.key"><span class="grow">{{f.name}}</span>
<button v-if="previewType(f.name)" @click="preview(f)">预览</button><small v-else>请在原邮箱查看</small></div></template>
</div>
<div :key="message.id" class="mailBody">{{original?.body||message.body||'没有可显示的文本正文。'}}</div></template>
<div class="empty mailIntro" v-else><ico n="Mail"/><h3>{{accounts.length?'选择一封邮件阅读':'连接你的邮箱'}}</h3>
<p>{{accounts.length?'重要、待办和处理状态只在本机保存。':'支持 QQ 邮箱、上海交大邮箱、Gmail 及其他 IMAP 邮箱。'}}</p>
<button v-if="!accounts.length" class="primary" @click="manage()">添加第一个邮箱</button></div>
</div></div>
<dialog class="batchDialog" ref="batchBox" aria-labelledby="batchTitle" @cancel="batch?.saving&&$event.preventDefault()" @close="batch=null">
 <template v-if="batch">
  <h2 id="batchTitle"><ico n="MailOpen"/>{{batch.target==='selected'?'将选中邮件标为已读':'全部标为已读'}}</h2>
  <p>{{current?.address||'全部账号'}} · {{folders[batch.folder][1]}}{{batch.q?' · 搜索“'+batch.q+'”':''}}{{batch.target==='selected'?' · 已选 '+batch.ids.length+' 封':''}}</p>
  <div class="batchModes">
   <button v-for="(label,k) in {local:'仅本机',server:'同步到原邮箱'}" :key="k" :class="{active:batch.scope===k}"
    :aria-pressed="batch.scope===k" :disabled="batch.waiting||batch.saving||!!batch.result" @click="previewBatch(k)">
    <ico :n="k==='server'?'Cloud':'Monitor'"/>{{label}}</button>
  </div>
  <p v-if="batch.scope==='local'">{{batch.target==='matching'?'包含当前范围内所有已同步的邮件，不限已加载的页数。':''}}只调整工作台，原邮箱不会改变。</p>
  <p v-else class="remoteHint">{{batch.target==='selected'?'仅处理已选邮件。':batch.folder==='all'&&!batch.q?'包含原收件箱中尚未下载的未读邮件。':'仅处理本机已同步且符合筛选的全部邮件。'}}确认后将写入原邮箱，其他设备同步后也会显示已读。</p>
  <p v-if="batch.waiting" role="status">正在核对未读邮件…</p>
  <div v-else-if="batch.plan" class="batchCounts">
   <template v-for="a in batch.plan.accounts" :key="a.address">
    <div><span>{{a.address}}</span><b>{{a.error?'跳过':a.count+' 封'}}</b></div>
    <p class="red" v-if="a.error">{{a.error}}</p>
   </template>
   <p v-if="!batch.plan.total&&!batch.plan.accounts.some(a=>a.error)">没有需要标为已读的邮件。</p>
  </div>
  <div v-if="batch.result" role="status">
   <b>已确认 {{batch.result.total}} 封，未确认 {{batch.result.failed}} 封</b>
   <p class="red" v-for="a in batch.result.accounts.filter(a=>a.error)">{{a.address}} · {{a.failed}} 封 · {{a.error}}</p>
  </div>
  <p v-if="batch.error" class="red" role="alert">{{batch.error}}</p>
  <div class="batchFoot">
   <button :disabled="batch.saving" @click="batchBox.close()">{{batch.result?'关闭':'取消'}}</button>
   <button v-if="!batch.result" class="primary" :disabled="!batch.plan?.token||batch.saving" @click="confirmBatch">
     {{batch.saving?'正在标记…':batch.scope==='server'?'确认同步':'确认标为已读'}}{{batch.plan?.total?' · '+batch.plan.total+' 封':''}}
   </button>
  </div>
 </template>
</dialog>
<dialog class="hwDetails" ref="viewer" @close="file=null"><file-viewer v-if="file" :file="file" @close="viewer.close()"></file-viewer></dialog>
<div v-if="form" class="overlay"><section role="dialog" class="mailSetup" aria-labelledby="mailSetupTitle">
<div class="setupFields"><h2 id="mailSetupTitle">{{form.id?'管理邮箱':'添加邮箱'}}</h2>
<form @submit.prevent="connect">
<label>邮箱地址<input required type="email" v-model.trim="form.address" :readonly="!!form.id" placeholder="name@qq.com / sjtu.edu.cn / gmail.com"></label>
<div class="two" v-if="!preset"><label>IMAP 服务器<input required v-model.trim="form.host" :readonly="!!form.id" placeholder="imap.example.org"></label>
<label>SSL 端口<input type="number" required min="1" max="65535" v-model="form.port" :readonly="!!form.id"></label></div>
<p v-else>IMAP · {{preset}} · 993 · SSL/TLS</p>
<label>登录用户名（选填）<input v-model.trim="form.username" :readonly="!!form.id" placeholder="默认使用完整邮箱地址"></label>
<label>{{form.id?'新':''}}{{mailGuides[provider].label}}<input required type="password" autocomplete="off" v-model="form.password"></label>
<p class="red" v-if="domain==='sjtu.edu.com'">请确认交大邮箱后缀为 @sjtu.edu.cn。</p>
<p class="red" v-if="provider==='outlook'">Outlook.com 要求 OAuth 登录，当前暂不支持。</p>
<p class="mailNotice">授权码由当前 Windows 用户加密保存。收件箱文本缓存在本地数据库，默认同步最近 200 封，可按账号继续加载。</p>
<p class="red" v-if="err">{{err}}</p>
<div class="line"><button type="button" class="red" v-if="form.id" :disabled="connecting" @click="remove">移除账号</button><div class="grow"></div>
<button type="button" :disabled="connecting" @click="form=null">取消</button>
<button class="primary" :disabled="connecting||domain==='sjtu.edu.com'">{{connecting?'正在验证…':'验证并保存'}}</button></div>
</form></div>
<div class="imapGuide">
<h2><ico n="BookOpen"/>如何开启 IMAP？</h2>
<p>填写邮箱地址会自动匹配教程，也可以手动查看。</p>
<div class="guideTabs"><button type="button" v-for="(g,k) in mailGuides" :key="k" :class="{active:guideKey===k}" :aria-pressed="guideKey===k" @click="guideKey=k">{{g.name}}</button></div>
<div aria-live="polite"><ol><li v-for="step in guide.steps" :key="step">{{step}}</li></ol>
<p class="guideTip">{{guide.tip}}</p></div>
<div class="line wrap"><button v-if="guideKey==='gmail'" type="button" @click="openHelp('app-password')">生成应用专用密码 <ico n="ArrowUpRight"/></button>
<button type="button" v-if="guideKey!=='other'" @click="openHelp(guideKey)">官方说明 <ico n="ArrowUpRight"/></button></div>
</div></section></div>`})
