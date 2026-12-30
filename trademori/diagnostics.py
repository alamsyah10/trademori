"""Bounded, read-only diagnostics. Never invoke a live trading session."""
from time import sleep

from .stream import OrderBookFeed

SAMPLE_SECONDS = 20


def diagnose_orderbook(*, feed_factory=OrderBookFeed, wait=sleep):
    """Observe a single managed subscription over a fixed 20-second sample."""
    feed = feed_factory()
    try:
        feed.start()
        wait(SAMPLE_SECONDS)
        stats = feed.snapshot()
    finally:
        feed.stop()
    stable = (stats["quote_state"] == "fresh" and stats["accepted"] >= 2
              and not stats["failures"] and not stats["gaps"] and not stats["rejected"])
    if stable:
        outcome = "OK · snapshot baru diterima"
    elif stats["quote_state"] != "fresh":
        outcome = stats["message"]
    elif stats["accepted"] < 2:
        outcome = "Belum cukup snapshot dengan timestamp berbeda"
    else:
        outcome = "Feed sempat bermasalah selama pemeriksaan"
    message = (f"WebSocket order book ({SAMPLE_SECONDS} dtk) · {outcome}"
               f" · frame {stats['frames']} · valid {stats['accepted']} · duplikat {stats['duplicates']}"
               f" · ditolak {stats['rejected']} · reconnect {stats['reconnects']}"
               f" · kegagalan {stats['failures']} · jeda {stats['gaps']}")
    if stats["last_error"] and stats["last_error"] != outcome:
        message += " · kejadian terakhir: " + stats["last_error"]
    return dict(ok=stable, message=message, seconds=SAMPLE_SECONDS, feed=stats)
