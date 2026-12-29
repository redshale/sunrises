"""Configuration from [tool.sunrises] in the nearest pyproject.toml."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

from .rules_ids import RULE_IDS


class ConfigError(Exception):
    pass


@dataclass
class Config:
    disable: list[str] = field(default_factory=list)
    extra_banned: list[str] = field(default_factory=list)
    max_em_dashes: int = 2
    max_inline_code: int = 3

    def enabled(self) -> set[str]:
        return set(RULE_IDS) - set(self.disable)


def _find_pyproject(start: Path) -> Path | None:
    for d in [start, *start.parents]:
        p = d / "pyproject.toml"
        if p.is_file():
            return p
    return None


def load_config(start: Path | None = None) -> Config:
    path = _find_pyproject((start or Path.cwd()).resolve())
    if path is None:
        return Config()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as e:
        raise ConfigError(f"{path}: {e}") from e
    table = data.get("tool", {}).get("sunrises", {})
    cfg = Config()
    disable = table.get("disable", [])
    unknown = [r for r in disable if r not in RULE_IDS]
    if unknown:
        raise ConfigError(f"{path}: unknown rule id(s): {', '.join(unknown)}")
    cfg.disable = list(disable)
    cfg.extra_banned = [str(p) for p in table.get("extra-banned", table.get("extra_banned", []))]
    for key, attr in (
        ("max-em-dashes", "max_em_dashes"),
        ("max-inline-code", "max_inline_code"),
    ):
        if key in table:
            v = table[key]
            if not isinstance(v, int) or v < 0:
                raise ConfigError(f"{path}: {key} must be a non-negative integer")
            setattr(cfg, attr, v)
    return cfg
