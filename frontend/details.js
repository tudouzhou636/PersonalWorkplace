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
