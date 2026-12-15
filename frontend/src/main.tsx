import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from './auth/AuthProvider'
import { ToastProvider } from './components/Toast'
import { App } from './app/App'
import './styles.css'

const queryClient = new QueryClient({ defaultOptions: {
  queries: { staleTime: 20_000, retry: (failureCount, error) => {
    if (error && typeof error === 'object' && 'status' in error && (error as { status: number }).status < 500) return false
    return failureCount < 1
  } },
  mutations: { retry: false },
} })

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><QueryClientProvider client={queryClient}><BrowserRouter><AuthProvider><ToastProvider><App /></ToastProvider></AuthProvider></BrowserRouter></QueryClientProvider></React.StrictMode>,
)
