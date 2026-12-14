"""Shadow-only XAUUSD M5 scalper research (signals + offline simulation only).

This package has NO order path and never sends orders. Only shadow_live.py attaches to a
running terminal, through read-only data calls on an allowlist enforced by its test. It exists to test pre-registered M5 scalping rules honestly on real
bars and real ticks after costs.
"""

SHADOW_ONLY = True
