"""Run configuration: plan section 3's baselines, the device presets and the die points.

Values come from TOML files under ``configs/``. Every device value is tagged
``uncalibrated``; every value that rests on an open item of plan section 7 names it
(see ``placeholders.py``). A run is one flat ``RunConfig``; sweeps vary its fields.
"""

from __future__ import annotations

import math
import tomllib
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

from functools import lru_cache

from .models import MODELS, WeightFormat, flash_sizes
from .placeholders import UNCALIBRATED

CONFIG_DIR = Path(__file__).resolve().parent.parent / "configs"


def load_toml(path: Path | str) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def die_points() -> dict[str, dict]:
    return {p.stem: load_toml(p) for p in sorted((CONFIG_DIR / "dies").glob("*.toml"))}


def presets() -> dict[str, dict]:
    return {p.stem: load_toml(p) for p in sorted((CONFIG_DIR / "presets").glob("*.toml"))}


@dataclass(frozen=True)
class RunConfig:
    """One simulated configuration. Units are in the field names."""

    model: str = "k2"
    preset: str = "drone"
    status: str = UNCALIBRATED
    # placement and formats
    placement: str = "P1"
    shared_format: str = "routed"
    routed_group: int = 0  # K2 only: weights per scale of the INT4 experts; 0 = as released (32)
    dram_format_bytes: float = 1.0
    context: int = 8192
    kda_state_bytes: int = 2
    # device (from the preset and die point unless overridden)
    dram_GBps: float = 0.0
    ext_iface_GBps: float = 0.0
    main_chip_TOPS: float = 0.0
    rber: float = 0.0
    die_point: str = ""
    capacity_bytes: float = 0.0
    planes: int = 0
    page_bytes: int = 0
    tR_us: float = 0.0
    fill: float = 1.0
    n_dies: int = 0  # 0: as many as the experts need at this fill
    # planes and datapath
    tR_cv: float = 0.2
    latches: int = 3
    sense_cap: float = 1.0
    beta_p: float = 0.5
    t_mac_us: float = 0.0  # datapath time per page; 0: beta_p * tR
    # read timing: "fixed" (every page tR) or "state" (by retained wordline / block, HBFound)
    read_timing: str = "fixed"
    state_layout: str = "id"  # "id", "coact" or "coact_half" (flash.StateTiming)
    t_wl_us: float = 0.25
    t_blk_us: float = 0.35
    t_cmd_us: float = 0.31
    strings_per_wl: int = 4
    pages_per_block: int = 256
    io_GBps: float = 8.0
    io_lat_us: float = 5.0
    # layout and routing
    layout: str = "L1"
    l2_on_die_sums: bool = True
    l2_partial_bytes: int = 4
    routing: str = "uniform"
    zipf_s: float = 0.0
    routing_prediction: bool = False
    # bit errors and ECC
    clustered: bool = False
    ecc_variant: str = "cfirst"
    codeword_bytes: int = 1024
    t: int = 16
    decoders: int = 2
    t_dec_us: float = 2.0
    t_ctrl_us: float = 50.0
    embed_read_us: float = 60.0
    # transfer baseline
    xfer_q_scale: float = 1.0
    xfer_prefetch: int = 1
    xfer_routing_ahead: int = 1
    xfer_stream_through: bool = False
    xfer_iface: str = "1x"  # "Nx" times the preset's interface, "planes", or GB/s
    seed: int = 1

    # -- derived --------------------------------------------------------------
    @property
    def shape(self):
        return _shape(self.model, self.routed_group)

    @property
    def sizes(self):
        return flash_sizes(self.shape, self.shared_format)

    @property
    def dies(self) -> int:
        if self.n_dies:
            return self.n_dies
        return math.ceil(self.sizes.total_bytes / (self.capacity_bytes * self.fill) - 1e-9)

    @property
    def n_planes(self) -> int:
        return self.dies * self.planes

    @property
    def tR(self) -> float:
        return self.tR_us * 1e-6

    @property
    def iface_GBps(self) -> float:
        """The transfer baseline's interface: a multiple of the preset's, the planes'
        summed sensing bandwidth, or a figure in GB/s."""
        spec = str(self.xfer_iface).strip()
        if spec == "planes":
            return self.n_planes * self.page_bytes / self.tR / 1e9
        if spec.endswith("x"):
            return self.ext_iface_GBps * float(spec[:-1])
        return float(spec)

    @property
    def placeholders(self) -> list[str]:
        """Open items of plan section 7 that this configuration rests on."""
        keys = ["preset_parts", "shared_format"]
        if self.model == "k2-phone":
            keys += ["k2_phone_depth", "criteria_scope"]
        if self.model == "k3":
            keys += ["k3_fill", "p3", "robot_preset", "criteria_scope"]
        return keys

    def with_(self, **kw) -> "RunConfig":
        return replace(self, **kw)

    def as_row(self) -> dict:
        row = asdict(self)
        row["n_dies_used"] = self.dies
        row["n_planes"] = self.n_planes
        row["placeholders"] = " ".join(self.placeholders)
        return row


@lru_cache(maxsize=None)
def _shape(model: str, routed_group: int):
    """The model, with K2's INT4 group size changed if asked (plan section 3: 32 or 128)."""
    m = MODELS[model]
    if not routed_group or routed_group == m.routed_format.group:
        return m
    if m.routed_format.name != "int4-g32":
        raise ValueError(f"{model}: the routed experts' format is fixed ({m.routed_format.name})")
    fmt = WeightFormat(f"int4-g{routed_group}", 4, routed_group, 16)
    return replace(m, routed_format=fmt)


_FIELDS = {f.name: f for f in fields(RunConfig)}
_DEVICE_KEYS = ("dram_GBps", "ext_iface_GBps", "main_chip_TOPS", "rber", "die_point")


def _coerce(name: str, value):
    """Turn a command-line or sweep value into the field's type."""
    typ = _FIELDS[name].type
    if isinstance(value, str):
        if typ in ("bool", bool):
            return value.lower() in ("1", "true", "yes", "on")
        if typ in ("int", int):
            return int(float(value))
        if typ in ("float", float):
            return float(value)
    if typ in ("int", int) and isinstance(value, float):
        return int(value)
    return value


def make_config(preset: str = "drone", model: str | None = None, **overrides) -> RunConfig:
    """The plan's baseline for one preset and model, with overrides applied.

    Device values come from the preset; the die point's values follow ``die_point``
    unless overridden individually.
    """
    pre = presets()[preset]
    defaults = load_toml(CONFIG_DIR / "defaults.toml")["values"]
    models = pre["models"]
    if model is None:
        model = next(iter(models))
    if model not in MODELS:
        raise KeyError(f"unknown model {model!r}")
    v = pre["values"]
    base = {
        "dram_GBps": float(v["dram_bw_GBps"]),
        "ext_iface_GBps": float(v["ext_iface_GBps"]),
        "main_chip_TOPS": float(v["main_chip_TOPS"]),
        "rber": float(v["rber"]),
        "die_point": v["die_point"],
        # a model the preset does not list runs at full fill
        "fill": float(models.get(model, {}).get("fill", 1.0)),
    }
    for k, val in defaults.items():
        if k in _FIELDS:
            base[k] = val
    for k, val in overrides.items():
        if k not in _FIELDS:
            raise KeyError(f"unknown parameter {k!r}")
        base[k] = _coerce(k, val)
    die = die_points()[base["die_point"]]["values"]
    for k in ("capacity_bytes", "planes", "page_bytes", "tR_us"):
        if k not in overrides:
            base[k] = die[k]
    base = {k: _coerce(k, val) for k, val in base.items()}
    return RunConfig(model=model, preset=preset, **base)


def preset_models(preset: str) -> list[str]:
    return list(presets()[preset]["models"])
