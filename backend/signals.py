"""Signal engine for CVD-based trading signals — v2 (accuracy upgrade)."""
import time
import math
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from config import BotConfig

logger = logging.getLogger(__name__)


class Direction(str, Enum):
    UP = "UP"
    DOWN = "DOWN"
    SKIP = "SKIP"


class Confidence(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    NONE = "NONE"


@dataclass
class Signal:
    direction: Direction
    confidence: Confidence
    reasons: list
    timestamp: float
    price_at_signal: float
    cvd_at_signal: float
    price_change_pct: float
    cvd_change: float
    volume_imbalance: float
    order_book_imbalance: float
    liquidation_signal: str
    score: float = 0.0
    bet_size: float = 0.0
    expected_payout: float = 0.0

    def to_dict(self) -> dict:
        return {
            "direction": self.direction.value,
            "confidence": self.confidence.value,
            "reasons": self.reasons,
            "timestamp": self.timestamp,
            "price_at_signal": self.price_at_signal,
            "cvd_at_signal": round(self.cvd_at_signal, 2),
            "price_change_pct": round(self.price_change_pct, 4),
            "cvd_change": round(self.cvd_change, 2),
            "volume_imbalance": round(self.volume_imbalance, 4),
            "order_book_imbalance": round(self.order_book_imbalance, 4),
            "liquidation_signal": self.liquidation_signal,
            "score": round(self.score, 2),
            "bet_size": round(self.bet_size, 2),
            "expected_payout": round(self.expected_payout, 2),
        }


@dataclass
class ConfidenceStats:
    """Per-confidence-level win/loss tracking."""
    trades: int = 0
    wins: int = 0
    losses: int = 0
    total_pnl: float = 0.0

    @property
    def win_rate(self) -> float:
        return (self.wins / self.trades * 100) if self.trades > 0 else 0.0

    @property
    def avg_pnl(self) -> float:
        return (self.total_pnl / self.trades) if self.trades > 0 else 0.0

    def to_dict(self) -> dict:
        return {
            "trades": self.trades,
            "wins": self.wins,
            "losses": self.losses,
            "total_pnl": round(self.total_pnl, 2),
            "win_rate": round(self.win_rate, 1),
            "avg_pnl": round(self.avg_pnl, 2),
        }


class SignalEngine:
    """
    v2 Signal Engine — improved accuracy with:
    - Multi-sample analysis (snapshots collected during analysis window)
    - CVD rate-of-change momentum
    - Price acceleration (2nd derivative)
    - Trend alignment filter
    - Signal cooldown after consecutive losses
    - Weighted multi-indicator scoring
    - Confidence-level performance tracking
    """

    def __init__(self, config: BotConfig):
        self.config = config
        self.signal_history: list[Signal] = []

        # Multi-sample collection
        self._snapshots: list[dict] = []

        # Cooldown state
        self._consecutive_losses: int = 0
        self._cooldown_remaining: int = 0

        # Per-confidence tracking
        self.confidence_stats: dict[str, ConfidenceStats] = {
            "HIGH": ConfidenceStats(),
            "MEDIUM": ConfidenceStats(),
            "LOW": ConfidenceStats(),
        }

    def collect_sample(self, snapshot: dict):
        """Collect a data sample during the analysis window."""
        self._snapshots.append({
            **snapshot,
            "_collected_at": time.time(),
        })

    def record_result(self, confidence: str, won: bool, pnl: float):
        """Record a trade result for confidence tracking."""
        if confidence in self.confidence_stats:
            stats = self.confidence_stats[confidence]
            stats.trades += 1
            stats.total_pnl += pnl
            if won:
                stats.wins += 1
                self._consecutive_losses = 0
                self._cooldown_remaining = 0
            else:
                stats.losses += 1
                self._consecutive_losses += 1
                if self._consecutive_losses >= 2:
                    self._cooldown_remaining = self.config.signal_cooldown_after_loss
                    logger.info(
                        f"COOLDOWN: {self._cooldown_remaining} cycles after "
                        f"{self._consecutive_losses} consecutive losses"
                    )

    def analyze(self, snapshot: dict) -> Signal:
        """
        Analyze using both the latest snapshot and collected samples.
        """
        # Include the final snapshot
        self.collect_sample(snapshot)
        samples = self._snapshots
        n_samples = len(samples)

        cvd = snapshot["cvd"]
        ob = snapshot["order_book"]
        liq = snapshot["liquidations"]

        price_change = cvd["price_change"]
        cvd_change = cvd["cvd_change"]
        vol_imbalance = cvd["volume_imbalance"]
        ob_imbalance = ob["imbalance"]

        reasons = []
        score = 0.0  # positive = UP, negative = DOWN

        # ── CHECK COOLDOWN ──
        if self._cooldown_remaining > 0:
            self._cooldown_remaining -= 1
            reasons.append(
                f"COOLDOWN: Skipping ({self._cooldown_remaining} cycles left) "
                f"after {self._consecutive_losses} losses"
            )
            self._snapshots.clear()
            return self._make_signal(
                Direction.SKIP, Confidence.NONE, reasons, 0, cvd, ob_imbalance, "NONE"
            )

        # ── MULTI-SAMPLE MOMENTUM (new v2) ──
        momentum_score, momentum_reason = self._compute_momentum(samples)
        score += momentum_score
        reasons.append(momentum_reason)

        # ── Condition 1: Price-CVD Divergence (MUST HAVE) ──
        divergence_exists = False
        divergence_direction = Direction.SKIP
        divergence_strength = 0.0

        # Use adaptive thresholds based on sample count
        price_thresh = 0.008 if n_samples >= 3 else 0.01
        cvd_thresh = 800 if n_samples >= 3 else 1000

        if price_change > price_thresh and cvd_change < -cvd_thresh:
            divergence_exists = True
            divergence_direction = Direction.DOWN
            # Score scales with divergence magnitude
            divergence_strength = min(5.0, abs(cvd_change) / 2000 + abs(price_change) / 0.05)
            score -= divergence_strength
            reasons.append(
                f"DIVERGENCE: Price +{price_change:.3f}% but CVD declining "
                f"({cvd_change:+.0f}) → Sellers dominating [str: {divergence_strength:.1f}]"
            )
        elif price_change < -price_thresh and cvd_change > cvd_thresh:
            divergence_exists = True
            divergence_direction = Direction.UP
            divergence_strength = min(5.0, abs(cvd_change) / 2000 + abs(price_change) / 0.05)
            score += divergence_strength
            reasons.append(
                f"DIVERGENCE: Price {price_change:.3f}% but CVD rising "
                f"({cvd_change:+.0f}) → Buyers accumulating [str: {divergence_strength:.1f}]"
            )
        else:
            reasons.append(
                f"NO DIVERGENCE: Price {price_change:+.3f}%, CVD {cvd_change:+.0f} "
                f"(aligned or weak)"
            )

        # ── Condition 2: Volume Imbalance (weighted) ──
        vol_threshold = self.config.volume_imbalance_threshold
        if abs(vol_imbalance) > vol_threshold:
            # Scale score by how far above threshold
            vol_strength = min(3.0, (abs(vol_imbalance) - vol_threshold) / 0.2 + 1.5)
            if vol_imbalance > 0:
                score += vol_strength
                reasons.append(
                    f"VOL IMBALANCE: Buyers dominate ({vol_imbalance:+.2%}) > "
                    f"{vol_threshold:.0%} [str: {vol_strength:.1f}]"
                )
            else:
                score -= vol_strength
                reasons.append(
                    f"VOL IMBALANCE: Sellers dominate ({vol_imbalance:+.2%}) > "
                    f"{vol_threshold:.0%} [str: {vol_strength:.1f}]"
                )
        elif abs(vol_imbalance) > vol_threshold * 0.7:
            # Partial credit for near-threshold
            partial = 0.5
            if vol_imbalance > 0:
                score += partial
            else:
                score -= partial
            reasons.append(
                f"VOL IMBALANCE: Near threshold ({vol_imbalance:+.2%}), "
                f"partial weight [+{partial:.1f}]"
            )
        else:
            reasons.append(
                f"VOL IMBALANCE: Neutral ({vol_imbalance:+.2%}), below {vol_threshold:.0%}"
            )

        # ── Condition 3: Liquidation Cascade ──
        liq_threshold = self.config.liquidation_cascade_threshold
        liq_signal = "NONE"
        if liq["recent_short_liq"] > liq_threshold:
            liq_strength = min(2.0, liq["recent_short_liq"] / (liq_threshold * 2) + 0.5)
            score += liq_strength
            liq_signal = f"SHORT_LIQ ${liq['recent_short_liq']:,.0f}"
            reasons.append(
                f"LIQUIDATION: Shorts ${liq['recent_short_liq']:,.0f} → Up [str: {liq_strength:.1f}]"
            )
        elif liq["recent_long_liq"] > liq_threshold:
            liq_strength = min(2.0, liq["recent_long_liq"] / (liq_threshold * 2) + 0.5)
            score -= liq_strength
            liq_signal = f"LONG_LIQ ${liq['recent_long_liq']:,.0f}"
            reasons.append(
                f"LIQUIDATION: Longs ${liq['recent_long_liq']:,.0f} → Down [str: {liq_strength:.1f}]"
            )
        else:
            reasons.append("LIQUIDATION: No significant cascade")

        # ── Condition 4: Order Book Imbalance ──
        if abs(ob_imbalance) > 0.3:
            ob_strength = min(1.5, abs(ob_imbalance) / 0.5)
            if ob_imbalance > 0:
                score += ob_strength
                reasons.append(
                    f"ORDER BOOK: Bid-heavy ({ob_imbalance:+.2%}) → Bullish [str: {ob_strength:.1f}]"
                )
            else:
                score -= ob_strength
                reasons.append(
                    f"ORDER BOOK: Ask-heavy ({ob_imbalance:+.2%}) → Bearish [str: {ob_strength:.1f}]"
                )
        elif abs(ob_imbalance) > 0.15:
            reasons.append(f"ORDER BOOK: Slight lean ({ob_imbalance:+.2%})")
        else:
            reasons.append(f"ORDER BOOK: Balanced ({ob_imbalance:+.2%})")

        # ── Condition 5: Trend Alignment Filter (new v2) ──
        if self.config.require_trend_alignment and divergence_exists:
            aligned = self._check_trend_alignment(
                divergence_direction, vol_imbalance, ob_imbalance, momentum_score
            )
            if not aligned:
                score *= 0.6  # Reduce confidence when fighting the trend
                reasons.append(
                    "TREND FILTER: Divergence opposes short-term trend → Reduced confidence"
                )
            else:
                score *= 1.15  # Boost when trend aligns
                reasons.append(
                    "TREND FILTER: Divergence confirmed by trend → Boosted confidence"
                )

        # ── Condition 6: Sample Quality (new v2) ──
        if n_samples < self.config.min_samples_for_signal:
            score *= 0.5
            reasons.append(
                f"SAMPLE QUALITY: Only {n_samples} samples "
                f"(need {self.config.min_samples_for_signal}) → Reduced confidence"
            )
        elif n_samples >= 5:
            reasons.append(f"SAMPLE QUALITY: {n_samples} samples → Good data quality")

        # ── Final Signal Determination ──
        abs_score = abs(score)

        if divergence_exists and abs(vol_imbalance) > vol_threshold and abs_score >= 6:
            direction = divergence_direction
            confidence = Confidence.HIGH
        elif divergence_exists and abs(vol_imbalance) > vol_threshold * 0.7 and abs_score >= 4:
            direction = divergence_direction
            confidence = Confidence.MEDIUM
        elif divergence_exists and abs_score >= 3:
            direction = divergence_direction
            confidence = Confidence.LOW
        elif abs_score >= 5:
            direction = Direction.UP if score > 0 else Direction.DOWN
            confidence = Confidence.LOW
            reasons.append("NOTE: No divergence, signal from secondary indicators only")
        else:
            direction = Direction.SKIP
            confidence = Confidence.NONE
            reasons.append(
                f"RESULT: Score {abs_score:.1f} too low, skipping (need 3.0+ with divergence)"
            )

        # Clear samples for next cycle
        self._snapshots.clear()

        signal = self._make_signal(
            direction, confidence, reasons, score, cvd, ob_imbalance, liq_signal
        )

        logger.info(
            f"Signal: {direction.value} ({confidence.value}) | "
            f"Score: {score:+.1f} | Samples: {n_samples}"
        )
        return signal

    def _compute_momentum(self, samples: list[dict]) -> tuple[float, str]:
        """
        Compute price & CVD momentum from multiple samples.
        Returns (score_delta, reason_string).
        """
        if len(samples) < 2:
            return 0.0, f"MOMENTUM: Insufficient samples ({len(samples)})"

        # Extract price and CVD series
        prices = [s["cvd"]["price"] for s in samples if s["cvd"]["price"] > 0]
        cvds = [s["cvd"]["cvd"] for s in samples]

        if len(prices) < 2:
            return 0.0, "MOMENTUM: No valid price series"

        # Price rate of change (recent vs early)
        mid = len(prices) // 2
        early_avg = sum(prices[:mid]) / mid if mid > 0 else prices[0]
        late_avg = sum(prices[mid:]) / (len(prices) - mid)
        price_roc = ((late_avg - early_avg) / early_avg) * 100 if early_avg else 0

        # CVD rate of change
        cvd_early = sum(cvds[:mid]) / mid if mid > 0 else cvds[0]
        cvd_late = sum(cvds[mid:]) / (len(cvds) - mid)
        cvd_roc = cvd_late - cvd_early

        # Price acceleration (2nd derivative)
        if len(prices) >= 3:
            third = len(prices) // 3
            p1 = sum(prices[:third]) / third
            p2 = sum(prices[third:2*third]) / max(1, third)
            p3 = sum(prices[2*third:]) / max(1, len(prices) - 2*third)
            accel = (p3 - p2) - (p2 - p1)  # 2nd derivative
        else:
            accel = 0

        # Momentum score
        momentum = 0.0
        details = []

        if abs(price_roc) > 0.005:
            m = min(1.5, abs(price_roc) / 0.02)
            momentum += m if price_roc > 0 else -m
            details.append(f"PriceROC {price_roc:+.4f}%")

        if abs(cvd_roc) > 500:
            m = min(1.0, abs(cvd_roc) / 5000)
            momentum += m if cvd_roc > 0 else -m
            details.append(f"CVD_ROC {cvd_roc:+.0f}")

        if abs(accel) > 1:
            m = min(0.5, abs(accel) / 10)
            momentum += m if accel > 0 else -m
            details.append(f"Accel {accel:+.2f}")

        direction = "Bullish" if momentum > 0 else "Bearish" if momentum < 0 else "Flat"
        detail_str = ", ".join(details) if details else "no strong momentum"

        return momentum, f"MOMENTUM: {direction} ({detail_str}) [str: {momentum:+.2f}]"

    def _check_trend_alignment(
        self,
        divergence_dir: Direction,
        vol_imbalance: float,
        ob_imbalance: float,
        momentum_score: float,
    ) -> bool:
        """Check if the volume/OB/momentum confirms the divergence direction."""
        alignment_count = 0

        if divergence_dir == Direction.UP:
            if vol_imbalance > 0.1:
                alignment_count += 1
            if ob_imbalance > 0.1:
                alignment_count += 1
            if momentum_score > 0:
                alignment_count += 1
        elif divergence_dir == Direction.DOWN:
            if vol_imbalance < -0.1:
                alignment_count += 1
            if ob_imbalance < -0.1:
                alignment_count += 1
            if momentum_score < 0:
                alignment_count += 1

        # Need at least 1 out of 3 indicators to align
        return alignment_count >= 1

    def _make_signal(
        self,
        direction: Direction,
        confidence: Confidence,
        reasons: list,
        score: float,
        cvd: dict,
        ob_imbalance: float,
        liq_signal: str,
    ) -> Signal:
        signal = Signal(
            direction=direction,
            confidence=confidence,
            reasons=reasons,
            timestamp=time.time(),
            price_at_signal=cvd["price"],
            cvd_at_signal=cvd["cvd"],
            price_change_pct=cvd["price_change"],
            cvd_change=cvd["cvd_change"],
            volume_imbalance=cvd["volume_imbalance"],
            order_book_imbalance=ob_imbalance,
            liquidation_signal=liq_signal,
            score=score,
        )

        self.signal_history.append(signal)
        if len(self.signal_history) > 100:
            self.signal_history = self.signal_history[-100:]

        return signal

    def get_confidence_stats(self) -> dict:
        return {k: v.to_dict() for k, v in self.confidence_stats.items()}
