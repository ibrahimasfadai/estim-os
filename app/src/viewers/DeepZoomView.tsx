/**
 * Deep-zoom drawing viewer: OpenSeadragon tiles plus one SVG overlay in image coordinates.
 * The overlay group is re-transformed on every viewport update (one attribute per frame), so
 * ~1 500 boxes pan and zoom smoothly. Clicks and hover are hit-tested in image space.
 */
import { memo, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import OpenSeadragon from 'openseadragon'
import { Check, ListTree, Maximize, Minus, Plus } from 'lucide-react'
import type { Doc, ProjectId, Rect, Ref, SymFile } from '../types/bundle'
import { asset, sessionMap } from '../projects'
import { useProject } from '../project/context'
import { useStore } from '../state/store'
import { fmtH, fmtNum, fmtT } from '../lib/format'
import { refLabel } from '../lib/refs'
import { LevelChip } from '../ui/LevelChip'

interface Props {
  id: ProjectId
  doc: Doc
  header: ReactNode
  /** Buttons after the zoom. */
  tail?: ReactNode
  /** Opens an item, or a source with no item; the Källpanel's own by default. */
  open?: (sel: string | null, ref: Ref) => void
  codes?: string[]          // codes to highlight (from the target ref)
  preset?: string
  focusKey: string          // changes when the target changes: fly again
}

type Box = { x: number; y: number; w: number; h: number; code: string; ci: number; sp: boolean }
const saved = sessionMap<string, { focusKey: string; b: OpenSeadragon.Rect }>()

export function DeepZoomView({ id, doc, header, tail, open: openIt, codes, preset, focusKey }: Props) {
  const { m, sym, b, st, select, calc, openRef } = useProject()
  const pick = openIt ?? ((s: string | null, r: Ref) => (s ? select(s, r) : openRef(r)))
  const patch = useStore((s) => s.patch)
  const md = m.docs[doc.id]
  const sf: SymFile | undefined = sym[doc.id]
  const host = useRef<HTMLDivElement>(null)
  const gRef = useRef<SVGGElement>(null)
  const labRef = useRef<SVGGElement>(null)
  const haloRef = useRef<SVGGElement>(null)
  const vRef = useRef<OpenSeadragon.Viewer | null>(null)
  const scaleRef = useRef(0)
  const [size, setSize] = useState<[number, number] | null>(md?.px ?? null)
  const [open, setOpen] = useState(false)
  const [failed, setFailed] = useState(false)
  const [local, setLocal] = useState<string[] | null>(null)
  const [activePreset, setActivePreset] = useState<string | null>(preset ?? null)
  const [legendPref, setLegendPref] = useState<boolean | null>(null)
  const [view, setView] = useState<{ inView: number; total: number; vis: number[]; where: string }>({ inView: 0, total: 0, vis: [], where: '' })
  const presetRef = useRef<{ rect: Rect; label: string } | null>(null)
  const clearPreset = () => { if (presetRef.current) { presetRef.current = null; setActivePreset(null) } }
  const clearPresetRef = useRef(clearPreset); clearPresetRef.current = clearPreset
  const [showLabels, setShowLabels] = useState(false)
  const hoverSet = useRef<(h: Hover | null) => void>(() => {})
  const rowRef = useRef<HTMLDivElement>(null)
  const [side, setSide] = useState(false)
  useEffect(() => {
    const el = rowRef.current
    if (!el) return
    const ro = new ResizeObserver(() => setSide(el.clientWidth >= 640))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const legend = legendPref ?? side

  useEffect(() => { setLocal(null); setActivePreset(preset ?? null) }, [focusKey, preset])

  const accepted = (code: string) => !!st.accepted[`${doc.id}:${code}`]

  // boxes in image px
  const boxes = useMemo<Box[]>(() => {
    if (!sf || !size) return []
    const [W, H] = size
    const pct = sf.boxes.every((bx) => bx[0] + bx[2] <= 100.5 && bx[1] + bx[3] <= 100.5)
    const sx = pct ? W / 100 : 1, sy = pct ? H / 100 : 1
    return sf.boxes.map((bx) => {
      const pad = bx[3] * sy * 0.18
      return { x: bx[0] * sx - pad, y: bx[1] * sy - pad, w: bx[2] * sx + pad * 2, h: bx[3] * sy + pad * 2, ci: bx[4], code: sf.legend[bx[4]]?.code ?? '', sp: bx[5] === 1 }
    })
  }, [sf, size])
  const pctRect = useCallback((r: Rect): Rect => {
    if (!size) return r
    const pct = r.every((v) => v <= 100.5)
    return pct ? [r[0] * size[0] / 100, r[1] * size[1] / 100, r[2] * size[0] / 100, r[3] * size[1] / 100] : r
  }, [size])

  const hl = useMemo(() => new Set(local ?? codes ?? []), [local, codes])
  const hlRef = useRef(hl); hlRef.current = hl
  const boxesRef = useRef(boxes); boxesRef.current = boxes

  // legend rows with counts and status
  const rows = useMemo(() => {
    if (!sf) return []
    const n = new Map<string, { all: number; sp: number }>()
    for (const bx of boxes) { const c = n.get(bx.code) ?? { all: 0, sp: 0 }; c.all++; if (bx.sp) c.sp++; n.set(bx.code, c) }
    return sf.legend.map((l) => ({ ...l, n: n.get(l.code)?.all ?? 0, sp: n.get(l.code)?.sp ?? 0 })).filter((l) => l.n > 0).sort((a, z) => z.n - a.n)
  }, [sf, boxes])
  const postsByCode = useMemo(() => {
    const out = new Map<string, string[]>()
    for (const p of b.posts) if (p.qFrom?.doc === doc.id) for (const c of p.qFrom.codes) out.set(c, [...(out.get(c) ?? []), p.nr])
    return out
  }, [b, doc.id])

  /* ---------- OpenSeadragon lifecycle ---------- */
  const tileSource = md?.dzi ? asset.dzi(id, doc.id) : null
  useEffect(() => {
    if (!host.current) return
    setOpen(false); setFailed(false)
    const fallback = { type: 'image', url: asset.page(id, doc.id, 1), buildPyramid: false }
    const v = OpenSeadragon({
      element: host.current,
      tileSources: (tileSource ?? fallback) as unknown as string,
      showNavigationControl: false,
      showNavigator: false,
      animationTime: 0.85,
      springStiffness: 9,
      blendTime: 0.12,
      maxZoomPixelRatio: 2.2,
      minZoomImageRatio: 0.7,
      visibilityRatio: 0.5,
      immediateRender: false,
      preserveImageSizeOnResize: true,
      gestureSettingsMouse: { clickToZoom: false, dblClickToZoom: true, scrollToZoom: true, flickEnabled: true },
      gestureSettingsTouch: { pinchToZoom: true, flickEnabled: true },
      zoomPerScroll: 1.25,
      crossOriginPolicy: false,
      loadTilesWithAjax: false,
    } as OpenSeadragon.Options)
    vRef.current = v
    let triedFallback = !tileSource
    v.addHandler('open-failed', () => {
      if (!triedFallback) { triedFallback = true; v.open(fallback as never); return }
      setFailed(true)
    })
    v.addHandler('open', () => {
      const ti = v.world.getItemAt(0)
      const dim = (ti?.source as unknown as { dimensions?: OpenSeadragon.Point })?.dimensions
      if (dim && (!md?.px || triedFallback)) setSize([dim.x, dim.y])
      const sv = saved.get(doc.id)
      if (sv && sv.focusKey === focusKeyRef.current) { v.viewport.fitBounds(sv.b, true); restored.current = true }
      setOpen(true)
    })
    const update = () => {
      const ti = v.world.getItemAt(0)
      const g = gRef.current
      if (!ti || !g) return
      const p0 = ti.imageToViewerElementCoordinates(new OpenSeadragon.Point(0, 0))
      const p1 = ti.imageToViewerElementCoordinates(new OpenSeadragon.Point(10000, 0))
      const s = (p1.x - p0.x) / 10000
      scaleRef.current = s
      g.setAttribute('transform', `matrix(${s} 0 0 ${s} ${p0.x} ${p0.y})`)
      const halo = haloRef.current
      if (halo) for (const c of Array.from(halo.children)) c.setAttribute('r', String(Math.max(Number(c.getAttribute('data-b')) + 5 / s, 11 / s)))
      const lab = labRef.current
      if (lab) { lab.setAttribute('font-size', String(11 / s)); lab.setAttribute('stroke-width', String(3 / s)) }
    }
    v.addHandler('update-viewport', update)
    v.addHandler('animation-finish', () => recount())
    v.addHandler('resize', () => recount())
    const manual = () => clearPresetRef.current()
    v.addHandler('canvas-drag', manual)
    v.addHandler('canvas-scroll', manual)
    v.addHandler('canvas-pinch', manual)
    v.addHandler('canvas-double-click', manual)
    v.addHandler('canvas-click', (e) => {
      if (!e.quick) return
      const i = hit(e.position)
      if (i >= 0) { e.preventDefaultAction = true; onBoxRef.current(boxesRef.current[i].code) }
    })
    const tracker = new OpenSeadragon.MouseTracker({
      element: v.canvas,
      moveHandler: (e) => {
        const i = hit(e.position)
        v.canvas.style.cursor = i >= 0 ? 'pointer' : ''
        hoverSet.current(i >= 0 ? { i, x: e.position.x, y: e.position.y } : null)
      },
      leaveHandler: () => { hoverSet.current(null) },
    })
    return () => {
      const ti = v.world.getItemAt(0)
      if (ti) saved.set(doc.id, { focusKey: focusKeyRef.current, b: v.viewport.getBounds() })
      tracker.destroy()
      v.destroy()
      vRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, doc.id, tileSource])

  const focusKeyRef = useRef(focusKey); focusKeyRef.current = focusKey
  const restored = useRef(false)

  const hit = (pos: OpenSeadragon.Point): number => {
    const v = vRef.current
    const ti = v?.world.getItemAt(0)
    if (!ti) return -1
    const pt = ti.viewerElementToImageCoordinates(pos)
    const tol = 4 / (scaleRef.current || 1)
    let best = -1, bestScore = Infinity
    const bs = boxesRef.current, h = hlRef.current
    for (let i = 0; i < bs.length; i++) {
      const bx = bs[i]
      if (pt.x < bx.x - tol || pt.x > bx.x + bx.w + tol || pt.y < bx.y - tol || pt.y > bx.y + bx.h + tol) continue
      const score = bx.w * bx.h * (h.size && !h.has(bx.code) ? 4 : 1)
      if (score < bestScore) { bestScore = score; best = i }
    }
    return best
  }

  const recount = () => {
    const v = vRef.current
    const ti = v?.world.getItemAt(0)
    if (!v || !ti) return
    const vr = ti.viewportToImageRectangle(v.viewport.getBounds(true))
    const pr = presetRef.current
    // with a preset active, count inside the area; otherwise inside the view
    const r = pr ? { x: pr.rect[0], y: pr.rect[1], width: pr.rect[2], height: pr.rect[3] } : vr
    const h = hlRef.current, bs = boxesRef.current
    let inView = 0, total = 0
    const vis: number[] = []
    const mx = vr.width * 0.25, my = vr.height * 0.25
    for (let i = 0; i < bs.length; i++) {
      const bx = bs[i]
      const cx = bx.x + bx.w / 2, cy = bx.y + bx.h / 2
      const inside = cx >= r.x && cx <= r.x + r.width && cy >= r.y && cy <= r.y + r.height
      const counted = !h.size || h.has(bx.code)
      if (counted) { total++; if (inside) inView++ }
      if (counted && cx >= vr.x - mx && cx <= vr.x + vr.width + mx && cy >= vr.y - my && cy <= vr.y + vr.height + my) vis.push(i)
    }
    const avgH = bs.length ? bs.slice(0, 200).reduce((a, x) => a + x.h, 0) / Math.min(200, bs.length) : 0
    setShowLabels(scaleRef.current * avgH > 16 && vis.length < 700)
    setView({ inView, total, vis, where: pr ? `i ${pr.label}` : 'i vyn' })
  }

  const fitImageRect = useCallback((r: Rect, immediately = false) => {
    const v = vRef.current
    const ti = v?.world.getItemAt(0)
    if (!v || !ti) return
    const minW = (size?.[0] ?? 1000) * 0.05
    let [x, y, w, h] = r
    if (w < minW) { x -= (minW - w) / 2; w = minW }
    if (h < minW * 0.6) { y -= (minW * 0.6 - h) / 2; h = minW * 0.6 }
    const m = 0.08
    v.viewport.fitBounds(ti.imageToViewportRectangle(x - w * m, y - h * m, w * (1 + 2 * m), h * (1 + 2 * m)), immediately)
  }, [size])

  const fitCodes = useCallback((cs: Set<string>, immediately = false) => {
    const bs = boxesRef.current.filter((bx) => cs.has(bx.code))
    if (!bs.length) return false
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
    for (const bx of bs) { x0 = Math.min(x0, bx.x); y0 = Math.min(y0, bx.y); x1 = Math.max(x1, bx.x + bx.w); y1 = Math.max(y1, bx.y + bx.h) }
    fitImageRect([x0, y0, x1 - x0, y1 - y0], immediately)
    return true
  }, [fitImageRect])

  const fitAll = () => { vRef.current?.viewport.goHome(); clearPreset() }

  // fly to the target when it changes (after open and once boxes are known)
  useEffect(() => {
    if (!open || !vRef.current) return
    if (restored.current) { restored.current = false; recount(); return }
    const t = setTimeout(() => {
      const pr = preset && sf?.presets.find((x) => x.id === preset)
      presetRef.current = pr ? { rect: pctRect(pr.rect), label: pr.label } : null
      if (pr) fitImageRect(pctRect(pr.rect))
      else if (!(codes?.length && fitCodes(new Set(codes)))) vRef.current?.viewport.goHome()
      recount()
    }, 80)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, focusKey, boxes.length > 0])

  useEffect(() => { if (open) recount() }, [hl, open]) // eslint-disable-line react-hooks/exhaustive-deps

  const onBox = (code: string) => {
    const nrs = postsByCode.get(code)
    const p = nrs?.[0] && b.posts.find((x) => x.nr === nrs[0])
    if (p) pick(`p:${p.nr}`, { d: doc.id, p: 1, sym: { codes: p.qFrom!.codes } })
    else pick(`sym:${doc.id}:${code}`, { d: doc.id, p: 1, sym: { codes: [code] } })
  }
  const onBoxRef = useRef(onBox); onBoxRef.current = onBox

  const pickCode = (code: string) => {
    if (hl.size === 1 && hl.has(code)) { setLocal([]); return }
    onBox(code)
  }

  const goPreset = (pid: string) => {
    const pr = sf?.presets.find((x) => x.id === pid)
    if (!pr) return
    setActivePreset(pid)
    presetRef.current = { rect: pctRect(pr.rect), label: pr.label }
    fitImageRect(pctRect(pr.rect))
  }

  const zoomBy = (f: number) => { const v = vRef.current; if (v) { clearPreset(); v.viewport.zoomBy(f); v.viewport.applyConstraints() } }

  const hlRows = rows.filter((r) => hl.has(r.code))
  const hlCount = hlRows.reduce((a, r) => a + r.n, 0)
  const hlName = hlRows.length === 1 ? hlRows[0].code : hlRows.length > 1 ? `${hlRows.length} beteckningar` : ''
  const unreadable = !sf || !sf.boxes.length
  const [W, H] = size ?? [1000, 1000 * (md?.ar?.[0] ?? 0.42)]

  const meta = (r: (typeof rows)[number]) => {
    const allSp = r.sp > 0 && r.sp === r.n
    const acc = accepted(r.code)
    const nrs = postsByCode.get(r.code) ?? []
    const post = nrs[0] ? b.posts.find((p) => p.nr === nrs[0]) : undefined
    return { on: hl.has(r.code), allSp, acc, lvl: (allSp ? (acc ? 'I' : 'SP') : 'R') as 'I' | 'SP' | 'R', post, pc: post ? calc.posts[post.nr] : undefined }
  }
  const postLink = (post: import('../types/bundle').Post, pc: import('../types/calc').PostCalc) => (
    <button className="b" onClick={() => pick(`p:${post.nr}`, { d: doc.id, p: 1, sym: { codes: post.qFrom!.codes } })} style={{ fontSize: 12.5, color: 'var(--ink)', textDecoration: 'underline', textDecorationColor: 'rgba(23,22,43,.3)', textUnderlineOffset: 3, whiteSpace: 'nowrap' }}>
      <span className="num">Post {post.nr} · {fmtNum(pc.q ?? 0)} {post.unit} × {fmtT(pc.t)} h = {fmtH(pc.h)} h</span>
    </button>
  )
  const acceptCtl = (code: string, acc: boolean) => acc
    ? <span style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5, color: 'var(--ink-2)', whiteSpace: 'nowrap' }}><Check size={14} strokeWidth={1.6} color="#5E8A70" />Godkänt av dig<button className="b" onClick={() => patch(id, (s) => { delete s.accepted[`${doc.id}:${code}`] })} style={{ marginLeft: 'auto', fontSize: 12.5, color: 'var(--ink)', fontWeight: 500 }}>Ångra</button></span>
    : <button className="btnp" onClick={() => patch(id, (s) => { s.accepted[`${doc.id}:${code}`] = new Date().toISOString() })} style={{ height: 32, padding: '0 14px', fontSize: 12.5, alignSelf: 'flex-start', flex: 'none' }}>Godkänn antalet</button>
  const swatch = (on: boolean, sp: boolean) => <span style={{ width: 12, height: 9, borderRadius: 2, flex: 'none', background: on ? 'var(--box-f)' : sp ? 'var(--box-sp)' : 'var(--box)', border: `1.5px ${sp ? 'dashed' : 'solid'} ${on ? 'var(--box-fbd)' : sp ? 'var(--box-spbd)' : 'var(--box-bd)'}` }} />
  const single = hlRows.length === 1 ? meta(hlRows[0]) : null

  // compact strip of codes under the drawing when the legend panel is closed
  const strip = !legend && !unreadable && sf ? (
    <div style={{ flex: 'none', borderTop: '1px solid var(--row)' }}>
      {single && hlRows[0] && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 12px', borderBottom: '1px solid var(--row)', background: 'rgba(94,125,87,.06)', minHeight: 48 }}>
          {swatch(true, single.allSp && !single.acc)}
          <span style={{ minWidth: 0, flex: '1 1 auto' }}>
            <span style={{ display: 'flex', gap: 7, alignItems: 'baseline', minWidth: 0 }}><span className="mono" style={{ fontSize: 12.5, fontWeight: 500 }}>{hlRows[0].code}</span><span className="ell" style={{ fontSize: 12.5, color: 'var(--ink-2)' }}>{hlRows[0].label}</span></span>
            {single.post && single.pc ? postLink(single.post, single.pc) : <LevelChip lvl={single.lvl} label={single.allSp ? (single.acc ? 'Godkänt av dig' : 'Förslag') : 'Räknat ur ritning'} />}
          </span>
          {single.allSp && acceptCtl(hlRows[0].code, single.acc)}
        </div>
      )}
      <div style={{ display: 'flex', gap: 6, padding: '8px 10px', overflowX: 'auto', scrollbarWidth: 'none', maskImage: 'linear-gradient(90deg, #000 calc(100% - 28px), transparent)', WebkitMaskImage: 'linear-gradient(90deg, #000 calc(100% - 28px), transparent)' }}>
        {rows.map((r) => {
          const { on, allSp, acc } = meta(r)
          const sp = allSp && !acc
          return (
            <button key={r.code} className="b" data-testid={`dz-code-${r.code}`} aria-pressed={on} onClick={() => pickCode(r.code)}
              title={r.label}
              style={{ ...chip(on), gap: 7, paddingLeft: 10 }}>
              {swatch(on, sp)}
              <span className="num">{/^\d+$/.test(r.code) ? `${r.code} · ${fmtNum(r.n)}` : `${r.code} ${fmtNum(r.n)}`}{sp ? ' · Förslag' : acc && allSp ? ' · Godkänt' : ''}</span>
            </button>
          )
        })}
      </div>
    </div>
  ) : null

  const legendEl = legend && !unreadable && sf ? (
      <div className={side ? undefined : 'card'} style={side ? { width: 280, flex: 'none', display: 'flex', flexDirection: 'column', overflow: 'hidden', borderLeft: '1px solid var(--row)', background: '#fff' } : { position: 'absolute', top: 10, right: 10, bottom: 10, width: 272, display: 'flex', flexDirection: 'column', overflow: 'hidden', boxShadow: '0 8px 24px rgba(16,24,40,.12)', borderRadius: 14 }}>
        <div style={{ padding: '11px 14px 9px', borderBottom: '1px solid var(--row)', flex: 'none' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 8 }}>
            <span style={{ fontSize: 13.5, fontWeight: 500 }}>Teckenförklaring</span>
            {hl.size > 0 && <button className="b" onClick={() => setLocal([])} style={{ fontSize: 12.5, color: 'var(--ink-2)', textDecoration: 'underline', textUnderlineOffset: 3 }}>Alla beteckningar</button>}
          </div>
          <LegendSource sf={sf} short={(d) => b.docs.find((x) => x.id === d)?.short ?? d} openRef={(r) => pick(null, r)} />
        </div>
        <div style={{ overflowY: 'auto', flex: '1 1 auto', padding: '4px 0' }}>
          {rows.map((r) => {
            const { on, allSp, acc, lvl, post, pc } = meta(r)
            return (
              <div key={r.code} style={{ background: on ? 'rgba(94,125,87,.08)' : undefined, boxShadow: on ? 'inset 3px 0 0 #5E8A70' : undefined }}>
                <button className="b hov" data-testid={`dz-code-${r.code}`} aria-pressed={on} onClick={() => pickCode(r.code)}
                  title={allSp ? undefined : 'Räknat ur ritningens text.'}
                  style={{ display: 'grid', gridTemplateColumns: '14px minmax(0,1fr) auto', gap: 9, alignItems: 'center', width: '100%', padding: '7px 14px', background: on ? 'transparent' : undefined }}>
                  {swatch(on, allSp && !acc)}
                  <span style={{ minWidth: 0 }}>
                    <span style={{ display: 'flex', gap: 7, alignItems: 'baseline' }}><span className="mono" style={{ fontSize: 12.5, fontWeight: 500 }}>{r.code}</span><span className="ell" style={{ fontSize: 12.5, color: 'var(--ink-2)' }}>{r.label}</span></span>
                    <span style={{ display: 'block', marginTop: 1 }}><LevelChip lvl={lvl} label={allSp ? (acc ? 'Godkänt av dig' : 'Förslag') : r.sp ? `Räknat · ${r.sp} förslag` : 'Räknat ur ritning'} /></span>
                  </span>
                  <span className="num" style={{ fontSize: 14, fontWeight: 500 }}>{fmtNum(r.n)}</span>
                </button>
                {on && (post || allSp) && (
                  <div style={{ padding: '0 14px 10px 37px', display: 'flex', flexDirection: 'column', gap: 6 }}>
                    {post && pc && postLink(post, pc)}
                    {allSp && acceptCtl(r.code, acc)}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      </div>
  ) : null

  return (
    <div style={{ display: 'flex', flexDirection: 'column', minHeight: 0, flex: '1 1 auto' }}>
      <div style={bar}>
        {header}
        <span style={{ display: 'flex', gap: 4, alignItems: 'center', flex: 'none' }}>
          <button className="ib" style={ib} onClick={() => zoomBy(0.8)} aria-label="Zooma ut"><Minus size={14} strokeWidth={1.6} /></button>
          <button className="ib" style={ib} onClick={() => zoomBy(1.25)} aria-label="Zooma in"><Plus size={14} strokeWidth={1.6} /></button>
          {tail}
        </span>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '8px 10px', borderBottom: '1px solid var(--row)', flex: 'none', overflowX: 'auto', scrollbarWidth: 'none', maskImage: 'linear-gradient(90deg, #000 calc(100% - 28px), transparent)', WebkitMaskImage: 'linear-gradient(90deg, #000 calc(100% - 28px), transparent)' }}>
        <button className="b" data-testid="dz-fit" onClick={fitAll} style={chip(false)}><Maximize size={13} strokeWidth={1.6} />Anpassa</button>
        {!unreadable && <button className="b" onClick={() => setLegendPref(!legend)} aria-pressed={legend} style={chip(legend)}><ListTree size={13} strokeWidth={1.6} />Teckenförklaring</button>}
        {sf && sf.presets.length > 0 && <span aria-hidden style={{ width: 1, height: 18, background: 'var(--line)', flex: 'none', margin: '0 2px' }} />}
        {sf?.presets.map((pr) => (
          <button key={pr.id} className="b" data-testid={`dz-preset-${pr.id}`} onClick={() => goPreset(pr.id)} aria-pressed={activePreset === pr.id} style={chip(activePreset === pr.id)}>{pr.label}</button>
        ))}
      </div>
      <div ref={rowRef} style={{ display: 'flex', flex: '1 1 auto', minHeight: 0 }}>
      <div data-testid="dz-viewer" style={{ position: 'relative', flex: '1 1 auto', minWidth: 0, minHeight: 0, overflow: 'hidden', backgroundColor: '#EDEDEA', backgroundImage: 'radial-gradient(#DCDCE2 1px, transparent 1px)', backgroundSize: '14px 14px' }}>
        {!open && (
          <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 24 }}>
            <div style={{ width: '100%', maxWidth: `calc((100% - 0px))`, aspectRatio: `${W / H}`, maxHeight: '100%', background: '#fff', borderRadius: 4, boxShadow: 'var(--sh-page)', animation: failed ? undefined : 'fadeIn .3s ease both' }} />
          </div>
        )}
        <div ref={host} style={{ position: 'absolute', inset: 0, opacity: open ? 1 : 0, transition: 'opacity .25s ease' }} />
        <svg style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none', opacity: open ? 1 : 0, overflow: 'hidden' }} aria-hidden>
          <g ref={gRef}>
            <BoxLayer boxes={boxes} hl={hl} accepted={st.accepted} doc={doc.id} />
            {hlCount > 0 && hlCount <= 80 && (
              <g ref={haloRef} style={{ fill: 'none', stroke: 'var(--box-fbd)', strokeWidth: 1.5, opacity: 0.75 }}>
                {boxes.map((bx, i) => hl.has(bx.code) ? <circle key={i} data-b={Math.hypot(bx.w, bx.h) / 2} cx={bx.x + bx.w / 2} cy={bx.y + bx.h / 2} r={Math.max(Math.hypot(bx.w, bx.h) / 2 + 5 / (scaleRef.current || 1), 11 / (scaleRef.current || 1))} vectorEffect="non-scaling-stroke" /> : null)}
              </g>
            )}
            {showLabels && (
              <g ref={labRef} fontFamily="Outfit Variable, system-ui, sans-serif" fontWeight={500} fontSize={11 / (scaleRef.current || 1)} strokeWidth={3 / (scaleRef.current || 1)} stroke="#fff" strokeLinejoin="round" style={{ paintOrder: 'stroke' }}>
                {view.vis.map((i) => { const bx = boxes[i]; return <text key={i} x={bx.x} y={bx.y} dy="-0.35em" fill={hl.has(bx.code) ? '#2F4A2A' : '#4F4E5B'}>{bx.code}{bx.sp && !accepted(bx.code) ? ' · förslag' : ''}</text> })}
              </g>
            )}
          </g>
        </svg>
        <HoverTip setRef={hoverSet} boxes={boxes} legend={sf?.legend ?? []} accepted={accepted} />
        {open && !unreadable && (
          <div style={{ position: 'absolute', left: 10, bottom: 10, display: 'flex', gap: 6, alignItems: 'center', pointerEvents: 'none' }}>
            <span className="num" style={pill}>{hlName ? `${hlName} · ` : ''}{fmtNum(view.inView)} av {fmtNum(view.total)} {view.where}</span>
          </div>
        )}
        {open && unreadable && (
          <div style={{ position: 'absolute', left: 10, bottom: 10, right: 10, pointerEvents: 'none' }}><span style={pill}>Ingen läsbar text</span></div>
        )}
        {legendEl && !side && legendEl}
      </div>
      {side && legendEl}
      </div>
      {strip}
    </div>
  )
}

function LegendSource({ sf, short, openRef }: { sf: SymFile; short: (d: string) => string; openRef: (r: import('../types/bundle').Ref) => void }) {
  const src = sf.legend.find((l) => l.src)?.src
  if (!src) return <div style={{ fontSize: 12, color: 'var(--ink-2)', marginTop: 2 }}>Beteckningar lästa ur ritningens text</div>
  return <button className="b" onClick={() => openRef(src)} style={{ fontSize: 12, color: 'var(--ink-2)', marginTop: 2, textDecoration: 'underline', textUnderlineOffset: 3, textDecorationColor: 'rgba(23,22,43,.25)' }}>{refLabel(src, short, () => 2)}</button>
}

/** The rectangles. Memoised so hover and counter updates never re-render 1 500 nodes. */
const BoxLayer = memo(function BoxLayer({ boxes, hl, accepted, doc }: { boxes: Box[]; hl: Set<string>; accepted: Record<string, string>; doc: string }) {
  const base: Box[] = [], sp: Box[] = [], on: Box[] = []
  for (const bx of boxes) {
    if (hl.has(bx.code)) on.push(bx)
    else if (bx.sp && !accepted[`${doc}:${bx.code}`]) sp.push(bx)
    else base.push(bx)
  }
  const dim = hl.size > 0
  return (
    <>
      <g style={{ fill: 'var(--box)', stroke: 'var(--box-bd)', strokeWidth: 1, opacity: dim ? 0.5 : 1, transition: 'opacity .2s' }}>
        {base.map((bx, i) => <rect key={i} x={bx.x} y={bx.y} width={bx.w} height={bx.h} rx={bx.h * 0.12} vectorEffect="non-scaling-stroke" />)}
      </g>
      <g style={{ fill: 'var(--box-sp)', stroke: 'var(--box-spbd)', strokeWidth: 1.4, strokeDasharray: '3 2', opacity: dim ? 0.6 : 1 }}>
        {sp.map((bx, i) => <rect key={i} x={bx.x} y={bx.y} width={bx.w} height={bx.h} rx={bx.h * 0.12} vectorEffect="non-scaling-stroke" />)}
      </g>
      <g style={{ fill: 'var(--box-f)', stroke: 'var(--box-fbd)', strokeWidth: 2 }}>
        {on.map((bx, i) => <rect key={i} x={bx.x} y={bx.y} width={bx.w} height={bx.h} rx={bx.h * 0.12} vectorEffect="non-scaling-stroke" strokeDasharray={bx.sp && !accepted[`${doc}:${bx.code}`] ? '4 2' : undefined} />)}
      </g>
    </>
  )
})

type Hover = { i: number; x: number; y: number }
function HoverTip({ setRef, boxes, legend, accepted }: { setRef: React.MutableRefObject<(h: Hover | null) => void>; boxes: Box[]; legend: SymFile['legend']; accepted: (c: string) => boolean }) {
  const [h, setH] = useState<Hover | null>(null)
  useEffect(() => { setRef.current = (x) => setH((old) => (old?.i === x?.i && (!x || (Math.abs(old!.x - x.x) < 3 && Math.abs(old!.y - x.y) < 3)) ? old : x)) }, [setRef])
  if (!h) return null
  const bx = boxes[h.i]
  if (!bx) return null
  const l = legend[bx.ci]
  const sp = bx.sp && !accepted(bx.code)
  return (
    <div style={{ position: 'absolute', left: h.x + 14, top: h.y + 14, pointerEvents: 'none', background: 'var(--ink)', color: '#fff', borderRadius: 8, padding: '6px 9px', fontSize: 12, lineHeight: 1.35, maxWidth: 240, boxShadow: 'var(--sh-toast)', zIndex: 5 }}>
      <div><span className="mono" style={{ fontWeight: 500 }}>{bx.code}</span>{l?.label ? ` · ${l.label}` : ''}</div>
      <div style={{ color: '#D4D4D8' }}>{sp ? 'Förslag' : 'Räknat ur ritning'}</div>
    </div>
  )
}

const bar: React.CSSProperties = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, padding: '8px 10px 8px 12px', borderBottom: '1px solid var(--row)', flex: 'none', minHeight: 50 }
const ib: React.CSSProperties = { width: 30, height: 30 }
const chip = (on: boolean): React.CSSProperties => ({ display: 'inline-flex', alignItems: 'center', gap: 6, height: 30, padding: '0 12px', borderRadius: 999, fontSize: 12.5, whiteSpace: 'nowrap', flex: 'none', background: on ? 'var(--ink)' : 'var(--chip)', color: on ? '#fff' : 'var(--ink)' })
const pill: React.CSSProperties = { display: 'inline-flex', alignItems: 'center', height: 28, padding: '0 11px', borderRadius: 999, background: 'rgba(255,255,255,.94)', boxShadow: '0 1px 3px rgba(16,24,40,.14)', fontSize: 12.5, color: 'var(--ink)' }
