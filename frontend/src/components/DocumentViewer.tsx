import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Expand, FileImage, Minus, Plus, ScanSearch } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../services/api'
import type { Evidence, Page, RecognitionResult } from '../types/api'

interface Props {
  pages: Page[]
  evidence?: Evidence[]
  recognition?: RecognitionResult[]
  selectedSourceId?: string
}

function evidenceBox(value: Evidence['geometry'] | Evidence['polygon']): [number, number, number, number] | null {
  if (!Array.isArray(value) || value.length === 0) return null
  if (value.length === 4 && value.every((point) => typeof point === 'number' && Number.isFinite(point))) {
    const [x1, y1, x2, y2] = value as number[]
    if (x2 > x1 && y2 > y1) return [x1, y1, x2 - x1, y2 - y1]
  }
  const points: number[][] = value.every((point) => Array.isArray(point)) ? value as number[][] : []
  if (points.length > 2 && points.every((point) => point.length >= 2 && point.slice(0, 2).every(Number.isFinite))) {
    const xs = points.map(([x]) => x), ys = points.map(([, y]) => y)
    const x = Math.min(...xs), y = Math.min(...ys), right = Math.max(...xs), bottom = Math.max(...ys)
    if (right > x && bottom > y) return [x, y, right - x, bottom - y]
  }
  return null
}

export function DocumentViewer({ pages, evidence = [], recognition = [], selectedSourceId }: Props) {
  const [pageId, setPageId] = useState(pages[0]?.id ?? '')
  const [zoom, setZoom] = useState(1)
  const [variant, setVariant] = useState('original')
  const [dimensions, setDimensions] = useState({ width: 0, height: 0 })
  const [notice, setNotice] = useState('')
  const viewRef = useRef<HTMLDivElement>(null)
  const imageRef = useRef<HTMLImageElement>(null)
  const panStart = useRef<{ x: number; y: number; scrollLeft: number; scrollTop: number } | null>(null)
  const [panning, setPanning] = useState(false)
  const page = pages.find((item) => item.id === pageId) ?? pages[0]
  const variantsQuery = useQuery({ queryKey: ['page-variants', page?.id], queryFn: () => api.variants(page!.id), enabled: !!page })
  useEffect(() => { if (pages.length && !pages.some((item) => item.id === pageId)) setPageId(pages[0].id) }, [pages, pageId])

  const currentEvidence = useMemo(() => evidence.filter((item) => item.page_id === page?.id), [evidence, page?.id])
  const selectedEvidence = currentEvidence.filter((item) => item.source_id === selectedSourceId || item.recognition_result_id === selectedSourceId)
  useEffect(() => {
    const target = evidence.find((item) => item.source_id === selectedSourceId || item.recognition_result_id === selectedSourceId)
    if (target?.page_id && pages.some((item) => item.id === target.page_id)) setPageId(target.page_id)
  }, [evidence, pages, selectedSourceId])

  const pageRecognitions = recognition.filter((result) => result.page_id === page?.id)
  const recognitionBoxes = pageRecognitions.flatMap((result) => result.raw_predictions.map((raw, index) => {
    if (!raw || typeof raw !== 'object') return null
    const prediction = raw as { geometry?: number[]; text?: string; engine?: string }
    const rect = evidenceBox(prediction.geometry)
    return rect ? { rect, key: `${result.id}-${index}`, label: `${prediction.engine ?? result.selected_engine ?? 'Recognition'} · ${prediction.text ?? ''}` } : null
  }).filter((item): item is { rect: [number, number, number, number]; key: string; label: string } => item !== null))

  const setImageSource = useCallback(() => {
    if (!page) return ''
    if (variant !== 'original') {
      const allowed = variantsQuery.data?.variants ?? {}
      if (Object.hasOwn(allowed, variant) && /^[a-zA-Z0-9_-]+$/.test(variant)) return `/api/pages/${encodeURIComponent(page.id)}/variants/${encodeURIComponent(variant)}`
    }
    return api.documentImage(page.id)
  }, [page, variant, variantsQuery.data])
  const source = setImageSource()

  const zoomBy = (factor: number) => setZoom((value) => Math.min(4, Math.max(0.1, Number((value * factor).toFixed(2)))))
  const fit = (mode: 'width' | 'page') => {
    if (!dimensions.width || !viewRef.current) return
    const rect = viewRef.current.getBoundingClientRect()
    const horizontal = Math.max(0.1, (rect.width - 36) / dimensions.width)
    const vertical = Math.max(0.1, (rect.height - 36) / dimensions.height)
    setZoom(Math.min(3, mode === 'width' ? horizontal : Math.min(horizontal, vertical)))
  }
  const onKeys = (event: React.KeyboardEvent) => {
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes((event.target as HTMLElement).tagName)) return
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault()
      const index = pages.findIndex((item) => item.id === page?.id)
      const next = Math.min(pages.length - 1, Math.max(0, index + (event.key === 'ArrowRight' ? 1 : -1)))
      setPageId(pages[next]?.id ?? '')
    } else if (event.key === '+' || event.key === '=') zoomBy(1.15)
    else if (event.key === '-') zoomBy(0.87)
    else if (event.key.toLowerCase() === 'f') fit('page')
  }

  if (!pages.length || !page) return <div className="viewer-empty"><FileImage size={27} /><b>Pages are not rendered yet</b><span>Render the source document to inspect its pages.</span></div>

  return <section className="viewer-shell" aria-label="Document image viewer" onKeyDown={onKeys} tabIndex={0}>
    <div className="viewer-toolbar">
      <div className="viewer-page-label"><FileImage size={16} /><b>Page {page.page_number}</b><span>of {pages.length}</span></div>
      <div className="viewer-tools">
        <button className="icon-button" title="Zoom out" aria-label="Zoom out" onClick={() => zoomBy(0.85)}><Minus size={16} /></button>
        <span className="zoom-value">{Math.round(zoom * 100)}%</span>
        <button className="icon-button" title="Zoom in" aria-label="Zoom in" onClick={() => zoomBy(1.18)}><Plus size={16} /></button>
        <span className="tool-divider" />
        <button className="viewer-text-button" onClick={() => fit('width')}>Fit width</button>
        <button className="viewer-text-button" onClick={() => fit('page')}>Fit page</button>
        <span className="tool-divider" />
        <select aria-label="Image version" value={variant} onChange={(event) => { setVariant(event.target.value); setDimensions({ width: 0, height: 0 }) }}>
          <option value="original">Original page</option>{Object.keys(variantsQuery.data?.variants ?? {}).map((name) => <option value={name} key={name}>{name.replaceAll('_', ' ')}</option>)}
        </select>
        <button className="icon-button" title="Full screen" aria-label="Full screen" onClick={() => void viewRef.current?.requestFullscreen?.()}><Expand size={16} /></button>
      </div>
    </div>
    <div className="viewer-body">
      {pages.length > 1 && <aside className="page-strip" aria-label="Page thumbnails">{pages.map((item) => <button key={item.id}
        className={`thumbnail-button ${item.id === page.id ? 'thumbnail-active' : ''}`} onClick={() => { setPageId(item.id); setDimensions({ width: 0, height: 0 }) }} aria-label={`Show page ${item.page_number}`}>
        <img src={api.documentImage(item.id)} alt="" loading="lazy" /><span>{String(item.page_number).padStart(2, '0')}</span></button>)}</aside>}
      <div className={`viewer-image-area ${panning ? 'viewer-panning' : ''}`} ref={viewRef}
        onPointerDown={(event) => {
          if (event.button !== 0 || !viewRef.current) return
          const box = viewRef.current.getBoundingClientRect()
          if (event.clientX < box.left || event.clientY < box.top || event.clientX > box.right || event.clientY > box.bottom) return
          panStart.current = { x: event.clientX, y: event.clientY, scrollLeft: viewRef.current.scrollLeft, scrollTop: viewRef.current.scrollTop }
          viewRef.current.setPointerCapture(event.pointerId); setPanning(true)
        }}
        onPointerMove={(event) => {
          if (!panStart.current || !viewRef.current) return
          viewRef.current.scrollLeft = panStart.current.scrollLeft - (event.clientX - panStart.current.x)
          viewRef.current.scrollTop = panStart.current.scrollTop - (event.clientY - panStart.current.y)
        }}
        onPointerUp={() => { panStart.current = null; setPanning(false) }}
        onPointerCancel={() => { panStart.current = null; setPanning(false) }}>
        <div className="image-canvas" style={{ width: dimensions.width ? dimensions.width * zoom : undefined,
          height: dimensions.height ? dimensions.height * zoom : undefined }}>
          <img key={`${page.id}:${variant}`} ref={imageRef} className="source-image" src={source} alt={`Document page ${page.page_number}`}
            onLoad={(event) => setDimensions({ width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight })}
            onError={() => setNotice('The authorized page image could not be loaded. Try rendering the source document again.')} />
          {dimensions.width > 0 && <svg className="evidence-overlay" viewBox={`0 0 ${dimensions.width} ${dimensions.height}`} aria-label="Evidence coordinate overlays">
            {recognitionBoxes.map(({ rect, key, label }) => <rect key={key} x={rect[0]} y={rect[1]} width={rect[2]} height={rect[3]} className="recognition-box"><title>{label}</title></rect>)}
            {currentEvidence.map((item, index) => {
              const rect = evidenceBox(item.polygon ?? item.geometry)
              if (!rect) return null
              const selected = selectedEvidence.includes(item)
              return <rect key={`${item.source_id}-${index}`} x={rect[0]} y={rect[1]} width={rect[2]} height={rect[3]}
                className={`evidence-box ${selected ? 'evidence-box-selected' : ''}`}><title>{item.quote}</title></rect>
            })}
          </svg>}
        </div>
        {notice && <div className="viewer-notice" role="alert">{notice}<button onClick={() => setNotice('')}>Dismiss</button></div>}
        {selectedEvidence.length > 0 && selectedEvidence.every((item) => !evidenceBox(item.polygon ?? item.geometry)) &&
          <div className="geometry-notice"><ScanSearch size={14} />The selected source span has no precise stored geometry.</div>}
      </div>
    </div>
    <footer className="viewer-footer"><span>{dimensions.width ? `${dimensions.width} × ${dimensions.height} px` : 'Loading page dimensions'}</span>
      <span>Coordinates are shown only when stored with the source evidence.</span><span>← → pages · +/- zoom · F fit</span></footer>
  </section>
}

export { evidenceBox }
