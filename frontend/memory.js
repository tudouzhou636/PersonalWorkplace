app.component('MemoryCenter',{
 props:['temporary'],emits:['run','refresh'],
 setup(props,{emit,expose}){
  const box=ref(),q=ref(''),group=ref(''),error=ref(''),data=ref({policy:{},items:[]})
  const labels={start_at:'最早 HH:MM',stop_at:'最晚 HH:MM',period:'偏好时段（晚上）',weekends:'周末 true / false',daily:'每日上限（分）',block:'单段（分）',workload:'每项预计（分）'}
  const names={study:'学习偏好',workflow:'流程',episode:'完成记录'}
  const form=ref({key:'start_at',value:'09:00',course:'',days:30})
  const visible=computed(()=>data.value.items.filter(r=>(!group.value||r.kind===group.value||r.state===group.value)&&
    [labels[r.key],r.key,r.scope,r.source,r.value].join(' ').includes(q.value)))
  async function update(path='',method='GET',body){
   error.value=''
   try{
    if(method!=='GET')await api('memories'+path,method,body)
    data.value=await api('memories')
    if(method!=='GET')emit('refresh')
   }catch(e){error.value=e.message}
  }
  function open(path){
   box.value.showModal()
   if(path)update('/'+path,'POST')
   else update()
  }
  function edit(r){form.value={key:r.key,value:String(r.value),course:r.scope,days:30};box.value.scrollTop=0}
  function clear(){if(confirm('清空全部记忆及候选？')&&confirm('清空后无法撤销，继续？'))update('/all?confirm=true','DELETE')}
  function run(i){box.value.close();emit('run',i)}
  Vue.onDeactivated(()=>box.value?.close())
  expose({open})
  return {box,data,form,visible,labels,names,edit,update,clear,run,error,q,group}
 },
 template:`<dialog class="memoryBox" ref="box">
 <div class="line"><h2>记忆中心</h2><div class="grow"></div><button @click="box.close()">返回对话</button></div>
 <div class="line wrap"><label v-for="(title,k) in {enabled:'本机读取',extract:'提取当前用户偏好',sharing:'允许模型参考'}">
 <input type="checkbox" :checked="data.policy[k]" @change="update('/policy','PUT',{...data.policy,[k]:$event.target.checked})">{{title}}</label></div>
 <p>模型还需聊天共享和排程授权。暂停读取会撤销关联草案。临时对话不读写记忆，聊天记录单独保留。</p>
 <p>试试「以后晚上学习」「记住每段30分钟」「忘掉学习偏好」。晚上按 18:00 起排。</p>
 <form class="line wrap" @submit.prevent="update('','POST',form)">
 <select v-model="form.key"><option v-for="(label,k) in labels" :value="k">{{label}}</option></select>
 <input aria-label="偏好值" required v-model.trim="form.value" placeholder="偏好值">
 <input v-model.trim="form.course" placeholder="已有课程全名（空为通用）">
 <label>有效天数 <input type="number" min="1" max="365" required v-model.number="form.days"></label>
 <button class="primary">保存或替换同项</button>
 </form>
 <p class="red" role="alert">{{error}}</p>
 <div class="line wrap"><input placeholder="搜索记忆" v-model="q"><select v-model="group"><option value="">全部分类</option><option v-for="(n,k) in names" :value="k">{{n}}</option><option value="candidate">候选</option></select></div>
 <article v-for="r in visible" :key="r.id">
 <b>{{r.scope||'通用'}} · {{labels[r.key]||names[r.kind]}} · {{r.kind==='episode'?'已完成，用时未知':String(r.value)}}</b>
 <p>{{r.source}} · {{r.basis}} · {{({active:'已确认',candidate:'候选',expired:'已失效'})[r.state]}} · {{new Date(r.expires*1000).toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai'})}} 到期</p>
 <button v-if="r.state==='candidate'" @click="update('/'+r.id+'/confirm','POST')">确认</button>
 <button v-if="r.kind==='study'" @click="edit(r)">编辑</button>
 <button v-if="r.kind==='workflow'" :disabled="temporary||r.state!=='active'" @click="run(r.id)">按本次授权执行</button>
 <button @click="update('/'+r.id,'DELETE')">{{r.state==='candidate'?'拒绝':'删除'}}</button>
 </article>
 <p v-if="!visible.length">暂无匹配记忆</p>
 <button @click="clear">清空全部记忆</button>
 </dialog>`
})
