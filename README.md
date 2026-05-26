# Financial Data Query Platform

Streamlit app for querying financial price data, technical indicators, and Google Trends interest.

## Install

```powershell
pip install -r requirements.txt
```

## Run

```powershell
streamlit run finance.py
```

The legacy command `streamlit run app.py` still works through a compatibility wrapper.

## Public Website

To keep the site available for other people at any time, deploy it to Streamlit Community Cloud with `finance.py` as the entrypoint file. See `DEPLOY.md`.

## Features

- Yahoo Finance daily OHLCV data
- CSV upload
- SMA, EMA, RSI, RSL, and MACD calculations
- Google Trends keyword interest
- Downloadable CSV with price data, indicators, and trend data
- Single-symbol and custom-universe backtests for MACD + RSL + Google Trends direction signals

Google Trends is queried only when the sidebar button is clicked. Results are cached for one hour and stored in the Streamlit session to reduce repeated requests and avoid rate limits.

## CSV Format

Required columns:

- `Date`
- `Close`

Optional columns:

- `Open`
- `High`
- `Low`
- `Adj Close`
- `Volume`

If optional price columns are missing, the app fills them from `Close`. If `Volume` is missing, it remains empty.

## Backtesting Workflow

The Backtest tab compares three next-day direction models:

- `Baseline MACD`: MACD histogram and MACD/signal direction.
- `Rule-based`: MACD direction + RSL above/below 1 + Google Trends momentum when available.
- `Scoring`: MACD, RSL, and Google Trends momentum votes with a configurable threshold in code.

The platform reports train, validation, and out-of-sample test performance. A result only passes the 80% gate when the test split has at least 80% direction accuracy, at least 15% signal coverage, and a cost-adjusted strategy return above buy-and-hold.

For practical research, the app now also highlights a softer 60% direction target. Results are grouped by symbol profile, such as high-dividend ETF, market ETF, large-cap technology, and cyclical/value stocks. The recommendation table prefers Walk-forward Test results, ignores parameter sets with less than 15% coverage, and shows the best parameter set per symbol.

The default parameter grid is tuned for broader symbol testing:

- MACD: `5/13/5`, `8/17/5`, `8/21/5`, `12/26/9`, `15/35/9`, `19/39/9`
- RSL: `5`, `10`, `20`, `60`, `90`, `120`

General parameter guidance:

- High-dividend ETFs: start with Scoring, MACD `5/13/5`, and RSL `90-120`.
- Market ETFs: start with Scoring, MACD `5/13/5` or `8/17/5`, and RSL `60-120`.
- Large-cap technology stocks: start with MACD `8/21/5` and RSL `20-60`; add market filters if daily accuracy stays below 60%.
- Cyclical/value stocks: start with MACD `15/35/9` and RSL `5-10`; consider macro or commodity filters if daily accuracy stays below 60%.

The Backtest tab also includes a low-usage preset for `2330.TW`, `1101.TW`, and `0056.TW`. This preset runs only a small set of category-specific parameter combinations, keeps Google Trends off by default to avoid cloud rate limits, and caches results for one hour.

For custom stock lists, upload a CSV with:

```text
symbol,name,trend_keyword,benchmark,enabled
2330.TW,TSMC,台積電,^TWII,true
```

Use `taiwan_stock_universe_template.csv` or download the same template from the Backtest tab.

## TradingView

TradingView single-indicator scripts:

- `tradingview_macd_strategy.pine`: MACD-only strategy.
- `tradingview_rsl_strategy.pine`: RSL-only strategy.
- `tradingview_google_trend_strategy.pine`: Google Trends-only strategy using `input.source()` for an externally supplied trend series.

`tradingview_macd_rsl_strategy.pine` is kept as the combined MACD + RSL version. Google Trends remains in the Python/platform backtest unless you maintain a TradingView-compatible external EOD feed such as Pine Seeds or provide a selectable external trend plot.
