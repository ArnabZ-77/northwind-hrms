import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  CalendarCheck,
  CalendarDays,
  FileSearch,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  Sheet,
  UserRound,
  Users,
  X,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { NavLink, Navigate, Outlet, useLocation } from 'react-router'

import { post } from '@/api/client'
import type { Me } from '@/api/types'
import { Loading } from '@/components/states'
import { isHR, isManager, useMe } from '@/lib/auth'
import { fmtDay, ROLE_LABEL } from '@/lib/format'
import { cn } from '@/lib/utils'

function navItems(me: Me) {
  const items = [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
    { to: '/leave', label: 'Leave', icon: CalendarDays },
    { to: '/attendance', label: 'Attendance', icon: CalendarCheck },
  ]
  if (isHR(me)) items.push({ to: '/employees', label: 'Employees', icon: Users })
  else if (isManager(me)) items.push({ to: '/employees', label: 'My team', icon: Users })
  items.push({ to: `/employees/${me.id}`, label: 'My profile', icon: UserRound, end: true })
  items.push({ to: '/policy', label: 'Policy assistant', icon: MessageSquareText })
  if (isHR(me)) {
    items.push({ to: '/screening', label: 'Resume screening', icon: FileSearch })
    items.push({ to: '/admin', label: 'Data import', icon: Sheet })
  }
  return items
}

export function AppShell() {
  const { data: me, isLoading } = useMe()
  const qc = useQueryClient()
  const location = useLocation()
  const [open, setOpen] = useState(false)
  const logout = useMutation({
    mutationFn: () => post('/api/auth/logout'),
    onSettled: () => {
      qc.setQueryData(['me'], null)
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' })
    },
  })

  useEffect(() => setOpen(false), [location.pathname])

  if (isLoading) {
    return (
      <div className="mx-auto max-w-md p-10">
        <Loading label="Checking your session" />
      </div>
    )
  }
  if (!me) return <Navigate to="/login" replace state={{ from: location.pathname }} />

  const nav = (
    <nav aria-label="Main" className="flex flex-1 flex-col gap-0.5 px-3">
      {navItems(me).map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          className={({ isActive }) =>
            cn(
              'flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors',
              isActive ? 'bg-rail-active text-white' : 'text-rail-muted hover:bg-rail-active/60 hover:text-white',
            )
          }
        >
          <Icon className="size-4" aria-hidden />
          {label}
        </NavLink>
      ))}
    </nav>
  )

  const footer = (
    <div className="border-t border-white/10 px-5 py-4 text-sm">
      <p className="font-medium text-white">{me.name}</p>
      <p className="text-rail-muted">
        {ROLE_LABEL[me.role]}
        {me.department ? `, ${me.department}` : ''}
      </p>
      <p className="mt-2 text-xs text-rail-muted" title="All leave and attendance rules use this date (India time)">
        Today is {fmtDay(me.today)}
      </p>
      <button
        onClick={() => logout.mutate()}
        className="mt-3 inline-flex items-center gap-2 rounded-md text-rail-muted hover:text-white"
      >
        <LogOut className="size-4" aria-hidden /> Log out
      </button>
    </div>
  )

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2">
        Skip to content
      </a>
      {/* Desktop rail */}
      <aside className="sticky top-0 hidden h-dvh flex-col bg-rail text-rail-foreground lg:flex">
        <Brand />
        {nav}
        {footer}
      </aside>
      {/* Mobile top bar */}
      <div className="sticky top-0 z-30 flex items-center justify-between bg-rail px-4 py-3 text-white lg:hidden">
        <Brand compact />
        <button aria-label={open ? 'Close menu' : 'Open menu'} aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
      </div>
      {open && (
        <div className="fixed inset-x-0 top-[52px] bottom-0 z-20 flex flex-col overflow-y-auto bg-rail pt-2 lg:hidden">
          {nav}
          {footer}
        </div>
      )}
      <main id="main" className="min-w-0 px-4 py-6 sm:px-8 lg:py-8">
        <div className="mx-auto max-w-6xl">
          <Outlet />
        </div>
      </main>
    </div>
  )
}

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className={cn('flex items-center gap-2.5', !compact && 'px-6 pt-6 pb-8')}>
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <circle cx="16" cy="16" r="15" fill="none" stroke="currentColor" strokeOpacity=".35" strokeWidth="1.5" />
        <path d="M16 4 L20 16 L16 13.5 L12 16 Z" fill="#7fd1cb" />
        <path d="M16 28 L12 16 L16 18.5 L20 16 Z" fill="currentColor" fillOpacity=".55" />
      </svg>
      <div className="leading-tight">
        <p className="text-[15px] font-semibold tracking-tight">Northwind Labs</p>
        {!compact && <p className="text-xs text-rail-muted">People portal</p>}
      </div>
    </div>
  )
}
