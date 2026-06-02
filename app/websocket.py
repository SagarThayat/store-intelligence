"""
app/websocket.py — WS /stores/{store_id}/live
Streams live events + metric snapshots to the React dashboard.
Uses Redis pub/sub — each store has its own channel: store:{id}:live
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from redis.asyncio import Redis

from app.redis_client import get_redis

router = APIRouter(tags=["websocket"])
logger = structlog.get_logger()

# How often to push a full metric snapshot (seconds)
METRIC_PUSH_INTERVAL = 10


@router.websocket("/stores/{store_id}/live")
async def live_feed(websocket: WebSocket, store_id: str):
    await websocket.accept()
    logger.info("ws_connected", store_id=store_id)

    redis: Redis = await get_redis()
    pubsub = redis.pubsub()
    channel = f"store:{store_id}:live"
    await pubsub.subscribe(channel)

    async def send_heartbeat():
        while True:
            try:
                await asyncio.sleep(METRIC_PUSH_INTERVAL)
                await websocket.send_json({
                    "type": "heartbeat",
                    "store_id": store_id,
                    "timestamp": datetime.utcnow().isoformat(),
                })
            except Exception:
                break

    heartbeat_task = asyncio.create_task(send_heartbeat())

    try:
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            try:
                data = json.loads(message["data"])
                await websocket.send_json({
                    "type": "event",
                    "store_id": store_id,
                    "timestamp": datetime.utcnow().isoformat(),
                    "payload": data,
                })
            except WebSocketDisconnect:
                break
            except Exception as exc:
                logger.warning("ws_send_error", exc=str(exc))
                break

    except WebSocketDisconnect:
        logger.info("ws_disconnected", store_id=store_id)
    except Exception as exc:
        logger.error("ws_error", store_id=store_id, exc=str(exc))
    finally:
        heartbeat_task.cancel()
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()
        logger.info("ws_cleanup_done", store_id=store_id)
