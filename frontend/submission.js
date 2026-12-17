app.component('SubmissionDialog',{
  props:['assignment'],emits:['close','open','success'],
  setup(props,{emit}){
    const dialog=ref(null),info=ref(null),files=ref([]),receipt=ref(null),error=ref('')
    const sending=ref(false),review=ref(false),loading=ref(false)
    const accept=computed(()=>info.value?.extensions.map(s=>'.'+s).join(',')||'')
    const total=computed(()=>files.value.reduce((n,f)=>n+f.size,0))
    const size=n=>n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(2)+' MB'
    const date=t=>local(t*1000).replace('T',' ')
    function close(){if(!sending.value){dialog.value.close();emit('close')}}
    async function load(){
      loading.value=true; error.value=''
      try{info.value=await api('ddl/submission?'+new URLSearchParams({id:props.assignment.id}))}
      catch(e){error.value=e.message}finally{loading.value=false}
    }
    function select(event){
      const chosen=Array.from(event.target.files)
      event.target.value=''
      error.value=''
      const ext=info.value.extensions
      for(const f of chosen){
        if(!f.size)error.value='不能提交空文件 · '+f.name
        else if(ext.length&&!ext.some(x=>f.name.toLowerCase().endsWith('.'+x)))error.value='格式不符合要求 · '+f.name
        else if(files.value.some(x=>x.name.toLowerCase()===f.name.toLowerCase()))error.value='文件名重复 · '+f.name
        else files.value.push(f)
      }
    }
    async function submit(event){
      if(event.detail>1||!review.value||sending.value||!files.value.length||receipt.value)return
      sending.value=true;error.value=''
      const form=new FormData()
      form.append('id',props.assignment.id)
      form.append('version',info.value.version)
      for(const f of files.value)form.append('files',f,f.name)
      try{
        receipt.value=await api('ddl/submit','POST',form)
        emit('success')
      }catch(e){
        error.value=e instanceof TypeError?'连接已中断，请在 Canvas 核对提交记录，避免重复提交。':e.message
      }finally{sending.value=false}
    }
    onMounted(()=>{
      dialog.value.showModal()
      flush=async()=>{if(sending.value)throw new Error('正在提交，请稍候')}
      return load()
    })
    onUnmounted(()=>{flush=null})
    return {dialog,info,files,error,loading,load,accept,size,date,total,select,review,submit,receipt,sending,close}
  },
  template:`
<dialog ref="dialog" class="submitBox" aria-labelledby="submitTitle" @cancel.prevent="close">
  <div class="line">
    <h2 class="grow" id="submitTitle"><ico :n="receipt?'CircleCheck':'Upload'"/>{{receipt?'Canvas 已确认提交':review?'核对本次提交':'提交作业'}}</h2>
    <button @click="close" :disabled="sending" title="关闭"><ico n="X"/></button>
  </div>
  <div class="submitTarget">
    <p>{{assignment.course}}</p><h3>{{info?.title||assignment.title}}</h3>
    <p v-if="info">{{info.due?'截止于 '+date(info.due):'未设截止时间'}} <span v-if="info.remaining!==null"> · 剩余 {{info.remaining}} 次</span></p>
  </div>
  <p v-if="loading" role="status">正在读取 Canvas 提交要求…</p>
  <template v-else-if="receipt">
    <div class="receipt">{{date(receipt.at)}} · 已提交 {{receipt.count}} 个文件 <span v-if="receipt.attempt"> · 第 {{receipt.attempt}} 次提交</span></div>
  </template>
  <p v-else-if="info?.reason" class="notice">{{info.reason}}</p>
  <template v-else-if="info">
    <p v-if="info.submitted" class="notice">这份作业已有提交记录。确认后将新增一次提交，请选齐本次要交的所有文件。</p>
    <p v-if="info.group" class="notice">这是小组作业，本次提交可能计入全组。</p>
    <p v-if="info.late" class="notice">已超过截止时间，Canvas 可能标记为迟交。</p>
    <template v-if="!review">
      <label class="fileSelect"><ico n="FolderOpen"/>选择本地文件
        <input type="file" multiple :accept="accept" @change="select">
        <small>{{accept?'允许格式 · '+accept:'可多选文件，请按作业要求选择格式'}}</small>
      </label>
      <p>文件只在最终确认后上传。</p>
    </template>
  </template>
  <div v-if="files.length" class="chosenFiles">
    <div class="line" v-for="(f,i) in files" :key="f.name"><ico n="FileText"/><span class="grow">{{f.name}}</span><small>{{size(f.size)}}</small>
      <button v-if="!review" title="移除文件" @click="files.splice(i,1);error=''"><ico n="X"/></button>
    </div>
    <p>共 {{files.length}} 个文件 · {{size(total)}}</p>
  </div>
  <p v-if="review&&!receipt&&!error" role="status">{{sending?'正在上传并提交，请等待 Canvas 回执…':'确认后将以当前 Canvas 账号正式提交这份作业。'}}</p>
  <div v-if="error" role="alert" class="notice red">{{error}}</div>
  <div class="line submitActions">
    <button class="webLink" @click="$emit('open')">打开 Canvas <ico n="ExternalLink"/></button><div class="grow"></div>
    <button v-if="!info&&error" @click="load">重试</button>
    <button v-if="receipt||info?.reason||(review&&error)" class="primary" @click="close">{{receipt?'完成':'关闭'}}</button>
    <template v-else-if="info">
      <button v-if="review" @click="review=false" :disabled="sending">返回修改</button>
      <button v-else @click="close">取消</button>
      <button v-if="!review" class="primary" :disabled="!files.length" @click="review=true;error=''">下一步，核对文件</button>
      <button v-else class="primary" :disabled="sending" @click="submit">{{sending?'提交中…':info.submitted?'确认重新提交':'确认提交到 Canvas'}}</button>
    </template>
  </div>
</dialog>`
})
