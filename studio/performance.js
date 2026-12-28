'use strict'
// Only play explicitly timed strokes, paint masks and shots supplied by the artist.
async function playScore(data) {
  const get=id=>document.getElementById(id)
  const canvas=get('showCanvas'), seek=get('seek'), play=get('play')
  const {duration,frame,tracks,shots,chapters}=data
  const finite=x=>typeof x==='number' && Number.isFinite(x)
  if(data.format!=='craft-score-1'||!finite(duration)||duration<=0||duration>3600||
    !Array.isArray(tracks)||tracks.length>100||!frame.every(finite)||frame.length!==4||
    frame[2]<=0||frame[3]<=0||!shots.length||!chapters.length) throw Error('无效的演示方案')
  const [left,top,w,h]=frame
  const W=1200,H=Math.round(W*h/w)
  if(!finite(H)||H<100||H>2200) throw Error('画幅超出范围')
  canvas.width=W
  canvas.height=H
  const ctx=canvas.getContext('2d')
  const tile=document.createElement('canvas')
  tile.width=W; tile.height=H
  const brush=tile.getContext('2d')
  let n=0, cachedPixels=0, imagePixels=0
  for(const [at,cx,cy,z] of shots)
    if(![at,cx,cy,z].every(finite)||z<=0||z>25) throw Error('镜头参数错误')
  for(const layer of tracks) {
    if(layer.image) {
      if(!/^data:image\/png;base64,/.test(layer.image)) throw Error('只支持内嵌 PNG')
      const im=new Image()
      im.src=layer.image
      await im.decode()
      imagePixels+=im.width*im.height
      if(im.width*im.height>16777216||imagePixels>64000000) throw Error('分件过大')
      layer.im=im
    }
    layer.strokes=(layer.paths||[]).map(([time,span,width,d])=>{
      if(++n>3000||![time,span,width].every(finite)||span<=0||width<=0||width>5000||
        typeof d!=='string'||d.length>30000) throw Error('笔迹参数错误')
      let p=document.createElementNS('http://www.w3.org/2000/svg','path')
      p.setAttribute('d',d)
      const length=p.getTotalLength()
      if(!length) throw Error('空笔迹')
      return {time,span,width,path:new Path2D(d),length}
    })
    if(!layer.im&&!layer.strokes.length) throw Error('缺少绘制内容')
  }
  const ease=x=>x*x*(3-2*x)
  function frameAt(t) {
    let j=shots.findIndex(r=>r[0]>t)
    let a=shots[j<0?shots.length-1:Math.max(j-1,0)], b=shots[j]||a
    const u=a===b?0:ease((t-a[0])/(b[0]-a[0]))
    const [_,cx,cy,z]=a.map((q,i)=>q+(b[i]-q)*u)
    ctx.setTransform(1,0,0,1,0,0)
    ctx.fillStyle='#0c304d';ctx.fillRect(0,0,W,H)
    const transform=[W*z/w,0,0,H*z/h,W/2-cx*W*z/w,H/2-cy*H*z/h]
    for(const layer of tracks) {
      if(t<(layer.at||0)||t>=(layer.until??Infinity)) continue
      ctx.globalAlpha=layer.opacity??1
      if(!layer.strokes.length){
        ctx.setTransform(...transform)
        ctx.drawImage(layer.im,left,top,w,h)
        continue
      }
      if(!layer.strokes.some(s=>s.time<t)) continue
      // Rasterize a finished mask only once, in the source's own coordinates.
      // Seeking back to an unfinished stroke always recomputes its partial path.
      if(layer.im && layer.strokes.every(s=>t>=s.time+s.span)) {
        const iw=layer.im.width, ih=layer.im.height
        if(!layer.masked && cachedPixels+iw*ih<=16000000){
          const plate=document.createElement('canvas')
          plate.width=iw;plate.height=ih
          const g=plate.getContext('2d')
          g.setTransform(iw/w,0,0,ih/h,-left*iw/w,-top*ih/h)
          g.lineJoin=g.lineCap='round'
          for(const s of layer.strokes){g.lineWidth=s.width;g.stroke(s.path)}
          g.globalCompositeOperation='source-in'
          g.setTransform(1,0,0,1,0,0)
          g.drawImage(layer.im,0,0)
          layer.masked=plate
          cachedPixels+=iw*ih
        }
        if(layer.masked){
          ctx.setTransform(...transform)
          ctx.drawImage(layer.masked,left,top,w,h)
          continue
        }
      }
      brush.setTransform(1,0,0,1,0,0)
      brush.clearRect(0,0,W,H)
      brush.setTransform(...transform)
      brush.lineJoin=brush.lineCap='round'
      brush.strokeStyle=layer.color||'#fff'
      for(const s of layer.strokes) {
        if(t<=s.time) continue
        let progress=Math.min(1,(t-s.time)/s.span)
        brush.lineWidth=s.width*(progress<.1?Math.sqrt(progress*10):1)
        brush.setLineDash(progress===1?[]:[s.length*(.5*progress+.5*ease(progress)),s.length+1])
        brush.stroke(s.path)
      }
      if(layer.im) {
        brush.globalCompositeOperation='source-in'
        brush.drawImage(layer.im,left,top,w,h)
        brush.globalCompositeOperation='source-over'
      }
      ctx.setTransform(1,0,0,1,0,0)
      ctx.drawImage(tile,0,0)
    }
    ctx.globalAlpha=1
    const chapter=[...chapters].reverse().find(q=>q[0]<=t)||chapters[0]
    get('stamp').textContent=chapter[1]
    get('chapter').textContent=chapter[2]
    seek.value=t
    get('counter').textContent=t.toFixed(1)+' / '+duration+' s'
  }
  seek.max=duration;seek.step=.01
  let tick=0, start=0, cursor=0
  function pause(){cancelAnimationFrame(tick);tick=0;play.textContent='播放'}
  function advance(now){
    cursor=Math.min(duration,Math.max(0,(now-start)/1000))
    frameAt(cursor)
    if(cursor>=duration)pause()
    else tick=requestAnimationFrame(advance)
  }
  play.onclick=()=>{
    if(tick) return pause()
    if(cursor>=duration) cursor=0
    start=performance.now()-cursor*1000
    play.textContent='暂停'
    tick=requestAnimationFrame(advance)
  }
  seek.oninput=()=>{pause();cursor=+seek.value;frameAt(cursor)}
  frameAt(0)
  return pause
}
