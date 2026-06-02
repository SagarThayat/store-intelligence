import React, { useState } from 'react'
import MetricCards from './components/MetricCards.jsx'
import FunnelChart from './components/FunnelChart.jsx'
import HeatmapGrid from './components/HeatmapGrid.jsx'
import AnomalyFeed from './components/AnomalyFeed.jsx'
import LiveTicker from './components/LiveTicker.jsx'
import {
  useStoreWebSocket, useStoreMetrics, useStoreFunnel,
  useStoreHeatmap, useStoreAnomalies, useHealth,
} from './hooks/useStoreWebSocket.js'

const STORES = [
  'ST1008',  // Brigade Road, Bangalore (primary)
]

const s = {
  app: { minHeight: '100vh', background: '#0f1117', color: '#e2e8f0', padding: '24px 28px' },
  header: {
    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
    marginBottom: 24, paddingBottom: 20, borderBottom: '1px solid #1e2130',
  },
  logo: { fontSize: 20, fontWeight: 700, color: '#e2e8f0' },
  logoSub: { fontSize: 12, color: '#64748b', marginTop: 2 },
  storeSelect: {
    background: '#1e2130', border: '1px solid #2d3148', borderRadius: 8,
    color: '#e2e8f0', padding: '8px 14px', fontSize: 13, cursor: 'pointer',
    outline: 'none',
  },
  healthBadge: {
    fontSize: 11, padding: '4px 10px', borderRadius: 20,
    fontWeight: 600, marginLeft: 12,
  },
  mainGrid: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginTop: 16 },
  bottomGrid: { display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 16, marginTop: 16 },
  section: { marginBottom: 16 },
  ts: { fontSize: 11, color: '#475569', marginTop: 8, textAlign: 'right' },
}

export default function App() {
  const [storeId, setStoreId] = useState(STORES[0])

  const { events, connected, lastEventTs } = useStoreWebSocket(storeId)
  const { metrics } = useStoreMetrics(storeId)
  const funnel = useStoreFunnel(storeId)
  const heatmap = useStoreHeatmap(storeId)
  const anomalies = useStoreAnomalies(storeId)
  const health = useHealth()

  const healthStatus = health?.status || 'unknown'
  const healthColor = { healthy: '#10b981', degraded: '#f59e0b', unhealthy: '#ef4444' }[healthStatus] || '#64748b'
  const isStaleFeed = health?.stale_feeds?.includes(storeId)

  return (
    <div style={s.app}>
      {/* ── Header ── */}
      <div style={s.header}>
        <div>
          <div style={s.logo}>
            ◈ Apex Retail — Store Intelligence
          </div>
          <div style={s.logoSub}>Brigade Road, Bangalore · Real-time analytics · {storeId}</div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          {isStaleFeed && (
            <span style={{ ...s.healthBadge, background: 'rgba(239,68,68,0.1)', color: '#ef4444', border: '1px solid #ef4444' }}>
              ⚠ STALE FEED
            </span>
          )}
          <span style={{ ...s.healthBadge, background: `rgba(${healthStatus === 'healthy' ? '16,185,129' : '245,158,11'},0.1)`, color: healthColor, border: `1px solid ${healthColor}` }}>
            API: {healthStatus.toUpperCase()}
          </span>
          <select style={s.storeSelect} value={storeId} onChange={e => setStoreId(e.target.value)}>
            {STORES.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
      </div>

      {/* ── KPI Cards ── */}
      <div style={s.section}>
        <MetricCards metrics={metrics} eventCount={events.length} />
      </div>

      {/* ── Main row: Funnel + Live Ticker ── */}
      <div style={s.mainGrid}>
        <FunnelChart funnel={funnel} />
        <LiveTicker events={events} connected={connected} />
      </div>

      {/* ── Bottom row: Heatmap + Anomalies ── */}
      <div style={{ ...s.mainGrid, gridTemplateColumns: '2fr 1fr', marginTop: 16 }}>
        <HeatmapGrid heatmap={heatmap} />
        <AnomalyFeed anomalies={anomalies} />
      </div>

      {/* ── Footer ── */}
      <div style={s.ts}>
        {lastEventTs
          ? `Last event: ${lastEventTs.toLocaleTimeString()}`
          : 'No events received yet'
        } · Store Intelligence v1.0
      </div>

      <style>{`
        @keyframes pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.4; }
        }
        @keyframes shimmer {
          0% { opacity: 0.6; } 50% { opacity: 1; } 100% { opacity: 0.6; }
        }
        select option { background: #1e2130; }
        ::-webkit-scrollbar { width: 4px; }
        ::-webkit-scrollbar-track { background: #1a1e2e; }
        ::-webkit-scrollbar-thumb { background: #2d3148; border-radius: 4px; }
      `}</style>
    </div>
  )
}
