import React, { useEffect, useRef } from 'react'

const EVENT_COLORS = {
  ENTRY: '#10b981',
  EXIT: '#64748b',
  ZONE_ENTER: '#6366f1',
  ZONE_EXIT: '#8b5cf6',
  ZONE_DWELL: '#a78bfa',
  BILLING_QUEUE_JOIN: '#f59e0b',
  BILLING_QUEUE_ABANDON: '#ef4444',
  REENTRY: '#06b6d4',
}

const s = {
  wrap: { background: '#1e2130', borderRadius: 12, padding: 24, border: '1px solid #2d3148', height: '100%' },
  title: { fontSize: 14, color: '#8892b0', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 12 },
  scroll: { overflowY: 'auto', maxHeight: 360 },
  row: {
    display: 'flex', alignItems: 'center', gap: 8, padding: '5px 0',
    borderBottom: '1px solid #1a1e2e', fontSize: 12,
  },
  dot: { width: 7, height: 7, borderRadius: '50%', flexShrink: 0 },
  type: { fontWeight: 600, minWidth: 140 },
  visitor: { color: '#64748b', fontFamily: 'monospace', fontSize: 11 },
  zone: { color: '#8892b0', fontSize: 11 },
  conf: { color: '#475569', fontSize: 10, marginLeft: 'auto' },
  empty: { color: '#64748b', textAlign: 'center', padding: '40px 0', fontSize: 13 },
  staff: {
    fontSize: 9, background: '#854d0e', color: '#fef3c7',
    padding: '1px 5px', borderRadius: 3, marginLeft: 4,
  },
}

function EventRow({ event }) {
  const color = EVENT_COLORS[event.event_type] || '#8892b0'
  const time = event.timestamp
    ? new Date(event.timestamp).toLocaleTimeString('en-US', { hour12: false })
    : ''

  return (
    <div style={s.row}>
      <div style={{ ...s.dot, background: color }} />
      <span style={{ ...s.type, color }}>{event.event_type}</span>
      <span style={s.visitor}>{event.visitor_id}</span>
      {event.zone_id && <span style={s.zone}>→ {event.zone_id}</span>}
      {event.is_staff && <span style={s.staff}>STAFF</span>}
      <span style={s.conf}>{time}</span>
    </div>
  )
}

export default function LiveTicker({ events, connected }) {
  const scrollRef = useRef(null)

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = 0
    }
  }, [events.length])

  return (
    <div style={s.wrap}>
      <div style={{ ...s.title, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span>Live Event Stream</span>
        <span style={{
          fontSize: 10, padding: '2px 8px', borderRadius: 12, fontWeight: 600,
          background: connected ? 'rgba(16,185,129,0.1)' : 'rgba(239,68,68,0.1)',
          color: connected ? '#10b981' : '#ef4444',
          border: `1px solid ${connected ? '#10b981' : '#ef4444'}`,
        }}>
          {connected ? '● LIVE' : '○ RECONNECTING'}
        </span>
      </div>
      {events.length === 0
        ? <div style={s.empty}>Waiting for events...</div>
        : <div style={s.scroll} ref={scrollRef}>
            {events.map((e, i) => <EventRow key={i} event={e} />)}
          </div>
      }
    </div>
  )
}
