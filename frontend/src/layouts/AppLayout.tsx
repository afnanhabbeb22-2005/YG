import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Archive, BookOpenText, ChevronDown, ClipboardCheck, FileSpreadsheet, FolderKanban, Gauge, LogOut, Play, Users, Workflow } from 'lucide-react'
import { api } from '../services/api'
import { useAuth } from '../auth/AuthProvider'
import { LoadingBlock, ErrorState } from '../components/Primitives'
import type { Project } from '../types/api'

interface Scope { projects: Project[]; project?: Project; setProjectId: (id: string) => void; canProject: (permission: string) => boolean }
const ScopeContext = createContext<Scope | null>(null)
export function useProjectScope() {
  const value = useContext(ScopeContext)
  if (!value) throw new Error('Project scope is missing')
  return value
}

const linkClass = ({ isActive }: { isActive: boolean }) => `nav-item${isActive ? ' nav-item-active' : ''}`

export function AppLayout() {
  const navigate = useNavigate()
  const location = useLocation()
  const { me, logout, isAdmin } = useAuth()
  const projectQuery = useQuery({ queryKey: ['projects'], queryFn: api.projects })
  const projects = projectQuery.data ?? []
  const [projectId, setProjectIdState] = useState(() => localStorage.getItem('archive.project') ?? '')
  useEffect(() => {
    if (projects.length && !projects.some((project) => project.id === projectId)) {
      setProjectIdState(projects[0].id)
      localStorage.setItem('archive.project', projects[0].id)
    }
  }, [projects, projectId])
  const setProjectId = (id: string) => { setProjectIdState(id); localStorage.setItem('archive.project', id) }
  const project = projects.find((item) => item.id === projectId)
  const access = me?.projects.find((item) => item.project_id === projectId)
  const canProject = (permission: string) => isAdmin || access?.permissions.includes(permission) === true
  const scope = useMemo(() => ({ projects, project, setProjectId, canProject }), [projects, project, projectId, me])
  const title = location.pathname.includes('/process') ? 'Unified processing'
    : location.pathname.includes('guidelines') ? 'Guideline studio'
    : location.pathname.includes('documents') || location.pathname.includes('verify') ? 'Document review'
    : location.pathname.includes('records') ? 'Record explorer'
    : location.pathname.includes('exports') ? 'Export center'
    : location.pathname.includes('processing') ? 'Processing center'
    : location.pathname.includes('admin') ? 'Access management'
    : location.pathname.includes('projects') ? 'Project workspace' : 'Overview'

  const goToProject = (id: string) => { setProjectId(id); if (location.pathname === '/') navigate('/dashboard') }

  return <ScopeContext.Provider value={scope}>
    <div className="app-shell">
      <aside className="sidebar">
        <NavLink to="/dashboard" className="brand-lockup"><span className="brand-symbol"><Archive size={19} /></span>
          <span><b>Archive</b><small>INTELLIGENCE</small></span></NavLink>
        <div className="sidebar-label">WORKSPACE</div>
        <nav className="main-nav" aria-label="Main navigation">
          <NavLink to="/dashboard" className={linkClass}><Gauge size={17} /><span>Overview</span></NavLink>
          <NavLink to="/projects" className={linkClass}><FolderKanban size={17} /><span>Projects</span></NavLink>
          {project && <>
            <div className="sidebar-section-name">{project.name}</div>
            <NavLink to={`/projects/${project.id}/process`} className={linkClass}><Play size={17} /><span>Client workflow</span></NavLink>
            <NavLink to={`/projects/${project.id}/documents`} className={linkClass}><Archive size={17} /><span>Documents</span></NavLink>
            <NavLink to={`/projects/${project.id}/guidelines`} className={linkClass}><BookOpenText size={17} /><span>Guideline studio</span></NavLink>
            <NavLink to={`/projects/${project.id}/records`} className={linkClass}><ClipboardCheck size={17} /><span>Records</span></NavLink>
            {canProject('export.read') && <NavLink to={`/projects/${project.id}/exports`} className={linkClass}><FileSpreadsheet size={17} /><span>Export center</span></NavLink>}
          </>}
          <NavLink to="/processing" className={linkClass}><Workflow size={17} /><span>Processing</span></NavLink>
          {isAdmin && <NavLink to="/admin/users" className={linkClass}><Users size={17} /><span>Access management</span></NavLink>}
        </nav>
        <div className="sidebar-bottom">
          <div className="connection-indicator"><span /> API session protected</div>
          <button className="account-button" onClick={async () => { await logout(); navigate('/login', { replace: true }) }}>
            <span className="avatar">{me?.user.email.slice(0, 1).toUpperCase()}</span>
            <span className="account-copy"><b>{me?.user.email}</b><small>{isAdmin ? 'Administrator' : access?.role?.replace('_', ' ') ?? 'Member'}</small></span>
            <LogOut size={16} />
          </button>
        </div>
      </aside>
      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb"><span>Archive</span><span className="crumb-divider">/</span><b>{title}</b></div>
          <div className="topbar-actions">
            <label className="project-picker"><span>Project</span><select aria-label="Current project" value={projectId}
              onChange={(event) => goToProject(event.target.value)} disabled={!projects.length}>
              {!projects.length && <option value="">No assigned projects</option>}
              {projects.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select><ChevronDown size={14} /></label>
            <span className="topbar-divider" />
          </div>
        </header>
        {projectQuery.isLoading ? <div className="content-wrap"><LoadingBlock /></div>
          : projectQuery.isError ? <div className="content-wrap"><ErrorState error={projectQuery.error} onRetry={() => void projectQuery.refetch()} /></div>
          : <div className="content-wrap"><Outlet /></div>}
      </main>
    </div>
  </ScopeContext.Provider>
}
