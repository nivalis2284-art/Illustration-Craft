'use strict'
let following = true, remoteHead, polling = false
function freeToFollow() {
  return following && !dirty && !undo.length && !redo.length && !drag && !dlg.open &&
    !pending && mode === 'view' && !solo && tool === 'pan' && m.revision === m.head &&
    !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)
}
function syncLabel() {
  if (!m) return
  const newer = remoteHead !== m.head, historic = m.revision !== m.head
  active('live', following)
  $('live').textContent = following ? (dirty || mode!=='view' || solo || undo.length || redo.length ? '跟随待机' : '● 跟随') : '已暂停'
  $('sync').textContent = (newer ? (dirty ? '有新版 · 本地修改已保留' : '有新版') :
    historic ? '历史' : dirty ? '编辑中' : '已保存') + '  ·  ' + m.revision.slice(0,7)
  $('sync').classList.toggle('newer',newer)
  show('latest', newer || historic)
  $('latest').textContent = dirty ? '处理修改' : '看新版'
}
async function checkHead() {
  if (polling || !m || document.hidden) return
  polling = true
  const project = m, ticket = openTicket
  try {
    const r = await api('head', {id:project.id})
    if (project !== m || openTicket !== ticket) return
    remoteHead = r.revision
    syncLabel()
    if (remoteHead === m.head || !freeToFollow()) return
    const newer = await api('open',{id:m.id})
    if (project !== m || ticket !== openTicket || !freeToFollow() || newer.head !== newer.revision) return
    await openProject(m.id,null,newer,m.width === newer.width && m.height === newer.height)
    toast('跟随新版 · ' + (m.versionInfo[m.head]?.changeNote || m.head.slice(0,7)))
  } catch {
    if (m === project) $('sync').textContent = '暂时离线 · 正在重试'
  } finally {polling = false}
}
on('live',()=>{
  if (!m) return
  if (m.revision !== m.head) return toast('请先返回最新版')
  following = !following
  syncLabel()
  if (following) checkHead()
})
on('latest',()=>{
  if (dirty) return $('save').click()
  if (guard()) openProject(m.id)
})
setInterval(checkHead,1800)
document.addEventListener('visibilitychange',checkHead)

async function bindMarks(region,old) {
  const box = $('objectRef'), hint=$('objectHint'), layer=$('related')
  if (old?.objects?.length) box.add(new Option(old.objects[0],old.objects[0],true,true))
  try {
    const {candidates} = await api('marks',{ ...ctx(),region })
    if (!box.isConnected) return
    for (const mark of [...candidates].reverse()) {
      if (mark.id !== old?.objects?.[0]) box.add(new Option(mark.name+' · '+mark.id,mark.id))
    }
    hint.textContent = candidates.length ? '中心附近有 '+candidates.length+' 个候选，可能含被遮挡的笔迹。' : '中心附近没有笔迹，可以直接标记范围。'
    box.onchange=()=>{
      const found=candidates.find(o=>o.id===box.value)
      if (found) layer.value=found.layer
    }
    layer.onchange=()=>{ box.value='' }
  } catch {hint.textContent='未能定位笔迹，仍可保存范围。'}
}

on('tone',()=>{
  let layer=current()
  if (locked(layer)) return
  const sliders=[['exposure','曝光'],['temperature','冷暖'],['saturation','饱和度']]
  const tone=layer.studioTone || {}
  modal('局部调色 · '+layer.name, '<p>在原有效果之上添加可撤销调整。归零后恢复原色。</p>'+
    sliders.map(([id,label])=>'<label>'+label+'<input type="range" min="-100" max="100" value="'+
    Math.round((tone[id]||0)*100)+'" id="'+id+'"><output></output></label>').join('')+
    '<button id="neutral">全部归零</button>',()=>{
      const value=Object.fromEntries(sliders.map(([id])=>[id,+$(id).value/100]))
      modify(()=>{ layer.studioTone=value })
    },'应用到选中层')
  for (const [id] of sliders) {
    const r=$(id)
    r.oninput=()=>r.nextElementSibling.textContent=r.value
    r.oninput()
  }
  on('neutral',()=>sliders.forEach(([id])=>{ $(id).value=0; $(id).oninput() }))
})

function player(title,screen,extras='') {
  modal(title,'<div id="screen">'+screen+'</div><div class="row transport">'+
   '<button id="play" class="primary">播放</button><input aria-label="进度" type="range" id="seek" min="0" value="0">'+
   '<span id="counter"></span></div><div class="row" id="stamp"></div><p id="chapter"></p>'+extras)
  dlg.classList.add('cinema')
  dlg.addEventListener('close',()=>dlg.classList.remove('cinema'),{once:true})
}
on('replay',()=>{
  if (!m) return
  const list=[...m.versions].reverse(), info=m.versionInfo, id=m.id
  player('真实回顾 · 已保存的版本','<img id="historyArt" alt="正在读取存档">','<small>按保存顺序逐版展示，停留时间为阅读节奏。未记录的中间过程不补帧。</small>')
  const art=$('historyArt'), range=$('seek'), btn=$('play')
  let token=0, playing=false, timer, index=0
  range.max=list.length-1
  function pause(){clearTimeout(timer); playing=false; btn.textContent='播放'}
  function next(){
    clearTimeout(timer)
    if(index===list.length-1) return pause()
    if (playing) timer=setTimeout(()=>frame(index+1),1600)
  }
  async function frame(i){
    const n=++token, rev=list[i], rec=info[rev]||{}
    index=i
    range.value=i
    $('counter').textContent=(i+1)+' / '+list.length
    $('stamp').textContent='正在读取 '+rev.slice(0,7)
    $('chapter').textContent=''
    art.style.visibility='hidden'
    try {
      const file=await api('render',{id,rev,size:800})
      if(n!==token || !dlg.open) return
      source(art,URL.createObjectURL(file))
      await art.decode()
      if(n!==token || !dlg.open) return
      art.style.visibility='visible'
      $('stamp').textContent=[rev.slice(0,7),rec.author,rec.branch,rec.savedAt&&new Date(rec.savedAt).toLocaleString(),
        rec.parentRevision&&'来自 '+rec.parentRevision.slice(0,7)].filter(Boolean).join('   ·   ')
      $('chapter').textContent=rec.changeNote||'没有保存修改说明'
      next()
    } catch(e) { if(n===token){pause(); $('stamp').textContent=e.message} }
  }
  range.oninput=()=>{pause();frame(+range.value)}
  btn.onclick=()=>{
    if(playing) return pause()
    playing=true
    btn.textContent='暂停'
    if(index===list.length-1) frame(0)
    else if(art.style.visibility!=='hidden') next()
  }
  dlg.addEventListener('close',()=>{++token;pause();source(art)},{once:true})
  frame(0)
})
on('showcase',()=>{
  modal('艺术化演示','<p>打开画者编排的演示 JSON。笔路、铺色和镜头均来自方案，独立于画稿与历史记录。</p><button id="openScore" class="primary">打开本地方案</button>')
  on('openScore',()=>$('score').click())
})
$('score').onchange=async e=>{
  const f=e.target.files[0]
  e.target.value=''
  if (!f) return
  try {
    if(f.size>48*1024**2) throw Error('演示文件过大')
    const data=JSON.parse(await f.text())
    player('艺术化演示 · '+data.title,'<canvas id="showCanvas"></canvas>')
    const stop=await playScore(data)
    if(!dlg.open) stop()
    else dlg.addEventListener('close',stop,{once:true})
  } catch(err){modal('无法打开演示','<p>'+esc(err.message)+'</p>')}
}
start()
