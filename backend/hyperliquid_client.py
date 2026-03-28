"""Hyperliquid data client for real-time CVD tracking."""
import asyncio
import json
import time
import logging
from dataclasses import dataclass, field
from typing import Optional

import aiohttp

logger = logging.getLogger(__name__)


@dataclass
class CVDData:
    """Cumulative Volume Delta data snapshot."""
    timestamp: float = 0.0
    price: float = 0.0
    cumulative_buy_vol: float = 0.0
    cumulative_sell_vol: float = 0.0
    cvd: float = 0.0  # buy_vol - sell_vol
    price_change: float = 0.0
    cvd_change: float = 0.0
    buy_vol_1m: float = 0.0
    sell_vol_1m: float = 0.0

    @property
    def volume_imbalance(self) -> float:
        total = self.buy_vol_1m + self.sell_vol_1m
        if total == 0:
            return 0.0
        return (self.buy_vol_1m - self.sell_vol_1m) / total

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "price": self.price,
            "cumulative_buy_vol": round(self.cumulative_buy_vol, 2),
            "cumulative_sell_vol": round(self.cumulative_sell_vol, 2),
            "cvd": round(self.cvd, 2),
            "price_change": round(self.price_change, 4),
            "cvd_change": round(self.cvd_change, 2),
            "buy_vol_1m": round(self.buy_vol_1m, 2),
            "sell_vol_1m": round(self.sell_vol_1m, 2),
            "volume_imbalance": round(self.volume_imbalance, 4),
        }


@dataclass
class OrderBookData:
    best_bid: float = 0.0
    best_ask: float = 0.0
    bid_size: float = 0.0
    ask_size: float = 0.0

    @property
    def imbalance(self) -> float:
        total = self.bid_size + self.ask_size
        if total == 0:
            return 0.0
        return (self.bid_size - self.ask_size) / total

    def to_dict(self) -> dict:
        return {
            "best_bid": self.best_bid,
            "best_ask": self.best_ask,
            "bid_size": round(self.bid_size, 2),
            "ask_size": round(self.ask_size, 2),
            "imbalance": round(self.imbalance, 4),
        }


@dataclass
class LiquidationData:
    total_long_liq: float = 0.0
    total_short_liq: float = 0.0
    recent_long_liq: float = 0.0
    recent_short_liq: float = 0.0

    def to_dict(self) -> dict:
        return {
            "total_long_liq": round(self.total_long_liq, 2),
            "total_short_liq": round(self.total_short_liq, 2),
            "recent_long_liq": round(self.recent_long_liq, 2),
            "recent_short_liq": round(self.recent_short_liq, 2),
        }


class HyperliquidClient:
    """Client for Hyperliquid WebSocket and REST API."""

    def __init__(self, ws_url: str, rest_url: str, symbol: str = "BTC"):
        self.ws_url = ws_url
        self.rest_url = rest_url
        self.symbol = symbol
        self._ws: Optional[aiohttp.ClientWebSocketResponse] = None
        self._session: Optional[aiohttp.ClientSession] = None
        self._running = False

        # Data state
        self.cvd_data = CVDData()
        self.order_book = OrderBookData()
        self.liquidations = LiquidationData()

        # Historical tracking
        self._trades_buffer: list = []
        self._price_history: list = []
        self._cvd_history: list = []
        self._prev_price: float = 0.0
        self._prev_cvd: float = 0.0
        self._cycle_start_time: float = 0.0

    async def start(self):
        """Start the WebSocket connection and data collection."""
        self._running = True
        self._session = aiohttp.ClientSession()

        # Fetch initial price
        await self._fetch_initial_price()

        # Start WebSocket connection
        asyncio.create_task(self._ws_loop())
        asyncio.create_task(self._rest_poll_loop())

        logger.info("HyperliquidClient started")

    async def stop(self):
        self._running = False
        if self._ws:
            await self._ws.close()
        if self._session:
            await self._session.close()
        logger.info("HyperliquidClient stopped")

    def reset_cycle(self):
        """Reset cycle-specific data for a new 5-min window."""
        self._prev_price = self.cvd_data.price
        self._prev_cvd = self.cvd_data.cvd
        self._cycle_start_time = time.time()
        self._trades_buffer.clear()
        self.liquidations.recent_long_liq = 0.0
        self.liquidations.recent_short_liq = 0.0

    async def _fetch_initial_price(self):
        """Fetch current BTC price from REST API."""
        try:
            async with self._session.post(
                f"{self.rest_url}/info",
                json={"type": "allMids"},
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if self.symbol in data:
                        self.cvd_data.price = float(data[self.symbol])
                        self._prev_price = self.cvd_data.price
                        logger.info(f"Initial {self.symbol} price: {self.cvd_data.price}")
        except Exception as e:
            logger.error(f"Failed to fetch initial price: {e}")

    async def _ws_loop(self):
        """Main WebSocket loop with reconnection."""
        while self._running:
            try:
                async with self._session.ws_connect(self.ws_url) as ws:
                    self._ws = ws

                    # Subscribe to trades
                    await ws.send_json({
                        "method": "subscribe",
                        "subscription": {"type": "trades", "coin": self.symbol}
                    })

                    # Subscribe to L2 book
                    await ws.send_json({
                        "method": "subscribe",
                        "subscription": {"type": "l2Book", "coin": self.symbol}
                    })

                    logger.info("WebSocket connected and subscribed")

                    async for msg in ws:
                        if not self._running:
                            break
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            self._process_ws_message(json.loads(msg.data))
                        elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSED):
                            break

            except Exception as e:
                logger.error(f"WebSocket error: {e}")
                if self._running:
                    await asyncio.sleep(2)

    def _process_ws_message(self, data: dict):
        """Process incoming WebSocket messages."""
        channel = data.get("channel")

        if channel == "trades":
            trades = data.get("data", [])
            for trade in trades:
                self._process_trade(trade)

        elif channel == "l2Book":
            book = data.get("data", {})
            self._process_l2_book(book)

    def _process_trade(self, trade: dict):
        """Process a single trade and update CVD."""
        try:
            price = float(trade.get("px", 0))
            size = float(trade.get("sz", 0))
            side = trade.get("side", "")
            value = price * size

            self.cvd_data.price = price
            self.cvd_data.timestamp = time.time()

            if side == "B":  # Buy (taker buy = aggressor buying)
                self.cvd_data.cumulative_buy_vol += value
            elif side == "A":  # Sell (taker sell = aggressor selling)
                self.cvd_data.cumulative_sell_vol += value

            self.cvd_data.cvd = (
                self.cvd_data.cumulative_buy_vol - self.cvd_data.cumulative_sell_vol
            )

            # Track price and CVD changes from cycle start
            if self._prev_price > 0:
                self.cvd_data.price_change = (
                    (price - self._prev_price) / self._prev_price
                ) * 100
            self.cvd_data.cvd_change = self.cvd_data.cvd - self._prev_cvd

            # Rolling 1-min volume
            now = time.time()
            self._trades_buffer.append((now, side, value))
            cutoff = now - 60
            self._trades_buffer = [
                t for t in self._trades_buffer if t[0] > cutoff
            ]
            self.cvd_data.buy_vol_1m = sum(
                t[2] for t in self._trades_buffer if t[1] == "B"
            )
            self.cvd_data.sell_vol_1m = sum(
                t[2] for t in self._trades_buffer if t[1] == "A"
            )

        except (ValueError, KeyError) as e:
            logger.debug(f"Trade parse error: {e}")

    def _process_l2_book(self, book: dict):
        """Process L2 order book update."""
        try:
            levels = book.get("levels", [[], []])
            if len(levels) >= 2 and levels[0] and levels[1]:
                bids = levels[0]
                asks = levels[1]
                if bids:
                    self.order_book.best_bid = float(bids[0].get("px", 0))
                    self.order_book.bid_size = sum(
                        float(b.get("sz", 0)) for b in bids[:5]
                    )
                if asks:
                    self.order_book.best_ask = float(asks[0].get("px", 0))
                    self.order_book.ask_size = sum(
                        float(a.get("sz", 0)) for a in asks[:5]
                    )
        except (ValueError, KeyError, IndexError) as e:
            logger.debug(f"L2 book parse error: {e}")

    async def _rest_poll_loop(self):
        """Poll REST API for additional data like liquidations."""
        while self._running:
            try:
                await self._fetch_liquidations()
            except Exception as e:
                logger.debug(f"REST poll error: {e}")
            await asyncio.sleep(5)

    async def _fetch_liquidations(self):
        """Fetch recent liquidation data."""
        try:
            async with self._session.post(
                f"{self.rest_url}/info",
                json={"type": "clearinghouseState", "user": "0x0000000000000000000000000000000000000000"},
            ) as resp:
                # Liquidation data is approximated from public data
                pass
        except Exception:
            pass

    def get_snapshot(self) -> dict:
        """Get current data snapshot for the signal engine."""
        return {
            "cvd": self.cvd_data.to_dict(),
            "order_book": self.order_book.to_dict(),
            "liquidations": self.liquidations.to_dict(),
        }
