/** The whole-bridge page: assembly, bearing selection and stiffness.
 *
 * This is where the separate member exports become one bridge. The page
 * shows the three things a reviewer has to be able to trust: that the
 * members share one coordinate system, that the bearings connect the two
 * parts, and that the bearing stiffness is the one the design uses.
 */
import {useEffect, useState} from 'react'
import {Boxes, Link2, ShieldCheck, Compass, Layers} from 'lucide-react'
import {Card, Chip, DataTable, Empty, Facts, Metrics, Notice, verdictOf} from './ui'
import {api, display, quantity, type Row} from '../domain'

export interface BridgeMember {
  name: string
  role: string
  nodes: number
  elements: number
  source?: string
}

export interface BearingLink {
  id: number
  name: string
  seat?: string
  i: number
  j: number
  gap_m: number
  stiffness: number[]
  stages?: string[]
}

export interface BridgeView {
  carriageway: string
  nodes: number
  elements: number
  sections: number
  materials: number
  members: BridgeMember[]
  bearing_links: BearingLink[]
  alignment?: {
    rotation_deg: number
    girder_span_m: number
    abutment_axis_m: number
    gap_m: number
    elevation_start_m: number
    elevation_end_m: number
  }
  bearing?: {
    family: string
    kind: string
    stiffness: number[]
    area_m2: number
    rubber_thickness_m: number
    shear_modulus_kN_m2: number
    compression_modulus_kN_m2: number
  }
  issues: string[]
  assumptions: string[]
  blockers: string[]
}

const STIFFNESS_LABEL = ['DX', 'DY', 'DZ', 'RX', 'RY', 'RZ']

/** A stiffness vector is only readable with its direction names. */
function StiffnessRow({values}: {values: number[]}) {
  return (
    <span className="mono" style={{fontSize: '12px'}}>
      {values.map((v, i) => (
        <span key={i} style={{marginRight: 10}}>
          {STIFFNESS_LABEL[i]}={quantity(v, 0)}
        </span>
      ))}
    </span>
  )
}

export function BridgePage({onBuild, busy}: {onBuild: () => void; busy: boolean}) {
  const [bridges, setBridges] = useState<BridgeView[] | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let live = true
    api<{bridges: BridgeView[]}>('/api/bridge')
      .then(r => { if (live) { setBridges(r.bridges); setError('') } })
      .catch(e => { if (live) setError(e instanceof Error ? e.message : String(e)) })
    return () => { live = false }
  }, [])

  if (error) {
    return (
      <Card title="全桥建模" icon={<Boxes/>}>
        <Notice tone="fail" title="读取全桥模型失败" items={[error]}/>
      </Card>
    )
  }
  if (!bridges) {
    return (
      <Card title="全桥建模" icon={<Boxes/>}>
        <p className="muted">正在读取已组装的全桥模型…</p>
      </Card>
    )
  }
  if (!bridges.length) {
    return (
      <Card title="全桥建模" icon={<Boxes/>}>
        <Empty
          icon={<Boxes/>}
          title="尚未组装全桥模型"
          hint="在“数据导入”选择方案设计师的构件计算目录，程序会识别主梁与下部结构并组装成整桥。"
        />
      </Card>
    )
  }

  return (
    <div className="stack">
      {bridges.map(bridge => (
        <BridgeCard key={bridge.carriageway} bridge={bridge} onBuild={onBuild} busy={busy}/>
      ))}
    </div>
  )
}

function BridgeCard({bridge, onBuild, busy}: {bridge: BridgeView; onBuild: () => void; busy: boolean}) {
  const total = bridge.nodes + bridge.elements
  return (
    <>
      <Card
        title={`${bridge.carriageway} · 全桥模型`}
        icon={<Boxes/>}
        hint={`${bridge.members.length} 个构件`}
        action={
          <button className="btn primary" onClick={onBuild} disabled={busy || bridge.blockers.length > 0}>
            <Layers/>写入 MIDAS
          </button>
        }
        body="flush"
      >
        <Metrics items={[
          ['节点', bridge.nodes],
          ['梁单元', bridge.elements],
          ['截面', bridge.sections],
          ['材料', bridge.materials],
          ['支座连接', bridge.bearing_links.length],
        ]}/>
      </Card>

      <div className="grid-main-aside">
        <Card title="构件组成" icon={<Layers/>} hint="上部结构与下部结构">
          <DataTable<BridgeMember>
            rows={bridge.members}
            columns={[
              {key: 'name', header: '构件', render: r => <b>{r.name}</b>},
              {key: 'role', header: '角色',
               render: r => <Chip verdict={r.role === 'superstructure' ? 'info' : 'idle'}>
                 {r.role === 'superstructure' ? '上部结构' : '下部结构'}
               </Chip>},
              {key: 'nodes', header: '节点', numeric: true},
              {key: 'elements', header: '单元', numeric: true},
              {key: 'source', header: '来源文件', render: r => <span className="muted">{display(r.source)}</span>},
            ]}
            rowKey={r => r.name}
          />
        </Card>

        <Card title="坐标统一" icon={<Compass/>} hint="上部与下部结构对齐">
          {bridge.alignment ? (
            <Facts rows={[
              ['旋转', `${quantity(bridge.alignment.rotation_deg)}°`],
              ['主梁跨径', `${quantity(bridge.alignment.girder_span_m)} m`],
              ['桥台轴线距', `${quantity(bridge.alignment.abutment_axis_m)} m`],
              ['构造间隙', `${quantity(bridge.alignment.gap_m)} m`],
              ['高程', `${quantity(bridge.alignment.elevation_start_m)} → ${quantity(bridge.alignment.elevation_end_m)} m`],
            ]}/>
          ) : (
            <p className="muted">该桥未做坐标对齐。</p>
          )}
          <Notice
            tone="info"
            items={['主梁跨径保持不变，不做缩放；桥台间距与跨径之差是构造间隙，按源数据保留。']}
          />
        </Card>
      </div>

      <Card title="支座连接与刚度" icon={<Link2/>}
            hint={`${bridge.bearing_links.length} 个支座`}>
        {bridge.bearing ? (
          <>
            <Facts rows={[
              ['支座类型', bridge.bearing.kind],
              ['有效面积', `${quantity(bridge.bearing.area_m2)} m²`],
              ['橡胶层总厚', `${quantity(bridge.bearing.rubber_thickness_m * 1000, 0)} mm`],
              ['剪切模量 G', `${quantity(bridge.bearing.shear_modulus_kN_m2, 0)} kN/m²`],
              ['压缩模量', `${quantity(bridge.bearing.compression_modulus_kN_m2, 0)} kN/m²`],
              ['刚度', <StiffnessRow key="k" values={bridge.bearing.stiffness}/>],
            ]}/>
            <div style={{height: 14}}/>
          </>
        ) : null}
        <DataTable<BearingLink>
          rows={bridge.bearing_links}
          columns={[
            {key: 'name', header: '支座', render: r => <b>{r.name}</b>},
            {key: 'seat', header: '位置', render: r => display(r.seat)},
            {key: 'i', header: '主梁节点', numeric: true},
            {key: 'j', header: '下部节点', numeric: true},
            {key: 'gap_m', header: '间距 m', numeric: true, render: r => quantity(r.gap_m)},
            {key: 'stages', header: '施工阶段',
             render: r => <span className="muted">{(r.stages ?? []).join('、') || '—'}</span>},
          ]}
          rowKey={r => String(r.id)}
          empty="未建立支座连接，上下部结构相互独立。"
        />
      </Card>

      {bridge.assumptions.length > 0 && (
        <Card title="建模假设" icon={<ShieldCheck/>} hint="可继续计算，但须核对">
          <Notice tone="warn" items={bridge.assumptions}/>
        </Card>
      )}
      {bridge.blockers.length > 0 && (
        <Card title="建模阻塞" icon={<ShieldCheck/>}>
          <Notice tone="fail" title="以下问题必须处理后才能写入 MIDAS" items={bridge.blockers}/>
        </Card>
      )}
      {bridge.issues.length > 0 && (
        <Card title="待核事项" icon={<ShieldCheck/>}>
          <Notice tone="warn" items={bridge.issues}/>
        </Card>
      )}
    </>
  )
}

export type {Row}
