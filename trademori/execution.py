"""Cash-only simulated fills. No exchange connection."""
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_CEILING, ROUND_FLOOR
from .model import Bar, D, Settings, ONE


@dataclass(frozen=True)
class Position:
    time: datetime
    units: D
    entry: D
    stop: D
    target: D
    planned_loss: D


def fee(value: D, cfg: Settings):
    # Assume a single fill, round up per side, ignore any subsequent rebate.
    amount = value * cfg.fee
    return amount if getattr(cfg, "fee_rounding", "ceil") == "exact" else amount.to_integral_value(rounding=ROUND_CEILING)


def fill_price(raw, cfg, buying):
    slip = cfg.slip + getattr(cfg, "spread", D(0))/2
    price = raw*(ONE+slip if buying else ONE-slip)
    tick = getattr(cfg, "tick", D(0))
    if tick:
        price = (price/tick).to_integral_value(rounding=ROUND_CEILING if buying else ROUND_FLOOR)*tick
    return price


def pnl(units, entry, raw_exit, cfg):
    value_in = units * entry
    fill = fill_price(raw_exit, cfg, False)
    value_out = units * fill
    fees = fee(value_in, cfg) + fee(value_out, cfg)
    return fill, fees, value_out - value_in - fees


def buy(time: datetime, raw: D, balance: D, cfg: Settings):
    entry = fill_price(raw, cfg, True)
    stop, target = entry * (ONE - cfg.stop), entry * (ONE + cfg.target)
    # Cap exposure at the starting capital, even after wins.
    budget = min(balance, cfg.capital)
    max_loss = budget * cfg.risk
    # At most two yen rounding overhead is included by checking exact fees.
    cost_per_lot = cfg.step * entry * (ONE + cfg.fee)
    loss_per_lot = cost_per_lot - cfg.step * fill_price(stop, cfg, False) * (ONE - cfg.fee)
    lots = min(budget // cost_per_lot, max_loss // loss_per_lot, getattr(cfg, "max_size", D("1e12")) // cfg.step)
    # For a small lot price, avoid a linear search through all fractional quantities.
    lo, hi = 0, int(lots)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        q = mid * cfg.step
        cost = q * entry + fee(q * entry, cfg)
        if cost <= budget and -pnl(q, entry, stop, cfg)[2] <= max_loss:
            lo = mid
        else:
            hi = mid - 1
    if not lo:
        return None, "Lot melebihi modal atau risiko"
    units = lo * cfg.step
    if units < getattr(cfg, "min_size", D(0)):
        return None, "Di bawah minimum order snapshot"
    if pnl(units, entry, target, cfg)[2] <= 0:
        return None, "Target habis oleh biaya"
    loss = -pnl(units, entry, stop, cfg)[2]
    return Position(time, units, entry, stop, target, loss), ""


def exit_price(pos: Position, bar: Bar, final: bool):
    if bar.open <= pos.stop:
        return bar.open, "Stop"
    if bar.open >= pos.target:
        return pos.target, "Target"
    # When both levels are touched in one candle, assume the stop was first.
    if bar.low <= pos.stop:
        return pos.stop, "Stop"
    if bar.high >= pos.target:
        return pos.target, "Target"
    if final:
        return bar.close, "Akhir sesi"
    return None


def sell(pos: Position, raw: D, reason: str, time: datetime, cfg: Settings):
    fill, fees, net = pnl(pos.units, pos.entry, raw, cfg)
    return dict(day=str(pos.time.date()), entered=pos.time.strftime("%H:%M"),
                exited=time.strftime("%H:%M"), entry=pos.entry, exit=fill, qty=pos.units,
                reason=reason, fees=fees, net=net, planned=pos.planned_loss)
