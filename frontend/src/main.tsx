import {useCallback, useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Box, Boxes, Database, FileDown, FileText, FolderOpen, Layers, LayoutGrid, Link2, ShieldCheck, Upload, Waves} from 'lucide-react'
import {api, hints, post, projectUrl, titles, type Bundle, type Catalog, type Connection, type Page} from './domain'
import {Overview, ImportPage, ModelPage, LoadPage, ReportPage, ConnectionPage} from './WorkbenchPages'
import {HydroPage} from './hydro/HydroPages'
import {BridgePage} from './components/BridgePage'
import {Notice} from './components/ui'
import {PageHead, Shell, type NavGroup} from './components/Shell'
import './styles/tokens.css'
import './styles/base.css'
import './styles/layout.css'
import './styles/components.css'
import './styles/workbench.css'
import './styles/hydro.css'

/** The navigation follows the order of the work, so the reader always knows
 *  which stage they are in. */
const GROUPS: NavGroup[] = [
  {title: '数据', items: [
    {key: 'overview', label: titles.overview, icon: <LayoutGrid/>},
    {key: 'import', label: titles.import, icon: <Database/>},
  ]},
  {title: '建模', items: [
    {key: 'bridge', label: titles.bridge, icon: <Boxes/>},
    {key: 'model', label: titles.model, icon: <Box/>},
  ]},
  {title: '计算', items: [
    {key: 'loads', label: titles.loads, icon: <Layers/>},
    {key: 'checks', label: titles.checks, icon: <ShieldCheck/>},
    {key: 'report', label: titles.report, icon: <FileText/>},
  ]},
  {title: '其他', items: [
    {key: 'hydro', label: titles.hydro, icon: <Waves/>},
  ]},
]

const pageFromHash = (): Page => {
  const h = location.hash.slice(1)
  return Object.hasOwn(titles, h) ? h as Page : 'overview'
}

function App() {
  const [page, setPage] = useState<Page>(pageFromHash)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [id, setId] = useState('')
  const [data, setData] = useState<Bundle | null>(null)
  const [standard, setStandard] = useState('EUROCODE')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [tick, setTick] = useState(0)
  const input = useRef<HTMLDivElement>(null)
  const [connection, setConnection] = useState<Connection>({connected: false, message: '尚未测试连接'})

  const go = (next: Page) => { location.hash = next; setPage(next); window.scrollTo(0, 0) }
  useEffect(() => {
    const sync = () => setPage(pageFromHash())
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [])

  const reload = useCallback(async () => {
    const c = await api<Catalog>('/api/workspace')
    setCatalog(c); setConnection(c.connection)
    return c
  }, [])

  useEffect(() => {
    reload().then(c => {
      const q = new URLSearchParams(location.search).get('project') || localStorage.getItem('famidas.project')
      setId(c.projects.some(p => p.id === q) ? q! : c.defaultId)
    }).catch(e => setError(e.message))
  }, [reload])

  useEffect(() => {
    if (!id) return
    let live = true
    api<Bundle>(projectUrl(id, standard)).then(b => {
      if (live) { setData(b); localStorage.setItem('famidas.project', id) }
    }).catch(e => { if (live) setError(e.message) })
    return () => { live = false }
  }, [id, standard, tick])

  useEffect(() => {
    if (data?.run?.status !== 'running') return
    const timer = setInterval(() => setTick(n => n + 1), 2500)
    return () => clearInterval(timer)
  }, [data?.run?.status])

  async function activate(value: string) {
    await reload(); setError('')
    if (id !== value) { setData(null); setId(value) } else setTick(n => n + 1)
    go('overview')
  }

  async function task(fn: () => Promise<void>) {
    setBusy(true); setError('')
    try { await fn() }
    catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      input.current?.scrollIntoView({block: 'nearest'})
    }
    finally { setBusy(false) }
  }

  const nextStandard = (s: string) => { setError(''); setData(null); setStandard(s) }
  const importProps = catalog ? {catalog, activate, busy, task} : null
  const base = data ? {data, standard, go} : null
  const standalone = page === 'connection' || page === 'import' || page === 'hydro' || page === 'bridge'

  return (
    <Shell groups={GROUPS} current={page} onNavigate={k => go(k as Page)}
           connection={connection} title={titles[page]}>
      <div className="content" ref={input as never}>
        <PageHead
          title={titles[page]}
          hint={hints[page]}
          actions={<>
            {page !== 'import' && page !== 'hydro' && (
              <button className="btn" onClick={() => go('import')}><Upload/>导入项目</button>
            )}
            {data && page !== 'hydro' && (
              <a className="btn primary" href={projectUrl(id, standard, 'report', {download: '1'})}>
                <FileDown/>导出计算书
              </a>
            )}
          </>}
        />
        {error && <Notice tone="fail" items={[error]} onDismiss={() => setError('')}/>}
        {busy && <Notice tone="info" items={['正在处理，请稍候…']}/>}

        {!standalone && catalog && (
          <div className="project-select">
            <FolderOpen size={16}/>
            <label htmlFor="project">当前项目</label>
            <select id="project" value={id} onChange={e => { setData(null); setId(e.target.value); setError('') }}>
              {catalog.projects.map(p => (
                <option key={p.id} value={p.id}>
                  {p.name}{catalog.projects.filter(a => a.name === p.name).length > 1 ? ' · ' + p.id.slice(0, 6) : ''}
                </option>
              ))}
            </select>
          </div>
        )}

        {page === 'hydro' ? <HydroPage/>
          : page === 'bridge' ? <BridgePage busy={busy} onBuild={() => task(async () => { setTick(n => n + 1) })}/>
          : page === 'import' && importProps ? <ImportPage {...importProps}/>
          : page === 'connection' ? (
            <ConnectionPage info={connection} busy={busy}
              save={(url, key) => task(async () => setConnection(await post<Connection>('/api/connection', {url, key})))}/>
          )
          : data && base ? (
            page === 'overview' ? <Overview {...base}/>
            : page === 'model' ? <ModelPage key={data.project.id} {...base} task={task} busy={busy}
                                            connected={connection.connected} activate={activate}/>
            : page === 'loads' ? <LoadPage {...base} change={nextStandard} task={task} activate={activate}/>
            : page === 'checks' ? <ModelPage key={data.project.id} {...base} task={task}
                                            busy={busy} connected={connection.connected} activate={activate}/>
            : <ReportPage {...base} busy={busy} connected={connection.connected}
                run={() => task(async () => { await post(projectUrl(id, standard, 'run')); setTick(n => n + 1) })}/>
          ) : <p className="muted" role="status">{error ? '请核对本机服务并重新加载。' : '正在读取项目…'}</p>}
      </div>
    </Shell>
  )
}

createRoot(document.getElementById('root')!).render(<App/>)
