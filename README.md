<div align="center">

# ◆ CVD TRADING TERMINAL

### Polymarket × Hyperliquid | BTC 5-Minute CVD Divergence Bot

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)

*A real-time quantitative trading bot that detects BTC price–CVD divergences on Hyperliquid and places directional bets on Polymarket 5-minute binary markets.*

<br>

```
╔══════════════════════════════════════════════════════════════╗
║  ◆ CVD   POLYMARKET × HYPERLIQUID   v2.0.0     [PAPER]     ║
╠══════════════════════════════════════════════════════════════╣
║  BTC $67,451.22  │  CVD -10.5K  │  BAL $80.00  │  WR 0.0%  ║
╠══════════════════════════════════════════════════════════════╣
║  ▲ YES (UP)  │  CONFIDENCE: HIGH  │  Score: 7.2            ║
║  Bet: $50.00  │  Payout: $92.50  │  Profit: +$42.50       ║
╚══════════════════════════════════════════════════════════════╝
```

</div>

---

## Features

- **CVD Divergence Detection** — Multi-sample analysis catches price vs. cumulative volume delta divergences in real time
- **Confidence-Based Sizing** — HIGH/MEDIUM/LOW scoring with configurable bet multipliers per tier
- **Terminal Dashboard** — Cyberpunk-styled dark UI with live WebSocket updates every second
- **Paper & Live Modes** — Sim trade with zero risk, then switch to live Polymarket execution
- **Risk Management** — Daily loss limits, max concurrent bets, signal cooldown after losses
- **Full Transparency** — Every signal scored and logged with reasons, all stats tracked per confidence level

---

## Quick Start

```bash
# Clone the repo
git clone https://github.com/YOUR_USERNAME/cvd-trading-bot.git
cd cvd-trading-bot

# Install dependencies
pip install -r requirements.txt

# Launch (paper trading mode by default)
cd backend
python main.py
```

Open **http://localhost:8080** — the terminal dashboard loads automatically.

---

## How It Works

```
 HYPERLIQUID                SIGNAL ENGINE v2              POLYMARKET
┌────────────┐     ┌──────────────────────────┐     ┌──────────────┐
│ Trade Stream│────▶│ Multi-Sample CVD Analysis│────▶│ Place Bet    │
│ L2 Book    │     │ Momentum + Divergence    │     │ YES/NO       │
│ Liquidations│     │ Weighted Scoring (0-10)  │     │ $15-$50      │
└────────────┘     │ Confidence Classification│     └──────┬───────┘
                   └──────────────────────────┘            │
                              ▲                            ▼
                   ┌──────────┴───────────┐     ┌──────────────┐
                   │ Trend Alignment Gate │     │ Monitor +    │
                   │ Cooldown After Loss  │     │ Resolve      │
                   │ Min Samples Required │     │ Track P&L    │
                   └──────────────────────┘     └──────────────┘
```

### 5-Minute Trading Cycle

| Phase | Duration | Action |
|-------|----------|--------|
| **ANALYZING** | 0–20s | Collect multiple data samples from Hyperliquid |
| **SIGNAL** | ~1s | Score divergence, classify confidence |
| **EXECUTING** | ~1s | Place bet if MEDIUM+ confidence |
| **MONITORING** | ~4 min | Track BTC price, update dashboard |
| **RESOLVING** | ~1s | Settle bet, record result, update stats |

### Signal Scoring

| Factor | Points | What It Measures |
|--------|--------|-----------------|
| CVD Divergence | 3–5 | Price moving opposite to cumulative volume delta |
| Volume Imbalance | 1–3 | Buy/sell volume ratio exceeding threshold |
| Momentum | 1–2 | Price ROC, CVD ROC, acceleration (2nd derivative) |
| Order Book Skew | 1 | Bid/ask size imbalance confirmation |
| Liquidation Cascade | 1–2 | Large forced liquidations detected |
| Trend Alignment | gate | CVD direction must agree with momentum |

### Confidence Levels & Payouts

| Confidence | Score | Multiplier | Bet Size | Win Payout | Win Profit |
|-----------|-------|-----------|----------|------------|------------|
| **HIGH** | ≥ 6 + div + vol | 100% | $50.00 | $92.50 | **+$42.50** |
| **MEDIUM** | ≥ 4 + div | 60% | $30.00 | $55.50 | **+$25.50** |
| ~~LOW~~ | ≥ 3 | ~~30%~~ | — | — | *Skipped* |

> Payout rate: **1.85×** on winning bets (configurable from dashboard)

---

## Dashboard Panels

| Panel | Description |
|-------|-------------|
| **CVD & Market Data** | BTC price, CVD, volume imbalance, order book, liquidations |
| **Signal Engine** | Direction, confidence, score, bet size, expected payout, reasons |
| **Account Stats** | Balance, total P&L, win rate, drawdown, streaks, best/worst trades |
| **Confidence Payouts** | Expected bet size and profit per confidence tier |
| **Confidence Performance** | Win rate and P&L tracked per HIGH/MEDIUM/LOW |
| **Open Positions** | Live bets with entry price, duration, status |
| **Trade History** | Recent settled bets with outcomes |
| **Signal History** | Full table of past signals with all indicators |
| **Configuration** | Live-adjustable parameters for all bot settings |
| **Event Log** | Real-time system, trade, and signal event stream |

---

## Configuration

All parameters adjustable live from the dashboard:

```python
# backend/config.py
bet_size = 50.0                       # Base bet amount ($)
payout_rate = 1.85                    # Win multiplier
max_concurrent_bets = 2               # Max open positions
max_daily_loss_pct = 3.0              # Daily stop-loss (% of peak)
cycle_seconds = 300                   # 5-minute cycles
analysis_window_seconds = 20          # Data collection window
sample_interval = 4                   # Seconds between samples

# Confidence multipliers
confidence_multiplier_high = 1.0      # 100% of base bet
confidence_multiplier_medium = 0.6    # 60% of base bet
confidence_multiplier_low = 0.3       # 30% of base bet (skipped)

# Signal filters
require_trend_alignment = True        # CVD must confirm momentum
signal_cooldown_after_loss = 1        # Pause cycles after loss streak
min_samples_for_signal = 3            # Minimum data points needed
```

---

## Project Structure

```
cvd-trading-bot/
├── backend/
│   ├── main.py                 # FastAPI server + WebSocket broadcasting
│   ├── bot.py                  # Core 5-min trading loop orchestrator
│   ├── signals.py              # Signal engine v2 — CVD divergence + scoring
│   ├── config.py               # All configurable parameters + bet sizing
│   ├── hyperliquid_client.py   # Hyperliquid WebSocket (trades, L2, liqs)
│   └── polymarket_client.py    # Polymarket bet execution + P&L tracking
├── frontend/
│   ├── index.html              # Terminal dashboard layout (10+ panels)
│   ├── styles.css              # Cyberpunk dark theme + JetBrains Mono
│   └── app.js                  # Real-time WebSocket rendering engine
├── requirements.txt
└── README.md
```

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Server** | Python 3.12, FastAPI, uvicorn |
| **Data** | aiohttp, WebSockets (Hyperliquid streams) |
| **Frontend** | Vanilla HTML/CSS/JS — no framework, no build step |
| **Font** | JetBrains Mono |
| **Styling** | CSS Grid, CSS custom properties, cyberpunk aesthetic |

---

## Risk Management

| Feature | Description |
|---------|-------------|
| **Daily Loss Limit** | Auto-shutdown when daily P&L hits configured threshold |
| **Max Concurrent Bets** | Caps open positions to prevent overexposure |
| **Confidence Gating** | Only MEDIUM+ confidence signals execute trades |
| **Signal Cooldown** | Pauses trading after consecutive losses |
| **Dynamic Sizing** | Bet amount scales with confidence level |
| **Peak Tracking** | Drawdown measured from peak balance, not starting balance |

---

## Modes

| Mode | Data Source | Execution | API Keys Required |
|------|-----------|-----------|-------------------|
| **Paper** *(default)* | Simulated market data | Virtual bets | No |
| **Live** | Hyperliquid WebSocket | Real Polymarket API | Yes |

Toggle from the dashboard header. Switching to Live requires confirmation dialog.

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Dashboard UI |
| `GET` | `/api/state` | Full bot state JSON |
| `POST` | `/api/config` | Update configuration |
| `WS` | `/ws` | Real-time state stream (1s interval) |

---

## License

MIT — use it, fork it, trade with it. Just don't blame us if you lose money.

## Disclaimer

**This is an experimental trading bot for educational and research purposes.** Paper trading mode is the default. Simulated results do not guarantee future performance. Never trade with money you cannot afford to lose.
