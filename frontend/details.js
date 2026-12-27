const fullTime=iso=>iso?local(Date.parse(iso)).replace('T',' '):'未设置'
const fileSize=n=>!n?'':n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB'
function previewType(name){
  const ext=name.split('.').pop().toLowerCase()
  if(ext==='pdf')return 'pdf'
  if(['png','jpg','jpeg','gif','bmp','webp'].includes(ext))return 'image'
  if(['txt','md','py','js','ts','java','cpp','c','h','go','json','csv','xml','html','css','log','sql','docx','tex','rs','m','ipynb'].includes(ext))return 'text'
  return ''
}
app.component('MaterialFiles',{props:['files'],emits:['preview'],setup(){
  const busy=ref(''),saved=reactive({}),error=ref('')
  async function action(f,cmd){
    busy.value=f.key;error.value=''
    try{
      const result=await api('ddl/materials/'+f.key+'/'+cmd,'POST')
      if(cmd==='download')saved[f.key]=result.path
    }catch(e){error.value=e.message}finally{busy.value=''}
  }
  return {action,busy,saved,error,fileSize,previewType}
},template:`
<div class="materials"><div v-for="f in files" :key="f.key">
<div class="line"><ico n="FileText"/><div class="grow">{{f.name}} <small>{{fileSize(f.size)}}</small></div>
<small v-if="f.locked">已锁定</small><template v-else>
<button v-if="previewType(f.name)" @click="$emit('preview',f)">预览</button>
<button :disabled="!!busy" @click="action(f,'download')"><ico n="Download"/>{{busy===f.key?'处理中':'下载'}}</button>
</template></div><p v-if="saved[f.key]">已保存到 {{saved[f.key]}} <button class="detailsLink" @click="action(f,'folder')">打开目录</button></p></div>
<p class="red" v-if="error" role="alert">{{error}}</p></div>`})

app.component('FileViewer',{props:['file'],emits:['close'],setup(props){
  let pdf=null,closed=false
  const kind=previewType(props.file.name),page=ref(1),pages=ref(0),canvas=ref(null),url=ref(''),text=ref(''),error=ref(''),busy=ref(true)
  async function draw(n){
    busy.value=true
    try{
      const p=await pdf.getPage(n)
      if(closed)return
      const view=p.getViewport({scale:Math.min(2,1700/Math.max(p.view[2],p.view[3]))})
      const c=canvas.value
      c.width=view.width;c.height=view.height
      await p.render({canvasContext:c.getContext('2d'),viewport:view}).promise
      page.value=n
    }catch(e){error.value='此页无法显示，请下载查看。'}finally{busy.value=false}
  }
  onMounted(async()=>{
    try{
      const base=props.file.mailId?'/api/mail/messages/'+props.file.mailId+'/files/':'/api/ddl/materials/'
      const res=await fetch(base+props.file.key+'/preview',{method:'POST',headers:{'X-Workspace':document.querySelector('meta[name=session]').content}})
      if(!res.ok){error.value=(await res.json()).detail;return}
      const data=await res.arrayBuffer()
      if(closed)return
      if(kind==='pdf'){
        const lib=await import('/ui/vendor/pdf.min.mjs')
        lib.GlobalWorkerOptions.workerSrc='/ui/vendor/pdf.worker.min.mjs'
        pdf=await lib.getDocument({data,isEvalSupported:false}).promise
        if(closed){pdf.destroy();return}
        pages.value=pdf.numPages
        await draw(1)
      }else if(kind==='image')url.value=URL.createObjectURL(new Blob([data]))
      else text.value=new TextDecoder().decode(data)
    }catch(e){error.value=props.file.mailId?'无法预览此文件，请在原邮箱查看。':'无法预览此文件，请下载后打开。'}finally{busy.value=false}
  })
  onUnmounted(()=>{closed=true;if(pdf)pdf.destroy();if(url.value)URL.revokeObjectURL(url.value)})
  return {kind,page,pages,canvas,url,text,error,busy,draw}
},template:`
<div class="fileView"><div class="line"><button @click="$emit('close')">‹ 返回详情</button><strong class="grow">{{file.name}}</strong>
<template v-if="pages"><button :disabled="page===1||busy" @click="draw(page-1)">上一页</button>{{page}} / {{pages}}<button :disabled="page>=pages||busy" @click="draw(page+1)">下一页</button></template></div>
<p v-if="busy">正在读取文件…</p><p v-if="error" class="red">{{error}}</p>
<div class="viewerBody"><canvas ref="canvas" v-show="kind==='pdf'&&!error"></canvas>
<img v-if="url" :src="url" alt="附件预览" @error="error='图片无法显示，请下载查看。'">
<pre v-if="kind==='text'">{{text}}</pre></div></div>`})

app.component('LearningPanel',{props:['obj','event'],emits:['changed'],setup(p,{emit}){
  const data=ref(),event=ref(p.event),busy=ref(false),error=ref(''),notice=ref('')
  const actual=ref(),minutes=ref(''),choices=ref([]),materials=ref(false),ticks=ref(0)
  const block=computed(()=>data.value?.blocks.find(b=>b.id===event.value))
  const timer=computed(()=>data.value?.timer)
  const pointKey=h=>[h.id,h.rev,h.seq].join(':')
  const pages=computed(()=>{
    const all=[...(block.value?.refs||[]),...(data.value?.refs||[])]
    return [...new Map(all.map(h=>[pointKey(h),h])).values()]
  })
  function resetChoices(){choices.value=(block.value?.refs||[]).map(pointKey)}
  watch(event,resetChoices)
  const elapsed=computed(()=>{
    const s=(timer.value?.seconds||0)+ticks.value
    return Math.floor(s/60)+' 分 '+String(s%60).padStart(2,'0')+' 秒'
  })
  let interval,anchor,alive=true
  async function load(){
    const res=await api('learning?'+new URLSearchParams({id:p.obj,materials:materials.value}))
    if(!alive)return
    data.value=res
    if(!block.value)event.value=res.timer?.event||res.blocks[0]?.id
    resetChoices()
    actual.value=res.actual??'';minutes.value=''
    anchor=Date.now();ticks.value=0
  }
  async function run(action,body,message=''){
    if(busy.value)return
    busy.value=true;error.value='';notice.value=''
    try{
      if(action){
        await api('learning/'+action,'POST',{obj:p.obj,scope:data.value.scope,...body})
        if(!alive)return
        emit('changed')
      }
      await load()
      notice.value=message
    }catch(e){error.value=e.message;if(e.status===409||e.status===410)data.value=null}
    finally{busy.value=false}
  }
  function clockAction(action){
    if(action==='discard'&&!confirm('放弃这次未入账的计时？此前累计时间不变。'))return
    const body={event:timer.value?.event||event.value,action,session:data.value.session}
    if(action==='finish'&&minutes.value!=='')body.minutes=minutes.value
    run('clock',body,action==='finish'?'本次用时已计入累计。':action==='discard'?'已放弃本次计时。':'')
  }
  function correct(){run('correct',{expected:data.value.actual,actual:actual.value===''?null:actual.value},'累计实际用时已修正。')}
  function attach(){
    const refs=pages.value.filter(h=>choices.value.includes(pointKey(h))).map(({id,rev,seq})=>({id,rev,seq}))
    run('link',{event:event.value,refs},'已更新本学习块的引用。')
  }
  onMounted(()=>{
    interval=setInterval(()=>{if(timer.value?.phase==='running')ticks.value=Math.max(0,Math.floor((Date.now()-anchor)/1000))},1000)
    run()
  })
  onUnmounted(()=>{alive=false;clearInterval(interval)})
  return {data,event,block,timer,elapsed,choices,pages,pointKey,actual,minutes,busy,error,notice,materials,display,run,correct,attach,clockAction}
},template:`<div class="learning">
<div class="line wrap"><strong class="grow">学习进度与资料</strong><button :disabled="busy" @click="run()">刷新进度</button></div>
<p v-if="error" role="alert" class="red">{{error}}</p>
<p role="status" class="learnNotice" v-if="notice">{{notice}}</p>
<template v-if="data">
<p v-if="data.detached">这份作业已不在本地同步列表中。{{timer?'可核对并结束或放弃本次计时。':'本次计时已关闭。'}}</p>
<template v-else>
<p><b>{{data.course}} · {{data.title}}</b></p>
<p v-if="data.warning" role="alert">{{data.warning}}</p>
<div class="learnStats">
<div>预计投入<b>{{data.estimate}} 分</b></div>
<div>累计实际<b>{{data.actual==null?'未知':data.actual+' 分'+(data.carry?' '+data.carry+' 秒':'')}}</b></div>
<div>剩余用时<b>{{data.remaining}} 分</b></div>
<div>尚未安排<b>{{data.gap}} 分</b></div></div>
<p>{{data.basis}} · 有效已排 {{data.arranged}} 分钟<span v-if="data.projected!=null"> · 若采纳完整方案还缺 {{data.projected}} 分钟</span></p>
<div v-if="data.blocks.length">
<label>学习块（{{data.blocks.length}}）
<select v-model="event" :disabled="busy"><option v-for="b in data.blocks" :key="b.id" :value="b.id">{{display(b.start)}} – {{display(b.end)}} · {{b.done?'已完成':'未完成'}} · #{{b.id}}</option></select></label>
<button v-if="!timer" class="primary" :disabled="busy" @click="clockAction('start')">开始计时</button>
</div>
<p v-else>暂无关联学习块。确认学习计划后，可在这里计时和附加引用。</p>
</template>
<div v-if="timer" class="learnClock">
<b>#{{timer.event}} · {{timer.phase==='review'?'上次计时中断，待核对':timer.phase==='paused'?'已暂停':'计时中'}} · {{elapsed}}</b>
<p v-if="timer.phase==='review'">末段开始于 {{display(timer.started)}}。上方时长包含离线时间，暂停前已计 {{timer.confirmed}} 秒。请填入本次实际总分钟，核对后才会入账。</p>
<p v-else>离开页面后保留计时状态。结束后才计入累计用时。</p>
<div class="line wrap">
<button v-if="!data.detached&&timer.phase==='running'" :disabled="busy" @click="clockAction('pause')">暂停计时</button>
<button v-if="!data.detached&&timer.phase==='paused'" :disabled="busy" @click="clockAction('resume')">恢复计时</button>
<label>本次总分钟<input type="number" min="0" max="10000" v-model.number="minutes" :placeholder="timer.phase==='review'?'核对必填':'默认按计时'"></label>
<button class="primary" :disabled="busy||(timer.phase==='review'&&minutes==='')" @click="clockAction('finish')">结束并入账</button>
<button :disabled="busy" @click="clockAction('discard')">放弃本次</button></div></div>
<details v-else-if="!data.detached"><summary>手动修正实际耗时</summary>
<p>覆盖这份作业的累计分钟，留空恢复未知。勾选完成不会增加耗时。</p>
<div class="line wrap"><label>累计分钟<input type="number" min="0" max="10000" v-model.number="actual"></label>
<button :disabled="busy" @click="correct">保存修正</button></div></details>
<template v-if="!data.detached">
<div class="line wrap"><b class="grow">同课资料</b>
<button :disabled="busy" @click="materials=true;run()">查找相关课件</button></div>
<p v-if="materials&&!data.refs.length">当前课程未找到足够相关的已授权资料。</p>
<div v-for="h in pages" :key="pointKey(h)" class="line wrap">
<input v-if="block" type="checkbox" v-model="choices" :value="pointKey(h)" :aria-label="'关联 '+h.name+' '+h.locator" :disabled="busy">
<learning-page :point="h" :obj="obj" :scope="data.scope"></learning-page>
<small v-if="block?.refs.some(x=>pointKey(x)===pointKey(h))">已关联</small></div>
<template v-if="block&&pages.length"><p>勾选后更新当前学习块，取消勾选可移除。只保存位置，不授权模型。</p>
<button :disabled="busy||choices.length>8" @click="attach">更新学习块引用（{{choices.length}}/8）</button></template>
</template></template></div>`})

app.component('AssignmentDetails',{props:['assignment'],emits:['close','open','submit'],setup(props){
  const dialog=ref(null),data=ref(null),busy=ref(false),error=ref(''),view=ref(null)
  async function load(){
    busy.value=true;error.value=''
    try{
      const res=await api('ddl/details?'+new URLSearchParams({id:props.assignment.id}))
      res.html=DOMPurify.sanitize(res.html,{ALLOWED_ATTR:[]})
      data.value=res
    }catch(e){error.value=e.message}finally{busy.value=false}
  }
  onMounted(()=>{dialog.value.showModal();return load()})
  return {dialog,data,busy,error,load,fullTime,view}
},template:`
<dialog class="hwDetails" ref="dialog" @cancel.prevent="view?view=null:$emit('close')">
<file-viewer v-if="view" :file="view" @close="view=null"></file-viewer>
<div v-show="!view">
<div class="line"><div class="grow"><small>{{assignment.course}}</small><h2>{{data?.title||assignment.title}}</h2></div>
<button title="刷新详情" @click="load" :disabled="busy"><ico n="RefreshCw"/></button><button title="关闭" @click="$emit('close')"><ico n="X"/></button></div>
<div class="hwBody">
<p v-if="busy">正在读取 Canvas 作业和提交历史…</p><p v-if="error" class="red">{{error}}</p>
<template v-if="data">
<div class="hwFacts">截止 {{fullTime(data.due)}} <span v-if="data.points!=null"> · 满分 {{data.points}}</span> <span v-if="data.extensions.length"> · 允许 {{data.extensions.join('、')}}</span></div>
<h3>作业要求</h3><article v-if="data.html" v-html="data.html"></article><p v-else>老师未填写文字说明。</p>
</template>
<learning-panel :obj="assignment.id" :key="assignment.id"></learning-panel>
<template v-if="data">
<h3>老师的附件 <small>{{data.files.length}}</small></h3>
<material-files v-if="data.files.length" :files="data.files" @preview="view=$event"></material-files><p v-else>未找到 Canvas 附件。</p>
<h3>我的提交</h3><p v-for="w in data.warnings" class="red">{{w}}</p>
<div v-for="s in data.history" :key="s.attempt" class="attempt">
<b>第 {{s.attempt}} 次</b> <small v-if="s.at">{{fullTime(s.at)}}</small>
<pre v-if="s.body">{{s.body}}</pre><material-files v-if="s.files.length" :files="s.files" @preview="view=$event"></material-files>
<p v-else>本次提交没有可下载的文件。</p></div><p v-if="!data.history.length">暂无可显示的提交记录。</p>
</template></div>
<div class="line hwActions"><button @click="$emit('open')"><ico n="ExternalLink"/>打开 Canvas</button>
<div class="grow"></div><button class="primary" v-if="data?.can_upload" @click="$emit('submit')">{{assignment.submitted?'重新提交':'提交文件'}}</button></div>
</div></dialog>`})
