/* ═══════════════════════════════════════════════════
   CVD TRADING TERMINAL — Dashboard App Logic
   ═══════════════════════════════════════════════════ */

(function () {
    "use strict";

    // ── State ──
    let ws = null;
    let connected = false;
    let state = null;
    let isLiveMode = false;
    let lastEventCount = 0;

    // ── DOM Refs ──
    const $ = (sel) => document.querySelector(sel);
    const $$ = (sel) => document.querySelectorAll(sel);

    // ── Elements ──
    const el = {
        // Header
        modeLabel: $("#modeLabel"),
        toggleTrack: $("#toggleTrack"),
        toggleThumb: $("#toggleThumb"),
        statusDot: $("#statusDot"),
        statusText: $("#statusText"),
        clock: $("#clock"),
        btnStop: $("#btnStopBot"),
        btnStart: $("#btnStartBot"),

        // Metrics
        btcPrice: $("#btcPrice"),
        cvdValue: $("#cvdValue"),
        volImbalance: $("#volImbalance"),
        balance: $("#balance"),
        dailyPnl: $("#dailyPnl"),
        winRate: $("#winRate"),
        cycleCount: $("#cycleCount"),
        phase: $("#phase"),

        // Market Data
        mdPrice: $("#mdPrice"),
        mdPriceChange: $("#mdPriceChange"),
        mdCvd: $("#mdCvd"),
        mdCvdChange: $("#mdCvdChange"),
        mdBuyVol: $("#mdBuyVol"),
        mdSellVol: $("#mdSellVol"),
        mdVolImb: $("#mdVolImb"),
        mdBid: $("#mdBid"),
        mdAsk: $("#mdAsk"),
        mdBidSize: $("#mdBidSize"),
        mdAskSize: $("#mdAskSize"),
        mdObImb: $("#mdObImb"),
        mdLongLiq: $("#mdLongLiq"),
        mdShortLiq: $("#mdShortLiq"),

        // Signal
        signalBadge: $("#signalBadge"),
        signalDirection: $("#signalDirection"),
        signalConfidence: $("#signalConfidence"),
        signalReasons: $("#signalReasons"),
        timerFill: $("#timerFill"),
        timerText: $("#timerText"),

        // Account
        accountMode: $("#accountMode"),
        accountBalance: $("#accountBalance"),
        accountPnl: $("#accountPnl"),
        statTotalTrades: $("#statTotalTrades"),
        statWinLoss: $("#statWinLoss"),
        statWinRate: $("#statWinRate"),
        statAvgPnl: $("#statAvgPnl"),
        statPeak: $("#statPeak"),
        statDrawdown: $("#statDrawdown"),
        statWinStreak: $("#statWinStreak"),
        statBest: $("#statBest"),
        statWorst: $("#statWorst"),
        statDailyTrades: $("#statDailyTrades"),

        // Positions
        openCount: $("#openCount"),
        openPositions: $("#openPositions"),

        // Config
        cfgBetSize: $("#cfgBetSize"),
        cfgMaxLoss: $("#cfgMaxLoss"),
        cfgMaxBets: $("#cfgMaxBets"),
        cfgVolThresh: $("#cfgVolThresh"),
        cfgLiqThresh: $("#cfgLiqThresh"),
        cfgAnalysis: $("#cfgAnalysis"),
        cfgPayoutRate: $("#cfgPayoutRate"),
        cfgMultHigh: $("#cfgMultHigh"),
        cfgMultMed: $("#cfgMultMed"),
        cfgMultLow: $("#cfgMultLow"),
        btnApplyConfig: $("#btnApplyConfig"),
        btnResetDaily: $("#btnResetDaily"),

        // Confidence Payouts
        cpHighBet: $("#cpHighBet"),
        cpHighPayout: $("#cpHighPayout"),
        cpHighProfit: $("#cpHighProfit"),
        cpMedBet: $("#cpMedBet"),
        cpMedPayout: $("#cpMedPayout"),
        cpMedProfit: $("#cpMedProfit"),
        cpLowBet: $("#cpLowBet"),
        cpLowPayout: $("#cpLowPayout"),
        cpLowProfit: $("#cpLowProfit"),

        // Confidence Stats
        csHighTrades: $("#csHighTrades"),
        csHighWins: $("#csHighWins"),
        csHighWinRate: $("#csHighWinRate"),
        csHighPnl: $("#csHighPnl"),
        csMedTrades: $("#csMedTrades"),
        csMedWins: $("#csMedWins"),
        csMedWinRate: $("#csMedWinRate"),
        csMedPnl: $("#csMedPnl"),
        csLowTrades: $("#csLowTrades"),
        csLowWins: $("#csLowWins"),
        csLowWinRate: $("#csLowWinRate"),
        csLowPnl: $("#csLowPnl"),

        // Trade History
        tradeHistory: $("#tradeHistory"),

        // Event Log
        eventLog: $("#eventLog"),
        btnClearLog: $("#btnClearLog"),

        // Signal History
        signalHistoryBody: $("#signalHistoryBody"),
    };

    // ═══════ WEBSOCKET ═══════

    function connect() {
        const protocol = location.protocol === "https:" ? "wss:" : "ws:";
        const url = `${protocol}//${location.host}/ws`;

        ws = new WebSocket(url);

        ws.onopen = () => {
            connected = true;
            el.statusDot.className = "status-dot connected";
            el.statusText.textContent = "CONNECTED";
            addLocalLog("SYSTEM", "Connected to CVD Trading Bot");
        };

        ws.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                if (data.ack) {
                    handleAck(data);
                } else {
                    state = data;
                    render();
                }
            } catch (e) {
                console.error("Parse error:", e);
            }
        };

        ws.onclose = () => {
            connected = false;
            el.statusDot.className = "status-dot disconnected";
            el.statusText.textContent = "DISCONNECTED";
            addLocalLog("SYSTEM", "Connection lost. Reconnecting...");
            setTimeout(connect, 3000);
        };

        ws.onerror = () => {
            el.statusDot.className = "status-dot disconnected";
            el.statusText.textContent = "ERROR";
        };
    }

    function send(action, data) {
        if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ action, data }));
        }
    }

    function handleAck(data) {
        if (data.ack === "config_updated") {
            addLocalLog("CONFIG", "Configuration updated");
        } else if (data.ack === "mode_toggled") {
            addLocalLog("SYSTEM", `Mode switched to ${data.mode.toUpperCase()}`);
        } else if (data.ack === "daily_reset") {
            addLocalLog("SYSTEM", "Daily stats reset");
        }
    }

    // ═══════ RENDER ═══════

    function render() {
        if (!state) return;

        renderMetrics();
        renderMarketData();
        renderSignal();
        renderAccount();
        renderPositions();
        renderTradeHistory();
        renderEventLog();
        renderSignalHistory();
        renderTimer();
        renderMode();
        renderConfidencePayouts();
        renderConfidenceStats();
    }

    function renderMetrics() {
        const bot = state.bot;
        const cvd = state.market.cvd;
        const stats = state.trading.stats;

        // BTC Price
        el.btcPrice.textContent = `$${fmtPrice(cvd.price)}`;

        // CVD
        el.cvdValue.textContent = fmtNum(cvd.cvd);
        colorize(el.cvdValue, cvd.cvd);

        // Vol imbalance
        el.volImbalance.textContent = fmtPct(cvd.volume_imbalance * 100);
        colorize(el.volImbalance, cvd.volume_imbalance);

        // Balance
        el.balance.textContent = `$${fmtMoney(stats.balance)}`;

        // Daily PnL
        el.dailyPnl.textContent = `${stats.daily_pnl >= 0 ? '+' : ''}$${fmtMoney(stats.daily_pnl)}`;
        colorize(el.dailyPnl, stats.daily_pnl);

        // Win rate
        el.winRate.textContent = `${stats.win_rate.toFixed(1)}%`;
        el.winRate.className = `metric-value ${stats.win_rate >= 50 ? 'green' : stats.total_trades > 0 ? 'red' : ''}`;

        // Cycle
        el.cycleCount.textContent = `#${bot.cycle_count}`;

        // Phase
        const phase = bot.phase;
        el.phase.textContent = phase;
        el.phase.className = `metric-value phase-badge ${phase.toLowerCase()}`;
    }

    function renderMarketData() {
        const cvd = state.market.cvd;
        const ob = state.market.order_book;
        const liq = state.market.liquidations;

        el.mdPrice.textContent = `$${fmtPrice(cvd.price)}`;
        el.mdPriceChange.textContent = `${cvd.price_change >= 0 ? '+' : ''}${cvd.price_change.toFixed(4)}%`;
        colorize(el.mdPriceChange, cvd.price_change);

        el.mdCvd.textContent = fmtNum(cvd.cvd);
        colorize(el.mdCvd, cvd.cvd);

        el.mdCvdChange.textContent = `${cvd.cvd_change >= 0 ? '+' : ''}${fmtNum(cvd.cvd_change)}`;
        colorize(el.mdCvdChange, cvd.cvd_change);

        el.mdBuyVol.textContent = `$${fmtCompact(cvd.buy_vol_1m)}`;
        el.mdSellVol.textContent = `$${fmtCompact(cvd.sell_vol_1m)}`;

        el.mdVolImb.textContent = fmtPct(cvd.volume_imbalance * 100);
        colorize(el.mdVolImb, cvd.volume_imbalance);

        el.mdBid.textContent = `$${fmtPrice(ob.best_bid)}`;
        el.mdAsk.textContent = `$${fmtPrice(ob.best_ask)}`;
        el.mdBidSize.textContent = `${ob.bid_size.toFixed(2)} BTC`;
        el.mdAskSize.textContent = `${ob.ask_size.toFixed(2)} BTC`;
        el.mdObImb.textContent = fmtPct(ob.imbalance * 100);
        colorize(el.mdObImb, ob.imbalance);

        el.mdLongLiq.textContent = `$${fmtCompact(liq.recent_long_liq)}`;
        el.mdShortLiq.textContent = `$${fmtCompact(liq.recent_short_liq)}`;
    }

    function renderSignal() {
        const signal = state.signal;
        if (!signal) return;

        // Direction
        const dir = signal.direction;
        el.signalDirection.textContent = dir === "UP" ? "▲ YES (UP)" : dir === "DOWN" ? "▼ NO (DOWN)" : "— SKIP";
        el.signalDirection.className = `signal-direction ${dir.toLowerCase()}`;

        // Confidence
        const conf = signal.confidence;
        el.signalConfidence.textContent = `CONFIDENCE: ${conf}`;
        el.signalConfidence.className = `signal-confidence ${conf.toLowerCase()}`;

        // Meta (score, bet size, expected payout)
        const meta = [];
        if (signal.score !== undefined) meta.push(`Score: ${signal.score}`);
        if (signal.bet_size !== undefined && signal.bet_size > 0) meta.push(`Bet: $${fmtMoney(signal.bet_size)}`);
        if (signal.expected_payout !== undefined && signal.expected_payout > 0) meta.push(`Payout: $${fmtMoney(signal.expected_payout)}`);
        const metaEl = document.getElementById("signalMeta");
        if (metaEl) metaEl.textContent = meta.join(" | ");

        // Badge
        el.signalBadge.textContent = dir;
        el.signalBadge.className = `panel-badge ${dir.toLowerCase()}`;

        // Reasons
        el.signalReasons.innerHTML = signal.reasons
            .map((r) => {
                let cls = "neutral";
                if (r.includes("Bullish") || r.includes("Buyers") || r.includes("UP") || r.includes("bid-heavy")) cls = "bullish";
                if (r.includes("Bearish") || r.includes("Sellers") || r.includes("DOWN") || r.includes("ask-heavy")) cls = "bearish";
                return `<div class="reason-item ${cls}">${escapeHtml(r)}</div>`;
            })
            .join("");
    }

    function renderTimer() {
        const bot = state.bot;
        if (!bot.cycle_start || !bot.next_cycle) {
            el.timerFill.style.width = "0%";
            el.timerText.textContent = "—";
            return;
        }

        const now = Date.now() / 1000;
        const total = bot.next_cycle - bot.cycle_start;
        const elapsed = now - bot.cycle_start;
        const pct = Math.min(100, Math.max(0, (elapsed / total) * 100));
        const remaining = Math.max(0, bot.next_cycle - now);

        el.timerFill.style.width = `${pct}%`;

        const mins = Math.floor(remaining / 60);
        const secs = Math.floor(remaining % 60);
        el.timerText.textContent = `${bot.phase_detail} | ${mins}:${secs.toString().padStart(2, "0")} remaining`;
    }

    function renderAccount() {
        const stats = state.trading.stats;
        const mode = state.bot.mode;

        el.accountMode.textContent = mode.toUpperCase();
        el.accountMode.className = `panel-badge ${mode === "live" ? "down" : ""}`;

        el.accountBalance.textContent = `$${fmtMoney(stats.balance)}`;
        el.accountBalance.className = `account-balance`;

        const pnlSign = stats.total_pnl >= 0 ? "+" : "";
        el.accountPnl.textContent = `${pnlSign}$${fmtMoney(stats.total_pnl)} total`;
        el.accountPnl.className = `account-pnl ${stats.total_pnl > 0 ? "positive" : stats.total_pnl < 0 ? "negative" : ""}`;

        el.statTotalTrades.textContent = stats.total_trades;
        el.statWinLoss.textContent = `${stats.winning_trades} / ${stats.losing_trades}`;
        el.statWinRate.textContent = `${stats.win_rate.toFixed(1)}%`;
        colorize(el.statWinRate, stats.win_rate - 50);
        el.statAvgPnl.textContent = `$${fmtMoney(stats.avg_pnl)}`;
        colorize(el.statAvgPnl, stats.avg_pnl);
        el.statPeak.textContent = `$${fmtMoney(stats.peak_balance)}`;
        el.statDrawdown.textContent = `$${fmtMoney(stats.max_drawdown)} (${stats.drawdown_pct.toFixed(1)}%)`;
        el.statWinStreak.textContent = stats.win_streak;
        el.statBest.textContent = `+$${fmtMoney(stats.best_trade)}`;
        el.statWorst.textContent = `-$${fmtMoney(Math.abs(stats.worst_trade))}`;
        el.statDailyTrades.textContent = stats.daily_trades;
    }

    function renderPositions() {
        const bets = state.trading.open_bets;
        el.openCount.textContent = bets.length;

        if (bets.length === 0) {
            el.openPositions.innerHTML = '<div class="empty-state">No open positions</div>';
            return;
        }

        el.openPositions.innerHTML = bets
            .map((b) => {
                const elapsed = (Date.now() / 1000 - b.entry_time);
                const mins = Math.floor(elapsed / 60);
                const secs = Math.floor(elapsed % 60);
                return `
                    <div class="position-card">
                        <div class="pos-header">
                            <span class="pos-id">${escapeHtml(b.id)}</span>
                            <span class="pos-side ${b.side.toLowerCase()}">${b.side}</span>
                        </div>
                        <div class="pos-detail">
                            <span class="pos-detail-label">Amount</span>
                            <span class="pos-detail-value">$${fmtMoney(b.amount)}</span>
                        </div>
                        <div class="pos-detail">
                            <span class="pos-detail-label">BTC Entry</span>
                            <span class="pos-detail-value">$${fmtPrice(b.btc_price_at_entry)}</span>
                        </div>
                        <div class="pos-detail">
                            <span class="pos-detail-label">Duration</span>
                            <span class="pos-detail-value">${mins}:${secs.toString().padStart(2, "0")}</span>
                        </div>
                        <div class="pos-detail">
                            <span class="pos-detail-label">Status</span>
                            <span class="pos-detail-value" style="color: var(--blue)">${b.status}</span>
                        </div>
                    </div>`;
            })
            .join("");
    }

    function renderTradeHistory() {
        const bets = state.trading.recent_bets;
        if (!bets || bets.length === 0) {
            el.tradeHistory.innerHTML = '<div class="empty-state">No trades yet</div>';
            return;
        }

        el.tradeHistory.innerHTML = bets
            .slice()
            .reverse()
            .map((b) => {
                const statusCls = b.status === "WON" ? "won" : b.status === "LOST" ? "lost" : "open";
                const pnlCls = b.pnl > 0 ? "positive" : b.pnl < 0 ? "negative" : "";
                const t = new Date(b.entry_time * 1000);
                const timeStr = t.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

                return `
                    <div class="trade-item ${statusCls}">
                        <span class="trade-id">${escapeHtml(b.id)}</span>
                        <span class="trade-side ${b.side.toLowerCase()}">${b.side}</span>
                        <span class="trade-amount">$${fmtMoney(b.amount)}</span>
                        <span class="trade-pnl ${pnlCls}">${b.pnl >= 0 ? '+' : ''}$${fmtMoney(b.pnl)}</span>
                        <span class="trade-status" style="color: var(--${statusCls === 'won' ? 'green' : statusCls === 'lost' ? 'red' : 'blue'})">${b.status}</span>
                        <span class="trade-time">${timeStr}</span>
                    </div>`;
            })
            .join("");
    }

    function renderEventLog() {
        const events = state.events;
        if (!events || events.length === 0) return;

        // Only update if new events arrived
        if (events.length === lastEventCount) return;
        lastEventCount = events.length;

        el.eventLog.innerHTML = events
            .slice(-40)
            .map((e) => {
                const t = new Date(e.time * 1000);
                const ts = t.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
                const detail = e.detail ? `<span class="log-detail">| ${escapeHtml(e.detail)}</span>` : "";
                return `<div class="log-line"><span class="log-time">${ts}</span><span class="log-cat ${e.category}">[${e.category}]</span>${escapeHtml(e.message)} ${detail}</div>`;
            })
            .join("");

        // Auto-scroll
        const logContainer = el.eventLog.parentElement;
        logContainer.scrollTop = logContainer.scrollHeight;
    }

    function renderSignalHistory() {
        const signals = state.signal_history;
        if (!signals || signals.length === 0) return;

        el.signalHistoryBody.innerHTML = signals
            .slice()
            .reverse()
            .map((s) => {
                const t = new Date(s.timestamp * 1000);
                const ts = t.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
                const dirCls = s.direction === "UP" ? "dir-up" : s.direction === "DOWN" ? "dir-down" : "dir-skip";
                const confCls = `conf-${s.confidence.toLowerCase()}`;

                return `<tr>
                    <td>${ts}</td>
                    <td class="${dirCls}">${s.direction}</td>
                    <td class="${confCls}">${s.confidence}</td>
                    <td>$${fmtPrice(s.price_at_signal)}</td>
                    <td class="${s.price_change_pct >= 0 ? 'dir-up' : 'dir-down'}">${s.price_change_pct >= 0 ? '+' : ''}${s.price_change_pct.toFixed(4)}%</td>
                    <td class="${s.cvd_change >= 0 ? 'dir-up' : 'dir-down'}">${s.cvd_change >= 0 ? '+' : ''}${fmtNum(s.cvd_change)}</td>
                    <td class="${s.volume_imbalance >= 0 ? 'dir-up' : 'dir-down'}">${fmtPct(s.volume_imbalance * 100)}</td>
                    <td class="${s.order_book_imbalance >= 0 ? 'dir-up' : 'dir-down'}">${fmtPct(s.order_book_imbalance * 100)}</td>
                    <td>${escapeHtml(s.liquidation_signal)}</td>
                </tr>`;
            })
            .join("");
    }

    function renderMode() {
        const mode = state.bot.mode;
        isLiveMode = mode === "live";

        el.modeLabel.textContent = isLiveMode ? "LIVE" : "PAPER";
        el.modeLabel.className = `mode-label ${isLiveMode ? "live-mode" : ""}`;
        el.toggleTrack.className = `toggle-track ${isLiveMode ? "live" : ""}`;
        el.toggleThumb.className = `toggle-thumb ${isLiveMode ? "live" : ""}`;

        // Show/hide start/stop
        if (state.bot.running) {
            el.btnStop.style.display = "";
            el.btnStart.style.display = "none";
        } else {
            el.btnStop.style.display = "none";
            el.btnStart.style.display = "";
        }
    }

    function renderConfidencePayouts() {
        const cp = state.confidence_payouts;
        if (!cp) return;

        if (cp.HIGH) {
            el.cpHighBet.textContent = `$${fmtMoney(cp.HIGH.bet_size)}`;
            el.cpHighPayout.textContent = `$${fmtMoney(cp.HIGH.expected_payout)}`;
            el.cpHighProfit.textContent = `+$${fmtMoney(cp.HIGH.expected_profit)}`;
        }
        if (cp.MEDIUM) {
            el.cpMedBet.textContent = `$${fmtMoney(cp.MEDIUM.bet_size)}`;
            el.cpMedPayout.textContent = `$${fmtMoney(cp.MEDIUM.expected_payout)}`;
            el.cpMedProfit.textContent = `+$${fmtMoney(cp.MEDIUM.expected_profit)}`;
        }
        if (cp.LOW) {
            el.cpLowBet.textContent = `$${fmtMoney(cp.LOW.bet_size)}`;
            el.cpLowPayout.textContent = `$${fmtMoney(cp.LOW.expected_payout)}`;
            el.cpLowProfit.textContent = `+$${fmtMoney(cp.LOW.expected_profit)}`;
        }
    }

    function renderConfidenceStats() {
        const cs = state.confidence_stats;
        if (!cs) return;

        if (cs.HIGH) {
            el.csHighTrades.textContent = cs.HIGH.trades;
            el.csHighWins.textContent = cs.HIGH.wins;
            el.csHighWinRate.textContent = `${cs.HIGH.win_rate.toFixed(1)}%`;
            colorize(el.csHighWinRate, cs.HIGH.win_rate - 50);
            el.csHighPnl.textContent = `${cs.HIGH.total_pnl >= 0 ? '+' : ''}$${fmtMoney(cs.HIGH.total_pnl)}`;
            colorize(el.csHighPnl, cs.HIGH.total_pnl);
        }
        if (cs.MEDIUM) {
            el.csMedTrades.textContent = cs.MEDIUM.trades;
            el.csMedWins.textContent = cs.MEDIUM.wins;
            el.csMedWinRate.textContent = `${cs.MEDIUM.win_rate.toFixed(1)}%`;
            colorize(el.csMedWinRate, cs.MEDIUM.win_rate - 50);
            el.csMedPnl.textContent = `${cs.MEDIUM.total_pnl >= 0 ? '+' : ''}$${fmtMoney(cs.MEDIUM.total_pnl)}`;
            colorize(el.csMedPnl, cs.MEDIUM.total_pnl);
        }
        if (cs.LOW) {
            el.csLowTrades.textContent = cs.LOW.trades;
            el.csLowWins.textContent = cs.LOW.wins;
            el.csLowWinRate.textContent = `${cs.LOW.win_rate.toFixed(1)}%`;
            colorize(el.csLowWinRate, cs.LOW.win_rate - 50);
            el.csLowPnl.textContent = `${cs.LOW.total_pnl >= 0 ? '+' : ''}$${fmtMoney(cs.LOW.total_pnl)}`;
            colorize(el.csLowPnl, cs.LOW.total_pnl);
        }
    }

    // ═══════ EVENTS ═══════

    function bindEvents() {
        // Mode toggle
        $("#modeToggle").addEventListener("click", () => {
            if (!isLiveMode) {
                // Switching to LIVE — show confirmation
                showConfirmModal(
                    "⚠ SWITCH TO LIVE MODE",
                    "You are about to switch to LIVE trading. Real money will be used. This action requires Polymarket API keys to be configured. Are you sure?",
                    () => send("toggle_mode")
                );
            } else {
                send("toggle_mode");
            }
        });

        // Stop/Start
        el.btnStop.addEventListener("click", () => send("stop_bot"));
        el.btnStart.addEventListener("click", () => send("start_bot"));

        // Apply Config
        el.btnApplyConfig.addEventListener("click", () => {
            const config = {
                bet_size: parseFloat(el.cfgBetSize.value),
                max_daily_loss_pct: parseFloat(el.cfgMaxLoss.value),
                max_concurrent_bets: parseInt(el.cfgMaxBets.value),
                volume_imbalance_threshold: parseFloat(el.cfgVolThresh.value),
                liquidation_cascade_threshold: parseFloat(el.cfgLiqThresh.value),
                analysis_window_seconds: parseInt(el.cfgAnalysis.value),
                payout_rate: parseFloat(el.cfgPayoutRate.value),
                confidence_multiplier_high: parseFloat(el.cfgMultHigh.value),
                confidence_multiplier_medium: parseFloat(el.cfgMultMed.value),
                confidence_multiplier_low: parseFloat(el.cfgMultLow.value),
            };
            send("update_config", config);
        });

        // Reset daily
        el.btnResetDaily.addEventListener("click", () => {
            send("reset_daily");
        });

        // Clear log
        el.btnClearLog.addEventListener("click", () => {
            el.eventLog.innerHTML = '<div class="log-line dim">[SYSTEM] Log cleared</div>';
            lastEventCount = 0;
        });

        // Sync config values when state arrives
        // (only once on first load or mode change)
    }

    function syncConfigInputs() {
        if (!state) return;
        const cfg = state.config;
        el.cfgBetSize.value = cfg.bet_size;
        el.cfgMaxLoss.value = cfg.max_daily_loss_pct;
        el.cfgMaxBets.value = cfg.max_concurrent_bets;
        el.cfgVolThresh.value = cfg.volume_imbalance_threshold;
        el.cfgLiqThresh.value = cfg.liquidation_cascade_threshold;
        el.cfgAnalysis.value = cfg.analysis_window_seconds;
        if (cfg.payout_rate !== undefined) el.cfgPayoutRate.value = cfg.payout_rate;
        if (cfg.confidence_multiplier_high !== undefined) el.cfgMultHigh.value = cfg.confidence_multiplier_high;
        if (cfg.confidence_multiplier_medium !== undefined) el.cfgMultMed.value = cfg.confidence_multiplier_medium;
        if (cfg.confidence_multiplier_low !== undefined) el.cfgMultLow.value = cfg.confidence_multiplier_low;
    }

    // ═══════ MODAL ═══════

    function showConfirmModal(title, text, onConfirm) {
        const overlay = document.createElement("div");
        overlay.className = "modal-overlay";
        overlay.innerHTML = `
            <div class="modal-box">
                <div class="modal-title">${escapeHtml(title)}</div>
                <div class="modal-text">${escapeHtml(text)}</div>
                <div class="modal-actions">
                    <button class="btn btn-ghost" id="modalCancel">CANCEL</button>
                    <button class="btn btn-danger" id="modalConfirm">CONFIRM</button>
                </div>
            </div>`;
        document.body.appendChild(overlay);

        overlay.querySelector("#modalCancel").addEventListener("click", () => overlay.remove());
        overlay.querySelector("#modalConfirm").addEventListener("click", () => {
            onConfirm();
            overlay.remove();
        });
        overlay.addEventListener("click", (e) => {
            if (e.target === overlay) overlay.remove();
        });
    }

    // ═══════ HELPERS ═══════

    function fmtPrice(v) {
        if (!v || v === 0) return "—";
        return v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }

    function fmtMoney(v) {
        return Math.abs(v).toFixed(2);
    }

    function fmtNum(v) {
        if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(2) + "M";
        if (Math.abs(v) >= 1e3) return (v / 1e3).toFixed(1) + "K";
        return v.toFixed(0);
    }

    function fmtCompact(v) {
        if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(2) + "M";
        if (Math.abs(v) >= 1e3) return (v / 1e3).toFixed(1) + "K";
        return v.toFixed(0);
    }

    function fmtPct(v) {
        return `${v >= 0 ? '+' : ''}${v.toFixed(2)}%`;
    }

    function colorize(el, value) {
        el.classList.remove("green", "red");
        if (value > 0) el.classList.add("green");
        else if (value < 0) el.classList.add("red");
    }

    function escapeHtml(str) {
        if (!str) return "";
        const div = document.createElement("div");
        div.textContent = str;
        return div.innerHTML;
    }

    function addLocalLog(cat, msg) {
        const t = new Date();
        const ts = t.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
        const line = document.createElement("div");
        line.className = "log-line";
        line.innerHTML = `<span class="log-time">${ts}</span><span class="log-cat ${cat}">[${cat}]</span>${escapeHtml(msg)}`;
        el.eventLog.appendChild(line);
        el.eventLog.parentElement.scrollTop = el.eventLog.parentElement.scrollHeight;
    }

    // ── Clock ──
    function updateClock() {
        const now = new Date();
        el.clock.textContent = now.toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
            hour12: false,
        });
    }

    // ═══════ INIT ═══════

    function init() {
        updateClock();
        setInterval(updateClock, 1000);

        bindEvents();
        connect();

        // Sync config on first data
        let configSynced = false;
        const origRender = render;
        // Use interval to check for first state
        const syncInterval = setInterval(() => {
            if (state && !configSynced) {
                syncConfigInputs();
                configSynced = true;
                clearInterval(syncInterval);
            }
        }, 500);
    }

    // Wait for DOM
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
