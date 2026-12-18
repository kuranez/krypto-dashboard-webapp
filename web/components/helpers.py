"""
Shared data loading, caching, and price calculation helpers.
Single source of truth for market data loading and financial metrics across all dashboards.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from typing import Dict, List, Optional, Union

import pandas as pd

from app.config import get_config
from app.data_manager import DataManager

_config = get_config()
_data_manager: Optional[DataManager] = None
_CACHE_LOCK = Lock()
_MARKET_DATA_CACHE: Dict[str, pd.DataFrame] = {}
_TICKER_24H_CACHE: Dict[str, dict] = {}


def get_data_manager() -> DataManager:
    """Return the shared DataManager singleton so @pn.cache is shared across dashboards."""
    global _data_manager
    if _data_manager is None:
        _data_manager = DataManager()
    return _data_manager


def to_pair(symbol: str, quote: str = "USDT") -> str:
    """Normalize a base symbol or pair to a trading pair (e.g., 'BTC' -> 'BTCUSDT')."""
    sym = symbol.upper()
    return sym if sym.endswith(quote) else f"{sym}{quote}"


def strip_quote(symbol: str, quote: str = "USDT") -> str:
    """Strip quote currency suffix if present (e.g., 'BTCUSDT' -> 'BTC')."""
    sym = symbol.upper()
    return sym[: -len(quote)] if sym.endswith(quote) else sym


def format_price(value: Optional[float]) -> str:
    """Format a USD price adaptively for large-cap and micro-cap assets."""
    if value is None or pd.isna(value):
        return "N/A"
    if abs(value) >= 1:
        return f"${value:,.2f}"
    if abs(value) >= 0.01:
        return f"${value:,.4f}"
    return f"${value:,.8f}"


# ---------------------------------------------------------------------------
# Shared Market Data Store & Loading
# ---------------------------------------------------------------------------

def get_loaded_data(symbol: str) -> Optional[pd.DataFrame]:
    """Return cached DataFrame for a symbol if already loaded, else None."""
    key = strip_quote(symbol)
    with _CACHE_LOCK:
        return _MARKET_DATA_CACHE.get(key)


def get_all_loaded_data() -> Dict[str, pd.DataFrame]:
    """Return a shallow copy of all currently loaded symbol DataFrames."""
    with _CACHE_LOCK:
        return dict(_MARKET_DATA_CACHE)


def has_loaded_data() -> bool:
    """Return True if at least one symbol has been loaded into the shared store."""
    with _CACHE_LOCK:
        return bool(_MARKET_DATA_CACHE)


def clear_loaded_data() -> None:
    """Clear the shared in-memory market data and 24h ticker caches."""
    with _CACHE_LOCK:
        _MARKET_DATA_CACHE.clear()
        _TICKER_24H_CACHE.clear()


def load_symbol_data(
    symbol: str,
    force_refresh: bool = False,
    spike_threshold: float = 4.0,
) -> pd.DataFrame:
    """Load, spike-filter, and cache historical data for one symbol."""
    key = strip_quote(symbol)
    if not force_refresh:
        cached = get_loaded_data(key)
        if cached is not None and not cached.empty:
            return cached

    dm = get_data_manager()
    if force_refresh:
        try:
            dm.fetch_historical_data.clear()
        except Exception:
            pass

    df = dm.fetch_combined_data(to_pair(key))
    if df.empty:
        return pd.DataFrame()

    df = dm.filter_price_spikes(df, spike_threshold=spike_threshold)
    df = df.sort_values("Date").reset_index(drop=True)
    df["Symbol"] = key

    with _CACHE_LOCK:
        _MARKET_DATA_CACHE[key] = df
    return df


def fetch_24h_tickers(force_refresh: bool = False) -> Dict[str, dict]:
    """Fetch and cache 24h ticker stats for all Binance.us pairs in one request."""
    global _TICKER_24H_CACHE
    with _CACHE_LOCK:
        if _TICKER_24H_CACHE and not force_refresh:
            return _TICKER_24H_CACHE

    dm = get_data_manager()
    if force_refresh:
        try:
            dm.fetch_24h_tickers.clear()
        except Exception:
            pass

    tickers = dm.fetch_24h_tickers()
    with _CACHE_LOCK:
        _TICKER_24H_CACHE = tickers
    return tickers


def load_market_data(
    symbols: Optional[List[str]] = None,
    force_refresh: bool = False,
    max_workers: int = 4,
) -> Dict[str, pd.DataFrame]:
    """Load historical data and 24h tickers once for all symbols into the shared store."""
    target_symbols = [strip_quote(s) for s in (symbols or _config.available_symbols)]

    if force_refresh:
        dm = get_data_manager()
        try:
            dm.fetch_historical_data.clear()
            dm.fetch_current_price.clear()
            dm.fetch_24h_tickers.clear()
        except Exception:
            pass

    # Refresh 24h tickers once upfront
    fetch_24h_tickers(force_refresh=force_refresh)

    to_fetch = [
        sym for sym in target_symbols
        if force_refresh or get_loaded_data(sym) is None
    ]

    if to_fetch:
        dm = get_data_manager()
        results: Dict[str, pd.DataFrame] = {}
        with ThreadPoolExecutor(max_workers=min(max_workers, len(to_fetch))) as pool:
            future_map = {
                pool.submit(_fetch_clean_symbol, dm, sym): sym
                for sym in to_fetch
            }
            for future in as_completed(future_map):
                sym = future_map[future]
                try:
                    df = future.result()
                    if not df.empty:
                        results[sym] = df
                except Exception as exc:
                    print(f"Error loading market data for {sym}: {exc}")

        with _CACHE_LOCK:
            _MARKET_DATA_CACHE.update(results)

    return {
        sym: df
        for sym in target_symbols
        if (df := get_loaded_data(sym)) is not None and not df.empty
    }


def _fetch_clean_symbol(dm: DataManager, key: str, spike_threshold: float = 4.0) -> pd.DataFrame:
    """Internal helper to fetch and clean a single symbol without touching cache locks."""
    df = dm.fetch_combined_data(to_pair(key))
    if df.empty:
        return pd.DataFrame()
    df = dm.filter_price_spikes(df, spike_threshold=spike_threshold)
    df = df.sort_values("Date").reset_index(drop=True)
    df["Symbol"] = key
    return df


def fetch_current_price(symbol: str) -> Optional[float]:
    """Return latest price from 24h ticker cache, loaded history, or Binance API."""
    pair = to_pair(symbol)
    tickers = fetch_24h_tickers()
    if pair in tickers:
        try:
            price = float(tickers[pair].get("lastPrice", 0))
            if price > 0:
                return price
        except (TypeError, ValueError):
            pass

    cached_df = get_loaded_data(symbol)
    if cached_df is not None and not cached_df.empty:
        return float(cached_df["Close"].iloc[-1])

    price = get_data_manager().fetch_current_price(pair)
    return price if price > 0 else None


def fetch_top_tokens_by_chain(
    chain: str = "USDT",
    limit: int = 10,
    exclude_stablecoins: bool = True,
    strip_suffix: bool = False,
) -> List[str]:
    """Fetch top symbols by 24h quote volume from Binance.us REST API."""
    stablecoins = {"USDT", "USDC", "BUSD", "TUSD", "DAI", "USDP", "USDD", "FDUSD", "USD", "EUR"}
    quote = chain.upper()
    tickers = fetch_24h_tickers()

    ranked = []
    for sym, info in tickers.items():
        if not sym.endswith(quote):
            continue
        base = sym[: -len(quote)]
        if exclude_stablecoins and base in stablecoins:
            continue
        try:
            vol = float(info.get("quoteVolume", 0))
        except (TypeError, ValueError):
            vol = 0.0
        ranked.append((base if strip_suffix else sym, vol))

    ranked.sort(key=lambda item: item[1], reverse=True)
    return [sym for sym, _ in ranked[:limit]]


# ---------------------------------------------------------------------------
# Price, Interval, & Indicator Calculations
# ---------------------------------------------------------------------------

def filter_by_time_interval(df: pd.DataFrame, interval: str) -> pd.DataFrame:
    """Filter a price DataFrame to the configured time interval."""
    return get_data_manager().filter_by_time_interval(df, interval)


def calculate_ath(
    symbol_or_df: Union[str, pd.DataFrame],
    filter_outliers: bool = False,
) -> float:
    """Calculate All-Time High from a loaded DataFrame or symbol name."""
    if isinstance(symbol_or_df, pd.DataFrame):
        df = symbol_or_df
    else:
        df = load_symbol_data(symbol_or_df)

    if df is None or df.empty:
        return 0.0

    if filter_outliers:
        df = get_data_manager().filter_outliers_percentiles(df, "High")
        if df.empty:
            return 0.0

    return float(df["High"].max())


def calculate_change(current_price: float, reference_price: Optional[float]) -> Optional[float]:
    """Return absolute price change (current - reference)."""
    if reference_price is None or pd.isna(reference_price):
        return None
    return float(current_price) - float(reference_price)


def calculate_change_percent(
    current_price: float,
    reference_price: Optional[float],
) -> Optional[float]:
    """Return percentage price change ((current - reference) / reference * 100)."""
    if reference_price is None or pd.isna(reference_price) or reference_price == 0:
        return None
    return ((float(current_price) - float(reference_price)) / float(reference_price)) * 100.0


def get_price_at_interval(df: pd.DataFrame, interval_key: str) -> Optional[float]:
    """Look up the Close price at `interval_key` ('24h' or a key in AppConfig.time_intervals)."""
    if df is None or df.empty:
        return None

    ordered = df if df["Date"].is_monotonic_increasing else df.sort_values("Date")
    latest_date = ordered["Date"].max()

    if interval_key == "24h":
        target_date = latest_date - pd.Timedelta(hours=24)
    else:
        days = _config.time_intervals.get(interval_key, {}).get("days")
        if days is None:
            return None
        if days == "max":
            return float(ordered["Close"].iloc[0])
        target_date = latest_date - pd.Timedelta(days=int(days))

    subset = ordered[ordered["Date"] <= target_date]
    return float(subset["Close"].iloc[-1]) if not subset.empty else None


def calculate_interval_changes(
    df: pd.DataFrame,
    intervals: List[str],
    current_price: Optional[float] = None,
) -> Dict[str, Dict[str, Optional[float]]]:
    """Compute reference price, total change, and percent change for each interval."""
    if df is None or df.empty:
        return {}

    latest = float(df["Close"].iloc[-1]) if current_price is None else float(current_price)
    results: Dict[str, Dict[str, Optional[float]]] = {}
    for key in intervals:
        ref = get_price_at_interval(df, key)
        results[key] = {
            "price": ref,
            "change": calculate_change(latest, ref),
            "change_pct": calculate_change_percent(latest, ref),
        }
    return results


def calculate_range_stats(df: pd.DataFrame, days: int) -> Dict[str, float]:
    """Calculate high, low, absolute range delta, and percent range for the last `days`."""
    if df is None or df.empty:
        return {"high": 0.0, "low": 0.0, "delta": 0.0, "delta_pct": 0.0}

    cutoff = df["Date"].max() - pd.Timedelta(days=days)
    window_df = df[df["Date"] >= cutoff]
    if window_df.empty:
        return {"high": 0.0, "low": 0.0, "delta": 0.0, "delta_pct": 0.0}

    high = float(window_df["High"].max())
    low = float(window_df["Low"].min())
    delta = high - low
    delta_pct = (delta / low * 100.0) if low > 0 else 0.0
    return {"high": high, "low": low, "delta": delta, "delta_pct": delta_pct}


def calculate_all_time_stats(df: pd.DataFrame) -> Dict[str, float]:
    """Calculate all-time statistics across entire DataFrame using accurate 24h lookup."""
    if df is None or df.empty:
        return {
            "current_price": 0.0,
            "ath": 0.0,
            "atl": 0.0,
            "avg_volume": 0.0,
            "price_change_24h": 0.0,
        }

    current = float(df["Close"].iloc[-1])
    ref_24h = get_price_at_interval(df, "24h")
    pct_24h = calculate_change_percent(current, ref_24h)
    return {
        "current_price": current,
        "ath": float(df["High"].max()),
        "atl": float(df["Low"].min()),
        "avg_volume": float(df["Volume"].mean()),
        "price_change_24h": float(pct_24h) if pct_24h is not None else 0.0,
    }


def calculate_period_stats(df: pd.DataFrame) -> Dict[str, float]:
    """Calculate statistics for a filtered time-period DataFrame."""
    if df is None or df.empty:
        return {
            "current_price": 0.0,
            "period_change": 0.0,
            "period_high": 0.0,
            "period_low": 0.0,
            "avg_volume": 0.0,
            "data_points": 0,
        }

    current = float(df["Close"].iloc[-1])
    start_price = float(df["Close"].iloc[0])
    pct_change = calculate_change_percent(current, start_price)
    return {
        "current_price": current,
        "period_change": float(pct_change) if pct_change is not None else 0.0,
        "period_high": float(df["High"].max()),
        "period_low": float(df["Low"].min()),
        "avg_volume": float(df["Volume"].mean()),
        "data_points": len(df),
    }


def get_indicator_values(df: pd.DataFrame) -> Dict[str, Optional[Union[float, str]]]:
    """Extract latest technical indicator values and SMA trend signal from DataFrame."""
    if df is None or df.empty:
        return {
            "sma_50": None,
            "sma_200": None,
            "ema_50": None,
            "ema_200": None,
            "trend": None,
        }

    def _latest(col: str) -> Optional[float]:
        if col not in df.columns or pd.isna(df[col].iloc[-1]):
            return None
        return float(df[col].iloc[-1])

    sma_50 = _latest("SMA_50")
    sma_200 = _latest("SMA_200")
    trend = None
    if sma_50 is not None and sma_200 is not None:
        trend = "bullish" if sma_50 > sma_200 else "bearish"

    return {
        "sma_50": sma_50,
        "sma_200": sma_200,
        "ema_50": _latest("EMA_50"),
        "ema_200": _latest("EMA_200"),
        "trend": trend,
    }



def calculate_range_stats(df: pd.DataFrame, days: int) -> Dict[str, float]:
    """Calculate high, low, absolute range delta, and percent range for the last `days`."""
    if df is None or df.empty:
        return {"high": 0.0, "low": 0.0, "delta": 0.0, "delta_pct": 0.0}

    cutoff = df["Date"].max() - pd.Timedelta(days=days)
    window_df = df[df["Date"] >= cutoff]
    if window_df.empty:
        return {"high": 0.0, "low": 0.0, "delta": 0.0, "delta_pct": 0.0}

    high = float(window_df["High"].max())
    low = float(window_df["Low"].min())
    delta = high - low
    delta_pct = (delta / low * 100.0) if low > 0 else 0.0
    return {"high": high, "low": low, "delta": delta, "delta_pct": delta_pct}


def calculate_all_time_stats(df: pd.DataFrame) -> Dict[str, float]:
    """Calculate all-time statistics across entire DataFrame using accurate 24h lookup."""
    if df is None or df.empty:
        return {
            "current_price": 0.0,
            "ath": 0.0,
            "atl": 0.0,
            "avg_volume": 0.0,
            "price_change_24h": 0.0,
        }

    current = float(df["Close"].iloc[-1])
    ref_24h = get_price_at_interval(df, "24h")
    pct_24h = calculate_change_percent(current, ref_24h)
    return {
        "current_price": current,
        "ath": float(df["High"].max()),
        "atl": float(df["Low"].min()),
        "avg_volume": float(df["Volume"].mean()),
        "price_change_24h": float(pct_24h) if pct_24h is not None else 0.0,
    }


def calculate_period_stats(df: pd.DataFrame) -> Dict[str, float]:
    """Calculate statistics for a filtered time-period DataFrame."""
    if df is None or df.empty:
        return {
            "current_price": 0.0,
            "period_change": 0.0,
            "period_high": 0.0,
            "period_low": 0.0,
            "avg_volume": 0.0,
            "data_points": 0,
        }

    current = float(df["Close"].iloc[-1])
    start_price = float(df["Close"].iloc[0])
    pct_change = calculate_change_percent(current, start_price)
    return {
        "current_price": current,
        "period_change": float(pct_change) if pct_change is not None else 0.0,
        "period_high": float(df["High"].max()),
        "period_low": float(df["Low"].min()),
        "avg_volume": float(df["Volume"].mean()),
        "data_points": len(df),
    }


def get_indicator_values(df: pd.DataFrame) -> Dict[str, Optional[Union[float, str]]]:
    """Extract latest technical indicator values and SMA trend signal from DataFrame."""
    if df is None or df.empty:
        return {
            "sma_50": None,
            "sma_200": None,
            "ema_50": None,
            "ema_200": None,
            "trend": None,
        }

    def _latest(col: str) -> Optional[float]:
        if col not in df.columns or pd.isna(df[col].iloc[-1]):
            return None
        return float(df[col].iloc[-1])

    sma_50 = _latest("SMA_50")
    sma_200 = _latest("SMA_200")
    trend = None
    if sma_50 is not None and sma_200 is not None:
        trend = "bullish" if sma_50 > sma_200 else "bearish"

    return {
        "sma_50": sma_50,
        "sma_200": sma_200,
        "ema_50": _latest("EMA_50"),
        "ema_200": _latest("EMA_200"),
        "trend": trend,
    }