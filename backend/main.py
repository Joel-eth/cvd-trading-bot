"""FastAPI server with WebSocket for real-time dashboard updates."""
import asyncio
import json
import logging
import os
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from typing import Optional

from config import BotConfig, TradingMode
from bot import TradingBot

# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# App
app = FastAPI(title="CVD Trading Bot")

# Bot instance
config = BotConfig()
bot = TradingBot(config)

# Connected WebSocket clients
clients: set[WebSocket] = set()

# Serve frontend
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"


@app.on_event("startup")
async def startup():
    logger.info("Starting CVD Trading Bot server...")
    await bot.start()
    asyncio.create_task(broadcast_loop())


@app.on_event("shutdown")
async def shutdown():
    await bot.stop()


async def broadcast_loop():
    """Broadcast bot state to all connected clients every second."""
    while True:
        if clients:
            state = bot.get_full_state()
            data = json.dumps(state)
            disconnected = set()
            for ws in clients:
                try:
                    await ws.send_text(data)
                except Exception:
                    disconnected.add(ws)
            clients.difference_update(disconnected)
        await asyncio.sleep(1)


# ── WebSocket ──

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    logger.info(f"Client connected ({len(clients)} total)")

    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
                await handle_ws_message(msg, ws)
            except json.JSONDecodeError:
                await ws.send_text(json.dumps({"error": "Invalid JSON"}))
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)
        logger.info(f"Client disconnected ({len(clients)} total)")


async def handle_ws_message(msg: dict, ws: WebSocket):
    """Handle incoming WebSocket messages from the dashboard."""
    action = msg.get("action")

    if action == "update_config":
        updates = msg.get("data", {})
        # Convert mode string to enum
        if "mode" in updates:
            updates["mode"] = TradingMode(updates["mode"])
        bot.update_config(updates)
        await ws.send_text(json.dumps({"ack": "config_updated", "data": updates}))

    elif action == "toggle_mode":
        new_mode = (
            TradingMode.LIVE
            if bot.config.mode == TradingMode.PAPER
            else TradingMode.PAPER
        )
        bot.update_config({"mode": new_mode.value})
        await ws.send_text(json.dumps({"ack": "mode_toggled", "mode": new_mode.value}))

    elif action == "reset_daily":
        bot.pm_client.reset_daily()
        await ws.send_text(json.dumps({"ack": "daily_reset"}))

    elif action == "stop_bot":
        await bot.stop()
        await ws.send_text(json.dumps({"ack": "bot_stopped"}))

    elif action == "start_bot":
        if not bot._running:
            await bot.start()
        await ws.send_text(json.dumps({"ack": "bot_started"}))

    elif action == "get_state":
        state = bot.get_full_state()
        await ws.send_text(json.dumps(state))


# ── REST endpoints ──

class ConfigUpdate(BaseModel):
    bet_size: Optional[float] = None
    max_daily_loss_pct: Optional[float] = None
    max_concurrent_bets: Optional[int] = None
    volume_imbalance_threshold: Optional[float] = None
    liquidation_cascade_threshold: Optional[float] = None
    mode: Optional[str] = None
    analysis_window_seconds: Optional[int] = None
    payout_rate: Optional[float] = None
    confidence_multiplier_high: Optional[float] = None
    confidence_multiplier_medium: Optional[float] = None
    confidence_multiplier_low: Optional[float] = None


@app.post("/api/config")
async def update_config(update: ConfigUpdate):
    updates = {k: v for k, v in update.dict().items() if v is not None}
    if "mode" in updates:
        updates["mode"] = TradingMode(updates["mode"])
    bot.update_config(updates)
    return {"status": "ok", "config": updates}


@app.get("/api/state")
async def get_state():
    return bot.get_full_state()


@app.post("/api/reset-daily")
async def reset_daily():
    bot.pm_client.reset_daily()
    return {"status": "ok"}


# ── Static files ──

@app.get("/")
async def serve_index():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
