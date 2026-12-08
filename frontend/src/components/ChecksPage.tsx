/** The verification page: what the workbench checked, and what it could not.
 *
 * The backend already computes the section checks and the coverage list, but
 * the page used to repeat the model page instead of showing them. A reviewer
 * needs three things from this page: the verdict for each control section,
 * the demand and resistance behind it, and an explicit list of what is still
 * outstanding.
 */
import {useMemo, useState} from 'react'
import {AlertTriangle, Check, CircleAlert, ListTree, ShieldCheck} from 'lucide-react'
import {Card, Chip, DataTable, Facts, Metrics, Notice, Tabs, Trace, verdictOf,
        type Column, type TraceStep} from './ui'
import {display, quantity, type Bundle, type Page, type Row} from '../domain'

type Base = {data: Bundle; standard: string; go: (page: Page) => void}

/** The backend writes its status in its own vocabulary; the chip reads one way. */
const CHECK_KIND: Record<string, string> = {
  flexure: '抗弯',
  shear: '抗剪',
  punching: '冲切',
  service_stress: '开裂应力',
  deflection: '挠度',
}

const KIND_LABEL = (kind: string) => CHECK_KIND[kind] ?? kind

/** A check that could not be computed is not a failure, but it is not a pass. */
const isOutstanding = (status: string) => status !== '满足' && status !== '超限'

/** The backend sends the derivation as {title, notes, steps:[...]}. */
interface TracePayload {
  title?: string
  notes?: string[]
  steps?: TraceStep[]
}

const traceOf = (check: Row): TracePayload | null => {
  const trace = check.trace as TracePayload | undefined
  return trace && Array.isArray(trace.steps) && trace.steps.length ? trace : null
}

const CHECK_COLUMNS: Column<Row>[] = [
  {key: 'item', header: '验算部位'},
  {key: 'kind', header: '项目', render: r => KIND_LABEL(String(r.kind ?? ''))},
  {key: 'status', header: '结论', chip: true},
  {key: 'ratio', header: '利用率', numeric: true,
   render: r => r.ratio === undefined || r.ratio === null ? '—' : quantity(r.ratio, 3)},
  {key: 'demand', header: '需求', numeric: true,
   render: r => r.demand === undefined || r.demand === null ? '—' : quantity(r.demand, 2)},
  {key: 'resistance', header: '抗力', numeric: true,
   render: r => r.resistance === undefined || r.resistance === null ? '—' : quantity(r.resistance, 2)},
]

export function ChecksPage({data, standard, go}: Base) {
  const checks = data.rules.checks ?? []
  const [filter, setFilter] = useState('全部')

  const kinds = useMemo(
    () => [...new Set(checks.map(c => String(c.kind ?? '其他')))],
    [checks],
  )
  const filtered = filter === '全部' ? checks : checks.filter(c => String(c.kind ?? '其他') === filter)

  const outstanding = checks.filter(c => isOutstanding(String(c.status ?? '')))
  const exceeded = checks.filter(c => String(c.status ?? '') === '超限')
  const satisfied = checks.filter(c => String(c.status ?? '') === '满足')

  if (!checks.length) {
    return (
      <Card title="验算结果" icon={<ShieldCheck/>}>
        <Notice
          tone="warn"
          title="尚无验算结果"
          items={['验算需要 MIDAS 的内力与位移输出。先在「计算书」页发起求解，再回到本页核对结论。']}
        />
        <div className="actions">
          <button className="btn primary" onClick={() => go('report')}>前往计算书</button>
        </div>
      </Card>
    )
  }

  return (
    <div className="stack">
      <Card title="验算概览" icon={<ShieldCheck/>} hint={`${data.rules.standard}`}>
        <Metrics items={[
          ['验算项', checks.length],
          ['满足', satisfied.length],
          ['超限', exceeded.length],
          ['待处理', outstanding.length],
        ]}/>
        {exceeded.length > 0 && (
          <Notice
            tone="fail"
            title={`${exceeded.length} 项超限`}
            items={exceeded.map(c => String(c.item ?? ''))}
          />
        )}
      </Card>

      <Card title="验算明细" icon={<ListTree/>}>
        <Tabs
          value={filter}
          options={['全部', ...kinds].map(k => ({
            value: k,
            label: k === '全部' ? '全部' : KIND_LABEL(k),
            count: k === '全部' ? checks.length : checks.filter(c => String(c.kind ?? '其他') === k).length,
          }))}
          onChange={setFilter}
        />
        <DataTable
          rows={filtered}
          columns={CHECK_COLUMNS}
          format={display}
          rowKey={(r, i) => `${r.item ?? ''}-${i}`}
          empty="该类别下没有验算项。"
        />
      </Card>

      {filtered.length > 0 && (
        <Card title="逐项说明" icon={<AlertTriangle/>} hint="需求、抗力与依据">
          <div className="records">
            {filtered.map((check, index) => {
              const trace = traceOf(check)
              return (
                <details key={index}>
                  <summary>
                    <b>{display(check.item)}</b>
                    <small>{KIND_LABEL(String(check.kind ?? ''))}</small>
                    <Chip verdict={verdictOf(check.status)}>{display(check.status)}</Chip>
                  </summary>
                  <Facts rows={[
                    ['需求', display(check.demand)],
                    ['抗力', display(check.resistance)],
                    ['利用率', display(check.ratio)],
                    ['控制组合', display(check.controlling)],
                    ['截面位置', display(check.part)],
                    ['说明', display(check.detail)],
                  ]}/>
                  {trace && <Trace steps={trace.steps ?? []}/>}
                </details>
              )
            })}
          </div>
        </Card>
      )}

      <Card title="验算覆盖范围" icon={<ListTree/>} hint="哪些已算、哪些待核">
        <div className="records">
          {(data.rules.coverage ?? []).map((c, i) => (
            <details key={i}>
              <summary>
                <b>{display(c.item)}</b>
                <Chip verdict={verdictOf(c.status)}>{display(c.status)}</Chip>
              </summary>
              <p className="muted">{display(c.detail)}</p>
            </details>
          ))}
        </div>
      </Card>

      {data.rules.errors.length > 0 && (
        <Card title="规则错误" icon={<CircleAlert/>}>
          <Notice tone="fail" items={data.rules.errors}/>
        </Card>
      )}
    </div>
  )
}

/** The verdict summary used by the report page. */
export function CheckSummary({checks}: {checks: Row[]}) {
  const failed = checks.filter(c => c.status === '超限').length
  return failed > 0
    ? <span className="status-label">{failed} 项超限</span>
    : <span className="status-label"><Check size={13}/> 全部满足</span>
}
