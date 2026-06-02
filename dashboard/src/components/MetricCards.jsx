import React from 'react'
import { Users, ShoppingCart, Clock, AlertTriangle, TrendingUp, TrendingDown } from 'lucide-react'

const s = {
  grid: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 16 },
  card: {
    background: '#1e2130', borderRadius: 12, padding: '20px 24px',
    border: '1px solid #2d3148', position: 'relative', overflow: 'hidden',
  },
  accent: { position: 'absolute', top: 0, left: 0, right: 0, height: 3, borderRadius: '12px 12px 0 0' },
  label: { fontSize: 12, color: '#8892b0', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 8 },
  value: { fontSize: 32, fontWeight: 700, color: '#e2e8f0', lineHeight: 1 },
  sub: { fontSize: 12, color: '#64748b', marginTop: 6 },
  icon: { position: 'absolute', top: 16, right: 16, opacity: 0.15 },
  pulse: {
    display: 'inline-block', width: 8, height: 8, borderRadius: '50%',
    background: '#10b981', marginRight: 6,
    animation: 'pulse 2s infinite',
  },
}

function MetricCard({ label, value, sub, color, icon: Icon, pulse }) {
  return (
    <div style={s.card}>
      <div style={{ ...s.accent, background: color }} />
      {Icon && <div style={s.icon}><Icon size={48} /></div>}
      <div style={s.label}>
        {pulse && <span style={s.pulse} />}
        {label}
      </div>
      <div style={s.value}>{value ?? '—'}</div>
      {sub && <div style={s.sub}>{sub}</div>}
    </div>
  )
}

export default function MetricCards({ metrics, eventCount }) {
  if (!metrics) {
    return (
      <div style={s.grid}>
        {[1,2,3,4,5].map(i => (
          <div key={i} style={{ ...s.card, animation: 'shimmer 1.5s infinite' }}>
            <div style={{ ...s.accent, background: '#2d3148' }} />
            <div style={{ height: 60, background: '#2d3148', borderRadius: 8 }} />
          </div>
        ))}
      </div>
    )
  }

  const convPct = (metrics.conversion_rate * 100).toFixed(1)
  const dwellSec = Math.round(metrics.avg_dwell_ms / 1000)
  const abandPct = (metrics.abandonment_rate * 100).toFixed(1)

  return (
    <div style={s.grid}>
      <MetricCard
        label="Unique Visitors"
        value={metrics.unique_visitors.toLocaleString()}
        sub="customers today"
        color="#6366f1"
        icon={Users}
        pulse
      />
      <MetricCard
        label="Conversion Rate"
        value={`${convPct}%`}
        sub="visitors who purchased"
        color={parseFloat(convPct) > 15 ? '#10b981' : parseFloat(convPct) > 8 ? '#f59e0b' : '#ef4444'}
        icon={ShoppingCart}
      />
      <MetricCard
        label="Avg Dwell Time"
        value={`${dwellSec}s`}
        sub="per zone visit"
        color="#8b5cf6"
        icon={Clock}
      />
      <MetricCard
        label="Queue Depth"
        value={metrics.queue_depth_current}
        sub="billing queue now"
        color={metrics.queue_depth_current > 8 ? '#ef4444' : metrics.queue_depth_current > 4 ? '#f59e0b' : '#10b981'}
        icon={AlertTriangle}
      />
      <MetricCard
        label="Queue Abandonment"
        value={`${abandPct}%`}
        sub="left before purchase"
        color={parseFloat(abandPct) > 30 ? '#ef4444' : '#64748b'}
        icon={parseFloat(abandPct) > 30 ? TrendingUp : TrendingDown}
      />
      {eventCount !== undefined && (
        <MetricCard
          label="Live Events"
          value={eventCount.toLocaleString()}
          sub="events ingested"
          color="#06b6d4"
          pulse
        />
      )}
    </div>
  )
}
