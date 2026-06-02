import React from 'react'
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell, LabelList } from 'recharts'

const COLORS = ['#6366f1', '#8b5cf6', '#a78bfa', '#c4b5fd']

const s = {
  wrap: { background: '#1e2130', borderRadius: 12, padding: 24, border: '1px solid #2d3148' },
  title: { fontSize: 14, color: '#8892b0', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 16 },
  empty: { color: '#64748b', textAlign: 'center', padding: '40px 0', fontSize: 14 },
  stageRow: { display: 'flex', justifyContent: 'space-between', marginTop: 12, gap: 8, flexWrap: 'wrap' },
  stageBox: {
    flex: 1, minWidth: 100, textAlign: 'center', padding: '8px 4px',
    background: '#252840', borderRadius: 8,
  },
  stageName: { fontSize: 10, color: '#8892b0', textTransform: 'uppercase' },
  stageCount: { fontSize: 22, fontWeight: 700, color: '#e2e8f0', lineHeight: 1.2 },
  stageDropoff: { fontSize: 11, color: '#ef4444', marginTop: 2 },
}

const CustomTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null
  const d = payload[0].payload
  return (
    <div style={{ background: '#252840', border: '1px solid #2d3148', borderRadius: 8, padding: '10px 14px' }}>
      <div style={{ color: '#e2e8f0', fontWeight: 600 }}>{d.stage}</div>
      <div style={{ color: '#6366f1', fontSize: 13 }}>{d.count} sessions</div>
      {d.drop_off_pct > 0 && (
        <div style={{ color: '#ef4444', fontSize: 12 }}>↓ {d.drop_off_pct}% drop-off</div>
      )}
      <div style={{ color: '#64748b', fontSize: 11 }}>{d.cumulative_pct}% of total</div>
    </div>
  )
}

export default function FunnelChart({ funnel }) {
  if (!funnel) return (
    <div style={s.wrap}>
      <div style={s.title}>Conversion Funnel</div>
      <div style={s.empty}>Loading funnel data...</div>
    </div>
  )

  const data = funnel.stages?.map(s => ({ ...s })) || []

  return (
    <div style={s.wrap}>
      <div style={s.title}>Conversion Funnel — {funnel.total_sessions} sessions</div>
      <ResponsiveContainer width="100%" height={200}>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -20 }}>
          <XAxis dataKey="stage" tick={{ fill: '#8892b0', fontSize: 11 }} axisLine={false} tickLine={false} />
          <YAxis tick={{ fill: '#64748b', fontSize: 10 }} axisLine={false} tickLine={false} />
          <Tooltip content={<CustomTooltip />} cursor={{ fill: 'rgba(99,102,241,0.08)' }} />
          <Bar dataKey="count" radius={[4, 4, 0, 0]} maxBarSize={64}>
            {data.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
            <LabelList dataKey="cumulative_pct" position="top"
              formatter={v => `${v}%`}
              style={{ fill: '#8892b0', fontSize: 10 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      <div style={s.stageRow}>
        {data.map((stage, i) => (
          <div key={stage.stage} style={s.stageBox}>
            <div style={s.stageName}>{stage.stage}</div>
            <div style={{ ...s.stageCount, color: COLORS[i] }}>{stage.count}</div>
            {stage.drop_off_pct > 0 && (
              <div style={s.stageDropoff}>-{stage.drop_off_pct}%</div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
