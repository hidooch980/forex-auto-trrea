import sys
from types import SimpleNamespace

import pytest

from src import mt5_readonly


class FakeMT5:
    TIMEFRAME_M15 = 15

    def __init__(self, rates=None):
        self.rates = [(1,)] if rates is None else rates
        self.calls = []
        self.closed = False

    def initialize(self):
        return True

    def copy_rates_from_pos(self, symbol, timeframe, start_pos, count):
        self.calls.append((symbol, timeframe, start_pos, count))
        return self.rates

    def symbol_info(self, symbol):
        return SimpleNamespace(point=0.0001, digits=5)

    def symbol_info_tick(self, symbol):
        return SimpleNamespace(bid=1.1, ask=1.1002)

    def shutdown(self):
        self.closed = True

    def last_error(self):
        return (0, "ok")


def test_snapshot_requests_closed_bars_and_always_shuts_down(monkeypatch):
    fake = FakeMT5()
    monkeypatch.setitem(sys.modules, "MetaTrader5", fake)
    result = mt5_readonly.snapshot("EURUSD", "TIMEFRAME_M15", 120)
    assert fake.calls == [("EURUSD", 15, 1, 120)]
    assert result["bar_state"] == "CLOSED_ONLY"
    assert result["source"] == "MT5_TERMINAL_READ_ONLY"
    assert fake.closed


def test_snapshot_rejects_empty_rates_and_shuts_down(monkeypatch):
    fake = FakeMT5(rates=[])
    monkeypatch.setitem(sys.modules, "MetaTrader5", fake)
    with pytest.raises(RuntimeError, match="no closed bars"):
        mt5_readonly.snapshot("EURUSD", "TIMEFRAME_M15", 10)
    assert fake.closed


@pytest.mark.parametrize("bars", [0, -1, True, 1.5, 10001])
def test_snapshot_rejects_invalid_bar_count_before_connecting(bars):
    with pytest.raises(ValueError, match="bars"):
        mt5_readonly.snapshot("EURUSD", "TIMEFRAME_M15", bars)


def test_snapshot_rejects_unknown_timeframe():
    with pytest.raises(ValueError, match="timeframe"):
        mt5_readonly.snapshot("EURUSD", "TIMEFRAME_S7", 10)


def test_send_order_is_permanently_disabled():
    with pytest.raises(RuntimeError, match="Trading disabled"):
        mt5_readonly.send_order("EURUSD")


def test_snapshot_rejects_crossed_or_non_finite_quotes(monkeypatch):
    fake = FakeMT5()
    fake.symbol_info_tick = lambda symbol: SimpleNamespace(bid=1.1002, ask=float("nan"))
    monkeypatch.setitem(sys.modules, "MetaTrader5", fake)
    with pytest.raises(RuntimeError, match="quote is invalid"):
        mt5_readonly.snapshot("EURUSD", "TIMEFRAME_M15", 10)
    assert fake.closed


def test_snapshot_rejects_invalid_symbol_specification(monkeypatch):
    fake = FakeMT5()
    fake.symbol_info = lambda symbol: SimpleNamespace(point=0, digits=5)
    monkeypatch.setitem(sys.modules, "MetaTrader5", fake)
    with pytest.raises(RuntimeError, match="specification is invalid"):
        mt5_readonly.snapshot("EURUSD", "TIMEFRAME_M15", 10)
    assert fake.closed
