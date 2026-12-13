"""Shadow-only XAUUSD M5 scalper research (signals + offline simulation only).

This package has NO order path. It never imports the MT5 terminal API and never sends
orders. It exists to test pre-registered M5 scalping rules honestly on real
bars and real ticks after costs.
"""

SHADOW_ONLY = True
