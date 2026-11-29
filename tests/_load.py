"""Laddar en modul ur integrationen via filsökväg, utan att importera paketet (som kräver Home Assistant)."""

import importlib.util
from pathlib import Path
import sys

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "smgd_volvo"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"smgd_volvo_{name}", COMPONENT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module
