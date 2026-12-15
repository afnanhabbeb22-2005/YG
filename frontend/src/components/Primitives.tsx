import type { ReactNode } from 'react'
import { AlertCircle, Check, LoaderCircle, RefreshCw, X } from 'lucide-react'

export function StatusPill({ status }: { status: string }) {
  const value = status.toLowerCase().replaceAll('_', ' ')
  return <span className={`status-pill status-${status.toLowerCase().replaceAll('_', '-')}`}><i aria-hidden="true" />{value}</span>
}
export function Spinner({ label = 'Loading' }: { label?: string }) {
  return <span className="spinner-label" role="status"><LoaderCircle className="spin" size={16} />{label}</span>
}
export function LoadingBlock({ rows = 3 }: { rows?: number }) {
  return <div className="loading-block" aria-label="Loading content">{Array.from({ length: rows }, (_, index) => <span key={index} />)}</div>
}
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : 'The request could not be completed.'
  return <div className="inline-error" role="alert"><AlertCircle size={18} /><span>{message}</span>
    {onRetry && <button className="icon-button" aria-label="Retry" onClick={onRetry}><RefreshCw size={15} /></button>}</div>
}
export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="empty-state"><span className="empty-mark"><Check size={18} /></span><h3>{title}</h3>
    {children && <p>{children}</p>}{action}</div>
}
export function PageHeading({ eyebrow, title, description, action }: { eyebrow: string; title: string; description?: string; action?: ReactNode }) {
  return <div className="page-heading"><div><span className="eyebrow">{eyebrow}</span><h1>{title}</h1>{description && <p>{description}</p>}</div>{action && <div className="heading-action">{action}</div>}</div>
}
export function Modal({ title, children, onClose, wide = false }: { title: string; children: ReactNode; onClose: () => void; wide?: boolean }) {
  return <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <section className={`modal ${wide ? 'modal-wide' : ''}`} role="dialog" aria-modal="true" aria-labelledby="modal-title">
      <header className="modal-header"><h2 id="modal-title">{title}</h2><button className="icon-button" aria-label="Close" onClick={onClose}><X size={18} /></button></header>
      <div className="modal-content">{children}</div>
    </section>
  </div>
}
