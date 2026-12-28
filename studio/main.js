'use strict'
const $ = (id) => document.getElementById(id),
  all = (s) => [...document.querySelectorAll(s)],
  on = (id, fn) => ($(id).onclick = fn),
  show = (id, v) => ($(id).hidden = !v),
  active = (id, v) => $(id).classList.toggle('active', !!v)
const esc = (v) =>
  String(v ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
const opt = (v, s) => '<option value="' + esc(v) + '">' + esc(s) + '</option>',
  el = (s, c) => Object.assign(document.createElement(s), c)
const board = $('board'),
  stage = $('stage'),
  dlg = $('modal'),
  body = $('body')
for (let b of all('[data-i]')) b.insertAdjacentHTML('afterbegin', icon(b.dataset.i))
let openTicket = 0,
  m,
  t,
  base,
  sel = new Set(),
  collapsed = new Set(),
  undo = [],
  redo = [],
  rows,
  mode = 'view',
  tool = 'pan',
  solo = null,
  dirty = false
let projects = [],
  epoch = 0,
  thumbs = new Map(),
  pending = 0,
  timer,
  zoom = 1,
  x = 0,
  y = 0,
  fit = true,
  flip = false,
  drag = null,
  space = false,
  pos = 0.5
const current = () => rows.get([...sel].at(-1)),
  snap = () => JSON.stringify(t),
  ctx = () => ({ id: m.id, rev: m.revision, state: t })
function toast(s) {
  $('toast').textContent = s
  show('toast', 1)
  clearTimeout(timer)
  timer = setTimeout(() => show('toast', 0), 4300)
}
function modal(title, html, go, label = '确定') {
  $('caption').textContent = title
  body.innerHTML =
    html +
    '<div class="error"></div>' +
    (go ? '<div class="submit"><button class="primary" id="go">' + label + '</button></div>' : '')
  if (!dlg.open) dlg.showModal()
  if (go)
    on('go', async (e) => {
      let b = e.currentTarget
      b.disabled = true
      try {
        if ((await go()) !== false) dlg.close()
      } catch (err) {
        body.querySelector('.error').textContent = err.message
      } finally {
        b.disabled = false
      }
    })
}
on('close', () => dlg.close())
function ask(title, fn, value = '') {
  modal(
    title,
    '<input style="width:100%" maxlength="140" id="field" value="' + esc(value) + '">',
    () => {
      let v = $('field').value.trim()
      if (!v) throw Error('请填写名称')
      fn(v)
    },
  )
  $('field').select()
}
dlg.onkeydown = (e) => {
  if (e.key === 'Enter' && !e.isComposing && e.target.tagName === 'INPUT' && $('go')) $('go').click()
}
async function api(op, data = {}, file) {
  const h = { 'X-Craft': document.querySelector('meta[name=craft]').content }
  if (file) h['X-Name'] = encodeURIComponent(file.name)
  const r = await fetch('/api/' + op, { method: 'POST', headers: h, body: file || JSON.stringify(data) })
  if (!r.ok) throw Error((await r.json()).error || '操作失败')
  return op === 'render' ? r.blob() : r.json()
}
window.addEventListener('unhandledrejection', (e) => toast(e.reason.message))
window.onbeforeunload = (e) => {
  if (dirty) {
    e.preventDefault()
    e.returnValue = true
  }
}
function busy(delta) {
  pending += delta
  show('busy', pending > 0)
}
function guard() {
  return !dirty || confirm('有未保存的修改，放弃并继续？')
}
function source(img, url) {
  if (img.src.startsWith('blob:')) URL.revokeObjectURL(img.src)
  if (url) img.src = url
  else img.removeAttribute('src')
}
let refBlob = null,
  jobs = new Map(),
  generation = 0
async function image(id, args) {
  const n = (jobs.get(id) || 0) + 1
  jobs.set(id, n)
  const v = generation
  busy(1)
  try {
    let blob = await api('render', args)
    if (v !== generation || n !== jobs.get(id)) return
    let url = URL.createObjectURL(blob),
      tmp = new Image()
    tmp.src = url
    await tmp.decode()
    if (v === generation && n === jobs.get(id)) {
      source($(id), url)
      if (id === 'art') {
        show('stage', 1)
        draftLoaded = tmp.naturalWidth < m.width
        $('type').textContent = draftLoaded ? '快速预览 · 放大后重绘' : sourceType
        if (draftLoaded && (zoom * devicePixelRatio >= 0.55 || mode === 'split')) {
          draftLoaded = false
          render()
        }
      }
    } else URL.revokeObjectURL(url)
  } finally {
    busy(-1)
  }
}
let rt,
  draftLoaded = false,
  sourceType = ''
function render() {
  clearTimeout(rt)
  jobs.set('art', (jobs.get('art') || 0) + 1)
  rt = setTimeout(
    () =>
      image('art', {
        ...ctx(),
        only: solo,
        size: 32000,
        draft: mode !== 'split' && zoom * devicePixelRatio < 0.55,
      }),
    65,
  )
}
async function thumbnails(seq) {
  for (let i of all('img[data-q]')) {
    if (seq !== epoch) return
    if (!i.isConnected) continue
    let key = i.dataset.q
    if (!thumbs.has(key)) {
      let q = i.dataset.k ? { id: i.dataset.k } : { id: m.id, rev: m.revision, only: key }
      try {
        let b = await api('render', { ...q, thumb: true, size: 180 })
        if (seq !== epoch) return
        thumbs.set(key, URL.createObjectURL(b))
      } catch {
        continue
      }
    }
    i.src = thumbs.get(key)
  }
}
function library() {
  let card = (p) =>
    '<button data-id="' +
    esc(p.id) +
    '" class="' +
    (m?.id === p.id ? 'active' : '') +
    '">' +
    (p.path ? icon('pen') : '<img alt="" data-k="' + p.id + '" data-q="p_' + p.id + '">') +
    '<span>' +
    esc(p.title) +
    '<small>' +
    p.width +
    ' × ' +
    p.height +
    '</small></span></button>'
  let paths = projects.filter((p) => p.path)
  $('projects').innerHTML =
    projects
      .filter((p) => !p.path)
      .map(card)
      .join('') +
    (paths.length
      ? '<details ' +
        (paths.some((p) => p.id === m?.id) ? 'open' : '') +
        '><summary>路径研究 · ' +
        paths.length +
        '</summary>' +
        paths.map(card).join('') +
        '</details>'
      : '')
  for (let b of all('#projects button'))
    b.onclick = () => {
      if (guard()) openProject(b.dataset.id)
    }
}
async function openProject(id, rev, loaded, keepView = false) {
  busy(1)
  try {
    const ticket = ++openTicket,
      n = loaded || (await api('open', { id, rev }))
    if (ticket !== openTicket) return
    refBlob = null
    ++generation
    ++epoch
    clearTimeout(rt)
    for (let [key, url] of thumbs)
      if (!key.startsWith('p_') || (loaded && (!keepView || key==='p_'+id))) {
        URL.revokeObjectURL(url)
        thumbs.delete(key)
      }
    for (let b of all('button')) b.disabled = false
    m = n
    if (!keepView) following = m.head === m.revision
    remoteHead = m.head
    t = {
      layers: m.layers,
      presets: m.presets || [],
      annotations: m.annotations || [],
      bookmarks: m.bookmarks || [],
    }
    base = snap()
    t = JSON.parse(base)
    undo = []
    redo = []
    solo = null
    if (!keepView) sel.clear()
    if (!keepView) collapsed = new Set(
      t.layers.filter((l) => l.group && (t.layers.length > 90 || l.id === 'studies')).map((l) => l.id),
    )
    if (!keepView) $('search').value = ''
    $('title').textContent = m.title
    $('size').textContent = m.width + ' × ' + m.height
    $('type').textContent =
      m.head !== m.revision
        ? '历史版本'
        : m.title.includes('路径研究')
          ? '路径版'
          : m.warnings?.[0]?.includes('烘焙')
            ? '外观分层'
            : ''
    $('notice').textContent = (m.warnings || []).join(' ')
    show('notice', !!m.warnings?.length)
    document.body.classList.remove('showL', 'showR')
    show('empty', false)
    if (!keepView) show('stage', false)
    draftLoaded = false
    sourceType = $('type').textContent
    if (!keepView) source($('art'))
    source($('compare'))
    if (!keepView) flip = false
    active('flip', flip)
    library()
    setMode('view')
    if (!keepView || fit) fitView()
    refresh()
  } finally {
    busy(-1)
  }
}
async function start() {
  projects = await api('list')
  if (projects.length) await openProject(projects[0].id)
  else {
    library()
    show('empty', true)
    for (let b of all('button:not(#help,#welcome,#import,#toggleL,#toggleR)')) b.disabled = true
  }
}
function modify(fn, draw = true) {
  if (!m) return
  let prev = snap()
  fn()
  if (prev === snap()) return
  undo.push(prev)
  if (undo.length > (t.layers.length > 500 ? 15 : 65)) undo.shift()
  redo = []
  refresh(draw)
}
function historyMove(a, b) {
  if (!a.length) return
  b.push(snap())
  t = JSON.parse(a.pop())
  solo = null
  refresh()
}
on('undo', () => historyMove(undo, redo))
on('redo', () => historyMove(redo, undo))
function refresh(draw = true) {
  dirty = snap() !== base
  syncLabel()
  $('dirty').textContent = dirty ? '●' : ''
  $('undo').disabled = !undo.length
  $('redo').disabled = !redo.length
  rows = new Map(t.layers.map((l) => [l.id, l]))
  sel = new Set([...sel].filter((k) => rows.has(k)))
  if (!sel.size && t.layers.length)
    sel.add(
      (t.layers.find((v) => v.id === 'figure') || t.layers.find((v) => v.visible) || t.layers[0]).id,
    )
  $('nCount').textContent = t.annotations.length || ''
  $('amount').textContent = t.layers.length
  tree()
  presets()
  notes()
  layout()
  if (draw) render()
}
const blends = {
  normal: '正常',
  multiply: '正片叠底',
  screen: '滤色',
  overlay: '叠加',
  darken: '变暗',
  lighten: '变亮',
  softlight: '柔光',
  add: '线性减淡',
  erase: '擦除',
  mask: '蒙版',
}
$('blend').innerHTML = Object.entries(blends)
  .map(([k, v]) => opt(k, v))
  .join('')
function parents(l) {
  let p = []
  while (l?.parent) {
    l = rows.get(l.parent)
    if (l) p.push(l)
  }
  return p
}
const locked = (l) => !l || l.locked || parents(l).some((q) => q.locked)
function controls() {
  let l = current()
  for (let id of ['blend', 'opacity', 'rename', 'up', 'down', 'parent', 'group', 'tone'])
    $(id).disabled = !!locked(l)
  $('solo').disabled = $('part').disabled = !l
  $('lock').disabled = !l || parents(l).some((q) => q.locked)
  $('lock').innerHTML = icon(l?.locked ? 'lock' : 'unlock')
  active('lock', l?.locked)
  active('solo', solo)
  $('solo').textContent = solo ? '退出独显' : '独显'
  $('rename').value = l?.name || ''
  $('blend').value = l?.blend || 'normal'
  $('opacity').value = Math.round((l?.opacity ?? 1) * 100)
  $('opText').textContent = $('opacity').value + '%'
}
function choose(l, multi = false, scroll = false) {
  if (!multi) sel.clear()
  if (sel.has(l.id) && sel.size > 1) sel.delete(l.id)
  else sel.add(l.id)
  if (solo) {
    solo = current().id
    render()
  }
  if (scroll) {
    $('search').value = ''
    parents(l).forEach((p) => collapsed.delete(p.id))
    tree()
    $('layers').querySelector('.on')?.scrollIntoView({ block: 'nearest' })
  } else {
    for (let b of all('.layer')) b.classList.toggle('on', sel.has(b.dataset.id))
    controls()
  }
}
function tree() {
  controls()
  const q = $('search').value.trim().toLowerCase(),
    child = new Map(),
    visible = new Set()
  for (let l of [...t.layers].reverse()) {
    let k = l.parent || ''
    if (!child.has(k)) child.set(k, [])
    child.get(k).push(l)
    if (q && l.name.toLowerCase().includes(q)) for (let p of [l, ...parents(l)]) visible.add(p.id)
  }
  function branch(id, depth) {
    return (child.get(id) || [])
      .map((l) => {
        if (q && !visible.has(l.id)) return ''
        let open = q || !collapsed.has(l.id),
          dim = !l.visible || parents(l).some((p) => !p.visible) || l.requires?.some(id=> {
             const ref=rows.get(id)
             return !ref || [ref,...parents(ref)].some(p=>!p.visible || !p.opacity)
           })
        let tag = l.group
          ? '<button class="arr">' + icon(open ? 'down' : 'next') + '</button>' + icon('folder')
          : t.layers.length > 90
            ? icon('pen')
            : '<img alt="" data-q="' + esc(l.id) + '">'
        return (
          '<div data-id="' +
          esc(l.id) +
          '" title="' +
          esc(l.name) +
          '" class="layer ' +
          (l.group ? 'group ' : '') +
          (dim ? 'muted ' : '') +
          (sel.has(l.id) ? 'on' : '') +
          '"><button class="eye" title="显示或隐藏">' +
          icon(l.visible ? 'eye' : 'off') +
          '</button><i style="width:' +
          Math.min(depth * 12, 56) +
          'px"></i>' +
          tag +
          '<span>' +
          esc(l.name) +
          '</span>' +
          (l.mask ? icon('grid') : '') +
          (l.locked ? icon('lock') : '') +
          (l.opacity < 1 ? '<small>' + Math.round(l.opacity * 100) + '%</small>' : '') +
          '</div>' +
          (open ? branch(l.id, depth + 1) : '')
        )
      })
      .join('')
  }
  $('layers').innerHTML = branch('', 0)
  thumbnails(++epoch)
}
$('layers').onclick = (e) => {
  let d = e.target.closest('.layer')
  if (!d) return
  let l = rows.get(d.dataset.id)
  if (e.target.closest('.eye')) {
    solo = null
    modify(() => (l.visible = !l.visible))
  } else if (e.target.closest('.arr')) {
    if (collapsed.has(l.id)) collapsed.delete(l.id)
    else collapsed.add(l.id)
    tree()
  } else choose(l, e.ctrlKey || e.metaKey)
}
$('search').oninput = () => {
  if (m) tree()
}
on('lock', () => {
  let l = current()
  if (l) modify(() => (l.locked = !l.locked), false)
})
on('solo', () => {
  solo = solo ? null : current().id
  controls()
  presets()
  render()
})
$('opacity').oninput = () => {
  $('opText').textContent = $('opacity').value + '%'
}
$('opacity').onchange = () =>
  modify(() => {
    current().opacity = +$('opacity').value / 100
    solo = null
  })
$('blend').onchange = () => modify(() => (current().blend = $('blend').value))
$('rename').onchange = () => {
  let v = $('rename').value.trim()
  if (v) modify(() => (current().name = v), false)
  else controls()
}
function move(dir) {
  let l = current(),
    siblings = t.layers.filter((v) => v.parent === l.parent),
    other = siblings[siblings.indexOf(l) + dir]
  if (!other || locked(other)) return toast('无法越过边界或锁定层')
  let a = t.layers.indexOf(l),
    b = t.layers.indexOf(other)
  modify(() => {
    t.layers[a] = other
    t.layers[b] = l
  })
}
on('up', () => move(1))
on('down', () => move(-1))
on('group', () => {
  let list = t.layers.filter((v) => sel.has(v.id)),
    a = list[0]
  if (!a || list.some((v) => v.parent !== a.parent || locked(v)))
    return toast('请选择同一组内未锁定的图层')
  let siblings = t.layers.filter((v) => v.parent === a.parent)
  if (siblings.indexOf(list.at(-1)) - siblings.indexOf(a) + 1 !== list.length)
    return toast('请连续选择同级图层，避免改变遮挡关系')
  ask('新建组 · ' + list.length + ' 层', (name) =>
    modify(() => {
      let id = 'new_' + crypto.randomUUID().replaceAll('-', '')
      t.layers.splice(t.layers.indexOf(a), 0, {
        id,
        name,
        visible: true,
        opacity: 1,
        blend: 'normal',
        group: true,
        parent: a.parent || null,
      })
      for (let v of list) v.parent = id
      sel = new Set([id])
    }),
  )
})
on('parent', () => {
  let l = current(),
    groups = t.layers.filter((v) => v.group && !locked(v) && v !== l && !parents(v).includes(l))
  modal(
    '移至组',
    '<label>目标组<select id="targetGroup">' +
      opt('', '顶层') +
      groups.map((v) => opt(v.id, v.name)).join('') +
      '</select></label><p>将按目标组的变换和蒙版重新合成。</p>',
    () =>
      modify(() => {
        l.parent = $('targetGroup').value || null
        collapsed.delete(l.parent)
      }),
  )
  $('targetGroup').value = l.parent || ''
})
on('reset', () => {
  solo = null
  modify(() => (t.layers = JSON.parse(base).layers))
})
function combination() {
  return Object.fromEntries(t.layers.map((l) => [l.id, [l.visible, l.opacity]]))
}
function applyPreset(state, i) {
  for (let l of state.layers) {
    let p = state.presets[i].states[l.id]
    if (Array.isArray(p)) [l.visible, l.opacity] = p
  }
  return state
}
function presets() {
  $('presets').replaceChildren()
  for (let [i, p] of t.presets.entries()) {
    let matches =
      !solo &&
      t.layers.every((l) => {
        let a = p.states[l.id]
        return !a || (l.visible === a[0] && l.opacity === a[1])
      })
    $('presets').append(
      el('button', {
        className: matches ? 'active' : '',
        innerHTML: esc(p.name) + (matches ? icon('check') : ''),
        onclick: () => {
          solo = null
          modify(() => applyPreset(t, i))
          controls()
          presets()
          render()
        },
      }),
    )
  }
  $('bookmarks').replaceChildren()
  for (let [name, ...rect] of t.bookmarks)
    $('bookmarks').append(el('button', { textContent: name, onclick: () => focusBox(rect) }))
}
on('newpreset', () => {
  if (solo) return toast('请先退出临时独显')
  ask('保存当前显示组合', (name) => modify(() => t.presets.push({ name, states: combination() }), false))
})
on('newspot', () => {
  let area = rectOf(point(0, 0), point(board.clientWidth, board.clientHeight))
  if (!area[2] || !area[3]) return toast('画布不在窗口中')
  ask('记录观察区', (name) => modify(() => t.bookmarks.push([name, ...area]), false))
})
function layout() {
  if (!m) return
  let w = m.width * zoom,
    h = m.height * zoom
  Object.assign(stage.style, { left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px' })
  if (draftLoaded && (mode === 'split' || zoom * devicePixelRatio >= 0.55)) {
    draftLoaded = false
    render()
  }
  stage.classList.toggle('flip', flip)
  $('zoom').textContent = +(zoom * devicePixelRatio * 100).toFixed(1) + '%'
  let k = pos * board.clientWidth
  $('divider').style.left = k + 'px'
  let clip = Math.min(w, Math.max(0, k - x))
  $('art').style.clipPath =
    mode !== 'split' ? 'none' : flip ? 'inset(0 ' + clip + 'px 0 0)' : 'inset(0 0 0 ' + clip + 'px)'
  $('compare').style.clipPath = flip
    ? 'inset(0 0 0 ' + (w - clip) + 'px)'
    : 'inset(0 ' + (w - clip) + 'px 0 0)'
}
function focusBox([a, b, w, h], full = false) {
  fit = full
  zoom =
    Math.min(20, Math.min((board.clientWidth - 38) / w, (board.clientHeight - 38) / h)) *
    (full ? 1 : 0.92)
  x = board.clientWidth / 2 - (flip ? m.width - a - w / 2 : a + w / 2) * zoom
  y = board.clientHeight / 2 - (b + h / 2) * zoom
  layout()
}
function fitView() {
  if (m) focusBox([0, 0, m.width, m.height], true)
}
function zoomAt(s, u = board.clientWidth / 2, v = board.clientHeight / 2) {
  if (!m) return
  fit = false
  s = Math.min(32, Math.max(0.01, s))
  x = u - ((u - x) * s) / zoom
  y = v - ((v - y) * s) / zoom
  zoom = s
  layout()
}
new ResizeObserver(() => (fit ? fitView() : layout())).observe(board)
on('zoom', () => zoomAt(1 / devicePixelRatio))
on('plus', () => zoomAt(zoom * 1.3))
on('minus', () => zoomAt(zoom / 1.3))
on('fit', fitView)
on('flip', () => {
  if (!m) return
  flip = !flip
  x = board.clientWidth - x - m.width * zoom
  active('flip', flip)
  notes()
  layout()
})
on('gray', () => active('gray', stage.classList.toggle('gray')))
let bg = 0
on('bg', () => {
  stage.style.background = ['', '#fff', '#858585', '#121212', '#faf4e7'][(bg = (bg + 1) % 5)]
})
on('full', () =>
  document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(),
)
for (let side of ['L', 'R'])
  on('toggle' + side, () => {
    document.body.classList.toggle((innerWidth <= (side === 'L' ? 950 : 700) ? 'show' : 'hide') + side)
    document.body.classList.remove('show' + (side === 'L' ? 'R' : 'L'))
  })
function setMode(v) {
  if (!m) return
  mode = v
  tool = 'pan'
  active('pick', false)
  board.style.cursor = v === 'note' ? 'crosshair' : ''
  for (let b of all('[data-mode]')) b.classList.toggle('active', b.dataset.mode === v)
  for (let id of ['divider', 'comparer', 'compare']) show(id, v === 'split')
  show('layerUI', v !== 'note')
  show('notesUI', v === 'note')
  show('marks', v === 'note')
  if (v === 'split') {
    $('against').innerHTML =
      opt('saved', '打开时的画面') +
      m.versions
        .filter((r) => r !== m.revision)
        .map((r) => opt('v' + r, (m.versionInfo?.[r]?.branch || '版本') + ' · ' + r.slice(0, 7)))
        .join('') +
      t.presets.map((p, i) => opt('p' + i, p.name)).join('')
    compare()
  }
  if (v === 'note') notes()
  syncLabel()
  layout()
}
for (let b of all('[data-mode]')) b.onclick = () => setMode(b.dataset.mode)
function compare() {
  let v = $('against').value
  if (v === 'ref') {
    jobs.set('compare', (jobs.get('compare') || 0) + 1)
    if (refBlob) source($('compare'), URL.createObjectURL(refBlob))
    return
  }
  let a = { id: m.id, rev: m.revision, size: 32000 }
  if (v.startsWith('p')) a.state = applyPreset(structuredClone(t), +v.slice(1))
  if (v.startsWith('v')) a.rev = v.slice(1)
  image('compare', a)
}
$('against').onchange = compare
on('ref', () => $('refFile').click())
$('refFile').onchange = async (e) => {
  let f = e.target.files[0]
  if (!f) return
  e.target.value = ''
  let im = new Image()
  im.src = URL.createObjectURL(f)
  await im.decode()
  if (Math.abs(((im.width / im.height) * m.height) / m.width - 1) > 0.001) {
    URL.revokeObjectURL(im.src)
    return toast('参考图需要相同的宽高比')
  }
  jobs.set('compare', (jobs.get('compare') || 0) + 1)
  refBlob = f
  source($('compare'), im.src)
  $('against').querySelector('[value=ref]')?.remove()
  $('against').add(new Option(f.name, 'ref', true, true))
}
const clamp = (n, max) => Math.min(Math.max(0, n), max)
function point(u, v) {
  let a = (u - x) / zoom
  return [clamp(flip ? m.width - a : a, m.width), clamp((v - y) / zoom, m.height)]
}
function rectOf([a, b], [c, d]) {
  const [x1,y1,x2,y2] = [a,b,c,d].map(Math.round)
  return [Math.min(x1,x2),Math.min(y1,y2),Math.abs(x1-x2),Math.abs(y1-y2)]
}
function box([a, b, w, h], label = '', protect = false) {
  let v = el('div', { className: 'markbox' + (protect ? ' protect' : '') })
  Object.assign(v.style, {
    left: (100 * (flip ? m.width - a - w : a)) / m.width + '%',
    top: (100 * b) / m.height + '%',
    width: (100 * w) / m.width + '%',
    height: (100 * h) / m.height + '%',
  })
  if (label) v.append(el('em', { textContent: label }))
  $('marks').append(v)
  return v
}
function notes() {
  $('marks').replaceChildren()
  $('notes').replaceChildren()
  t.annotations.forEach((a, i) => {
    box(a.region, i + 1, a.protect)
    let card = el('div', { className: 'card' }),
      r = el('div', { className: 'row' })
    r.append(
      el('small', {
        textContent:
          i + 1 + ' · ' + (a.protect ? '保护' : '修改') + ' · ' + (rows?.get(a.layer)?.name || '全画面'),
      }),
      el('button', { innerHTML: icon('pen'), title: '编辑', onclick: () => note(a.region, i) }),
      el('button', {
        innerHTML: icon('bin'),
        title: '删除',
        onclick: () => modify(() => t.annotations.splice(i, 1), false),
      }),
    )
    card.append(
      r,
      el('button', { textContent: a.text, onclick: () => focusBox(a.region) }),
      el('small', { textContent: a.region.join(' , ') }),
      el('small', { textContent: [a.revision?.slice(0,7), ...(a.objects || [])].filter(Boolean).join(' · ') }),
    )
    $('notes').append(card)
  })
}
function note(region, i) {
  let old = t.annotations[i],
    lid = old ? old.layer : current()?.id
  modal(
    '画面批注',
    '<label>范围 <small>' +
      region.join(' · ') +
      '</small></label><label>关联图层<select id="related">' +
      opt('', '全画面') +
      t.layers.map((l) => opt(l.id, l.name)).join('') +
      '</select></label><label>关联笔迹<select id="objectRef">' + opt('', '只标区域') +
      '</select></label><small id="objectHint">正在查找中心附近的笔迹…</small><textarea id="memo" rows="4" maxlength="4000" placeholder="描述问题、预期效果或需要保留的细节">' +
      esc(old?.text) +
      '</textarea><label>保护此处，不做改动<input type="checkbox" id="protect" ' +
      (old?.protect ? 'checked' : '') +
      '></label>',
    () => {
      let text = $('memo').value.trim()
      if (!text) throw Error('请写下批注')
      modify(
        () =>
          (t.annotations[i ?? t.annotations.length] = {
            id: old?.id || crypto.randomUUID(),
            revision: old?.revision || m.revision,
            updatedOn: m.revision,
            objects: $('objectRef').value ? [$('objectRef').value] : [],
            region,
            text,
            protect: $('protect').checked,
            layer: $('related').value || null,
          }),
        false,
      )
    },
  )
  $('related').value = lid || ''
  bindMarks(region, old)
  $('memo').focus()
}
function local(e) {
  let r = board.getBoundingClientRect()
  return [e.clientX - r.left, e.clientY - r.top]
}
board.onwheel = (e) => {
  e.preventDefault()
  zoomAt(zoom * Math.exp(-e.deltaY * 0.0016), ...local(e))
}
board.onpointerdown = (e) => {
  if (!m || e.button > 1 || drag) return
  let [u, v] = local(e),
    kind = e.target.closest('#divider')
      ? 'divide'
      : space || e.button === 1
        ? 'pan'
        : mode === 'note'
          ? 'note'
          : tool
  drag = { id: e.pointerId, u, v, x, y, kind, start: point(u, v) }
  board.setPointerCapture(e.pointerId)
  document.body.classList.remove('showL', 'showR')
}
board.onpointermove = (e) => {
  if (!m) return
  let [u, v] = local(e),
    p = point(u, v)
  $('coord').textContent =
    p[0] * p[1] && p[0] < m.width && p[1] < m.height
      ? 'X ' + Math.floor(p[0]) + '   Y ' + Math.floor(p[1])
      : ''
  if (drag?.id !== e.pointerId) return
  if (drag.kind === 'divide') {
    pos = clamp(u / board.clientWidth, 1)
    layout()
  }
  if (drag.kind === 'pan') {
    fit = false
    x = drag.x + u - drag.u
    y = drag.y + v - drag.v
    layout()
  }
  if (drag.kind === 'note') {
    drag.box?.remove()
    drag.box = box(rectOf(drag.start, p))
  }
}
board.onpointerleave = () => ($('coord').textContent = '')
board.onpointercancel = () => {
  drag?.box?.remove()
  drag = null
}
board.onpointerup = async (e) => {
  if (drag?.id !== e.pointerId) return
  let d = drag
  board.onpointercancel()
  if (d.kind === 'note') {
    let a = rectOf(d.start, point(...local(e)))
    if (a[2] && a[3]) note(a)
  }
  if (d.kind === 'pick') {
    let [u, v] = d.start,
      session = generation
    busy(1)
    try {
      let hits = await api('pick', { ...ctx(), x: u, y: v, only: solo })
      if (session !== generation) return
      if (!hits.length) return toast('这里没有可见图层')
      let hit = hits[(hits.indexOf(current()?.id) + 1) % hits.length]
      choose(rows.get(hit), false, true)
      toast(rows.get(hit).name + ' · 再点切换下层')
    } finally {
      busy(-1)
    }
  }
}
on('pick', () => {
  if (!m) return
  setMode('view')
  tool = 'pick'
  active('pick', true)
  board.style.cursor = 'crosshair'
})
on('pan', () => setMode('view'))
on('versions', () => {
  if (!m) return
  modal(
    '版本历史',
    '<p>打开旧版本后再次保存会新建一版。历史文件仍在本机保留。</p>' +
      m.versions
        .map(
          (r, i) =>
            '<button class="wide" data-ver="' +
            esc(r) +
            '">' +
            icon('clock') +
            '第 ' +
            (m.versions.length - i) +
            ' 版　' +
            esc(r) +
            (r === m.head ? ' · 最新' : '') +
            (r === m.revision ? ' · 正在查看' : '') +
            (m.versionInfo?.[r]?.branch ? ' · ' + esc(m.versionInfo[r].branch) : '') +
            (m.versionInfo?.[r]?.changeNote ? '<br><small>' + esc(m.versionInfo[r].changeNote) + '</small>' : '') +
            '</button>',
        )
        .join(''),
  )
  for (let b of all('[data-ver]'))
    b.onclick = () => {
      if (guard()) {
        dlg.close()
        openProject(m.id, b.dataset.ver)
      }
    }
})
on('save', () => {
  if (!m) return
  modal(
    '保存画稿',
    '<label>保存方式<select id="saveMode">' +
      opt('rev', '保存为新版本') +
      (m.revision === m.head ? opt('merge', '合并不冲突的修改') : '') +
      opt('copy', '另存独立副本') +
      '</select></label><label id="copyLabel" hidden>副本名称<input maxlength="68" id="copy" value="' +
      esc(m.title) +
      ' · 副本"></label><label>修改说明<input id="editNote" maxlength="200" placeholder="本轮修改了什么？"></label><p>临时独显、灰度、翻转与对照不会写入画稿。双方改动同一属性时可另存副本。</p>',
    async () => {
      let copy = $('saveMode').value === 'copy' ? $('copy').value.trim() : null
      if (copy === '') throw Error('请填写名称')
      let fresh = await api('save', { ...ctx(), head: m.head, copy, merge: $('saveMode').value === 'merge', note: $('editNote').value })
      projects = await api('list')
      await openProject(fresh.id, null, fresh)
      toast('已保存 · ' + fresh.title)
    },
    '保存',
  )
  if (remoteHead !== m.head && m.revision === m.head) $('saveMode').value='merge'
  $('saveMode').onchange = () => show('copyLabel', $('saveMode').value === 'copy')
})
for (let b of ['import', 'welcome'])
  on(b, () => {
    if (guard()) $('upload').click()
  })
$('upload').onchange = async (e) => {
  let f = e.target.files[0]
  if (!f) return
  e.target.value = ''
  modal('正在导入', '<p>' + esc(f.name) + '</p>')
  try {
    let id = await api('import', null, f)
    projects = await api('list')
    await openProject(id)
    dlg.close()
  } catch (err) {
    modal('未能导入', '<p class="error">' + esc(err.message) + '</p>')
  }
}
async function runExport(jobs) {
  if (!jobs.length) return toast('请至少选择一项')
  modal('正在生成文件', '<p>共 ' + jobs.length + ' 项。文件会保存在作品库的导出目录。</p>')
  try {
    let files = await api('export', { ...ctx(), jobs })
    modal(
      '已导出 ' + files.length + ' 个文件',
      '<p>已保存到本机，点击文件名可再下载一份。</p><code>' +
        esc(files[0].path.replace(/[\\/][^\\/]*$/, '')) +
        '</code><hr>' +
        files
          .map(
            (f) =>
              '<a class="link" href="' +
              esc(f.link) +
              '" download="' +
              esc(f.name) +
              '">' +
              icon('download') +
              esc(f.name) +
              ' <small>' +
              (f.size / 1048576).toFixed(2) +
              ' MB</small></a>',
          )
          .join(''),
    )
  } catch (err) {
    modal('未能导出', '<p class="error">' + esc(err.message) + '</p>')
  }
  return false
}
on('feedback', () => runExport([{ format: 'json', name: m.title + ' · 批注' }]))
on('part', () => {
  if (current()) runExport([{ name: current().name, only: current().id, format: 'png' }])
})
on('export', () => {
  if (!m) return
  let views = (m.views || []).map((v) => {
      // Fit the exact delivery aspect inside the integer source rectangle, without stretching.
      let [x, y, w, h] = v.region,
        s = Math.min(w / v.size[0], h / v.size[1]),
        a = s * v.size[0],
        b = s * v.size[1]
      return { ...v, region: [x + (w - a) / 2, y + (h - b) / 2, a, b] }
    }),
    options = [
      { name: '完整画布', size: [m.width, m.height] },
      ...views,
      ...t.bookmarks.map(([name, ...region]) => ({ name, region, size: region.slice(2) })),
    ]
  modal(
    '导出画稿',
    '<label>格式<select id="format">' +
      [
        ['png', 'PNG · 透明无损'],
        ['jpg', 'JPEG · 白底'],
        ['webp', 'WebP'],
        ['psd', 'PSD · 像素图层'],
        ['ora', 'OpenRaster · 分层'],
        ['svg', 'SVG · 路径与内嵌位图'],
        ['zip', 'ZIP · 可编辑工程快照'],
        ['json', 'JSON · AI 批注'],
      ]
        .map((v) => opt(...v))
        .join('') +
      '</select></label>' +
      '<div id="raster"><label>画幅<select id="view">' +
      options.map((v, i) => opt(i, v.name + '　' + v.size.join(' × '))).join('') +
      '</select></label><label>宽度<input type="number" id="width" min="1" max="24000"></label><label>采样<select id="ss">' +
      opt(1, '原生') +
      opt(2, '2× 超采样') +
      opt(3, '3× 超采样') +
      '</select></label><label>衬底<select id="paper">' +
      opt('', '透明') +
      opt('#ffffff', '白色') +
      opt('#17191a', '深灰') +
      '</select></label><label id="qualityRow">质量<input type="number" id="quality" value="95" min="1" max="100"></label><p id="estimate"></p><div class="checks"><label><input type="checkbox" id="now" checked>' +
      (solo ? '当前独显' : '当前画面') +
      '</label>' +
      t.presets
        .map(
          (p, i) =>
            '<label><input type="checkbox" class="batch" value="' + i + '">' + esc(p.name) + '</label>',
        )
        .join('') +
      '</div></div>' +
      '<label id="paths">笔触<select id="outline">' +
      opt(1, '展开笔压外形') +
      opt(0, '保留中心线') +
      '</select></label><p id="tip"></p>',
    () => {
      let format = $('format').value
      if ($('raster').hidden)
        return runExport([{ format, name: m.title, outline: !!+$('outline').value }])
      let jobs = [],
        optionsHere = options[+$('view').value],
        args = {
          format,
          region: optionsHere.region,
          width: +$('width').value,
          bg: $('paper').value || undefined,
          ss: +$('ss').value,
          quality: +$('quality').value,
        }
      if (![$('quality'), $('width')].every((v) => v.reportValidity() && v.value)) return false
      if ($('now').checked) jobs.push({ ...args, name: m.title, only: solo })
      for (let b of all('.batch:checked'))
        jobs.push({ ...args, name: m.title + ' · ' + t.presets[+b.value].name, preset: +b.value })
      if (!jobs.length) throw Error('请至少选择一个画面')
      return runExport(jobs)
    },
    '导出到本机',
  )
  function update() {
    let f = $('format').value,
      bitmap = ['png', 'jpg', 'webp'].includes(f)
    show('raster', bitmap)
    show('qualityRow', f !== 'png')
    show('paths', f === 'svg')
    $('paper').disabled = f === 'jpg'
    if (f === 'jpg') $('paper').value = '#ffffff'
    $('tip').textContent = bitmap
      ? '可同时勾选多个预设。翻转、灰度和批注框不参与导出。'
      : '输出完整画布，忽略临时独显。' +
        ({
          svg: '位图仍为位图，部分效果会栅格化。',
          zip: '含当前图层和资源，不含旧版本。',
          psd: '图形会栅格化，部分混合模式或蒙版无法转换。',
          ora: '按图层栅格化。',
        }[f] || '')
  }
  $('format').onchange = update
  update()
  $('width').oninput = () => {
    let [w, h] = options[+$('view').value].region?.slice(2) || [m.width, m.height]
    $('estimate').textContent =
      '输出 ' + $('width').value + ' × ' + Math.round((h * +$('width').value) / w) + ' px'
  }
  $('view').onchange = () => {
    $('width').value = options[+$('view').value].size[0]
    $('width').oninput()
  }
  $('view').onchange()
})
on('help', () =>
  modal(
    '画室使用提示',
    '<p>滚轮缩放，拖动平移。按 1 查看原尺寸，0 适应画布，F 全屏。对照模式可拖动分隔线。点选工具在同一处重复点按可逐层选择。</p><p>按 Ctrl 或 ⌘ 多选连续图层后编组。锁定保护编辑，仍可临时开关可见性。独显按满不透明度查看选中层。按 Ctrl + Z 撤销，Ctrl + Shift + Z 重做，Ctrl + S 保存新版本。</p><p>批注模式拖出矩形，空格加拖动平移。批注 JSON 可交给 AI，需同时提供对应画稿。所有处理均在本机，关掉启动窗口将停止服务。</p>',
  ),
)
window.onkeydown = (e) => {
  if (dlg.open || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return
  if (e.code === 'Space') {
    space = true
    e.preventDefault()
  }
  let k = e.key.toLowerCase(),
    id =
      e.ctrlKey || e.metaKey
        ? { s: 'save', z: e.shiftKey ? 'redo' : 'undo', y: 'redo' }[k]
        : { 0: 'fit', 1: 'zoom', f: 'full', escape: solo ? 'solo' : 'pan' }[k]
  if (id) {
    e.preventDefault()
    $(id).click()
  }
}
window.onkeyup = (e) => {
  if (e.code === 'Space') space = false
}
window.onblur = () => {
  space = false
  board.onpointercancel()
}
