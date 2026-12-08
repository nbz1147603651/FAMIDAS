/** The application shell: the rail, the breadcrumb and the connection state. */
import {useEffect, useState, type ReactNode} from 'react'
import {ChevronRight, Link2, Menu, X} from 'lucide-react'
import type {Connection} from '../domain'

export interface NavItem {
  key: string
  label: string
  icon: ReactNode
  count?: number
}

export interface NavGroup {
  title: string
  items: NavItem[]
}

/** A brand mark drawn from the subject: a bridge elevation with its piers. */
export function Brand() {
  return (
    <div className="brand">
      <svg width="72" height="42" viewBox="0 0 88 48" aria-hidden="true">
        <g stroke="currentColor" fill="none" strokeLinecap="round" strokeLinejoin="round">
          <path strokeWidth="3" d="M3 35H85M33 39V7L37 3v36M55 39V17l3-3v25"/>
          <path strokeWidth="1.5"
                d="M4 34L33 9 14 34l19-21-11 21 11-18-5 18M37 9l18 25M37 14l13 20M37 20l7 14M58 18l25 16-25-12 16 12-16-8 8 8"/>
        </g>
      </svg>
      <strong>方案迈大师</strong>
      <small>F A M I D A S</small>
    </div>
  )
}

export function Shell({groups, current, onNavigate, connection, title, children}: {
  groups: NavGroup[]
  current: string
  onNavigate: (key: string) => void
  connection: Connection
  title: string
  children: ReactNode
}) {
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  const go = (key: string) => { onNavigate(key); setOpen(false) }
  return (
    <div className="app">
      <a className="skip" href="#content">跳至内容</a>
      {open && <button className="scrim" aria-label="关闭导航" onClick={() => setOpen(false)}/>}
      <aside className={open ? 'rail open' : 'rail'}>
        <Brand/>
        <nav aria-label="主导航">
          {groups.map(group => (
            <div key={group.title}>
              <div className="rail-group">{group.title}</div>
              {group.items.map(item => (
                <button key={item.key} onClick={() => go(item.key)}
                        aria-current={current === item.key ? 'page' : undefined}>
                  {item.icon}
                  {item.label}
                  {item.count !== undefined && <span className="count">{item.count}</span>}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <button className="rail-link" onClick={() => go('connection')}
                aria-current={current === 'connection' ? 'page' : undefined}>
          <Link2/>MIDAS 连接
        </button>
      </aside>
      <main id="content">
        <div className="topbar">
          <button className="mobile-toggle btn ghost small" aria-label="展开导航"
                  onClick={() => setOpen(true)}>
            {open ? <X/> : <Menu/>}
          </button>
          <div className="trail">
            <span>工作台</span>
            <ChevronRight/>
            <b>{title}</b>
          </div>
          <button className="top-status" onClick={() => go('connection')}>
            <i className={connection.connected ? 'live' : ''}/>
            {connection.connected ? 'MIDAS 已连接' : 'MIDAS 未连接'}
          </button>
        </div>
        {children}
      </main>
    </div>
  )
}

/** The heading of a page: what it is for, and what can be done from it. */
export function PageHead({title, hint, actions}: {
  title: string
  hint?: string
  actions?: ReactNode
}) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {hint && <p>{hint}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  )
}
