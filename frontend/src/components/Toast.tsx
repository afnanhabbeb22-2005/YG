import { createContext, useCallback, useContext, useState } from 'react'
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react'
import type { ReactNode } from 'react'

type ToastItem = { id: number; message: string; kind: 'success' | 'error' | 'info' }
const ToastContext = createContext<(message: string, kind?: ToastItem['kind']) => void>(() => undefined)
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const notify = useCallback((message: string, kind: ToastItem['kind'] = 'info') => {
    const id = Date.now() + Math.random()
    setItems((current) => [...current, { id, message, kind }])
    window.setTimeout(() => setItems((current) => current.filter((item) => item.id !== id)), 5200)
  }, [])
  return <ToastContext.Provider value={notify}>{children}
    <div className="toast-stack" aria-live="polite">{items.map((item) => <div key={item.id} className={`toast toast-${item.kind}`} role={item.kind === 'error' ? 'alert' : 'status'}>
      {item.kind === 'success' ? <CheckCircle2 size={17} /> : item.kind === 'error' ? <AlertCircle size={17} /> : <Info size={17} />}
      <span>{item.message}</span><button className="icon-button" aria-label="Dismiss notification" onClick={() => setItems((current) => current.filter((x) => x.id !== item.id))}><X size={14} /></button>
    </div>)}</div>
  </ToastContext.Provider>
}
export const useToast = () => useContext(ToastContext)
