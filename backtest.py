from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Callable, Iterable

import pandas as pd

from data import DataError, load_yahoo_data
from indicators import add_macd, add_rsl
from trends import load_google_trends, merge_google_trends


MACD_PARAMETER_SETS = [
    (5, 13, 5),
    (8, 17, 5),
    (8, 21, 5),
    (12, 26, 9),
    (15, 35, 9),
    (19, 39, 9),
]
RSL_WINDOWS = [5, 10, 20, 60, 90, 120]
MIN_COVERAGE_RATE = 0.15
TARGET_ACCURACY = 0.80
RESEARCH_TARGET_ACCURACY = 0.60
BUY_FEE_RATE = 0.001425
SELL_FEE_RATE = 0.001425
SELL_TAX_RATE = 0.003


RESEARCH_CANDIDATES = [
    {"symbol": "0056.TW", "name": "Yuanta High Dividend ETF", "trend_keyword": "元大高股息", "benchmark": "^TWII", "enabled": True},
    {"symbol": "00878.TW", "name": "Cathay Taiwan ESG High Dividend ETF", "trend_keyword": "國泰永續高股息", "benchmark": "^TWII", "enabled": True},
    {"symbol": "00919.TW", "name": "Capital Taiwan Select High Dividend ETF", "trend_keyword": "群益台灣精選高息", "benchmark": "^TWII", "enabled": True},
    {"symbol": "0050.TW", "name": "Yuanta Taiwan 50 ETF", "trend_keyword": "元大台灣50", "benchmark": "^TWII", "enabled": True},
    {"symbol": "006208.TW", "name": "Fubon Taiwan 50 ETF", "trend_keyword": "富邦台50", "benchmark": "^TWII", "enabled": True},
    {"symbol": "2330.TW", "name": "TSMC", "trend_keyword": "台積電", "benchmark": "^TWII", "enabled": True},
    {"symbol": "2308.TW", "name": "Delta Electronics", "trend_keyword": "台達電", "benchmark": "^TWII", "enabled": True},
    {"symbol": "2454.TW", "name": "MediaTek", "trend_keyword": "聯發科", "benchmark": "^TWII", "enabled": True},
    {"symbol": "2317.TW", "name": "Hon Hai", "trend_keyword": "鴻海", "benchmark": "^TWII", "enabled": True},
]

DEFAULT_EVALUATION_UNIVERSE = [
    {"symbol": "2330.TW", "name": "TSMC", "trend_keyword": "台積電", "benchmark": "^TWII", "enabled": True},
    {"symbol": "1101.TW", "name": "Taiwan Cement", "trend_keyword": "台泥", "benchmark": "^TWII", "enabled": True},
    {"symbol": "0056.TW", "name": "Yuanta High Dividend ETF", "trend_keyword": "元大高股息", "benchmark": "^TWII", "enabled": True},
]


@dataclass(frozen=True)
class BacktestConfig:
    macd_fast: int
    macd_slow: int
    macd_signal: int
    rsl_window: int
    score_threshold: int = 2

    @property
    def label(self) -> str:
        macd = f"{self.macd_fast}/{self.macd_slow}/{self.macd_signal}"
        return f"MACD {macd}, RSL {self.rsl_window}"


def sample_universe_template() -> pd.DataFrame:
    return pd.DataFrame(RESEARCH_CANDIDATES)


def symbol_profile(symbol: str, name: str = "") -> str:
    normalized = symbol.strip().upper()
    lower_name = name.strip().lower()
    if normalized in {"0056.TW", "00878.TW", "00919.TW"} or "dividend" in lower_name or "高股息" in name:
        return "High-dividend ETF"
    if normalized in {"0050.TW", "006208.TW"} or "taiwan 50" in lower_name:
        return "Market ETF"
    if normalized in {"2330.TW", "2454.TW", "2308.TW", "2317.TW"}:
        return "Large-cap technology"
    if normalized in {"1101.TW", "1102.TW", "1301.TW", "1303.TW", "2002.TW"}:
        return "Cyclical/value"
    return "General Taiwan stock"


def parameter_hint(symbol: str, name: str = "") -> str:
    profile = symbol_profile(symbol, name)
    if profile == "High-dividend ETF":
        return "Prefer Scoring with MACD 5/13/5 and RSL 90-120 for 60% direction tests."
    if profile == "Market ETF":
        return "Start with Scoring, MACD 5/13/5 or 8/17/5, and RSL 60-120."
    if profile == "Large-cap technology":
        return "Start with MACD 8/21/5 plus RSL 20-60; add market filters if accuracy stalls below 60%."
    if profile == "Cyclical/value":
        return "Start with MACD 15/35/9 plus RSL 5-10; single-stock 60% accuracy may need macro filters."
    return "Run the expanded grid and prefer Walk-forward Test rows with coverage above 15%."


def default_evaluation_universe() -> pd.DataFrame:
    return pd.DataFrame(DEFAULT_EVALUATION_UNIVERSE)


def optimized_configs_for_symbol(symbol: str, name: str = "") -> list[BacktestConfig]:
    profile = symbol_profile(symbol, name)
    if profile == "High-dividend ETF":
        parameter_sets = [
            (5, 13, 5, 60),
            (5, 13, 5, 90),
            (5, 13, 5, 120),
            (15, 35, 9, 90),
            (15, 35, 9, 120),
            (19, 39, 9, 90),
        ]
    elif profile == "Large-cap technology":
        parameter_sets = [
            (8, 21, 5, 20),
            (8, 21, 5, 60),
            (12, 26, 9, 20),
            (19, 39, 9, 20),
        ]
    elif profile == "Cyclical/value":
        parameter_sets = [
            (8, 17, 5, 5),
            (8, 21, 5, 5),
            (10, 30, 7, 5),
            (15, 35, 9, 5),
            (15, 35, 9, 10),
        ]
    elif profile == "Market ETF":
        parameter_sets = [
            (5, 13, 5, 60),
            (5, 13, 5, 90),
            (8, 17, 5, 60),
            (8, 17, 5, 120),
        ]
    else:
        parameter_sets = [
            (5, 13, 5, 60),
            (8, 21, 5, 20),
            (12, 26, 9, 20),
            (15, 35, 9, 10),
        ]

    return [BacktestConfig(fast, slow, signal, rsl) for fast, slow, signal, rsl in parameter_sets]


def parse_universe(file) -> pd.DataFrame:
    try:
        universe = pd.read_csv(file)
    except Exception as error:
        raise DataError(f"股票清單 CSV 讀取失敗：{error}") from error

    required = {"symbol", "name", "trend_keyword", "benchmark", "enabled"}
    missing = required - set(universe.columns)
    if missing:
        raise DataError(f"股票清單缺少欄位：{', '.join(sorted(missing))}")

    output = universe.copy()
    output["symbol"] = output["symbol"].astype(str).str.strip().str.upper()
    output["name"] = output["name"].astype(str).str.strip()
    output["trend_keyword"] = output["trend_keyword"].astype(str).str.strip()
    output["benchmark"] = output["benchmark"].astype(str).str.strip().str.upper()
    output["enabled"] = output["enabled"].map(_to_bool)
    output = output[output["enabled"] & output["symbol"].ne("")]
    if output.empty:
        raise DataError("股票清單沒有啟用中的有效 symbol。")
    return output


def build_parameter_grid(
    macd_parameter_sets: Iterable[tuple[int, int, int]] = MACD_PARAMETER_SETS,
    rsl_windows: Iterable[int] = RSL_WINDOWS,
) -> list[BacktestConfig]:
    configs: list[BacktestConfig] = []
    for macd_fast, macd_slow, macd_signal in macd_parameter_sets:
        for rsl_window in rsl_windows:
            configs.append(
                BacktestConfig(
                    macd_fast=macd_fast,
                    macd_slow=macd_slow,
                    macd_signal=macd_signal,
                    rsl_window=rsl_window,
                )
            )
    return configs


def run_strategy_grid(
    data: pd.DataFrame,
    symbol: str,
    configs: Iterable[BacktestConfig] | None = None,
    buy_fee_rate: float = BUY_FEE_RATE,
    sell_fee_rate: float = SELL_FEE_RATE,
    sell_tax_rate: float = SELL_TAX_RATE,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    all_results: list[dict[str, object]] = []
    all_trades: list[pd.DataFrame] = []
    for config in configs or build_parameter_grid():
        prepared = prepare_features(data, config)
        for model_name, predictor in STRATEGIES.items():
            trades = build_predictions(
                prepared,
                symbol=symbol,
                model_name=model_name,
                config=config,
                predictor=predictor,
                buy_fee_rate=buy_fee_rate,
                sell_fee_rate=sell_fee_rate,
                sell_tax_rate=sell_tax_rate,
            )
            all_trades.append(trades)
            for split_name, split_data in split_samples(trades).items():
                all_results.append(
                    summarize_trades(
                        split_data,
                        symbol=symbol,
                        model_name=model_name,
                        config=config,
                        split_name=split_name,
                    )
                )

    results = pd.DataFrame(all_results)
    results = append_walk_forward_tests(results)
    trades = pd.concat(all_trades, ignore_index=True) if all_trades else pd.DataFrame()
    return sort_results(results), trades


def run_universe_backtest(
    universe: pd.DataFrame,
    start_date: date,
    end_date: date,
    include_google_trends: bool = False,
    trend_geo: str = "TW",
    use_optimized_configs: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    result_frames: list[pd.DataFrame] = []
    trade_frames: list[pd.DataFrame] = []
    errors: list[dict[str, str]] = []

    for row in universe.to_dict("records"):
        symbol = str(row["symbol"])
        try:
            price_data = load_yahoo_data(symbol, start_date, end_date)
            if include_google_trends and str(row["trend_keyword"]).strip():
                trends = load_google_trends(str(row["trend_keyword"]), start_date, end_date, trend_geo)
                price_data = merge_google_trends(price_data, trends)

            configs = optimized_configs_for_symbol(symbol, str(row["name"])) if use_optimized_configs else None
            results, trades = run_strategy_grid(price_data, symbol, configs=configs)
            results["Name"] = row["name"]
            results["Profile"] = symbol_profile(symbol, str(row["name"]))
            results["Parameter Hint"] = parameter_hint(symbol, str(row["name"]))
            results["Trend Keyword"] = row["trend_keyword"]
            results["Benchmark"] = row["benchmark"]
            trades["Name"] = row["name"]
            result_frames.append(results)
            trade_frames.append(trades)
        except Exception as error:  # pragma: no cover - UI reports per-symbol data/provider errors.
            errors.append({"Symbol": symbol, "Error": str(error)})

    result_table = pd.concat(result_frames, ignore_index=True) if result_frames else pd.DataFrame()
    trade_table = pd.concat(trade_frames, ignore_index=True) if trade_frames else pd.DataFrame()
    error_table = pd.DataFrame(errors)
    return result_table, trade_table, error_table


def best_oos_results(results: pd.DataFrame) -> pd.DataFrame:
    if results.empty:
        return results
    oos = results[results["Split"].isin(["Walk-forward Test", "Test"])].copy()
    if oos.empty:
        return oos
    return oos.sort_values(
        ["Pass 80% Gate", "Accuracy", "Coverage", "Strategy Return"],
        ascending=[False, False, False, False],
    )


def symbol_recommendations(results: pd.DataFrame, target_accuracy: float = RESEARCH_TARGET_ACCURACY) -> pd.DataFrame:
    if results.empty:
        return results

    rows: list[dict[str, object]] = []
    source = results[results["Split"].isin(["Walk-forward Test", "Test"])].copy()
    source = source[source["Coverage"].ge(MIN_COVERAGE_RATE)]
    for symbol, symbol_results in source.groupby("Symbol", dropna=False):
        preferred = symbol_results[symbol_results["Split"].eq("Walk-forward Test")]
        pool = preferred if not preferred.empty else symbol_results
        best = pool.sort_values(
            ["Accuracy", "Strategy Return", "Coverage"],
            ascending=[False, False, False],
        ).iloc[0]
        accuracy = float(best["Accuracy"])
        profile = str(best.get("Profile", symbol_profile(str(symbol), str(best.get("Name", "")))))
        rows.append(
            {
                "Symbol": symbol,
                "Name": best.get("Name", ""),
                "Profile": profile,
                "Best Split": best["Split"],
                "Best Model": best["Model"],
                "Best Parameters": best["Parameters"],
                "Accuracy": accuracy,
                "Coverage": float(best["Coverage"]),
                "Strategy Return": float(best["Strategy Return"]),
                "Buy Hold Return": float(best["Buy Hold Return"]),
                "Meets 60% Target": accuracy >= target_accuracy,
                "Parameter Hint": best.get("Parameter Hint", parameter_hint(str(symbol), str(best.get("Name", "")))),
                "Next Step": recommendation_next_step(profile, accuracy, target_accuracy),
            }
        )

    return pd.DataFrame(rows).sort_values(
        ["Meets 60% Target", "Accuracy", "Coverage"],
        ascending=[False, False, False],
    )


def recommendation_next_step(profile: str, accuracy: float, target_accuracy: float) -> str:
    if accuracy >= target_accuracy:
        return "Keep this symbol in the watchlist and verify with a longer out-of-sample period."
    if profile in {"High-dividend ETF", "Market ETF"}:
        return "Try RSL 90-120 and short MACD first; compare with other ETF candidates."
    if profile == "Large-cap technology":
        return "Add a market trend filter or test 5-day direction instead of forcing daily signals."
    if profile == "Cyclical/value":
        return "Add macro/commodity filters; otherwise test more liquid ETF or technology candidates."
    return "Compare against the research candidate list and avoid low-coverage parameter picks."


def candidate_universe() -> pd.DataFrame:
    output = pd.DataFrame(RESEARCH_CANDIDATES)
    output["Profile"] = output.apply(lambda row: symbol_profile(str(row["symbol"]), str(row["name"])), axis=1)
    output["Parameter Hint"] = output.apply(lambda row: parameter_hint(str(row["symbol"]), str(row["name"])), axis=1)
    return output


def append_walk_forward_tests(results: pd.DataFrame) -> pd.DataFrame:
    if results.empty:
        return results

    rows: list[pd.Series] = []
    for (symbol, model), model_results in results.groupby(["Symbol", "Model"], dropna=False):
        validation = model_results[model_results["Split"].eq("Validation")].copy()
        validation = validation[validation["Coverage"].ge(MIN_COVERAGE_RATE)]
        if validation.empty:
            continue

        selected = validation.sort_values(
            ["Accuracy", "Strategy Return", "Coverage"],
            ascending=[False, False, False],
        ).iloc[0]
        test_match = model_results[
            model_results["Split"].eq("Test") & model_results["Parameters"].eq(selected["Parameters"])
        ]
        if test_match.empty:
            continue

        walk_forward_row = test_match.iloc[0].copy()
        walk_forward_row["Split"] = "Walk-forward Test"
        walk_forward_row["Selection Source"] = "Best validation split using past data"
        rows.append(walk_forward_row)

    if not rows:
        return results

    output = pd.concat([results, pd.DataFrame(rows)], ignore_index=True)
    if "Selection Source" not in output.columns:
        output["Selection Source"] = ""
    output["Selection Source"] = output["Selection Source"].fillna("")
    return output


def sort_results(results: pd.DataFrame) -> pd.DataFrame:
    if results.empty:
        return results
    output = results.copy()
    split_order = {
        "Train": 0,
        "Validation": 1,
        "Test": 2,
        "Walk-forward Test": 3,
    }
    output["_split_order"] = output["Split"].map(split_order).fillna(99)
    output = output.sort_values(
        ["_split_order", "Pass 80% Gate", "Accuracy", "Coverage"],
        ascending=[True, False, False, False],
    )
    return output.drop(columns=["_split_order"])


def prepare_features(data: pd.DataFrame, config: BacktestConfig) -> pd.DataFrame:
    output = data.sort_values("Date").copy()
    output = add_macd(output, config.macd_fast, config.macd_slow, config.macd_signal)
    output = add_rsl(output, config.rsl_window)
    output["Trend Momentum"] = 0.0
    if "Google Trend" in output.columns:
        output["Google Trend"] = pd.to_numeric(output["Google Trend"], errors="coerce").ffill()
        output["Trend Momentum"] = output["Google Trend"].diff()

    output["Next Close"] = output["Close"].shift(-1)
    output["Next Return"] = (output["Next Close"] / output["Close"]) - 1
    output["Actual Direction"] = (output["Next Return"] > 0).astype("Int64")
    return output.dropna(subset=["MACD", "MACD Signal", "MACD Histogram", "RSL", "Next Return"])


def build_predictions(
    data: pd.DataFrame,
    symbol: str,
    model_name: str,
    config: BacktestConfig,
    predictor: Callable[[pd.DataFrame, BacktestConfig], pd.Series],
    buy_fee_rate: float,
    sell_fee_rate: float,
    sell_tax_rate: float,
) -> pd.DataFrame:
    output = data.copy()
    output["Prediction"] = predictor(output, config)
    output["Prediction"] = output["Prediction"].astype("Int64")
    output["Correct"] = output["Prediction"].eq(output["Actual Direction"].astype(int))
    output.loc[output["Prediction"].isna(), "Correct"] = pd.NA
    output["Long Signal"] = output["Prediction"].eq(1).fillna(False).astype(bool)
    round_trip_cost = buy_fee_rate + sell_fee_rate + sell_tax_rate
    output["Strategy Return"] = output["Next Return"].where(output["Long Signal"], 0.0)
    output.loc[output["Long Signal"], "Strategy Return"] -= round_trip_cost
    output["Buy Hold Return"] = output["Next Return"]
    output["Symbol"] = symbol
    output["Model"] = model_name
    output["Parameters"] = config.label
    return output[
        [
            "Symbol",
            "Date",
            "Model",
            "Parameters",
            "Close",
            "Next Close",
            "Prediction",
            "Actual Direction",
            "Correct",
            "Long Signal",
            "Next Return",
            "Strategy Return",
            "Buy Hold Return",
            "MACD",
            "MACD Signal",
            "MACD Histogram",
            "RSL",
            "Trend Momentum",
        ]
    ]


def split_samples(data: pd.DataFrame) -> dict[str, pd.DataFrame]:
    output = data.sort_values("Date").reset_index(drop=True)
    total = len(output)
    train_end = int(total * 0.6)
    validation_end = int(total * 0.8)
    return {
        "Train": output.iloc[:train_end],
        "Validation": output.iloc[train_end:validation_end],
        "Test": output.iloc[validation_end:],
    }


def summarize_trades(
    trades: pd.DataFrame,
    symbol: str,
    model_name: str,
    config: BacktestConfig,
    split_name: str,
) -> dict[str, object]:
    total_bars = len(trades)
    signal_trades = trades.dropna(subset=["Prediction"])
    signal_count = len(signal_trades)
    long_count = int(trades["Long Signal"].sum()) if not trades.empty else 0
    accuracy = float(signal_trades["Correct"].mean()) if signal_count else 0.0
    coverage = signal_count / total_bars if total_bars else 0.0
    win_rate = float((trades.loc[trades["Long Signal"], "Strategy Return"] > 0).mean()) if long_count else 0.0
    strategy_return = compound_return(trades["Strategy Return"]) if signal_count else 0.0
    buy_hold_return = compound_return(trades["Buy Hold Return"]) if signal_count else 0.0
    max_drawdown = calculate_max_drawdown(trades["Strategy Return"]) if signal_count else 0.0
    sharpe = calculate_sharpe(trades["Strategy Return"]) if signal_count else 0.0
    pass_gate = (
        split_name == "Test"
        and accuracy >= TARGET_ACCURACY
        and coverage >= MIN_COVERAGE_RATE
        and strategy_return > buy_hold_return
    )

    return {
        "Symbol": symbol,
        "Split": split_name,
        "Model": model_name,
        "Parameters": config.label,
        "Bars": total_bars,
        "Signals": signal_count,
        "Long Trades": long_count,
        "Accuracy": accuracy,
        "Coverage": coverage,
        "Long Win Rate": win_rate,
        "Strategy Return": strategy_return,
        "Buy Hold Return": buy_hold_return,
        "Max Drawdown": max_drawdown,
        "Sharpe": sharpe,
        "Pass 80% Gate": pass_gate,
        "Failure Reason": failure_reason(accuracy, coverage, strategy_return, buy_hold_return),
    }


def baseline_macd(data: pd.DataFrame, config: BacktestConfig) -> pd.Series:
    bullish = data["MACD Histogram"].gt(0) & data["MACD"].gt(data["MACD Signal"])
    bearish = data["MACD Histogram"].lt(0) & data["MACD"].lt(data["MACD Signal"])
    return pd.Series(pd.NA, index=data.index).mask(bullish, 1).mask(bearish, 0)


def rule_based(data: pd.DataFrame, config: BacktestConfig) -> pd.Series:
    trend_available = data["Trend Momentum"].notna()
    trend_up = data["Trend Momentum"].gt(0) | ~trend_available
    trend_down = data["Trend Momentum"].lt(0) | ~trend_available
    bullish = data["MACD Histogram"].gt(0) & data["MACD"].gt(data["MACD Signal"]) & data["RSL"].gt(1) & trend_up
    bearish = data["MACD Histogram"].lt(0) & data["MACD"].lt(data["MACD Signal"]) & data["RSL"].lt(1) & trend_down
    return pd.Series(pd.NA, index=data.index).mask(bullish, 1).mask(bearish, 0)


def scoring_model(data: pd.DataFrame, config: BacktestConfig) -> pd.Series:
    score = pd.Series(0, index=data.index)
    score += data["MACD Histogram"].gt(0).astype(int)
    score -= data["MACD Histogram"].lt(0).astype(int)
    score += data["RSL"].gt(1).astype(int)
    score -= data["RSL"].lt(1).astype(int)
    score += data["Trend Momentum"].gt(0).astype(int)
    score -= data["Trend Momentum"].lt(0).astype(int)
    bullish = score.ge(config.score_threshold)
    bearish = score.le(-config.score_threshold)
    return pd.Series(pd.NA, index=data.index).mask(bullish, 1).mask(bearish, 0)


STRATEGIES: dict[str, Callable[[pd.DataFrame, BacktestConfig], pd.Series]] = {
    "Baseline MACD": baseline_macd,
    "Rule-based": rule_based,
    "Scoring": scoring_model,
}


def compound_return(returns: pd.Series) -> float:
    clean = pd.to_numeric(returns, errors="coerce").fillna(0)
    return float((1 + clean).prod() - 1)


def calculate_max_drawdown(returns: pd.Series) -> float:
    clean = pd.to_numeric(returns, errors="coerce").fillna(0)
    equity = (1 + clean).cumprod()
    drawdown = equity / equity.cummax() - 1
    return float(drawdown.min()) if not drawdown.empty else 0.0


def calculate_sharpe(returns: pd.Series) -> float:
    clean = pd.to_numeric(returns, errors="coerce").dropna()
    if clean.empty or clean.std() == 0:
        return 0.0
    return float((clean.mean() / clean.std()) * (252 ** 0.5))


def failure_reason(accuracy: float, coverage: float, strategy_return: float, buy_hold_return: float) -> str:
    reasons: list[str] = []
    if accuracy < TARGET_ACCURACY:
        reasons.append("accuracy below 80%")
    if coverage < MIN_COVERAGE_RATE:
        reasons.append("coverage below 15%")
    if strategy_return <= buy_hold_return:
        reasons.append("does not beat buy-and-hold after costs")
    return "; ".join(reasons) if reasons else ""


def _to_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    return normalized in {"1", "true", "yes", "y", "on", "啟用", "是"}
