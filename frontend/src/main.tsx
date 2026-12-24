import { QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, StrictMode, Suspense, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'

import { ApiError, setUnauthorizedHandler } from '@/api/client'
import { AppShell } from '@/components/AppShell'
import { Loading } from '@/components/states'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'
import { LoginPage } from '@/pages/LoginPage'
import './index.css'

const AdminPage = lazy(() => import('@/pages/AdminPage').then((m) => ({ default: m.AdminPage })))
const AttendancePage = lazy(() => import('@/pages/AttendancePage').then((m) => ({ default: m.AttendancePage })))
const DashboardPage = lazy(() => import('@/pages/DashboardPage').then((m) => ({ default: m.DashboardPage })))
const EmployeeDetailPage = lazy(() => import('@/pages/EmployeeDetailPage').then((m) => ({ default: m.EmployeeDetailPage })))
const EmployeesPage = lazy(() => import('@/pages/EmployeesPage').then((m) => ({ default: m.EmployeesPage })))
const LeavePage = lazy(() => import('@/pages/LeavePage').then((m) => ({ default: m.LeavePage })))
const NotFoundPage = lazy(() => import('@/pages/NotFoundPage').then((m) => ({ default: m.NotFoundPage })))
const PolicyPage = lazy(() => import('@/pages/PolicyPage').then((m) => ({ default: m.PolicyPage })))
const ScreeningPage = lazy(() => import('@/pages/ScreeningPage').then((m) => ({ default: m.ScreeningPage })))

const queryClient = new QueryClient({
  queryCache: new QueryCache(),
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: (count, e) => !(e instanceof ApiError && e.status >= 400 && e.status < 500) && count < 2,
    },
  },
})

// A 401 anywhere (session expired, account deactivated) sends the person back to the login screen.
setUnauthorizedHandler(() => {
  if (queryClient.getQueryData(['me'])) queryClient.setQueryData(['me'], null)
})

// Pages load on first visit, so the login screen does not download every page.
const page = (el: ReactNode) => <Suspense fallback={<Loading rows={4} />}>{el}</Suspense>

const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    element: <AppShell />,
    children: [
      { path: '/', element: page(<DashboardPage />) },
      { path: '/leave', element: page(<LeavePage />) },
      { path: '/attendance', element: page(<AttendancePage />) },
      { path: '/employees', element: page(<EmployeesPage />) },
      { path: '/employees/:id', element: page(<EmployeeDetailPage />) },
      { path: '/policy', element: page(<PolicyPage />) },
      { path: '/screening', element: page(<ScreeningPage />) },
      { path: '/admin', element: page(<AdminPage />) },
      { path: '*', element: page(<NotFoundPage />) },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={200}>
        <RouterProvider router={router} />
        <Toaster theme="light" position="top-right" richColors={false} />
      </TooltipProvider>
    </QueryClientProvider>
  </StrictMode>,
)
