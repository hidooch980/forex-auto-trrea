"""Read-only MT5 adapter. Returns closed bars only; no order_send import or call exists."""
import math
TIMEFRAME_NAMES = {
    "TIMEFRAME_M1", "TIMEFRAME_M5", "TIMEFRAME_M15", "TIMEFRAME_M30",
    "TIMEFRAME_H1", "TIMEFRAME_H4", "TIMEFRAME_D1", "TIMEFRAME_W1",
    "TIMEFRAME_MN1",
}


def connect():
    try:
        import MetaTrader5 as mt5
    except ImportError as e:
        raise RuntimeError("Install MetaTrader5 on supported Windows environment") from e
    if not mt5.initialize():
        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")
    return mt5


def snapshot(symbol="EURUSD", timeframe_name="TIMEFRAME_M1", bars=300):
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must be non-empty text")
    if timeframe_name not in TIMEFRAME_NAMES:
        raise ValueError("unsupported MT5 timeframe")
    if isinstance(bars, bool) or not isinstance(bars, int) or not 1 <= bars <= 10000:
        raise ValueError("bars must be an integer between 1 and 10000")
    mt5 = connect()
    try:
        timeframe = getattr(mt5, timeframe_name)
        # MT5 position 0 is the still-forming candle; position 1 starts at the latest closed bar.
        rates = mt5.copy_rates_from_pos(symbol, timeframe, 1, bars)
        if rates is None or len(rates) == 0:
            raise RuntimeError(f"copy_rates returned no closed bars: {mt5.last_error()}")
        info = mt5.symbol_info(symbol)
        tick = mt5.symbol_info_tick(symbol)
        if info is None:
            raise RuntimeError("MT5 symbol specification is unavailable")
        if tick is None:
            raise RuntimeError("MT5 current quote is unavailable")
        if (isinstance(info.point, bool) or not isinstance(info.point, (int, float))
                or not math.isfinite(info.point) or info.point <= 0
                or isinstance(info.digits, bool) or not isinstance(info.digits, int)
                or info.digits < 0):
            raise RuntimeError("MT5 symbol specification is invalid")
        if (any(isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value <= 0 for value in (tick.bid, tick.ask))
                or tick.ask < tick.bid):
            raise RuntimeError("MT5 quote is invalid")
        return {
            "rates": rates,
            "point": info.point,
            "digits": info.digits,
            "bid": tick.bid,
            "ask": tick.ask,
            "bar_state": "CLOSED_ONLY",
            "source": "MT5_TERMINAL_READ_ONLY",
        }
    finally:
        mt5.shutdown()


def send_order(*args, **kwargs):
    raise RuntimeError("Trading disabled: this adapter is read-only; order execution is not implemented.")
