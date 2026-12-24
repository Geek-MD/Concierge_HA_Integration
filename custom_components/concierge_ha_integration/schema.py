"""Use the validation engine native to the running Home Assistant release."""
from importlib import import_module
from types import ModuleType

from homeassistant.helpers import config_validation as cv


def schema_module(platform_schema: object) -> ModuleType:
    """Select HA's engine even when both validation libraries are installed."""
    engine = type(platform_schema).__module__.split(".", 1)[0]
    if engine not in {"voluptuous", "probatio"}:
        raise RuntimeError(f"Unsupported Home Assistant validation engine: {engine}")
    return import_module(engine)


vol = schema_module(cv.PLATFORM_SCHEMA)
