"""Polymarket integration for placing bets on BTC 5-min markets."""
import time
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class BetSide(str, Enum):
    YES = "YES"
    NO = "NO"


class BetStatus(str, Enum):
    OPEN = "OPEN"
    WON = "WON"
    LOST = "LOST"
    EXITED = "EXITED"


@dataclass
class Bet:
    id: str
    market_id: str
    side: BetSide
    amount: float
    entry_price: float
    entry_time: float
    btc_price_at_entry: float
    status: BetStatus = BetStatus.OPEN
    exit_time: Optional[float] = None
    pnl: float = 0.0
    resolution_price: Optional[float] = None
    confidence: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "market_id": self.market_id,
            "side": self.side.value,
            "amount": self.amount,
            "entry_price": self.entry_price,
            "entry_time": self.entry_time,
            "btc_price_at_entry": self.btc_price_at_entry,
            "status": self.status.value,
            "exit_time": self.exit_time,
            "pnl": round(self.pnl, 2),
            "resolution_price": self.resolution_price,
            "confidence": self.confidence,
        }


@dataclass
class AccountStats:
    balance: float = 80.0
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_pnl: float = 0.0
    daily_pnl: float = 0.0
    daily_trades: int = 0
    peak_balance: float = 80.0
    max_drawdown: float = 0.0
    win_streak: int = 0
    current_streak: int = 0
    best_trade: float = 0.0
    worst_trade: float = 0.0

    @property
    def win_rate(self) -> float:
        if self.total_trades == 0:
            return 0.0
        return (self.winning_trades / self.total_trades) * 100

    @property
    def avg_pnl(self) -> float:
        if self.total_trades == 0:
            return 0.0
        return self.total_pnl / self.total_trades

    @property
    def drawdown_pct(self) -> float:
        if self.peak_balance == 0:
            return 0.0
        return ((self.peak_balance - self.balance) / self.peak_balance) * 100

    def to_dict(self) -> dict:
        return {
            "balance": round(self.balance, 2),
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "total_pnl": round(self.total_pnl, 2),
            "daily_pnl": round(self.daily_pnl, 2),
            "daily_trades": self.daily_trades,
            "peak_balance": round(self.peak_balance, 2),
            "max_drawdown": round(self.max_drawdown, 2),
            "drawdown_pct": round(self.drawdown_pct, 2),
            "win_rate": round(self.win_rate, 1),
            "avg_pnl": round(self.avg_pnl, 2),
            "win_streak": self.win_streak,
            "current_streak": self.current_streak,
            "best_trade": round(self.best_trade, 2),
            "worst_trade": round(self.worst_trade, 2),
        }


class PolymarketClient:
    """
    Client for Polymarket betting.

    In PAPER mode: simulates bets with realistic probabilities.
    In LIVE mode: would connect to Polymarket APIs (requires API keys).
    """

    def __init__(self, is_paper: bool = True):
        self.is_paper = is_paper
        self.bets: list[Bet] = []
        self.stats = AccountStats()
        self._bet_counter = 0
        self._shutdown = False

    def set_balance(self, balance: float):
        self.stats.balance = balance
        self.stats.peak_balance = balance

    @property
    def open_bets(self) -> list[Bet]:
        return [b for b in self.bets if b.status == BetStatus.OPEN]

    @property
    def is_shutdown(self) -> bool:
        return self._shutdown

    def check_daily_loss_limit(self, max_loss: float) -> bool:
        """Check if daily loss limit has been hit."""
        if self.stats.daily_pnl <= -abs(max_loss):
            self._shutdown = True
            logger.warning(
                f"DAILY LOSS LIMIT HIT: ${self.stats.daily_pnl:.2f} "
                f"(limit: -${max_loss:.2f}). Bot shutting down."
            )
            return True
        return False

    def place_bet(
        self,
        direction: str,
        amount: float,
        btc_price: float,
        market_id: str = "",
        confidence: str = "",
    ) -> Optional[Bet]:
        """Place a bet on Polymarket."""
        if self._shutdown:
            logger.warning("Bot is shut down due to daily loss limit")
            return None

        if len(self.open_bets) >= 2:
            logger.warning("Max concurrent bets reached (2)")
            return None

        if amount > self.stats.balance:
            logger.warning(f"Insufficient balance: ${self.stats.balance:.2f} < ${amount:.2f}")
            return None

        self._bet_counter += 1
        bet_id = f"BET-{self._bet_counter:04d}"

        side = BetSide.YES if direction == "UP" else BetSide.NO
        entry_price = 0.50  # Typical 5-min market starts around 50/50

        bet = Bet(
            id=bet_id,
            market_id=market_id or f"MKT-{int(time.time())}",
            side=side,
            amount=amount,
            entry_price=entry_price,
            entry_time=time.time(),
            btc_price_at_entry=btc_price,
            confidence=confidence,
        )

        self.stats.balance -= amount
        self.bets.append(bet)

        logger.info(
            f"BET PLACED: {bet_id} | {side.value} ${amount:.2f} "
            f"@ BTC ${btc_price:,.2f}"
        )
        return bet

    def resolve_bet(self, bet_id: str, btc_final_price: float) -> Optional[Bet]:
        """Resolve a bet based on final BTC price."""
        bet = next((b for b in self.bets if b.id == bet_id), None)
        if not bet or bet.status != BetStatus.OPEN:
            return None

        btc_went_up = btc_final_price > bet.btc_price_at_entry

        # Determine if bet won
        won = (bet.side == BetSide.YES and btc_went_up) or (
            bet.side == BetSide.NO and not btc_went_up
        )

        if won:
            # Win: get back ~2x (minus small fee)
            payout = bet.amount * 1.85  # ~85% return on winning bet
            bet.pnl = payout - bet.amount
            bet.status = BetStatus.WON
            self.stats.balance += payout
            self.stats.winning_trades += 1
            self.stats.current_streak = max(1, self.stats.current_streak + 1)
            self.stats.win_streak = max(
                self.stats.win_streak, self.stats.current_streak
            )
            if bet.pnl > self.stats.best_trade:
                self.stats.best_trade = bet.pnl
        else:
            # Loss: lose the bet amount
            bet.pnl = -bet.amount
            bet.status = BetStatus.LOST
            self.stats.losing_trades += 1
            self.stats.current_streak = min(-1, self.stats.current_streak - 1)
            if bet.pnl < self.stats.worst_trade:
                self.stats.worst_trade = bet.pnl

        bet.exit_time = time.time()
        bet.resolution_price = btc_final_price

        # Update stats
        self.stats.total_trades += 1
        self.stats.total_pnl += bet.pnl
        self.stats.daily_pnl += bet.pnl
        self.stats.daily_trades += 1
        self.stats.peak_balance = max(self.stats.peak_balance, self.stats.balance)
        current_dd = self.stats.peak_balance - self.stats.balance
        self.stats.max_drawdown = max(self.stats.max_drawdown, current_dd)

        result = "WON" if won else "LOST"
        logger.info(
            f"BET RESOLVED: {bet_id} {result} | PnL: ${bet.pnl:+.2f} "
            f"| Balance: ${self.stats.balance:.2f}"
        )
        return bet

    def reset_daily(self):
        """Reset daily stats."""
        self.stats.daily_pnl = 0.0
        self.stats.daily_trades = 0
        self._shutdown = False

    def get_state(self) -> dict:
        return {
            "stats": self.stats.to_dict(),
            "open_bets": [b.to_dict() for b in self.open_bets],
            "recent_bets": [b.to_dict() for b in self.bets[-10:]],
            "is_shutdown": self._shutdown,
        }
