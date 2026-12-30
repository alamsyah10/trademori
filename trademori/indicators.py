"""Close-based indicators. All arithmetic uses Decimal, including the seed."""
from .model import D, ZERO


def ema(prices, period):
    if period < 2 or len(prices) < period:
        raise ValueError("Data EMA belum cukup.")
    average = sum(prices[:period]) / period
    alpha = D(2) / (period + 1)
    for price in prices[period:]:
        average += alpha * (price - average)
    return average


def rsi(prices, period):
    if period < 2 or len(prices) <= period:
        raise ValueError("Data RSI belum cukup.")
    changes = [b - a for a, b in zip(prices, prices[1:])]
    gain = sum((max(change, ZERO) for change in changes[:period]), ZERO) / period
    loss = sum((max(-change, ZERO) for change in changes[:period]), ZERO) / period
    for change in changes[period:]:
        gain = (gain * (period - 1) + max(change, ZERO)) / period
        loss = (loss * (period - 1) + max(-change, ZERO)) / period
    return D(50) if gain == loss == 0 else 100 * gain / (gain + loss)


def lower_band(prices, period, deviation):
    if period < 2 or len(prices) < period:
        raise ValueError("Data Bollinger belum cukup.")
    window = prices[-period:]
    mean = sum(window) / period
    variance = sum((x - mean) ** 2 for x in window) / period
    return mean - deviation * variance.sqrt()
