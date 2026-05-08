# Intraday Algorithmic Trading System — Master Plan v3
*₹2 Lakh Capital | NSE + BSE | Nifty 500 | Python | Timothy Masters Principles*
*Incorporates full algorithmic audit — all critical and important gaps resolved*

---

## System Constraints

| Item | Detail |
|---|---|
| Capital | ₹2,00,000 |
| Universe | Nifty 500 → filtered to ~150–175 liquid stocks |
| Exchanges | NSE primary, BSE for data quality cross-check |
| Timeframe | 5-min signals, 15-min regime filter, 1-min execution |
| Horizon | Intraday only — all positions closed by 3:13 PM |
| Derivatives | Pure equity, F&O out of scope |
| Direction | Long and short |
| Historical data | Angel One SmartAPI (free, 1–2 years 5-min) for backtesting |
| Live execution | Angel One SmartAPI (free) |
| Language | Python 3.11+ |
| Machine | 16GB RAM — sufficient for 175 stocks × 5-min × 2 years |

### Data Source Reality Check (Most Important Constraint)
Angel One SmartAPI is used for both historical data and live execution. It provides 1–2 years of 5-min historical data (sufficient for backtesting) and a full order execution API at no cost beyond the trading account. A single unified broker layer simplifies the architecture significantly.

### Capital Math at ₹2L
```
Position size:    ₹50,000–80,000 per trade (25–40% of capital)
Max positions:    2 concurrent (never use full leverage early)
Risk per trade:   ₹1,000–2,000 (0.5–1% of capital)
Stop-loss:        1.5% from entry (long); 1.0% (short — tighter due to circuit risk)
Round-trip cost:  ~₹40 flat brokerage + STT + exchange = ~0.07% per trade
Break-even move:  0.10% minimum just to cover costs
Daily loss halt:  ₹4,000 (2% of capital) — hard portfolio-level stop
```

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│  DATA LAYER                                                      │
│  Angel One SmartAPI  → Historical 5-min (1-2 yrs, backtesting)  │
│  NSE Bhavcopy (free) → Daily official prices, circuit limits     │
│  India VIX (NSE)     → Volatility regime, position sizing input  │
│  Gift Nifty feed     → Pre-market gap signal                     │
│  Angel One WebSocket → Live ticks (execution session)          │
│  Event calendar DB   → RBI/Budget/Expiry/Earnings tags           │
└──────────────────────────────┬───────────────────────────────────┘
                               ↓
┌──────────────────────────────────────────────────────────────────┐
│  DATA QUALITY LAYER  (new — runs before every backtest)         │
│  Audit pass | Circuit candle detection | Corporate action check  │
│  Bhavcopy reconciliation | Hypothesis registry                   │
└──────────────────────────────┬───────────────────────────────────┘
                               ↓
┌──────────────────────────────────────────────────────────────────┐
│  VALIDATION ENGINE  (Masters core)                              │
│  Permutation tests | Walk-forward (expiry-aware) | Monte Carlo  │
│  Benchmark-relative | MAE/MFE | Slippage budget | Trial tracker │
└──────────────────────────────┬───────────────────────────────────┘
                               ↓
┌──────────────────────────────────────────────────────────────────┐
│  STRATEGY LIBRARY                                               │
│  15–20 intraday strategies | Robustness surface per strategy    │
│  Circuit-aware signals | Long/short reported separately          │
└──────────────────────────────┬───────────────────────────────────┘
                               ↓
┌──────────────────────────────────────────────────────────────────┐
│  CLI + MORNING REPORT                                           │
│  India VIX sizing scalar | Gift Nifty gap | Event flag          │
│  Portfolio beta | Correlation check | Order type spec           │
│  Portfolio-level loss halt | Daily P&L circuit breaker          │
└──────────────────────────────┬───────────────────────────────────┘
                               ↓
        ┌──────────────┬───────────────┬────────────────┐
        │ LLM Layer    │  ML/DL Layer  │   Web UI       │
        │ (Phase 5)    │  (Phase 6)    │  (Phase 7)     │
        └──────────────┴───────────────┴────────────────┘
                               ↓
┌──────────────────────────────────────────────────────────────────┐
│  EXECUTION ENGINE  (paper → staged live)                        │
│  Order type logic | Partial fill rules | Safety-net orders      │
│  WebSocket reconnection | Heartbeat | EOD reconciliation        │
│  Telegram alerts | Auto square-off 3:13 PM                      │
└──────────────────────────────────────────────────────────────────┘
```

---

## Phase 0: Prerequisites & Setup
**Duration**: 1–2 weeks
**Deliverable**: All accounts open, APIs authenticated, authentication automation solved, alerting ready. Nothing else can start until this is done.

### 0.1 Accounts to Open
1. **Angel One account** — single account for both historical data and live execution. SmartAPI is free with no monthly API fee.
2. **Upstox account** (optional) — free. Backup historical data source if Angel One has gaps on specific symbols.

### 0.2 Solving the Daily Re-Authentication Problem *(Critical — solve in Phase 0)*
Angel One SmartAPI access tokens also expire daily and require TOTP 2FA to renew. This must be solved in Phase 0.

**Option A — Automated TOTP (recommended)**:
```python
import pyotp
import keyring  # OS-level secure storage

# Store TOTP secret securely (once, at setup)
keyring.set_password("angelone", "totp_secret", "YOUR_TOTP_SECRET")

def get_angelone_session():
    totp_secret = keyring.get_password("angelone", "totp_secret")
    totp = pyotp.TOTP(totp_secret).now()
    # SmartAPI login with TOTP
    smartapi = SmartConnect(api_key=API_KEY)
    session = smartapi.generateSession(client_code=CLIENT_CODE,
                                       password=PIN,
                                       totp=totp)
    return session
```

**Option B — Manual morning login** (simpler, acceptable):
- Run `trade auth` at 8:45 AM before market. Takes 30 seconds.
- Access token stored in a session file, valid for the day.
- The `trade auth` command is the first step in the morning routine.

Decide on Option A or B in Phase 0. Do not discover this in Phase 8.

### 0.3 Telegram Bot for Alerts *(Set up now — used from Phase 4 onwards)*
```python
# Create bot via @BotFather, get token
TELEGRAM_TOKEN = "your_bot_token"
CHAT_ID = "your_chat_id"

def alert(message: str, level: str = "INFO"):
    emoji = {"INFO": "ℹ️", "TRADE": "📈", "STOP": "🛑", "WARN": "⚠️", "CRITICAL": "🚨"}
    requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                  json={"chat_id": CHAT_ID, "text": f"{emoji[level]} {message}"})
```

Alerts sent for: new trade entered, stop hit, target hit, EOD square-off, daily loss limit hit, WebSocket outage, auth failure, data quality warning.

### 0.4 Dev Environment
```bash
pip install smartapi-python pyotp keyring
pip install duckdb pandas numpy scipy statsmodels vectorbt
pip install click fastapi schedule requests python-telegram-bot
```

### 0.5 Phase 0 Exit Criteria
- `trade auth` command authenticates with Angel One SmartAPI
- Can pull 6 months of 5-min RELIANCE data from Angel One
- Telegram alert delivered successfully on test message
- TOTP strategy decided and implemented

---

## Phase 1: Data Foundation
**Duration**: 2–3 weeks
**Deliverable**: Clean, audited, tagged intraday data for ~175 stocks. Partitioned. Event calendar populated. Data quality layer running.

### 1.1 Timeframe Strategy

| Timeframe | Bars/day | Bars/year per stock | Role |
|---|---|---|---|
| 1-min | ~375 | ~94,000 | Execution timing only — not used for signals |
| **5-min** | **~75** | **~18,750** | **Primary signal timeframe** |
| **15-min** | **~25** | **~6,250** | **Trend/regime filter** |
| 60-min | ~6 | ~1,500 | Higher-timeframe context |
| Daily | 1 | ~250 | Universe selection, India VIX, longer context |

### 1.2 Universe Construction
```python
universe_filters = {
    "index": "nifty500",
    "min_avg_daily_value_inr": 10_00_00_000,   # ₹10 crore/day — liquidity floor
    "min_listing_years": 3,
    "price_min": 50,                            # Exclude penny stocks
    "exclude_under_surveillance": True,
    "exclude_asm_gsm_stocks": True,             # ASM/GSM lists — circuit risk
}
# Expected: 150–175 qualifying stocks
```

NSE is the primary exchange. BSE data pulled only as a daily quality cross-check via bhavcopy — not as a separate signal universe.

### 1.3 Data Partitioning — Done Once, Immutable
```
Total history: ~2.5 years of 5-min (Jan 2022 – present, from Angel One)

|──────────── IS 60% ────────────|── Val 20% ──|──── OOS 20% ──── |
  Jan 2022 – Jun 2023              Jul–Dec 2023   Jan 2024 – now

OOS partition → separate read-only DuckDB file.
Any code that touches OOS triggers a logged WARNING and requires explicit confirmation.
```

### 1.4 Data Quality Audit Layer *(New — runs before every backtest, not just once)*

Masters would flag this before anything else. Indian retail intraday data from Angel One is not reliably clean. This audit runs automatically on every symbol before it enters any backtest.

```python
class DataQualityAuditor:
    def audit(self, df: pd.DataFrame, symbol: str) -> QualityReport:
        checks = {
            # Market hours: no bars outside 9:15–15:30
            "no_outside_hours_bars": self._check_hours(df),

            # Corporate actions: detect unadjusted price jumps > 15% overnight
            "no_unadjusted_corp_actions": self._check_corp_action_jumps(df),

            # Circuit candles: zero-spread sustained bars indicate circuit halt
            # These should be flagged, not treated as normal candles
            "circuit_candles_flagged": self._flag_circuit_candles(df),

            # Session completeness: count expected bars per session vs actual
            "session_completeness_pct": self._check_session_completeness(df),

            # Flat candle runs: >10 consecutive identical OHLC → data gap
            "no_flat_runs": self._check_flat_runs(df),

            # Volume zero bars: flag, do not exclude (may be valid thin periods)
            "zero_volume_bars_pct": self._check_zero_volume(df),

            # Bhavcopy reconciliation: daily close matches NSE bhavcopy
            "bhavcopy_close_match": self._reconcile_with_bhavcopy(df, symbol),
        }
        # Fail threshold: if session_completeness < 95% or unadjusted jumps found → EXCLUDE
        return QualityReport(symbol=symbol, checks=checks)
```

Symbols failing the audit are excluded from all backtests and flagged in the universe report.

### 1.5 NSE Closing Price — Official Source
NSE uses a call auction (3:00–3:15 PM) to compute the official closing price (VWAP of that window). The last traded price at 3:29 PM is not the closing price and can differ by 0.5–1% on volatile days.

**Fix**: Download NSE bhavcopy daily (~6 PM, free). Use bhavcopy closing price for all daily-level calculations and as the reconciliation benchmark.

```bash
# Daily job at 6 PM
trade bhavcopy sync --date today
# Downloads NSE equity bhavcopy
# Updates: official close, delivery volume, circuit limits, ASM/GSM status
```

### 1.6 Date Tagging — All Dates Classified *(Critical for expiry-aware walk-forward)*

Every trading date gets tagged in the database. This is foundational for Phase 2's expiry-aware validation.

```python
date_tags = {
    "is_fo_weekly_expiry": True,      # Every Thursday
    "is_fo_monthly_expiry": True,     # Last Thursday of month
    "is_rbi_mpc_day": True,           # RBI policy announcement days (bi-monthly)
    "is_budget_day": True,            # Union Budget (Feb 1)
    "is_election_result_day": True,   # General/state election result days
    "is_earnings_day": True,          # Per-stock: quarterly earnings announcement
    "is_holiday": False,              # Exchange holiday
    "market_regime": "normal",        # normal / event / expiry (derived)
}
```

Source: NSE holiday calendar (free), F&O expiry schedule (fixed pattern), RBI calendar (published annually), earnings dates (from NSE corporate action data).

### 1.7 India VIX Historical Data

Pull India VIX daily series alongside price data. Stored in the same DuckDB database.

```python
# DuckDB schema addition
CREATE TABLE india_vix (
    date DATE PRIMARY KEY,
    vix_open DOUBLE,
    vix_close DOUBLE,
    vix_high DOUBLE,
    vix_low DOUBLE
);

# Volatility regime classification (used in Phase 4 position sizing)
def classify_vix_regime(vix: float) -> str:
    if vix < 13:   return "low"       # Full position size
    if vix < 18:   return "normal"    # 75% size
    if vix < 25:   return "elevated"  # 50% size
    return "extreme"                   # 25% size
```

### 1.8 Hypothesis Status Registry *(Tracks all strategies across their lifecycle)*

```python
# Every strategy must be in this registry before it can be tested
hypothesis_registry = {
    "ORB_15": {
        "status": "VALIDATED",          # HYPOTHESIS|TESTING|VALIDATED|DEPLOYED|DEPRECATED|REJECTED
        "theoretical_basis": "First 15-min defines day range; breakouts follow through due to momentum cascade",
        "date_added": "2024-01-15",
        "trials_run": 23,
        "rejection_reason": None,
        "validation_date": "2024-02-10",
        "oos_sharpe": 1.42,
    },
    "VWAP_REV": {
        "status": "TESTING",
        "theoretical_basis": "VWAP is institutional benchmark; >1.5σ deviation statistically reverts",
        "date_added": "2024-01-20",
        "trials_run": 7,
        ...
    }
}
```

Any strategy not in the registry cannot run. Any rejection must include a reason. This is the multiple comparisons tracker made explicit and durable.

### 1.9 Phase 1 Exit Criteria
- `data fetch --universe filtered_nifty500 --interval 5min` populates DuckDB for all 175 stocks
- Every symbol has a quality audit report — failing symbols excluded
- All dates tagged: expiry / event / normal
- India VIX series loaded and regime-classified
- NSE bhavcopy daily sync job running at 6 PM
- Hypothesis registry initialized with all planned strategies

---

## Phase 2: Statistical Validation Framework
**Duration**: 2–3 weeks
**Deliverable**: A validation engine that produces statistically honest, benchmark-relative, MAE/MFE-enriched reports. The heart of the system.

### 2.1 Complete Metrics Suite

**Standard metrics** (unchanged from v2):
CAGR, Sharpe, Sortino, Max Drawdown, Profit Factor, Win Rate, Avg Win/Loss, Expectancy, Number of Trades

**New additions from audit**:

```python
@dataclass
class ValidationMetrics:
    # Standard
    cagr: float
    sharpe: float
    sortino: float
    max_drawdown: float
    profit_factor: float
    win_rate: float
    avg_win_loss_ratio: float
    trade_count: int

    # Added: Calmar ratio
    calmar: float          # = CAGR / abs(max_drawdown). Target > 1.0

    # Added: Benchmark-relative
    benchmark_cagr: float          # Nifty 50 CAGR same period
    alpha: float                    # strategy CAGR - benchmark CAGR
    information_ratio: float        # alpha / tracking_error
    pct_windows_beat_benchmark: float  # Walk-forward windows where alpha > 0

    # Added: MAE/MFE
    mae_p50: float         # Median max adverse excursion (% from entry)
    mae_p90: float         # 90th percentile MAE — sets realistic stop level
    mfe_p50: float         # Median max favorable excursion
    mfe_p90: float         # 90th percentile MFE — sets realistic target level
    mae_mfe_ratio: float   # MFE/MAE — above 2.0 is healthy

    # Added: Time-in-trade
    avg_duration_minutes: float
    pct_resolved_30min: float
    pct_resolved_60min: float
    pct_resolved_90min: float
    forced_squareoff_rate: float   # % trades hitting 3:13 PM exit

    # Added: Slippage budget
    max_tolerable_slippage_pct: float  # (mean_profit - min_acceptable) / 2
    # If live slippage exceeds this, strategy is unviable in live trading

    # Intraday
    time_of_day_sharpe: dict      # {hour: sharpe} — which hours drive returns
    net_profit_after_costs: float  # gross profit minus all transaction costs

    # Short vs long split
    long_sharpe: float
    short_sharpe: float
    long_win_rate: float
    short_win_rate: float
```

### 2.2 MAE/MFE Analysis *(New — critical for stop and target design)*

```python
def compute_mae_mfe(trades: list[Trade], prices_1min: pd.DataFrame) -> MAEMFEResult:
    """
    For each trade, use 1-min data to find:
    - MAE: worst point reached against the trade before it closed
    - MFE: best point reached in favor of the trade before it closed
    """
    for trade in trades:
        bars = prices_1min.loc[trade.entry_time:trade.exit_time]
        if trade.direction == "LONG":
            trade.mae = (trade.entry_price - bars["low"].min()) / trade.entry_price
            trade.mfe = (bars["high"].max() - trade.entry_price) / trade.entry_price
        else:
            trade.mae = (bars["high"].max() - trade.entry_price) / trade.entry_price
            trade.mfe = (trade.entry_price - bars["low"].min()) / trade.entry_price

    # Key output: the MAE p90 tells you where to set the stop
    # If p90 MAE for winning trades is 0.8%, a 1.5% stop keeps 90% of winners alive
    # If MFE p50 is 1.2% but you're targeting 2.5%, you're rarely hitting targets
```

The MAE/MFE chart is included in every strategy validation report. Stop and target parameters are informed by actual MAE/MFE distributions, not convention.

### 2.3 Permutation Testing — Intraday Correct Method

Shuffle entire trading days (not individual bars). This preserves intraday autocorrelation within a session while destroying cross-day predictability. Shuffle returns (not prices) to preserve the return distribution.

```python
def permutation_test_intraday(strategy, data, n_permutations=1000):
    real_result = run_strategy(strategy, data)
    null_distribution = []

    # Get list of unique trading dates in IS partition
    dates = data["date"].unique()

    for _ in range(n_permutations):
        # Shuffle entire days: preserve intra-day structure, destroy cross-day signal
        shuffled_dates = np.random.permutation(dates)
        date_map = dict(zip(dates, shuffled_dates))
        shuffled_data = data.copy()
        shuffled_data["date"] = shuffled_data["date"].map(date_map)
        shuffled_data = shuffled_data.sort_values(["date", "time"])

        null_result = run_strategy(strategy, shuffled_data)
        null_distribution.append(null_result.sharpe)

    p_value = np.mean([n >= real_result.sharpe for n in null_distribution])
    return PermutationResult(real=real_result, null=null_distribution, p_value=p_value)
```

### 2.4 Walk-Forward — Expiry-Aware *(New)*

Standard walk-forward runs as before (12-month train, 3-month test, 1-month step). **Addition**: each walk-forward window also reports results split by day type.

```python
def walk_forward_with_day_split(strategy, data):
    windows = generate_rolling_windows(data, train_months=12, test_months=3, step_months=1)
    results = []
    for window in windows:
        oos_data = window.test_data
        result = WalkForwardWindowResult(
            overall=run_strategy(strategy, oos_data),
            # Separately on expiry vs non-expiry days in the OOS window
            expiry_days=run_strategy(strategy, oos_data[oos_data["is_fo_expiry"]]),
            non_expiry_days=run_strategy(strategy, oos_data[~oos_data["is_fo_expiry"]]),
        )
        results.append(result)

    # A strategy that only works on non-expiry days is still usable — you just
    # skip expiry days. But you need to know this before deploying.
    return WalkForwardReport(windows=results)
```

### 2.5 Benchmark-Relative Testing *(New)*

Nifty 50 total return index (or Nifty BeES ETF as a proxy) is the benchmark. Every validation report includes:

```python
def compute_benchmark_metrics(strategy_returns, benchmark_returns):
    alpha = strategy_returns.mean() - benchmark_returns.mean()
    tracking_error = (strategy_returns - benchmark_returns).std()
    information_ratio = alpha / tracking_error if tracking_error > 0 else 0
    return BenchmarkMetrics(alpha=alpha * 252,   # annualized
                            information_ratio=information_ratio,
                            pct_days_outperforming=(strategy_returns > benchmark_returns).mean())
```

A strategy with negative alpha (underperforms Nifty 50) on a risk-adjusted basis after costs is rejected regardless of absolute Sharpe.

### 2.6 Slippage Budget Per Strategy *(New)*

```python
def compute_slippage_budget(trades: list[Trade]) -> float:
    """
    Max tolerable slippage = (mean profit per trade - minimum acceptable profit) / 2
    Minimum acceptable profit = transaction costs × 2 (need to at least 2× cover costs)
    """
    mean_profit = np.mean([t.pnl_pct for t in trades])
    min_acceptable = ROUND_TRIP_COST_PCT * 2   # ~0.14%
    return (mean_profit - min_acceptable) / 2

# In live trading: track actual_fill_price vs signal_bar_close_price per trade
# If rolling 20-trade avg slippage > slippage_budget → flag strategy for review
```

### 2.7 Multiple Comparisons Trial Tracker — Unchanged but Enforced

```python
class TrialTracker:
    # Singleton — persists to disk across sessions
    def log(self, strategy_id, stock, params, metrics):
        # Every test run — including exploratory runs — is logged
        self.db.execute("INSERT INTO trials VALUES (...)")

    @property
    def adjusted_p_threshold(self):
        return 0.05 / self.total_trials  # Bonferroni correction

    # Shown on every output — never hidden
```

### 2.8 Complete Validation Report

```
═══════════════════════════════════════════════════════════════════════
Strategy: ORB_15 | Stock: HDFCBANK | Direction: BOTH | Params: {or_min: 15}
═══════════════════════════════════════════════════════════════════════
RETURNS
  CAGR:          21.4%   Benchmark (Nifty50): 13.2%   Alpha: +8.2% ✓
  Sharpe:         1.61   Sortino:    2.04              IR:     0.82 ✓
  Calmar:         1.47   (CAGR/MaxDD — target >1.0) ✓
  Max Drawdown: -14.6%   Avg DD duration: 4.3 days

DIRECTION SPLIT
  Long  → Sharpe: 1.72 | Win rate: 58% | ✓ Deploy long signals
  Short → Sharpe: 0.94 | Win rate: 52% | ⚠ Short edge weaker — monitor

MAE / MFE ANALYSIS (1-min precision)
  MAE p50: 0.41%   MAE p90: 0.79%   → Suggested stop: 1.0%  (covers p90 MAE)
  MFE p50: 1.12%   MFE p90: 2.31%   → Suggested target: 1.8% (between p50 and p90)
  MFE/MAE ratio: 2.73 ✓ (healthy — winners run further than losers)

TIME IN TRADE
  Avg duration: 47 min   Within 30min: 38%   60min: 71%   90min: 88%
  Forced square-off: 4%  → Late entries (post 12:30 PM) cause these

COSTS & SLIPPAGE
  Gross profit/trade: 0.91%   Net after costs: 0.84%   Slippage budget: 0.35%
  If live avg slippage exceeds 0.35%, strategy is unviable

WALK-FORWARD (12mo train / 3mo test / 1mo step)
  Windows: 7 total | Profitable: 5/7 (71%) ✓
  Expiry days:     Sharpe 1.21 ⚠ (weaker — reduce to 50% size on expiry days)
  Non-expiry days: Sharpe 1.84 ✓

BENCHMARK-RELATIVE
  % WF windows beating Nifty: 71% ✓
  Information ratio: 0.82 ✓

PERMUTATION TEST
  Real Sharpe: 1.61   Permutation p-value: 0.009
  Trial count: 31     Adjusted threshold:  0.0016
  RESULT: FAILS multiple comparisons correction ✗
  → 31 trials is too many. Confirm with fewer trials on held-out subset.

PARAMETER ROBUSTNESS SURFACE
  or_min:  10   12   15   17   20   25
  Sharpe: 1.21 1.38 1.61 1.55 1.44 1.18
  Peak is wide and smooth ✓ (not a single-value spike)

OVERALL VERDICT: CONDITIONALLY PASS (permutation fails — reduce trial count)
═══════════════════════════════════════════════════════════════════════
```

---

## Phase 3: Strategy Library
**Duration**: 3–4 weeks
**Deliverable**: 15–20 intraday strategies — each with parameter robustness surface, circuit filter awareness, and separate long/short performance tracking.

### 3.1 Strategy Selection Principles
- Every strategy must have a theoretical justification before entering the registry
- Structural strategies first (ORB, VWAP) — they exist because of how markets are microstructurally built
- Simple rules before complex rules — complexity is a liability unless it clearly earns its keep
- Circuit-aware: every signal generator checks whether the stock is near a circuit limit before firing

### 3.2 Strategy Candidates

| # | Strategy | Type | Parameters | Theoretical Basis |
|---|---|---|---|---|
| 1 | **Opening Range Breakout (ORB)** | Momentum | or_minutes {15,30,60}, atr_mult | First N minutes define day's range; breakout → momentum cascade |
| 2 | **VWAP mean reversion** | Mean-rev | vwap_std_bands, hold_bars | VWAP is institutional benchmark; >1.5σ deviation reverts |
| 3 | **VWAP momentum** | Momentum | vwap_cross_confirm, vol_filter | Price crossing VWAP with volume confirms direction |
| 4 | **Gap and go** | Momentum | gap_pct_threshold, or_confirm | Large gaps continue due to overnight positioning momentum |
| 5 | **Gap fill** | Mean-rev | gap_pct_threshold, fill_target | Small gaps fill as intraday traders fade the move |
| 6 | **Volatility-scaled momentum** | Momentum | lookback, vol_window | ATR-normalized momentum; comparable across stocks |
| 7 | **Intraday high-low breakout** | Momentum | channel_window_bars, atr_filter | Donchian on intraday bars; volume-confirmed |
| 8 | **First 30-min range** | Support/Res | range_mult | 9:15–9:45 range acts as strong S/R for remainder of day |
| 9 | **Volume price spike** | Momentum | vol_mult, price_move_pct | Unusual volume + move signals institutional entry |
| 10 | **Relative strength intraday** | Cross-sec | lookback_bars, sector_filter | Stock outperforming Nifty 50 on same-session basis → follow |
| 11 | **Bollinger squeeze breakout** | Volatility | bb_window, squeeze_def | Volatility contraction → expansion; squeeze breakout |
| 12 | **Time-of-day momentum** | Calendar | hour, direction_prior | Certain hours have structural biases; test per stock |
| 13 | **Nifty trend filter overlay** | Macro | nifty_direction | Long only when Nifty trending up; short only when down |
| 14 | **ADX trend strength filter** | Filter | adx_threshold, adx_window | Only take momentum trades when ADX confirms trend strength |
| 15 | **Equity curve regime (meta)** | Meta | ec_ma_window | Reduce size when system's own equity curve below its MA |

### 3.3 Parameter Robustness Surface *(New — required for every strategy)*

For every strategy parameter being optimized, generate the full surface. Only strategies with a wide, smooth peak pass.

```python
def compute_robustness_surface(strategy, data, param_grid):
    results = {}
    for param_value in param_grid:
        metrics = run_validation(strategy, data, {strategy.primary_param: param_value})
        results[param_value] = metrics.sharpe

    # Robustness score = width of region where Sharpe > 0.8
    robust_region = [v for v, s in results.items() if s > 0.8]
    robustness_score = len(robust_region) / len(param_grid)  # 0–1

    # Fail if peak is isolated (robustness_score < 0.3)
    # Pass if performance is stable across a wide range (robustness_score > 0.5)
    return RobustnessSurface(values=results, score=robustness_score)
```

Example for ORB:
```
or_minutes:   10    12    15    17    20    25    30    45    60
Sharpe:       1.21  1.38  1.61  1.55  1.44  1.31  1.18  0.94  0.71
                         ↑ best param
Robustness score: 0.67 — wide peak — PASS
```

vs a data-mined strategy:
```
window:   14   15   16   17   18   19   20   21   22
Sharpe:  0.41 0.48 0.39 0.51 1.72 0.44 0.37 0.41 0.39
                              ↑ spike only at 18
Robustness score: 0.11 — single spike — REJECT
```

### 3.4 Circuit Filter Awareness in Signal Generators *(New)*

Every signal generator checks circuit proximity before firing. This is non-negotiable for short positions.

```python
def check_circuit_safety(symbol: str, direction: str, 
                          current_price: float, bhavcopy: dict) -> bool:
    upper_circuit = bhavcopy[symbol]["upper_circuit_limit"]
    lower_circuit = bhavcopy[symbol]["lower_circuit_limit"]

    if direction == "SHORT":
        # If price is within 3% of upper circuit, do NOT short
        # Getting stuck in an upper circuit with a short position is catastrophic
        proximity_to_upper = (upper_circuit - current_price) / current_price
        if proximity_to_upper < 0.03:
            log(f"SHORT blocked: {symbol} within 3% of upper circuit")
            return False

    if direction == "LONG":
        # If price is within 3% of lower circuit, do NOT go long
        # Cannot exit if stock hits lower circuit
        proximity_to_lower = (current_price - lower_circuit) / current_price
        if proximity_to_lower < 0.03:
            log(f"LONG blocked: {symbol} within 3% of lower circuit")
            return False

    return True
```

### 3.5 Long vs Short Performance Reported Separately

All validation reports include separate Sharpe, win rate, and MAE/MFE for long and short trades. A strategy may be deployed long-only if the short edge is insufficient. The walk-forward report shows this clearly per window.

### 3.6 Strategy-Stock Random Assignment
```python
# Prevent overfitting: each strategy tests only ~20 of 175 stocks
# Fixed seed ensures reproducibility and prevents re-testing after peeking at results
assignment = random_assign(
    strategies=15, universe=175,
    stocks_per_strategy=20,
    seed=42
)
# Total pairs: 300 (15 × 20) — manageable, honest
```

---

## Phase 4: CLI + Testing Pipeline + Morning Report
**Duration**: 2–3 weeks
**Deliverable**: Full `trade` CLI with regime-aware morning report, VIX-scaled position sizing, Gift Nifty gap signal, event calendar, portfolio beta, and portfolio-level risk controls.

### 4.1 CLI Commands
```bash
trade auth                          # Morning Angel One re-auth (if Option B)
trade scan --universe nifty500      # Overnight full universe scan
trade find --sector banking --top 5 # Find best setups for tomorrow
trade test --strategy orb --stock HDFCBANK --optimize  # Full validation run
trade morning                       # Generate morning report
trade ask "HDFCBANK ORB setup valid at 10:30 AM?"  # LLM-assisted query
trade status                        # Current open positions + P&L
trade results --passed-only         # All validated strategy-stock pairs
```

### 4.2 Morning Report — Full Specification

Generated at 8:00 AM. Includes all Phase 4 audit additions.

```
══════════════════════════════════════════════════════════════════════
MORNING REPORT — Thursday, 15 Jan 2025
Capital: ₹2,00,000 | Max positions: 2 | Session: Normal
══════════════════════════════════════════════════════════════════════

⚠ TODAY IS F&O WEEKLY EXPIRY (Thursday)
  Strategies: reduce all position sizes to 50%
  Expected: elevated volatility, distorted intraday patterns

INDIA VIX:    16.4  (Normal regime — 75% of normal position size)
GIFT NIFTY:   -82 pts vs prev close (-0.38%)
  → Gap-down open expected. Activate gap-FILL setups. Suppress gap-and-go.
  → Prefer SHORT bias setups in the first hour.

NIFTY REGIME: Neutral (15-min ADX: 18.2 — no strong trend)
PORTFOLIO BETA (30d): 0.31 ✓ (below 0.4 target — well-hedged)
EQUITY CURVE: System above 20-day MA — normal sizing
DAILY LOSS HALT: Active at ₹4,000 loss (currently ₹0 today)
TRIALS LOGGED: 48 total | Adjusted p-threshold: 0.00104

TODAY'S WATCHLIST
──────────────────────────────────────────────────────────────────────
 1. HDFCBANK | ORB-15 | SHORT bias today (gap-down, banking weak)
    Range after 9:30: watch ₹1,582 (support) and ₹1,618 (resistance)
    Position: ₹48,750 (75% normal × 50% expiry adj) | Stop: 1.0% | Target: 1.8%
    Circuit check: upper ₹1,752 (10.7% away) ✓ Safe to short
    Robustness: HIGH | 30d OOS Sharpe: 1.8 | MAE p90: 0.79%

 2. TCS | VWAP-Rev | Wait for >1.5σ deviation from VWAP after 10:00 AM
    VWAP ~₹3,920 (est.) | ±1.5σ bands: ₹3,981 / ₹3,859
    Position: ₹45,000 (75% VIX × 50% expiry) | Stop: 1.0% | Target: 1.6%
    Circuit check: ✓ Both directions safe
    Robustness: MEDIUM | 30d OOS Sharpe: 1.2

 ⚠ CORRELATION CHECK: HDFCBANK + TCS are in different sectors ✓
   No more than 1 banking stock in the watchlist — sector cap enforced.

CIRCUIT ALERTS: None today (no stocks in universe near circuits)
══════════════════════════════════════════════════════════════════════
```

### 4.3 Position Sizing — VIX-Scaled *(Replaces flat position sizing)*

```python
def calculate_position_size(capital: float,
                             risk_per_trade_pct: float,
                             stop_distance_pct: float,
                             india_vix: float,
                             is_expiry_day: bool,
                             max_position_pct: float = 0.40) -> float:

    # Base position from risk parameters
    risk_amount = capital * risk_per_trade_pct
    base_position = risk_amount / stop_distance_pct

    # VIX scalar
    vix_scalar = {
        "low":      1.00,   # VIX < 13
        "normal":   0.75,   # 13 ≤ VIX < 18
        "elevated": 0.50,   # 18 ≤ VIX < 25
        "extreme":  0.25,   # VIX ≥ 25
    }[classify_vix_regime(india_vix)]

    # Expiry day: reduce by additional 50%
    expiry_scalar = 0.50 if is_expiry_day else 1.00

    # Event day (RBI/Budget/Election): reduce by 50%
    event_scalar = 0.50 if is_event_day() else 1.00

    # Apply scalars (multiplicative)
    adjusted_position = base_position * vix_scalar * expiry_scalar * event_scalar

    # Cap at max_position_pct of capital
    return min(adjusted_position, capital * max_position_pct)
```

### 4.4 Order Type Strategy *(New — previously missing entirely)*

```python
class OrderTypeStrategy:
    """
    Defines which order type to use in every scenario.
    Wrong order types on mid-cap stocks can add 0.3–0.5% slippage vs LIMIT.
    """
    ENTRY = "LIMIT"          # Limit at signal_price + 0.05% buffer
    ENTRY_TIMEOUT = 3        # Cancel if unfilled after 3 candles (15 min at 5-min TF)
    STOP_LOSS = "SL"         # Stop-loss limit (trigger + limit, 2-leg)
    PROFIT_TARGET = "LIMIT"  # Limit at target price
    EOD_SQUAREOFF = "SL-M"   # Stop-loss market at 3:13 PM — guarantees exit
    EMERGENCY = "MARKET"     # Only for circuit-related emergency exits

    def entry_limit_price(self, signal_price: float, direction: str) -> float:
        buffer = 0.0005  # 0.05% buffer — improves fill rate without significant slippage
        return signal_price * (1 + buffer) if direction == "LONG" else signal_price * (1 - buffer)
```

### 4.5 Portfolio-Level Daily Loss Halt *(New)*

```python
class PortfolioRiskManager:
    DAILY_LOSS_HALT_PCT = 0.02      # 2% of capital = ₹4,000
    MONTHLY_LOSS_HALT_PCT = 0.075   # 7.5% = ₹15,000 — drop to Stage B sizing

    def check_daily_halt(self, capital: float, today_pnl: float) -> bool:
        if today_pnl < -(capital * self.DAILY_LOSS_HALT_PCT):
            alert("🚨 Daily loss limit hit. No new entries for the rest of today.", "CRITICAL")
            self.halt_new_entries()
            self.close_all_positions()   # Exit everything that's open
            return True
        return False

    def check_monthly_halt(self, capital: float, month_pnl: float) -> bool:
        if month_pnl < -(capital * self.MONTHLY_LOSS_HALT_PCT):
            alert("⚠️ Monthly loss limit hit. Dropping to Stage B sizing.", "WARN")
            self.set_max_position_size(capital * 0.125)  # 25k slice
            return True
        return False
```

### 4.6 Strategy Correlation Management *(New)*

```python
class CorrelationManager:
    MAX_POSITIONS_PER_STOCK = 1      # Never double up on same stock
    MAX_SECTOR_EXPOSURE_PCT = 0.50   # No more than 50% in one sector

    def can_enter(self, new_signal: Signal, open_positions: list) -> tuple[bool, str]:
        # Rule 1: no same stock twice
        if any(p.stock == new_signal.stock for p in open_positions):
            return False, f"Already have open position in {new_signal.stock}"

        # Rule 2: sector concentration
        sector = get_sector(new_signal.stock)
        sector_exposure = sum(p.value for p in open_positions if get_sector(p.stock) == sector)
        if (sector_exposure + new_signal.position_size) / CAPITAL > self.MAX_SECTOR_EXPOSURE_PCT:
            return False, f"Sector {sector} would exceed 50% concentration limit"

        return True, "OK"
```

### 4.7 Portfolio Beta Tracker *(New)*

```python
def compute_portfolio_beta(daily_pnl_series: pd.Series,
                            nifty_returns: pd.Series,
                            lookback_days: int = 30) -> float:
    """
    Rolling 30-day beta of system P&L vs Nifty 50 returns.
    Target: beta < 0.4 for a well-hedged intraday system.
    If beta > 0.6, the system is too directional — add more short signals
    or reduce correlated long positions.
    """
    recent_pnl = daily_pnl_series.tail(lookback_days)
    recent_nifty = nifty_returns.tail(lookback_days)
    beta = np.cov(recent_pnl, recent_nifty)[0,1] / np.var(recent_nifty)
    return beta
```

---

## Phase 5: LLM Feedback Loop
**Duration**: 2 weeks
**Deliverable**: Natural language queries, real-time intraday assist, and systematic strategy mining via hypothesis registry.

### 5.1 What the LLM Does and Does Not Do

**Does**: interpret statistical output in plain English, explain why strategies failed validation, suggest next untested combinations from the hypothesis registry, answer real-time intraday questions with data context, mine strategy hypotheses from papers/circulars.

**Does not**: make final trading decisions, override statistical tests, bypass the hypothesis registry.

### 5.2 Real-Time Intraday Queries
```bash
trade ask "HDFCBANK ORB broke up at 9:34, Nifty is flat, now 10:05 AM — still valid?"
# LLM response uses: time-in-trade distribution (71% of wins resolve by 60min),
# current time elapsed (31 min), Nifty context, and MAE/MFE to frame the decision.
# Never says "enter" or "exit" — gives the statistical context.
```

### 5.3 Hypothesis Mining → Registry
```python
# LLM extracts testable hypotheses from supplied papers, NSE circulars, blogs
# Each hypothesis is logged to the registry with status HYPOTHESIS
# Nothing runs until it passes Phase 2 validation

mined = llm.extract_hypotheses(paper_text)
for h in mined:
    registry.add(hypothesis=h, status="HYPOTHESIS", source="paper_doi")
```

---

## Phase 6: ML/DL Layer
**Duration**: 3–4 weeks
**Deliverable**: Feature-based ML on top of validated rule-based signals. Same validation bar. Logistic regression first.

### 6.1 Position in Architecture
ML is a second layer on top of Phase 3 strategies — it does not replace them. The rule-based strategies generate candidate signals. ML weights and filters them based on contextual features.

### 6.2 Intraday Feature Set
```python
features = [
    # Time context
    "minutes_since_open", "is_first_30_min", "is_last_45_min",
    "is_fo_expiry_day", "india_vix_regime",    # New — from Phase 1

    # Price structure
    "gap_pct_from_prev_close", "position_in_day_range",
    "distance_from_vwap_std", "dist_from_orb_high",
    "gift_nifty_gap_pct",                       # New — pre-market signal

    # Volume
    "volume_vs_same_time_20d_avg", "cumulative_vol_ratio",

    # Nifty context
    "nifty_5min_return", "nifty_adx", "nifty_above_vwap",

    # Strategy signals (from Phase 3)
    "orb_signal", "vwap_signal", "momentum_signal", "volume_spike_signal",

    # MAE/MFE informed (from Phase 2)
    "time_elapsed_pct_of_typical_duration",  # How much of the typical trade window has elapsed
]
```

### 6.3 Validation (Same Bar as Rule-Based)
Permutation test: shuffle labels (not features), retrain, compare — expensive but mandatory. Walk-forward: retrain on each IS window, evaluate OOS. Robustness surface: plot performance vs regularization strength for logistic regression (analogous to parameter robustness in Phase 3).

Model order: logistic regression → random forest → XGBoost → LSTM. Escalate only when simpler model genuinely fails and complexity has theoretical justification.

---

## Phase 7: Web UI Dashboard
**Duration**: 3–4 weeks
**Deliverable**: FastAPI + React. Four key views.

**Strategy scanner**: filter by sector, horizon, confidence, expiry-day performance. Shows robustness surface inline.

**Validation detail**: permutation test histogram, walk-forward chart by window, Monte Carlo fan chart, MAE/MFE scatter plot, time-in-trade distribution histogram.

**Live P&L during market hours**: open positions, current P&L per position, stop distance, time-to-square-off countdown (permanent, prominent), daily loss halt status bar, portfolio beta readout.

**System health panel**: WebSocket status, last tick received, heartbeat status, Telegram alert log, trial tracker count and adjusted threshold.

---

## Phase 8: Live Execution — Staged with Full Reliability
**Duration**: Ongoing
**Deliverable**: Staged real-money deployment with crash recovery, WebSocket resilience, partial fill rules, and daily reconciliation.

### 8.1 Execution Stages

| Stage | Capital | Conditions | Loss Tolerance |
|---|---|---|---|
| A — Paper | ₹0 | 4–6 weeks minimum; no exceptions | N/A |
| B — Pilot | ₹25,000 | 1 strategy, 1 stock, 1 position max | ₹5,000 before return to paper |
| C — Partial | ₹50,000 | 2 strategies max; live tracks paper within tolerance | ₹10,000 |
| D — Full | ₹2,00,000 | After C shows consistency | Monthly 7.5% → drop to B |

### 8.2 Safety-Net Orders — Crash Recovery *(New)*

The single most important operational addition. If the system crashes at 2 PM with open positions, Angel One holds the trade with no exit.

```python
def place_safety_net_orders(positions: list[Position]):
    """
    Called at session start for any position that might be open during the day.
    These SL-M orders are placed immediately after entry.
    They are the last line of defense if the system goes dark.
    """
    for pos in positions:
        # Place a GTC (good-till-cancelled) SL-M order at the absolute max loss price
        # This is separate from the strategy stop-loss — it's the portfolio-level emergency stop
        safety_stop_price = pos.entry_price * (1 - MAX_SINGLE_POSITION_LOSS)
        order = smartapi.placeOrder({
            "variety":          "NORMAL",
            "tradingsymbol":    pos.symbol,
            "symboltoken":      pos.symbol_token,
            "transactiontype":  "SELL" if pos.direction == "LONG" else "BUY",
            "exchange":         "NSE",
            "ordertype":        "STOPLOSS_MARKET",
            "producttype":      "INTRADAY",
            "duration":         "DAY",
            "triggerprice":     str(safety_stop_price),
            "quantity":         str(pos.quantity),
        })
        # Cancel this order only after confirmed clean exit
        pos.safety_net_order_id = order["order_id"]
```

### 8.3 WebSocket Reconnection & Fallback *(New)*

```python
class RobustTickStream:
    MAX_RECONNECT_ATTEMPTS = 5
    RECONNECT_BACKOFF_BASE = 2   # seconds
    NO_TICK_TIMEOUT = 30         # seconds before declaring feed dead

    def on_disconnect(self, ws, code, reason):
        alert(f"⚠️ WebSocket disconnected: {reason}", "WARN")
        for attempt in range(self.MAX_RECONNECT_ATTEMPTS):
            wait = self.RECONNECT_BACKOFF_BASE ** attempt
            time.sleep(wait)
            try:
                self.reconnect()
                alert("WebSocket reconnected ✓", "INFO")
                return
            except Exception as e:
                log(f"Reconnect attempt {attempt+1} failed: {e}")

        # All reconnect attempts failed — fall back to REST polling
        alert("🚨 WebSocket permanently down. Falling back to 1-min REST polling.", "CRITICAL")
        self.start_rest_fallback_polling(interval_seconds=60)

    def health_check_loop(self):
        """Runs in background thread — detects silent feed death"""
        while True:
            if time.time() - self.last_tick_time > self.NO_TICK_TIMEOUT:
                alert("🚨 No tick received in 30s. Possible silent disconnect.", "CRITICAL")
                self.on_disconnect(None, -1, "silent timeout")
            time.sleep(10)
```

### 8.4 System Heartbeat & Watchdog *(New)*

```python
# Main trading process writes heartbeat file every 60 seconds
def write_heartbeat():
    with open("/tmp/trading_heartbeat", "w") as f:
        f.write(str(time.time()))

# Separate watchdog process (started independently)
def watchdog():
    while True:
        try:
            mtime = os.path.getmtime("/tmp/trading_heartbeat")
            if time.time() - mtime > 120:   # 2 minutes stale
                alert("🚨 Trading system heartbeat lost. Manual check required.", "CRITICAL")
        except FileNotFoundError:
            alert("🚨 Heartbeat file missing. System may not be running.", "CRITICAL")
        time.sleep(60)
```

### 8.5 Partial Fill Handling *(New)*

```python
def handle_fill(order_id: str, filled_qty: int, intended_qty: int):
    fill_ratio = filled_qty / intended_qty

    if fill_ratio >= 0.70:
        # Accept partial fill — adjust stop and target proportionally
        position = create_position(qty=filled_qty)
        position.stop = calculate_stop(position)    # Recalculated for actual qty
        position.target = calculate_target(position)
        cancel_remaining_order(order_id)
        alert(f"Partial fill accepted: {filled_qty}/{intended_qty} ({fill_ratio:.0%})", "TRADE")

    else:
        # Cancel — don't hold a fragment position with wrong risk params
        cancel_remaining_order(order_id)
        cancel_safety_net_order_if_placed(order_id)
        alert(f"Partial fill rejected: {filled_qty}/{intended_qty} too small", "INFO")
```

### 8.6 End-of-Day Position Reconciliation *(New)*

```python
def eod_reconciliation():
    """Runs at 3:45 PM every trading day."""
    system_positions = position_manager.get_all()
    broker_positions = smartapi.position()["data"] or []

    for symbol in set(list(system_positions.keys()) + [p["tradingsymbol"] for p in broker_positions]):
        system_qty = system_positions.get(symbol, 0)
        broker_qty = next((p["quantity"] for p in broker_positions if p["tradingsymbol"] == symbol), 0)

        if system_qty != broker_qty:
            alert(f"🚨 RECONCILIATION MISMATCH: {symbol} — system:{system_qty} broker:{broker_qty}", "CRITICAL")
            # Do NOT attempt auto-correction — log and require manual review
            log_reconciliation_event(symbol, system_qty, broker_qty)

    alert("EOD reconciliation complete ✓", "INFO")
```

### 8.7 Short-Specific Risk Rules *(New)*

For all short positions, apply tighter rules than long positions:

```python
SHORT_STOP_PCT = 0.010        # 1.0% stop for shorts (vs 1.5% for longs)
SHORT_MAX_POSITION = 0.30     # 30% of capital max per short (vs 40% for long)

# Pre-entry check: verify short is not near upper circuit (already in 3.4)
# During trade: monitor upper circuit proximity continuously
def monitor_short_position(position: Position, current_price: float, bhavcopy: dict):
    upper_circuit = bhavcopy[position.symbol]["upper_circuit_limit"]
    pct_to_circuit = (upper_circuit - current_price) / current_price
    if pct_to_circuit < 0.02:
        alert(f"🚨 {position.symbol} approaching upper circuit ({pct_to_circuit:.1%} away). Closing short.", "CRITICAL")
        close_position_immediately(position, order_type="MARKET")
```

### 8.8 Auto Square-Off — Non-Negotiable

```python
# At 3:13 PM: place SL-M orders for all open positions
# At 3:15 PM: if any still open, place MARKET orders — no exceptions
scheduler.every().day.at("15:13").do(square_off_all_positions, order_type="SL-M")
scheduler.every().day.at("15:15").do(emergency_square_off, order_type="MARKET")
# Cancel all safety-net GTC orders after confirmed square-off
scheduler.every().day.at("15:20").do(cancel_all_safety_net_orders)
```

---

## Phase Summary — Final

| Phase | Deliverable | Duration | Key Additions vs v2 |
|---|---|---|---|
| **0. Prerequisites** | Accounts, APIs, TOTP solved, Telegram ready | 1–2 wks | TOTP auth automation, Telegram bot |
| **1. Data Foundation** | Clean audited data, VIX, bhavcopy, date tags, registry | 2–3 wks | Data audit layer, expiry tags, VIX, bhavcopy, hypothesis registry |
| **2. Validation Framework** | MAE/MFE, Calmar, alpha, slippage budget, expiry-aware WF | 2–3 wks | MAE/MFE, Calmar, benchmark-relative, time-in-trade, slippage budget |
| **3. Strategy Library** | 15 strategies with robustness surface, circuit-aware signals | 3–4 wks | Robustness surface, circuit checks, long/short split |
| **4. CLI + Pipeline** | Morning report with VIX, Gift Nifty, events, beta, halt | 2–3 wks | VIX sizing, Gift Nifty, event flags, order types, daily halt, correlation mgmt |
| **5. LLM Integration** | NL queries, real-time assist, mining → registry | 2 wks | Mining now goes through hypothesis registry |
| **6. ML/DL Layer** | Feature ML, same validation bar, expiry/VIX features | 3–4 wks | VIX regime, Gift Nifty, expiry as features |
| **7. Web UI** | Dashboard + live P&L + health panel | 3–4 wks | System health panel, heartbeat display, MAE/MFE charts |
| **8. Live Execution** | Staged + crash recovery + WebSocket + reconciliation | Ongoing | Safety-net orders, WS reconnect, heartbeat, partial fills, EOD reconcile, short rules |

**Total to first validated CLI output**: ~10–13 weeks
**Total to first live trade (paper stage included)**: ~17–20 weeks

---

## Masters Would Say

1. **The data audit is the foundation.** Before a single permutation test runs, every symbol in the universe must pass the quality audit. Garbage in, garbage out — and Indian retail intraday data has more garbage than most.

2. **Robustness surface before optimization.** Finding the best parameter is meaningless if performance collapses one value away. The robustness score must be computed for every strategy.

3. **Benchmark-relative alpha is the only alpha that counts.** An 18% CAGR during a 22% Nifty bull run is not a trading edge. It is beta dressed as strategy.

4. **MAE/MFE replaces guesswork.** Stop and target placement based on "feels right" or "industry convention" is not acceptable. Use the actual trade distribution data from your own backtest.

5. **Paper trade until it hurts.** The staged execution approach (A → B → C → D) is not optional. With ₹2L, a bad Phase 8 launch can wipe 20% of capital before you understand what went wrong. The paper stage costs nothing and teaches everything.

6. **Every expiry Thursday is a different market.** The strategy that works 4 days a week may bleed on Thursdays. Knowing this in advance is the difference between a calibrated system and a confusing one.

---

## Project Structure — Full Layout

The codebase is organized so that each layer is independently testable and the execution engine cannot touch the validation engine's data partitions.

```
trading_system/
│
├── config/
│   ├── settings.yaml              # API keys, paths, capital, risk params
│   ├── universe.yaml              # Nifty 500 base list + filter params
│   ├── strategy_registry.yaml     # All strategies: status, params, assignment
│   └── event_calendar.yaml        # RBI dates, budget, election dates
│
├── data/
│   ├── fetcher.py                 # Angel One SmartAPI data pull — historical and live
│   ├── storage.py                 # DuckDB read/write, partition enforcement
│   ├── bhavcopy.py                # NSE bhavcopy daily download + parse
│   ├── vix.py                     # India VIX fetch and regime classification
│   ├── gift_nifty.py              # Gift Nifty pre-market signal
│   ├── universe.py                # Universe construction and filtering
│   ├── calendar.py                # Date tagging: expiry, event, normal
│   └── auditor.py                 # Data quality audit — runs before every backtest
│
├── validation/
│   ├── engine.py                  # Main validation orchestrator
│   ├── permutation.py             # Day-shuffle permutation test
│   ├── walk_forward.py            # Rolling windows + expiry-aware split
│   ├── monte_carlo.py             # Trade order randomization, fan chart data
│   ├── mae_mfe.py                 # MAE/MFE analysis on 1-min precision
│   ├── benchmark.py               # Alpha, IR, % windows beating Nifty
│   ├── robustness.py              # Parameter surface + robustness score
│   ├── slippage.py                # Slippage budget calculation
│   ├── trial_tracker.py           # Persistent trial log, Bonferroni correction
│   ├── report.py                  # Produces full validation report (text + JSON)
│   └── costs.py                   # Transaction cost model (brokerage + STT + charges)
│
├── strategies/
│   ├── base.py                    # BaseStrategy interface: generate_signals(prices, params)
│   ├── orb.py                     # Opening Range Breakout
│   ├── vwap_reversion.py          # VWAP mean reversion
│   ├── vwap_momentum.py           # VWAP crossover momentum
│   ├── gap_and_go.py              # Gap continuation
│   ├── gap_fill.py                # Gap fade
│   ├── vol_momentum.py            # Volatility-scaled momentum
│   ├── hl_breakout.py             # Intraday high-low channel breakout
│   ├── first_range.py             # First 30-min range support/resistance
│   ├── volume_spike.py            # Volume-price anomaly
│   ├── relative_strength.py       # Intraday relative strength vs Nifty
│   ├── bb_squeeze.py              # Bollinger band squeeze breakout
│   ├── time_of_day.py             # Time-of-day structural bias
│   ├── nifty_filter.py            # Nifty trend direction overlay
│   ├── adx_filter.py              # ADX trend strength filter
│   ├── equity_curve_meta.py       # Equity curve regime (meta-strategy)
│   ├── circuit_guard.py           # Circuit proximity check — used by all strategies
│   └── assignment.py              # Random seeded strategy-stock assignment
│
├── engine/
│   ├── backtester.py              # Session-aware intraday backtester (vectorbt wrapper)
│   ├── pipeline.py                # Full test pipeline: audit → backtest → validate
│   ├── scanner.py                 # Universe scan: runs pipeline for all assigned pairs
│   ├── optimizer.py               # Parameter grid search + Bayesian (Optuna)
│   ├── position_sizer.py          # VIX-scaled, expiry-aware position sizing
│   ├── correlation_manager.py     # Live strategy correlation + sector concentration
│   ├── beta_tracker.py            # Rolling portfolio beta vs Nifty
│   └── morning_report.py          # Generates morning report from validated pairs
│
├── execution/                     # Phase 8 — not touched until paper trading stage
│   ├── broker.py                  # Angel One SmartAPI wrapper (unified order interface)
│   ├── order_manager.py           # Order lifecycle: entry, stop, target, cancel
│   ├── position_manager.py        # Live position state, safety-net order tracking
│   ├── safety_net.py              # Places and cancels backup SL-M orders
│   ├── square_off.py              # EOD square-off scheduler (3:13 + 3:15 PM)
│   ├── partial_fill.py            # Partial fill accept/reject logic
│   ├── reconciler.py              # EOD: system state vs Angel One API reconciliation
│   ├── tick_stream.py             # Robust WebSocket with reconnection + fallback
│   └── heartbeat.py               # Heartbeat writer + watchdog process
│
├── monitor/
│   ├── alerts.py                  # Telegram bot wrapper (all alert routing)
│   ├── circuit_monitor.py         # Continuous circuit proximity monitor for open shorts
│   ├── portfolio_risk.py          # Daily halt, monthly halt, beta check
│   └── equity_curve.py            # Equity curve MA filter (meta-strategy computation)
│
├── ml/                            # Phase 6
│   ├── features.py                # Feature engineering for all intraday features
│   ├── trainer.py                 # Model training + walk-forward refit
│   ├── validator.py               # ML-specific permutation test (label shuffle + retrain)
│   └── models/
│       ├── logistic.py
│       ├── random_forest.py
│       ├── xgboost_model.py
│       └── lstm.py
│
├── api/                           # Phase 7 — FastAPI backend
│   ├── main.py
│   ├── routes/
│   │   ├── scanner.py
│   │   ├── validation.py
│   │   ├── live.py
│   │   └── system.py
│   └── schemas.py
│
├── cli/
│   └── main.py                    # Click CLI: trade auth/find/test/scan/morning/ask/status
│
├── tests/
│   ├── test_data_auditor.py
│   ├── test_permutation.py
│   ├── test_walk_forward.py
│   ├── test_mae_mfe.py
│   ├── test_strategies.py         # Signal generation unit tests for every strategy
│   ├── test_position_sizer.py
│   ├── test_circuit_guard.py
│   └── test_reconciler.py
│
├── notebooks/                     # Exploratory analysis only — never used in production
│   └── .gitkeep
│
├── data_store/                    # DuckDB files (gitignored)
│   ├── market_data.duckdb         # IS + Validation partitions (read-write)
│   ├── oos_data.duckdb            # OOS partition (read-only, locked)
│   ├── trials.duckdb              # Trial tracker (append-only)
│   └── live_state.duckdb          # Current session state (execution engine)
│
├── logs/
│   └── trading_YYYYMMDD.log
│
├── /tmp/trading_heartbeat         # Written every 60s during market hours
│
├── requirements.txt
├── pyproject.toml
└── README.md
```

**Key structural principles:**
- `execution/` is completely isolated from `validation/` — the backtesting code cannot accidentally run during live trading and vice versa
- `data_store/oos_data.duckdb` has file-system read-only permissions set at Phase 1 setup — the OS enforces the partition lock, not just the application
- `notebooks/` is for exploration only and has a linting rule that blocks any import from `execution/`
- All strategy classes inherit from `BaseStrategy` — adding a new strategy is adding one file and registering it in `strategy_registry.yaml`

---

## Tech Stack — Full Specification with Justifications

| Component | Choice | Why |
|---|---|---|
| Language | Python 3.11 | Ecosystem breadth; smartapi-python, vectorbt all Python-native |
| Database | DuckDB | Columnar, embedded (no server), handles 175 stocks × 5-min × 2yrs in seconds, excellent pandas interop |
| Backtesting | vectorbt | Vectorized (100× faster than loop-based), handles portfolios, built-in stats, supports custom signals |
| Data fetching | smartapi-python | Official Angel One SDK — handles both historical data and live execution |
| CLI | Click | Clean command structure, auto-generates help, good for complex param handling |
| Scheduling | APScheduler | More robust than `schedule` for production use; handles missed runs on restart |
| API backend | FastAPI | Async, fast, auto-generates OpenAPI docs, shares Python models with CLI |
| Frontend | React + Recharts | Recharts handles financial charts well; lightweight |
| Stats | scipy, statsmodels | Permutation tests, regression, time series |
| Optimization | Optuna | Bayesian optimization reduces trial count vs grid search — important for multiple comparisons |
| ML | scikit-learn, xgboost, pytorch | Logistic/RF/XGB in sklearn; LSTM if needed in pytorch |
| Alerting | python-telegram-bot | Most practical real-time alert channel for Indian retail users |
| Auth security | keyring, pyotp | OS-level secret storage; TOTP automation |
| Testing | pytest + pytest-mock | Standard; mock broker API calls in unit tests |

**16GB RAM usage estimate:**
```
175 stocks × 5-min × 2 years × ~500 bytes/row ≈ 1.8 GB raw data
DuckDB working set for a full scan ≈ 3–4 GB
Permutation test (1000 runs, one strategy): peaks at ~2 GB
OS + Python overhead: ~2 GB
Parallel scan (4 workers): ~10–12 GB peak
→ 16GB is sufficient; avoid running >4 parallel workers
```

---

## Database Schema — DuckDB

```sql
-- market_data.duckdb

CREATE TABLE prices (
    symbol      VARCHAR NOT NULL,
    exchange    VARCHAR NOT NULL DEFAULT 'NSE',  -- NSE or BSE
    interval    VARCHAR NOT NULL,  -- '5min', '15min', '1min', 'day'
    ts          TIMESTAMP NOT NULL,
    date        DATE NOT NULL,
    time        TIME NOT NULL,
    open        DOUBLE NOT NULL,
    high        DOUBLE NOT NULL,
    low         DOUBLE NOT NULL,
    close       DOUBLE NOT NULL,
    volume      BIGINT NOT NULL,
    -- Derived / tagged
    is_circuit_candle   BOOLEAN DEFAULT FALSE,
    data_quality_flag   VARCHAR DEFAULT 'OK',  -- OK | SUSPECT | EXCLUDED
    PRIMARY KEY (symbol, interval, ts)
);

CREATE TABLE daily_bhavcopy (
    symbol              VARCHAR NOT NULL,
    date                DATE NOT NULL,
    open                DOUBLE,
    high                DOUBLE,
    low                 DOUBLE,
    official_close      DOUBLE,  -- NSE call auction close, NOT last traded price
    volume              BIGINT,
    delivery_volume     BIGINT,
    upper_circuit       DOUBLE,
    lower_circuit       DOUBLE,
    series              VARCHAR, -- EQ, BE, SM, etc.
    asm_flag            BOOLEAN DEFAULT FALSE,
    gsm_flag            BOOLEAN DEFAULT FALSE,
    PRIMARY KEY (symbol, date)
);

CREATE TABLE india_vix (
    date        DATE PRIMARY KEY,
    vix_open    DOUBLE,
    vix_high    DOUBLE,
    vix_low     DOUBLE,
    vix_close   DOUBLE,
    regime      VARCHAR  -- low | normal | elevated | extreme
);

CREATE TABLE universe (
    symbol              VARCHAR PRIMARY KEY,
    name                VARCHAR,
    sector              VARCHAR,
    industry            VARCHAR,
    market_cap_category VARCHAR,  -- largecap | midcap | smallcap
    nifty_indices       VARCHAR[],  -- ['nifty50', 'nifty500', ...]
    avg_daily_value_cr  DOUBLE,   -- average daily turnover in crores
    listing_date        DATE,
    is_active           BOOLEAN DEFAULT TRUE,
    last_updated        DATE
);

CREATE TABLE date_tags (
    date                    DATE PRIMARY KEY,
    is_trading_day          BOOLEAN,
    is_fo_weekly_expiry     BOOLEAN DEFAULT FALSE,
    is_fo_monthly_expiry    BOOLEAN DEFAULT FALSE,
    is_rbi_mpc_day          BOOLEAN DEFAULT FALSE,
    is_budget_day           BOOLEAN DEFAULT FALSE,
    is_election_result_day  BOOLEAN DEFAULT FALSE,
    market_regime           VARCHAR DEFAULT 'normal'  -- normal | event | expiry
);

CREATE TABLE earnings_calendar (
    symbol          VARCHAR NOT NULL,
    date            DATE NOT NULL,
    quarter         VARCHAR,  -- Q1FY25, etc.
    result_type     VARCHAR,  -- quarterly | annual
    PRIMARY KEY (symbol, date)
);

-- trials.duckdb (append-only — never update or delete)

CREATE TABLE trials (
    trial_id        UUID DEFAULT gen_random_uuid(),
    timestamp       TIMESTAMP DEFAULT now(),
    strategy_id     VARCHAR NOT NULL,
    symbol          VARCHAR NOT NULL,
    params          JSON,
    interval        VARCHAR,
    is_partition    VARCHAR,  -- IS | VAL | OOS
    -- Metrics
    sharpe          DOUBLE,
    calmar          DOUBLE,
    cagr            DOUBLE,
    max_drawdown    DOUBLE,
    profit_factor   DOUBLE,
    win_rate        DOUBLE,
    trade_count     INTEGER,
    alpha           DOUBLE,   -- vs Nifty 50
    -- Validation results
    permutation_pval    DOUBLE,
    permutation_passed  BOOLEAN,
    bonferroni_threshold_at_time DOUBLE,
    walk_forward_win_pct DOUBLE,
    robustness_score    DOUBLE,
    -- Outcome
    verdict         VARCHAR,  -- PASS | FAIL | INSUFFICIENT_TRADES | PENDING
    rejection_reason VARCHAR
);

-- live_state.duckdb (execution session only)

CREATE TABLE open_positions (
    position_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    symbol              VARCHAR NOT NULL,
    direction           VARCHAR NOT NULL,  -- LONG | SHORT
    quantity            INTEGER NOT NULL,
    entry_price         DOUBLE NOT NULL,
    entry_time          TIMESTAMP NOT NULL,
    strategy_id         VARCHAR NOT NULL,
    stop_price          DOUBLE NOT NULL,
    target_price        DOUBLE NOT NULL,
    stop_order_id       VARCHAR,
    target_order_id     VARCHAR,
    safety_net_order_id VARCHAR,
    current_pnl         DOUBLE DEFAULT 0
);

CREATE TABLE daily_pnl (
    date        DATE NOT NULL,
    symbol      VARCHAR NOT NULL,
    strategy_id VARCHAR NOT NULL,
    direction   VARCHAR NOT NULL,
    entry_price DOUBLE,
    exit_price  DOUBLE,
    quantity    INTEGER,
    gross_pnl   DOUBLE,
    costs       DOUBLE,
    net_pnl     DOUBLE,
    exit_reason VARCHAR,  -- TARGET | STOP | EOD_SQUAREOFF | MANUAL | SAFETY_NET
    duration_min INTEGER,
    PRIMARY KEY (date, symbol, strategy_id)
);
```

---

## Daily Operations Runbook

What the system does and what you do, every trading day.

### Pre-Market (8:00–9:14 AM)

| Time | Who | Action |
|---|---|---|
| 8:00 AM | System | Morning scan runs automatically (if overnight scan was triggered) |
| 8:00 AM | System | India VIX pulled from NSE. Gift Nifty premium fetched. |
| 8:00 AM | System | Morning report generated. Telegram alert sent: "Morning report ready" |
| 8:05 AM | You | Review morning report. Note: VIX regime, Gift Nifty gap, event flags, watchlist |
| 8:45 AM | You (if Option B auth) | Run `trade auth` — Angel One re-authentication. Takes 30 seconds. |
| 8:45 AM | System | WebSocket subscriber starts connecting to Angel One tick stream |
| 9:00 AM | System | Safety-net check: if any positions carried from previous session (shouldn't happen — EOD square-off), place safety-net SL-M orders |
| 9:14 AM | System | Final pre-market check: circuit limits loaded from bhavcopy, event day flag confirmed |
| 9:14 AM | System | Telegram: "System ready. VIX: 16.4 (Normal). Gift Nifty: -82pts. Watchlist: HDFCBANK ORB-15, TCS VWAP-Rev" |

### Market Hours (9:15 AM–3:13 PM)

| Time | Who | Action |
|---|---|---|
| 9:15 AM | System | Market opens. Strategies begin watching their assigned stocks |
| 9:15–9:30 | System | ORB strategies: recording opening range bars. No entries yet. |
| 9:30 AM | System | ORB-15 strategies armed: watching for breakout above/below range |
| On signal | System | Entry check: circuit guard → correlation manager → daily halt check → position sizer → LIMIT order placed |
| On fill | System | Stop-loss SL order placed. Target LIMIT order placed. Safety-net SL-M placed. Telegram: "📈 LONG HDFCBANK 100 @ ₹1,624. Stop ₹1,608. Target ₹1,653" |
| Every 60s | System | Heartbeat file written. Short positions checked for circuit proximity. |
| Every 5-min | System | Portfolio beta recalculated. Daily P&L vs halt threshold checked. |
| On stop hit | System | Telegram: "🛑 Stop hit: HDFCBANK. Exit ₹1,608. P&L: -₹1,020 (-0.63%)" |
| On target | System | Telegram: "✅ Target hit: HDFCBANK. Exit ₹1,652. P&L: +₹2,800 (+1.72%)" |
| 2:45 PM | System | LAST_ENTRY cutoff enforced — no new entries after this time |
| 3:13 PM | System | SL-M square-off orders for all open positions. Telegram: "📋 EOD square-off initiated" |
| 3:15 PM | System | MARKET order backup for any still-open positions (should not trigger if 3:13 worked) |
| During session | You | Can run `trade status` at any time to see live positions + P&L |
| During session | You | Can run `trade ask "..."` for LLM-assisted context on any live situation |

### Post-Market (3:15–6:30 PM)

| Time | Who | Action |
|---|---|---|
| 3:20 PM | System | Cancel all remaining safety-net GTC orders |
| 3:45 PM | System | EOD reconciliation: system state vs Angel One API. Alert if mismatch. |
| 3:45 PM | System | Daily P&L report to Telegram: trades taken, wins/losses, net P&L, cumulative monthly P&L |
| 4:00 PM | System | Download NSE bhavcopy. Update circuit limits, ASM/GSM flags, official closing prices. |
| 4:30 PM | System | Data quality audit on today's bars for all active symbols |
| 5:00 PM | System (optional) | Overnight universe scan triggered — results ready for morning report |
| 6:00 PM | System | Full DuckDB backup (copy to a backup folder) |
| 6:30 PM | You | Review daily P&L report. If anything unexpected: check reconciliation log. |

### Weekly (Sunday evening or Saturday morning)

| Task | Who | What |
|---|---|---|
| Walk-forward refresh | System | Re-run walk-forward on all deployed strategies with latest data |
| Portfolio beta review | You | Check rolling 30-day beta. If > 0.6, review strategy mix. |
| Trial tracker review | You | Run `trade results --all` — check if any strategies have degraded |
| Universe refresh | System | Re-run universe filters — remove stocks that have fallen below liquidity threshold, add new qualifiers |
| Strategy registry review | You | Move any HYPOTHESIS-status strategies into TESTING if data is now available |

---

## Success Criteria — When Is the System Good Enough to Trade Live?

These are the gates. No stage of live trading begins until the corresponding gate is cleared.

### Gate 1: Data Quality (Phase 1 Complete)
- [ ] All 175 universe stocks pass data quality audit with session completeness > 95%
- [ ] Bhavcopy reconciliation: official close matches API close within 0.5% for > 98% of days
- [ ] Zero corporate action adjustment errors detected (price jumps > 15% overnight confirmed as genuine)
- [ ] All trading dates tagged: expiry, event, normal
- [ ] India VIX series complete with no gaps > 5 consecutive days

### Gate 2: Validation Framework (Phase 2 Complete)
- [ ] Permutation test produces p-values that correctly concentrate near 1.0 for a known-bad strategy (random entry/exit) and near 0.0 for a known-good synthetic strategy
- [ ] Walk-forward windows produce consistent results on a known stable signal (e.g. pure Nifty ETF momentum)
- [ ] MAE/MFE values look reasonable on test data (MAE p90 < stop distance for winning trades)
- [ ] Transaction costs correctly modeled: net profit < gross profit by expected brokerage + charges amount

### Gate 3: Strategy Library (Phase 3 Complete)
- [ ] At least 3 strategies pass all of: permutation test (after multiple comparisons correction), walk-forward (> 60% windows profitable), benchmark-relative (positive alpha), and robustness surface (score > 0.4)
- [ ] At least 1 of those 3 has a positive short Sharpe — confirming the system is genuinely bidirectional
- [ ] All strategies have MAE/MFE distributions that are coherent with their stop/target design

### Gate 4: Paper Trading (Phase 8 Stage A)
- [ ] 4 weeks minimum of paper trading completed (no exceptions)
- [ ] Simulated fills tracked against actual market prices — average slippage measured
- [ ] If measured slippage > slippage budget for any strategy, that strategy is paused before going live
- [ ] Morning report running reliably at 8:00 AM every day
- [ ] Telegram alerts arriving correctly for every simulated trade event
- [ ] EOD reconciliation running cleanly every day (no phantom positions)
- [ ] WebSocket reconnection tested: pull network cable mid-session, verify recovery within 60 seconds

### Gate 5: Stage B Live (₹25,000 slice)
- [ ] Live Sharpe after 20+ trades tracks paper Sharpe within 30% (e.g. paper Sharpe 1.4 → live Sharpe > 0.98)
- [ ] Average live slippage < slippage budget
- [ ] No circuit-related incidents (position caught in circuit halt)
- [ ] Reconciliation clean for every day of Stage B
- [ ] No daily loss halt triggered more than once in Stage B period (if it is, investigate cause before proceeding)

### Gate 6: Full Capital (Stage D)
- [ ] Stage C (₹50,000) shows consistent live-vs-paper tracking for 4+ weeks
- [ ] Rolling 30-day Sharpe > 1.0 in live trading
- [ ] Portfolio beta < 0.4 in live trading
- [ ] No open operational issues (unresolved reconciliation mismatches, unexplained losses, etc.)

---

## Risk Register

Risks specific to this system, with mitigations that are already in the plan.

| Risk | Severity | Probability | Mitigation in Plan |
|---|---|---|---|
| Indian retail intraday data is dirty | High | High | Data audit layer (Phase 1); bhavcopy reconciliation |
| Overfitting — strategies look good IS but fail OOS | High | High | Permutation test + multiple comparisons; robustness surface; random assignment |
| Short caught in upper circuit halt | High | Low | Circuit guard (Phase 3); continuous circuit monitor (Phase 8); short stop at 1% not 1.5% |
| Angel One TOTP auth fails before market open | Medium | Medium | TOTP automation (Phase 0); fallback to manual login routine |
| WebSocket drops mid-session with open position | High | Medium | Reconnect logic + REST fallback (Phase 8); safety-net SL-M orders |
| System crash with open positions | High | Low | Safety-net GTC orders placed at entry; watchdog + Telegram alert |
| Two strategies fire same stock simultaneously | Medium | Medium | Correlation manager (Phase 4): max 1 position per stock at all times |
| Expiry day distortion kills strategy performance | Medium | High | Expiry-aware walk-forward; VIX + expiry position size reduction; morning report flags |
| Transaction costs erode edge at ₹2L scale | High | Medium | Costs explicitly modeled in validation; slippage budget per strategy; strategies require net profit, not gross |
| Overfitting via parameter optimization | High | Medium | Robustness surface; Optuna (fewer trials); multiple comparisons correction |
| Benchmark creep — strategy is just Nifty beta | Medium | High | Benchmark-relative testing in every validation report; portfolio beta tracker |
| Angel One API data gaps for certain stocks | Medium | Medium | Data audit excludes symbols with < 95% session completeness; Upstox as backup |
| Capital insufficient to recover from early mistakes | Medium | Medium | Staged execution (paper → ₹25k → ₹50k → ₹2L); daily loss halt at ₹4,000 |
| Strategy edge disappears post-deployment (regime change) | Medium | Medium | CUSUM test on rolling OOS performance; equity curve meta-strategy reduces sizing automatically |
| Equity curve monitor itself overfits to IS data | Low | Low | Equity curve MA window validated separately; simple rule (above/below 20-day MA) preferred |

---

## Phase Exit Checklists

Concrete "definition of done" for each phase before the next begins.

### Phase 0 ✓ Exit
- [ ] `trade auth` authenticates with Angel One SmartAPI in < 10 seconds
- [ ] Telegram test alert received on phone
- [ ] TOTP strategy (A or B) decided, implemented, tested
- [ ] Dev environment: all packages install cleanly, `pytest tests/` runs with 0 errors (empty tests pass)

### Phase 1 ✓ Exit
- [ ] `data fetch --universe filtered_nifty500 --interval 5min` completes without errors
- [ ] 150+ stocks in universe after filtering (if < 150, relax min volume threshold slightly)
- [ ] Data audit report generated: shows % passing per stock, failing stocks listed
- [ ] All 2+ years of data partitioned: IS / Validation / OOS. `storage.py` refuses OOS access without explicit flag.
- [ ] Date tags populated for all trading dates in dataset
- [ ] India VIX series loaded with no gaps
- [ ] NSE bhavcopy sync job runs at 6 PM and produces correct output

### Phase 2 ✓ Exit
- [ ] Permutation test on a known-random strategy produces p > 0.4 (correctly identifies no edge)
- [ ] Permutation test on a synthetic perfect-edge strategy produces p < 0.01
- [ ] Walk-forward report shows correct window counts and dates
- [ ] MAE/MFE computed correctly: tested against a manually calculated trade (verify p50/p90 values by hand for 5 sample trades)
- [ ] Transaction cost model: verified against Angel One brokerage calculator for 3 test scenarios
- [ ] Full validation report renders correctly for a test strategy-stock pair
- [ ] Trial tracker persists across sessions: close and reopen Python, verify trial count unchanged

### Phase 3 ✓ Exit
- [ ] All 15 strategies have unit tests passing (signal generation correctness)
- [ ] At least 3 strategies pass full validation (permutation + WF + benchmark + robustness)
- [ ] Circuit guard tested: confirmed it blocks short entry when within 3% of upper circuit
- [ ] Robustness surface generated for all 15 strategies — at least 5 have score > 0.4
- [ ] Random assignment generated with seed=42 and documented in strategy_registry.yaml

### Phase 4 ✓ Exit
- [ ] `trade morning` generates correct report at 8 AM
- [ ] VIX scalar applies correctly to position sizing (verified for each regime)
- [ ] Gift Nifty signal present in morning report
- [ ] Daily loss halt tested in simulation: triggers and halts entries at ₹4,000 loss
- [ ] Correlation manager tested: second entry in same stock correctly blocked
- [ ] Order type strategy implemented and documented in code comments

### Phase 8 ✓ Stage A Exit (Paper Trading)
- [ ] 20+ simulated trading days completed
- [ ] Average simulated slippage measured and within budget for each deployed strategy
- [ ] Telegram alerts received for every trade event without exception
- [ ] WebSocket kill-and-recover test: passed
- [ ] EOD reconciliation: clean every day (system state matches broker API)
- [ ] At least 1 simulated daily loss halt triggered and handled correctly
- [ ] Morning report delivered every day without manual intervention

---

## Technology Decisions That Need to Be Made Before Phase 0

These are decision points where there is no single right answer — they depend on your preferences. They should be decided before writing any code.

| Decision | Options | Recommendation | Reason |
|---|---|---|---|
| Angel One auth strategy | A: Automated TOTP, B: Manual daily login | **B to start** | Simpler, more reliable, takes 30s. Automate later if it becomes friction. |
| Backtesting engine | vectorbt vs backtrader vs custom | **vectorbt** | 10–100× faster for portfolio scans; Python-native; handles the 175-stock universe without batching |
| Parameter optimization | Grid search vs Optuna Bayesian | **Optuna** | Fewer trials = smaller multiple comparisons problem. Grid search is fine for simple 1-parameter strategies; use Optuna for 3+ parameters |
| ML framework | scikit-learn only vs add PyTorch later | **sklearn only until Phase 6** | Don't set up PyTorch infrastructure until logistic regression and RF results are known. If they're good enough, LSTM adds complexity without benefit. |
| Live execution safety | Conservative (SL + safety net + auto sq-off) vs aggressive | **Conservative** | ₹2L capital. Recovery from a bad incident takes months. Extra safety costs nothing. |
| Agentic features | Phase 5 LLM vs defer to later | **Keep Phase 5 simple** | NL query over stats output is valuable. Full agentic trading loop adds risk without proportional benefit at this stage. |

---

## Appendix: Key Formulas and Constants

```python
# ── TRANSACTION COSTS (NSE Equity Intraday MIS) ──────────────────
BROKERAGE_PER_ORDER     = 20.00          # ₹20 flat (Angel One intraday)
STT_INTRADAY_SELL       = 0.025 / 100   # 0.025% on sell side only for MIS
EXCHANGE_NSE            = 0.00335 / 100  # 0.00335% both sides
SEBI_CHARGES            = 0.0001 / 100   # ₹10 per crore
GST_RATE                = 0.18           # 18% on brokerage + exchange charges
STAMP_DUTY_BUY          = 0.015 / 100    # 0.015% on buy side only

def total_round_trip_cost(position_value: float, price: float, qty: int) -> float:
    # Entry leg
    brokerage_in  = BROKERAGE_PER_ORDER
    exchange_in   = position_value * EXCHANGE_NSE
    stamp         = position_value * STAMP_DUTY_BUY
    sebi_in       = position_value * SEBI_CHARGES
    gst_in        = (brokerage_in + exchange_in) * GST_RATE

    # Exit leg
    brokerage_out = BROKERAGE_PER_ORDER
    stt_out       = position_value * STT_INTRADAY_SELL
    exchange_out  = position_value * EXCHANGE_NSE
    sebi_out      = position_value * SEBI_CHARGES
    gst_out       = (brokerage_out + exchange_out) * GST_RATE

    total = brokerage_in + exchange_in + stamp + sebi_in + gst_in + \
            brokerage_out + stt_out + exchange_out + sebi_out + gst_out

    return total  # Approximate: ₹65–80 round trip on ₹50,000 position

# ── POSITION SIZING ───────────────────────────────────────────────
CAPITAL                 = 200_000
RISK_PER_TRADE_PCT      = 0.01           # 1% of capital
MAX_POSITION_PCT        = 0.40           # 40% max per trade
MAX_CONCURRENT          = 2

VIX_SCALARS = {"low": 1.0, "normal": 0.75, "elevated": 0.50, "extreme": 0.25}
EXPIRY_SCALAR           = 0.50
EVENT_SCALAR            = 0.50

# ── VALIDATION THRESHOLDS ─────────────────────────────────────────
MIN_TRADES_FOR_VALIDITY = 100
MIN_WALK_FORWARD_WIN_PCT = 0.60          # 60% of windows must be profitable
MIN_OOS_SHARPE           = 0.80          # Minimum acceptable OOS Sharpe
MIN_CALMAR               = 1.00          # CAGR must exceed max drawdown
MIN_ROBUSTNESS_SCORE     = 0.40          # 40% of param range above Sharpe 0.8
MIN_ALPHA_VS_NIFTY       = 0.0           # Must beat Nifty on a risk-adjusted basis

# ── RISK CONTROLS ─────────────────────────────────────────────────
DAILY_LOSS_HALT_PCT      = 0.02          # ₹4,000 at ₹2L capital
MONTHLY_LOSS_HALT_PCT    = 0.075         # ₹15,000 → drop to Stage B
SHORT_STOP_PCT           = 0.010         # Tighter stop for shorts
LONG_STOP_PCT            = 0.015
CIRCUIT_PROXIMITY_BLOCK  = 0.03          # Block entry within 3% of circuit
TARGET_PORTFOLIO_BETA    = 0.40          # Above this: flag for review
EOD_SQUAREOFF_TIME       = "15:13"       # SL-M square-off
EOD_BACKUP_TIME          = "15:15"       # MARKET order backup
SAFETY_NET_CANCEL_TIME   = "15:20"       # Cancel GTC safety-nets

# ── WALK-FORWARD ──────────────────────────────────────────────────
WF_TRAIN_MONTHS          = 12
WF_TEST_MONTHS           = 3
WF_STEP_MONTHS           = 1

# ── PERMUTATION TEST ──────────────────────────────────────────────
N_PERMUTATIONS           = 1000          # Minimum
N_PERMUTATIONS_FINAL     = 5000          # For strategies going to OOS test
PERMUTATION_SIGNIFICANCE = 0.05          # Before Bonferroni correction

# ── WEBSOCKET HEALTH ──────────────────────────────────────────────
WS_NO_TICK_TIMEOUT_SEC   = 30
WS_MAX_RECONNECT         = 5
WS_RECONNECT_BACKOFF     = 2             # seconds, exponential
HEARTBEAT_INTERVAL_SEC   = 60
WATCHDOG_STALE_THRESHOLD = 120           # Alert if heartbeat stale > 2 min
```
