"""Core trading bot orchestrator."""
import asyncio
import time
import logging
import random
from typing import Optional

from config import BotConfig, TradingMode
from hyperliquid_client import HyperliquidClient, CVDData, OrderBookData, LiquidationData
from polymarket_client import PolymarketClient, Bet
from signals import SignalEngine, Signal, Direction, Confidence

logger = logging.getLogger(__name__)


class TradingBot:
    """
    Main bot that orchestrates the 5-minute trading cycle:
    1. Fetch Hyperliquid CVD data
    2. Analyze signals
    3. Place bets on Polymarket
    4. Monitor and resolve
    """

    def __init__(self, config: BotConfig):
        self.config = config
        self.hl_client = HyperliquidClient(
            ws_url=config.hyperliquid_ws_url,
            rest_url=config.hyperliquid_rest_url,
            symbol=config.symbol,
        )
        self.pm_client = PolymarketClient(
            is_paper=(config.mode == TradingMode.PAPER)
        )
        self.signal_engine = SignalEngine(config)

        self.pm_client.set_balance(config.paper_balance)

        self._running = False
        self._cycle_count = 0
        self._current_phase = "IDLE"
        self._phase_detail = ""
        self._last_signal: Optional[Signal] = None
        self._cycle_start: float = 0
        self._next_cycle: float = 0

        # Event log
        self._events: list[dict] = []

        # Use simulated data if in paper mode
        self._use_simulated = True

    async def start(self):
        """Start the trading bot."""
        self._running = True
        self._log_event("SYSTEM", "Bot started", f"Mode: {self.config.mode.value}")

        if not self._use_simulated:
            await self.hl_client.start()

        asyncio.create_task(self._main_loop())
        logger.info("Trading bot started")

    async def stop(self):
        self._running = False
        self._current_phase = "STOPPED"
        if not self._use_simulated:
            await self.hl_client.stop()
        self._log_event("SYSTEM", "Bot stopped", "")
        logger.info("Trading bot stopped")

    def update_config(self, updates: dict):
        """Update bot configuration."""
        for key, value in updates.items():
            if hasattr(self.config, key):
                setattr(self.config, key, value)
                self._log_event("CONFIG", f"Updated {key}", str(value))

        # Sync paper/live mode
        if "mode" in updates:
            self.pm_client.is_paper = self.config.mode == TradingMode.PAPER

    async def _main_loop(self):
        """Main 5-minute cycle loop."""
        while self._running:
            try:
                if self.pm_client.is_shutdown:
                    self._current_phase = "SHUTDOWN"
                    self._phase_detail = "Daily loss limit reached"
                    await asyncio.sleep(5)
                    continue

                await self._run_cycle()

            except Exception as e:
                logger.error(f"Cycle error: {e}", exc_info=True)
                self._log_event("ERROR", "Cycle failed", str(e))
                await asyncio.sleep(10)

    async def _run_cycle(self):
        """Execute one 5-minute trading cycle."""
        self._cycle_count += 1
        self._cycle_start = time.time()
        cycle_end = self._cycle_start + self.config.cycle_seconds
        self._next_cycle = cycle_end

        self._log_event(
            "CYCLE",
            f"Cycle #{self._cycle_count} started",
            f"{'PAPER' if self.pm_client.is_paper else 'LIVE'} mode"
        )

        # ── Phase 1: ANALYSIS (first 20 seconds) ──
        self._current_phase = "ANALYZING"
        self._phase_detail = "Collecting CVD data..."

        if self._use_simulated:
            self._simulate_market_data()

        # Collect multiple data samples during analysis window
        analysis_end = self._cycle_start + self.config.analysis_window_seconds
        sample_interval = max(2, self.config.analysis_window_seconds // 8)
        last_sample = 0
        while time.time() < analysis_end and self._running:
            elapsed = time.time() - self._cycle_start
            self._phase_detail = f"Analyzing... {elapsed:.0f}/{self.config.analysis_window_seconds}s"

            # Collect samples every few seconds
            now = time.time()
            if now - last_sample >= sample_interval:
                if self._use_simulated:
                    self._simulate_market_data()  # Update simulated data
                snapshot = self.hl_client.get_snapshot()
                self.signal_engine.collect_sample(snapshot)
                last_sample = now
                sample_count = len(self.signal_engine._snapshots)
                self._phase_detail = f"Analyzing... {elapsed:.0f}/{self.config.analysis_window_seconds}s [{sample_count} samples]"

            await asyncio.sleep(1)

        if not self._running:
            return

        # ── Phase 2: SIGNAL ──
        self._current_phase = "SIGNAL"
        snapshot = self.hl_client.get_snapshot()
        signal = self.signal_engine.analyze(snapshot)
        self._last_signal = signal

        self._log_event(
            "SIGNAL",
            f"{signal.direction.value} ({signal.confidence.value})",
            signal.reasons[0] if signal.reasons else ""
        )

        # ── Phase 3: EXECUTE (if signal fires) ──
        bet: Optional[Bet] = None
        if signal.direction != Direction.SKIP and signal.confidence in (Confidence.HIGH, Confidence.MEDIUM):
            self._current_phase = "EXECUTING"
            bet_size = self.config.get_bet_size(
                self.pm_client.stats.balance, signal.confidence.value
            )
            expected = self.config.get_expected_payout(
                self.pm_client.stats.balance, signal.confidence.value
            )
            signal.bet_size = bet_size
            signal.expected_payout = expected
            self._phase_detail = (
                f"Placing {signal.direction.value} bet: ${bet_size:.2f} "
                f"({signal.confidence.value}) → Win: +${expected:.2f}"
            )

            bet = self.pm_client.place_bet(
                direction=signal.direction.value,
                amount=bet_size,
                btc_price=signal.price_at_signal,
                confidence=signal.confidence.value,
            )

            if bet:
                self._log_event(
                    "TRADE",
                    f"Bet placed: {bet.side.value} ${bet.amount:.2f}",
                    f"BTC @ ${bet.btc_price_at_entry:,.2f}"
                )
            else:
                self._log_event("TRADE", "Bet rejected", "Max bets or insufficient balance")
        else:
            self._current_phase = "SKIPPING"
            skip_reason = "No actionable signal"
            if signal.confidence not in (Confidence.NONE, Confidence.HIGH, Confidence.MEDIUM):
                skip_reason = f"Skipped {signal.confidence.value} confidence (MEDIUM+ only)"
            self._phase_detail = skip_reason
            self._log_event("SKIP", "No trade this cycle", skip_reason)

        # ── Phase 4: MONITOR (remaining time) ──
        self._current_phase = "MONITORING"
        while time.time() < cycle_end and self._running:
            remaining = cycle_end - time.time()
            self._phase_detail = f"Monitoring... {remaining:.0f}s remaining"

            if self._use_simulated:
                self._update_simulated_price()

            await asyncio.sleep(1)

        if not self._running:
            return

        # ── Phase 5: RESOLVE ──
        self._current_phase = "RESOLVING"
        self._phase_detail = "Resolving open bets..."

        # Resolve any bets from this cycle
        current_price = self.hl_client.cvd_data.price
        for open_bet in list(self.pm_client.open_bets):
            resolved = self.pm_client.resolve_bet(open_bet.id, current_price)
            if resolved:
                result = "WON" if resolved.pnl > 0 else "LOST"
                # Record result for confidence tracking
                self.signal_engine.record_result(
                    resolved.confidence, resolved.pnl > 0, resolved.pnl
                )
                self._log_event(
                    "RESOLVE",
                    f"{resolved.id} {result}: ${resolved.pnl:+.2f} ({resolved.confidence})",
                    f"Balance: ${self.pm_client.stats.balance:.2f}"
                )

        # Check daily loss limit
        max_loss = self.config.max_daily_loss(self.pm_client.stats.peak_balance)
        self.pm_client.check_daily_loss_limit(max_loss)

        # Reset cycle data
        self.hl_client.reset_cycle()
        self._current_phase = "WAITING"
        self._phase_detail = "Next cycle starting..."

    def _simulate_market_data(self):
        """Generate realistic simulated market data for paper trading."""
        base_price = self.hl_client.cvd_data.price or 67500.0

        # Random walk for price
        price_change = random.gauss(0, 0.001)  # ~0.1% std dev
        new_price = base_price * (1 + price_change)
        self.hl_client.cvd_data.price = new_price
        self.hl_client.cvd_data.timestamp = time.time()

        if self.hl_client._prev_price == 0:
            self.hl_client._prev_price = base_price

        self.hl_client.cvd_data.price_change = (
            (new_price - self.hl_client._prev_price) / self.hl_client._prev_price
        ) * 100

        # Simulate CVD with some correlation but also divergence opportunities
        cvd_base = self.hl_client.cvd_data.cvd or 0
        # Sometimes create divergence (30% of the time)
        if random.random() < 0.3:
            cvd_change = -price_change * random.uniform(50000, 200000)
        else:
            cvd_change = price_change * random.uniform(20000, 100000)

        cvd_noise = random.gauss(0, 5000)
        self.hl_client.cvd_data.cvd = cvd_base + cvd_change + cvd_noise
        self.hl_client.cvd_data.cvd_change = (
            self.hl_client.cvd_data.cvd - self.hl_client._prev_cvd
        )

        self.hl_client.cvd_data.cumulative_buy_vol += abs(random.gauss(50000, 20000))
        self.hl_client.cvd_data.cumulative_sell_vol += abs(random.gauss(48000, 20000))

        # Simulate 1-min volumes
        self.hl_client.cvd_data.buy_vol_1m = abs(random.gauss(300000, 100000))
        self.hl_client.cvd_data.sell_vol_1m = abs(random.gauss(280000, 100000))

        # Simulate order book
        spread = random.uniform(0.5, 2.0)
        self.hl_client.order_book.best_bid = new_price - spread / 2
        self.hl_client.order_book.best_ask = new_price + spread / 2
        self.hl_client.order_book.bid_size = abs(random.gauss(50, 20))
        self.hl_client.order_book.ask_size = abs(random.gauss(48, 20))

        # Simulate liquidations (rare events)
        if random.random() < 0.1:
            if random.random() < 0.5:
                self.hl_client.liquidations.recent_short_liq = random.uniform(50000, 500000)
            else:
                self.hl_client.liquidations.recent_long_liq = random.uniform(50000, 500000)
        else:
            self.hl_client.liquidations.recent_short_liq = random.uniform(0, 30000)
            self.hl_client.liquidations.recent_long_liq = random.uniform(0, 30000)

    def _update_simulated_price(self):
        """Small price updates during monitoring phase."""
        if self.hl_client.cvd_data.price > 0:
            change = random.gauss(0, 0.0002)
            self.hl_client.cvd_data.price *= (1 + change)

    def _log_event(self, category: str, message: str, detail: str = ""):
        self._events.append({
            "time": time.time(),
            "category": category,
            "message": message,
            "detail": detail,
        })
        # Keep last 200 events
        if len(self._events) > 200:
            self._events = self._events[-200:]

    def get_full_state(self) -> dict:
        """Get complete bot state for the dashboard."""
        bal = self.pm_client.stats.balance
        return {
            "bot": {
                "running": self._running,
                "mode": self.config.mode.value,
                "phase": self._current_phase,
                "phase_detail": self._phase_detail,
                "cycle_count": self._cycle_count,
                "cycle_start": self._cycle_start,
                "next_cycle": self._next_cycle,
                "cycle_seconds": self.config.cycle_seconds,
            },
            "config": {
                "bet_size": self.config.bet_size,
                "max_concurrent_bets": self.config.max_concurrent_bets,
                "max_daily_loss_pct": self.config.max_daily_loss_pct,
                "volume_imbalance_threshold": self.config.volume_imbalance_threshold,
                "liquidation_cascade_threshold": self.config.liquidation_cascade_threshold,
                "dynamic_sizing": self.config.dynamic_sizing,
                "analysis_window_seconds": self.config.analysis_window_seconds,
                "confidence_multiplier_high": self.config.confidence_multiplier_high,
                "confidence_multiplier_medium": self.config.confidence_multiplier_medium,
                "confidence_multiplier_low": self.config.confidence_multiplier_low,
                "payout_rate": self.config.payout_rate,
            },
            "confidence_payouts": {
                "HIGH": {
                    "bet_size": round(self.config.get_bet_size(bal, "HIGH"), 2),
                    "expected_payout": round(self.config.get_expected_payout(bal, "HIGH"), 2),
                    "expected_profit": round(self.config.get_expected_payout(bal, "HIGH") - self.config.get_bet_size(bal, "HIGH"), 2),
                },
                "MEDIUM": {
                    "bet_size": round(self.config.get_bet_size(bal, "MEDIUM"), 2),
                    "expected_payout": round(self.config.get_expected_payout(bal, "MEDIUM"), 2),
                    "expected_profit": round(self.config.get_expected_payout(bal, "MEDIUM") - self.config.get_bet_size(bal, "MEDIUM"), 2),
                },
                "LOW": {
                    "bet_size": round(self.config.get_bet_size(bal, "LOW"), 2),
                    "expected_payout": round(self.config.get_expected_payout(bal, "LOW"), 2),
                    "expected_profit": round(self.config.get_expected_payout(bal, "LOW") - self.config.get_bet_size(bal, "LOW"), 2),
                },
            },
            "confidence_stats": self.signal_engine.get_confidence_stats(),
            "market": self.hl_client.get_snapshot(),
            "signal": self._last_signal.to_dict() if self._last_signal else None,
            "signal_history": [
                s.to_dict() for s in self.signal_engine.signal_history[-20:]
            ],
            "trading": self.pm_client.get_state(),
            "events": self._events[-50:],
        }
