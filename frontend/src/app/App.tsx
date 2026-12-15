import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { RequireAuth } from '../auth/AuthProvider'
import { AppLayout } from '../layouts/AppLayout'
import { Spinner } from '../components/Primitives'
import { LoginPage } from '../pages/LoginPage'

const DashboardPage = lazy(() => import('../pages/DashboardPage').then((module) => ({ default: module.DashboardPage })))
const ProjectsPage = lazy(() => import('../pages/ProjectsPage').then((module) => ({ default: module.ProjectsPage })))
const ProjectOverviewPage = lazy(() => import('../pages/ProjectsPage').then((module) => ({ default: module.ProjectOverviewPage })))
const DocumentsPage = lazy(() => import('../pages/DocumentsPage').then((module) => ({ default: module.DocumentsPage })))
const DocumentPage = lazy(() => import('../pages/DocumentPage').then((module) => ({ default: module.DocumentPage })))
const GuidelineStudioPage = lazy(() => import('../pages/GuidelineStudioPage').then((module) => ({ default: module.GuidelineStudioPage })))
const RecordsPage = lazy(() => import('../pages/RecordsPage').then((module) => ({ default: module.RecordsPage })))
const VerificationPage = lazy(() => import('../pages/VerificationPage').then((module) => ({ default: module.VerificationPage })))
const ProcessingPage = lazy(() => import('../pages/ProcessingPage').then((module) => ({ default: module.ProcessingPage })))
const AdminUsersPage = lazy(() => import('../pages/AdminUsersPage').then((module) => ({ default: module.AdminUsersPage })))
const ExportCenterPage = lazy(() => import('../pages/ExportCenterPage').then((module) => ({ default: module.ExportCenterPage })))
const ProjectProcessingPage = lazy(() => import('../pages/ProjectProcessingPage').then((module) => ({ default: module.ProjectProcessingPage })))

export function App() {
  return <Suspense fallback={<div className="route-loading"><Spinner label="Loading workspace" /></div>}>
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<RequireAuth><AppLayout /></RequireAuth>}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="dashboard" element={<DashboardPage />} />
        <Route path="projects" element={<ProjectsPage />} />
        <Route path="projects/:projectId" element={<ProjectOverviewPage />} />
        <Route path="projects/:projectId/documents" element={<DocumentsPage />} />
        <Route path="projects/:projectId/process" element={<ProjectProcessingPage />} />
        <Route path="projects/:projectId/guidelines" element={<GuidelineStudioPage />} />
        <Route path="projects/:projectId/records" element={<RecordsPage />} />
        <Route path="projects/:projectId/exports" element={<ExportCenterPage />} />
        <Route path="documents/:documentId" element={<DocumentPage />} />
        <Route path="verify/:resultId" element={<VerificationPage />} />
        <Route path="processing" element={<ProcessingPage />} />
        <Route path="admin/users" element={<AdminUsersPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  </Suspense>
}
