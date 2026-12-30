"""Signal definitions shared by historical and forward simulations."""
from collections.abc import Callable
from dataclasses import asdict, dataclass

from .model import Bar, D, number

DEFAULT = "opening_range_breakout"
LAST_SIGNAL = 18


def breakout(closed: list[Bar]) -> bool:
    # Decision after a completed candle. No entry in the final 30 minutes.
    if not 4 <= len(closed) <= LAST_SIGNAL:
        return False
    level = max(b.high for b in closed[:3])
    last = closed[-1]
    previous_volume = sum(b.volume for b in closed[-4:-1])
    return (closed[-2].close <= level < last.close
            and last.volume * D(3) > previous_volume > 0)


@dataclass(frozen=True)
class Parameter:
    key: str
    label: str
    default: int
    minimum: int
    maximum: int
    step: str = "1"

    def parse(self, raw):
        value = number(raw, self.minimum, self.maximum)
        if value % D(self.step):
            raise ValueError(f"{self.label} harus kelipatan {self.step}.")
        return int(value) if self.step == "1" else value


@dataclass(frozen=True)
class Definition:
    label: str
    description: str
    signal: Callable[..., bool]
    warmup: int = 0
    fields: tuple[Parameter, ...] = ()


REGISTRY = {
    DEFAULT: Definition(
        "Breakout 15 menit",
        "Harga penutupan menembus puncak tiga candle awal dengan volume di atas "
        "rata-rata tiga candle sebelumnya.",
        breakout,
    ),
}


@dataclass(frozen=True)
class Strategy:
    name: str = DEFAULT
    values: tuple = ()

    @property
    def definition(self):
        return REGISTRY[self.name]

    @property
    def params(self):
        return dict(self.values)

    @property
    def warmup(self):
        return self.definition.warmup

    def describe(self):
        return dict(strategy=self.name, params=self.params, warmup=self.warmup)

    def triggered(self, prior: list[Bar], closed: list[Bar]) -> bool:
        """The caller supplies only pre-session history and completed session bars."""
        if len(prior) != self.warmup or not 1 <= len(closed) <= LAST_SIGNAL:
            return False
        return self.definition.signal(prior + closed, **self.params)


def select(data):
    name = data.get("strategy", DEFAULT)
    if not isinstance(name, str) or name not in REGISTRY:
        raise ValueError("Strategi tidak dikenal.")
    raw = data.get("params", {})
    fields = REGISTRY[name].fields
    if not isinstance(raw, dict) or raw.keys() - {f.key for f in fields}:
        raise ValueError("Parameter tidak sesuai dengan strategi.")
    params = {f.key: f.parse(raw.get(f.key, f.default)) for f in fields}
    return Strategy(name, tuple(params.items()))


def catalog():
    return [dict(name=name, label=spec.label, description=spec.description,
                 warmup=spec.warmup, fields=[asdict(field) for field in spec.fields])
            for name, spec in REGISTRY.items()]
