import React from 'react'

const s = {
  wrap: { background: '#1e2130', borderRadius: 12, padding: 24, border: '1px solid #2d3148' },
  title: { fontSize: 14, color: '#8892b0', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 16 },
  grid: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(130px, 1fr))', gap: 10 },
  cell: { borderRadius: 8, padding: '12px 10px', textAlign: 'center', cursor: 'default', transition: 'transform 0.15s' },
  zoneName: { fontSize: 11, fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.06em' },
  visits: { fontSize: 20, fontWeight: 700, lineHeight: 1.3, marginTop: 4 },
  dwell: { fontSize: 11, marginTop: 2, opacity: 0.7 },
  conf: { fontSize: 9, marginTop: 4, opacity: 0.5 },
  empty: { color: '#64748b', textAlign: 'center', padding: '40px 0', fontSize: 14 },
  legend: { display: 'flex', gap: 8, marginTop: 16, alignItems: 'center', fontSize: 11, color: '#64748b' },
  swatch: { width: 16, height: 12, borderRadius: 3, display: 'inline-block' },
}

function heatColor(score) {
  // 0 = cool blue, 100 = hot red
  const stops = [
    [15, 23, 42],   // 0: dark slate
    [30, 58, 138],  // 25: blue
    [21, 128, 61],  // 50: green
    [161, 98, 7],   // 75: amber
    [153, 27, 27],  // 100: red
  ]
  const t = score / 100
  const idx = Math.min(Math.floor(t * 4), 3)
  const frac = (t * 4) - idx
  const c1 = stops[idx], c2 = stops[idx + 1]
  const r = Math.round(c1[0] + (c2[0] - c1[0]) * frac)
  const g = Math.round(c1[1] + (c2[1] - c1[1]) * frac)
  const b = Math.round(c1[2] + (c2[2] - c1[2]) * frac)
  return `rgb(${r},${g},${b})`
}

function textColor(score) {
  return score > 50 ? '#f1f5f9' : '#94a3b8'
}

export default function HeatmapGrid({ heatmap }) {
  if (!heatmap) return (
    <div style={s.wrap}>
      <div style={s.title}>Zone Heatmap</div>
      <div style={s.empty}>Loading heatmap...</div>
    </div>
  )

  const zones = heatmap.zones || []

  if (zones.length === 0) return (
    <div style={s.wrap}>
      <div style={s.title}>Zone Heatmap</div>
      <div style={s.empty}>No zone data yet</div>
    </div>
  )

  return (
    <div style={s.wrap}>
      <div style={s.title}>Zone Heatmap — visit frequency</div>
      <div style={s.grid}>
        {zones.map(z => {
          const bg = heatColor(z.normalised_score)
          const tc = textColor(z.normalised_score)
          const dwell = Math.round(z.avg_dwell_ms / 1000)
          return (
            <div
              key={z.zone_id}
              style={{ ...s.cell, background: bg }}
              title={`${z.zone_id}: ${z.visit_count} visits, ${dwell}s avg dwell`}
            >
              <div style={{ ...s.zoneName, color: tc }}>{z.zone_id.replace(/_/g, ' ')}</div>
              <div style={{ ...s.visits, color: tc }}>{z.visit_count}</div>
              <div style={{ ...s.dwell, color: tc }}>{dwell}s avg</div>
              {z.data_confidence === 'LOW' && (
                <div style={{ ...s.conf, color: tc }}>⚠ low data</div>
              )}
            </div>
          )
        })}
      </div>
      <div style={s.legend}>
        <span style={{ ...s.swatch, background: heatColor(0) }} />Low
        <span style={{ ...s.swatch, background: heatColor(50), marginLeft: 8 }} />Medium
        <span style={{ ...s.swatch, background: heatColor(100), marginLeft: 8 }} />High
        <span style={{ marginLeft: 'auto' }}>Score normalised 0–100</span>
      </div>
    </div>
  )
}
