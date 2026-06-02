import { useState, useEffect, useRef, useCallback } from 'react'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'
const WS_URL = import.meta.env.VITE_WS_URL || 'ws://localhost:8000'

export function useStoreWebSocket(storeId) {
  const [events, setEvents] = useState([])
  const [connected, setConnected] = useState(false)
  const [lastEventTs, setLastEventTs] = useState(null)
  const wsRef = useRef(null)
  const reconnectTimer = useRef(null)

  const connect = useCallback(() => {
    if (!storeId) return
    const url = `${WS_URL}/stores/${storeId}/live`
    const ws = new WebSocket(url)

    ws.onopen = () => {
      setConnected(true)
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current)
    }

    ws.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data)
        if (msg.type === 'event' && msg.payload) {
          setLastEventTs(new Date(msg.timestamp))
          setEvents(prev => {
            const next = [msg.payload, ...prev]
            return next.slice(0, 200) // keep last 200 events
          })
        }
      } catch {}
    }

    ws.onclose = () => {
      setConnected(false)
      reconnectTimer.current = setTimeout(connect, 3000)
    }

    ws.onerror = () => ws.close()
    wsRef.current = ws
  }, [storeId])

  useEffect(() => {
    connect()
    return () => {
      if (wsRef.current) wsRef.current.close()
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current)
    }
  }, [connect])

  return { events, connected, lastEventTs }
}

export function useStoreMetrics(storeId, intervalMs = 10000) {
  const [metrics, setMetrics] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const fetch_ = useCallback(async () => {
    if (!storeId) return
    try {
      const res = await fetch(`${API_URL}/stores/${storeId}/metrics`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = await res.json()
      setMetrics(data)
      setError(null)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [storeId])

  useEffect(() => {
    fetch_()
    const timer = setInterval(fetch_, intervalMs)
    return () => clearInterval(timer)
  }, [fetch_, intervalMs])

  return { metrics, loading, error, refetch: fetch_ }
}

export function useStoreFunnel(storeId, intervalMs = 15000) {
  const [funnel, setFunnel] = useState(null)

  useEffect(() => {
    if (!storeId) return
    const fetch_ = async () => {
      try {
        const res = await fetch(`${API_URL}/stores/${storeId}/funnel`)
        if (res.ok) setFunnel(await res.json())
      } catch {}
    }
    fetch_()
    const t = setInterval(fetch_, intervalMs)
    return () => clearInterval(t)
  }, [storeId, intervalMs])

  return funnel
}

export function useStoreHeatmap(storeId, intervalMs = 20000) {
  const [heatmap, setHeatmap] = useState(null)

  useEffect(() => {
    if (!storeId) return
    const fetch_ = async () => {
      try {
        const res = await fetch(`${API_URL}/stores/${storeId}/heatmap`)
        if (res.ok) setHeatmap(await res.json())
      } catch {}
    }
    fetch_()
    const t = setInterval(fetch_, intervalMs)
    return () => clearInterval(t)
  }, [storeId, intervalMs])

  return heatmap
}

export function useStoreAnomalies(storeId, intervalMs = 8000) {
  const [anomalies, setAnomalies] = useState([])

  useEffect(() => {
    if (!storeId) return
    const fetch_ = async () => {
      try {
        const res = await fetch(`${API_URL}/stores/${storeId}/anomalies`)
        if (res.ok) {
          const data = await res.json()
          setAnomalies(data.anomalies || [])
        }
      } catch {}
    }
    fetch_()
    const t = setInterval(fetch_, intervalMs)
    return () => clearInterval(t)
  }, [storeId, intervalMs])

  return anomalies
}

export function useHealth(intervalMs = 30000) {
  const [health, setHealth] = useState(null)

  useEffect(() => {
    const fetch_ = async () => {
      try {
        const res = await fetch(`${API_URL}/health`)
        if (res.ok) setHealth(await res.json())
      } catch {}
    }
    fetch_()
    const t = setInterval(fetch_, intervalMs)
    return () => clearInterval(t)
  }, [intervalMs])

  return health
}
