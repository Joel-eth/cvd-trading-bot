"""Configuration for the CVD Trading Bot."""
from dataclasses import dataclass, field
from enum import Enum


class TradingMode(str, Enum):
    PAPER = "paper"
    LIVE = "live"


@dataclass
class BotConfig:
    # Trading mode
    mode: TradingMode = TradingMode.PAPER

    # Account
    initial_balance: float = 80.0
    paper_balance: float = 80.0

    # Risk management
    bet_size: float = 50.0
    max_concurrent_bets: int = 2
    max_daily_loss_pct: float = 3.0  # percent
    volume_imbalance_threshold: float = 0.4
    liquidation_cascade_threshold: float = 50_000.0

    # Dynamic sizing tiers
    dynamic_sizing: bool = True
    sizing_tiers: dict = field(default_factory=lambda: {
        100: 60,
        500: 100,
        1000: 150,
    })

    # Confidence-based bet multipliers (% of base bet size)
    confidence_multiplier_high: float = 1.0    # 100% of bet size
    confidence_multiplier_medium: float = 0.6  # 60% of bet size
    confidence_multiplier_low: float = 0.3     # 30% of bet size
    payout_rate: float = 1.85  # ~85% return on winning bet

    # Signal quality filters
    signal_cooldown_after_loss: int = 1   # skip N cycles after a loss
    require_trend_alignment: bool = True  # require momentum confirms divergence
    min_samples_for_signal: int = 3       # minimum data samples in analysis window

    # Cycle timing
    cycle_seconds: int = 300  # 5 minutes
    analysis_window_seconds: int = 20  # first 20 seconds for analysis

    # Hyperliquid
    hyperliquid_ws_url: str = "wss://api.hyperliquid.xyz/ws"
    hyperliquid_rest_url: str = "https://api.hyperliquid.xyz"
    symbol: str = "BTC"

    def get_bet_size(self, balance: float, confidence: str = "HIGH") -> float:
        """Calculate bet size based on balance and signal confidence."""
        if not self.dynamic_sizing:
            base = min(self.bet_size, balance * 0.8)
        else:
            base = self.bet_size
            for tier_balance, tier_size in sorted(self.sizing_tiers.items()):
                if balance >= tier_balance:
                    base = tier_size
                else:
                    break
            base = min(base, balance * 0.8)

        # Apply confidence multiplier
        multiplier = {
            "HIGH": self.confidence_multiplier_high,
            "MEDIUM": self.confidence_multiplier_medium,
            "LOW": self.confidence_multiplier_low,
        }.get(confidence, 0.3)

        return round(base * multiplier, 2)

    def get_expected_payout(self, balance: float, confidence: str = "HIGH") -> float:
        """Calculate expected payout (total return) for a winning bet at given confidence."""
        bet = self.get_bet_size(balance, confidence)
        return round(bet * self.payout_rate, 2)

    def max_daily_loss(self, balance: float) -> float:
        return balance * (self.max_daily_loss_pct / 100.0)
