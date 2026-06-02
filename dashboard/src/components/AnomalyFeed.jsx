import React from 'react'
import { AlertTriangle, AlertCircle, Info, ChevronRight } from 'lucide-react'

const SEV_CONFIG = {
  CRITICAL: { color: '#ef4444', bg: 'rgba(239,68,68,0.08)', border: '#ef4444', icon: AlertTriangle },
  WARN:     { color: '#f59e0b', bg: 'rgba(245,158,11,0.08)', border: '#f59e0b', icon: AlertCircle },
  INFO:     { color: '#6366f1', bg: 'rgba(99,102,241,0.08)', border: '#6366f1', icon: Info },
}

const s = {
  wrap: { background: '#1e2130', borderRadius: 12, padding: 24, border: '1px solid #2d3148' },
  title: { fontSize: 14, color: '#8892b0', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 16 },
  empty: { color: '#64748b', textAlign: 'center', padding: '32px 0', fontSize: 14 },
  ok: { color: '#10b981', textAlign: 'center', padding: '32px 0', fontSize: 14 },
  item: { borderRadius: 8, padding: '12px 14px', marginBottom: 10, borderLeft: '3px solid' },
  row: { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 },
  type: { fontSize: 11, fontWeight: 700, letterSpacing: '0.06em' },
  desc: { fontSize: 12, marginTop: 3, lineHeight: 1.4 },
  action: { fontSize: 11, marginTop: 6, opacity: 0.65, display: 'flex', alignItems: 'flex-start', gap: 4 },
  badge: {
    fontSize: 10, fontWeight: 700, padding: '2px 7px', borderRadius: 4,
    textTransform: 'uppercase', whiteSpace: 'nowrap', flexShrink: 0,
  },
  zone: { fontSize: 10, color: '#8892b0', marginTop: 2 },
}

function AnomalyItem({ anomaly }) {
  const cfg = SEV_CONFIG[anomaly.severity] || SEV_CONFIG.INFO
  const Icon = cfg.icon
  return (
    <div style={{ ...s.item, background: cfg.bg, borderLeftColor: cfg.border }}>
      <div style={s.row}>
        <div style={{ flex: 1 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Icon size={13} color={cfg.color} />
            <span style={{ ...s.type, color: cfg.color }}>{anomaly.anomaly_type.replace(/_/g, ' ')}</span>
          </div>
          {anomaly.zone_id && <div style={s.zone}>Zone: {anomaly.zone_id}</div>}
          <div style={{ ...s.desc, color: '#cbd5e1' }}>{anomaly.description}</div>
          <div style={s.action}>
            <ChevronRight size={10} style={{ marginTop: 2, flexShrink: 0 }} />
            <span style={{ color: '#94a3b8' }}>{anomaly.suggested_action}</span>
          </div>
        </div>
        <div style={{ ...s.badge, background: cfg.bg, color: cfg.color, border: `1px solid ${cfg.border}` }}>
          {anomaly.severity}
        </div>
      </div>
    </div>
  )
}

export default function AnomalyFeed({ anomalies }) {
  if (!anomalies) return (
    <div style={s.wrap}>
      <div style={s.title}>Active Anomalies</div>
      <div style={s.empty}>Checking for anomalies...</div>
    </div>
  )

  const sorted = [...anomalies].sort((a, b) => {
    const order = { CRITICAL: 0, WARN: 1, INFO: 2 }
    return (order[a.severity] ?? 3) - (order[b.severity] ?? 3)
  })

  return (
    <div style={s.wrap}>
      <div style={{ ...s.title, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span>Active Anomalies</span>
        {anomalies.length > 0 && (
          <span style={{
            background: anomalies.some(a => a.severity === 'CRITICAL') ? '#ef4444' : '#f59e0b',
            color: '#fff', fontSize: 11, padding: '2px 8px', borderRadius: 20, fontWeight: 700,
          }}>
            {anomalies.length}
          </span>
        )}
      </div>
      {sorted.length === 0
        ? <div style={s.ok}>✓ No active anomalies</div>
        : sorted.map((a, i) => <AnomalyItem key={i} anomaly={a} />)
      }
    </div>
  )
}
