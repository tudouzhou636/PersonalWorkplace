app.component('DocumentEditor',{props:['initial'],emits:['edit'],setup(props,{emit}){
  const surface=ref(null)
  let editor, previous
  onMounted(()=>{
    editor=new toastui.Editor({
      el:surface.value,initialValue:props.initial,initialEditType:'wysiwyg',
      usageStatistics:false,autofocus:false,hideModeSwitch:true,
      language:'zh-CN',height:Math.max(390,window.innerHeight-238)+'px',
      placeholder:'写下今天的故事…',
      customHTMLSanitizer:html=>DOMPurify.sanitize(html,{FORBID_TAGS:['style','form','iframe','video','audio'],FORBID_ATTR:['style','target']}),
      toolbarItems:[['heading','bold','italic','strike'],['hr','quote'],['ul','ol','task','indent','outdent'],['table','link'],['code','codeblock']],
      hooks:{addImageBlobHook:()=>{say('图片请通过本地 Word 或 WPS 副本编辑。');return false}}
    })
    previous=editor.getMarkdown()
    editor.on('change',()=>{
      const value=editor.getMarkdown()
      if(previous!==value){previous=value;emit('edit',value)}
    })
  })
  Vue.onBeforeUnmount(()=>{editor?.destroy()})
  return {surface}
},template:'<div class="docSurface" ref="surface" @click.capture="e=>{if(e.target.closest(\'a\'))e.preventDefault()}"></div>'})

app.component('OfficeDialog',{props:['day','version'],emits:['close','loaded'],setup(props,{emit}){
  const dialog=ref(null),pending=ref(false),name=ref(''),incoming=ref(null),error=ref(''),note=ref('')
  const path='office/'+props.day
  async function run(fn){
    pending.value=true;error.value='';note.value=''
    try{await fn()}catch(e){error.value=e.message}finally{pending.value=false}
  }
  function open(action){
    return run(async()=>{
      try{
        await api(path+'/open','POST',{action,version:props.version})
        if(action!=='folder')note.value='已请求打开 DOCX。请在 Word 或 WPS 中保存后，再读取修改。'
      }finally{name.value=(await api(path)).name}
    })
  }
  function preview(){return run(async()=>{incoming.value=await api(path+'/preview')})}
  function apply(){return run(async()=>{
    const result=await api(path+'/import','PUT',{version:props.version,body:incoming.value.body})
    emit('loaded',result)
    say('已写回日记，原文已备份')
  })}
  onMounted(()=>{dialog.value.showModal();return run(async()=>{name.value=(await api(path)).name})})
  return {dialog,pending,name,incoming,open,preview,apply,error,note}
},template:`
<dialog class="officeDlg" ref="dialog" @cancel.prevent="!pending&&$emit('close')">
<div class="line"><h2 class="grow"><ico n="FilePenLine"/>Word / WPS · {{day}}</h2><button :disabled="pending" @click="$emit('close')"><ico n="X"/></button></div>
<template v-if="!incoming">
<p>生成当天的 DOCX 副本，用系统默认的 Word 或 WPS 打开。保存修改后，回到这里读取副本。</p>
<div class="line wrap"><button :disabled="pending" class="primary" @click="open('create')">生成副本并打开</button>
<button :disabled="pending" @click="open('folder')">打开副本目录</button></div>
<div v-if="name" class="hwFacts">最近修改的副本<br><strong>{{name}}</strong>
<div class="line"><button :disabled="pending" @click="open('reopen')">继续编辑</button><button class="primary" :disabled="pending" @click="preview">读取修改</button></div></div>
</template>
<template v-else><p>写回预览 · {{incoming.name}}</p>
<textarea v-model="incoming.body" rows="10"></textarea>
<div class="line"><button @click="incoming=null">返回</button><div class="grow"></div><button :disabled="pending||!incoming.body.trim()" @click="apply" class="primary">备份原文并写回日记</button></div></template>
<p class="notice">Markdown 保留正文和常用格式。图片、字体、精确排版等请保留在 DOCX 副本中。</p>
<p v-if="note">{{note}}</p><p v-if="error" class="red">{{error}}</p>
</dialog>`})
