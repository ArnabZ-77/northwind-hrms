import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'

import { post } from '@/api/client'
import type { Me } from '@/api/types'
import { Brand } from '@/components/AppShell'
import { FieldError, Spinner } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useMe } from '@/lib/auth'

const DEMO = [
  { role: 'HR admin', name: 'Priya Sharma', email: 'priya.sharma@northwindlabs.example' },
  { role: 'Manager', name: 'Vikram Iyer', email: 'vikram.iyer@northwindlabs.example' },
  { role: 'Employee', name: 'Aditya Kumar, reports to Vikram', email: 'aditya.kumar@northwindlabs.example' },
]
const DEMO_PASSWORD = 'Northwind@123'

export function LoginPage() {
  const { data: me } = useMe()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const login = useMutation({
    mutationFn: (body: { email: string; password: string }) => post<Me>('/api/auth/login', body),
    onSuccess: (user) => {
      qc.clear()
      qc.setQueryData(['me'], user)
      const from = (location.state as { from?: string } | null)?.from
      navigate(from && from !== '/login' ? from : '/', { replace: true })
    },
  })

  if (me) return <Navigate to="/" replace />

  const submit = (e: FormEvent) => {
    e.preventDefault()
    login.mutate({ email, password })
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <div className="flex flex-col justify-between bg-rail p-8 text-rail-foreground lg:p-12">
        <Brand compact />
        <div className="my-10 max-w-md lg:my-0">
          <h1 className="text-3xl font-semibold leading-tight tracking-tight text-white sm:text-4xl">
            Leave, attendance and people records for Northwind Labs.
          </h1>
          <p className="mt-4 text-rail-muted">
            Apply for leave and see exactly which days are charged, mark today's attendance, and ask the policy
            assistant, which answers only from the company policy and shows you the lines it used.
          </p>
        </div>
        <p className="hidden text-xs text-rail-muted lg:block">Fictional company. All people and data are made up.</p>
      </div>

      <div className="flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-sm">
          <h2 className="text-xl font-semibold text-rail">Log in</h2>
          <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
            <div>
              <Label htmlFor="email">Work email</Label>
              <Input
                id="email"
                type="email"
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1.5 h-10 bg-white"
                required
              />
            </div>
            <div>
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1.5 h-10 bg-white"
                required
              />
            </div>
            <FieldError message={login.error?.message} />
            <Button type="submit" className="h-10 w-full" disabled={login.isPending || !email || !password}>
              {login.isPending && <Spinner />} Log in
            </Button>
          </form>

          <div className="mt-10">
            <h3 className="text-sm font-semibold text-rail">Demo accounts</h3>
            <p className="mt-1 text-sm text-muted-foreground">
              Every demo account uses the password <code className="rounded bg-muted px-1 py-0.5">{DEMO_PASSWORD}</code>.
              Choose one to fill the form.
            </p>
            <ul className="mt-3 divide-y rounded-lg border bg-card">
              {DEMO.map((d) => (
                <li key={d.email}>
                  <button
                    type="button"
                    onClick={() => {
                      setEmail(d.email)
                      setPassword(DEMO_PASSWORD)
                    }}
                    className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left text-sm hover:bg-accent"
                  >
                    <span>
                      <span className="font-medium">{d.role}</span>
                      <span className="block text-muted-foreground">{d.name}</span>
                    </span>
                    <span className="text-xs text-primary">Use</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </div>
  )
}
