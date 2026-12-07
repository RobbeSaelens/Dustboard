"""Features are small modules dropped in this folder. Each one may define:

    routes(ctx) -> list[(method, path, handler)]   web routes, behind the login unless the path is in PUBLIC
    PUBLIC: tuple[str, ...]                        path prefixes that do their own authentication (a webhook token)
    on_robot(ctx, sn)                              called once the robot object exists (subscribe to sn here)
    on_stop(ctx)                                   called when Dustboard shuts down or the robot is forgotten

The browser side of a feature is a file in static/features/*.js, served together as /features.js.
A feature owns one sub-dict of the config (cfg.feature("name", defaults)) and decides what the browser may see of it.
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
from types import ModuleType

log = logging.getLogger("dustboard")


def load_features() -> list[ModuleType]:
    found: list[ModuleType] = []
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda i: i.name):
        if info.name.startswith("_"):
            continue
        try:
            found.append(importlib.import_module(f"{__name__}.{info.name}"))
        except Exception:
            log.exception("feature %s failed to load and is skipped", info.name)
    return found


def public_prefixes(features: list[ModuleType]) -> tuple[str, ...]:
    return tuple(p for f in features for p in getattr(f, "PUBLIC", ()))
