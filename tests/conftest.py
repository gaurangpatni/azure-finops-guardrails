"""Shared fixtures. The repository root is on sys.path (pyproject.toml: pythonpath)."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
import yaml

from finops.pricing import PriceBook

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def policy() -> dict:
    return yaml.safe_load((ROOT / "config" / "cost-policy.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def prices(policy) -> PriceBook:
    return PriceBook(ROOT / policy["price_snapshot"])


@pytest.fixture
def tf(tmp_path):
    """Write Terraform files into a temporary module: tf({"main.tf": "..."}) -> directory."""

    def write(files: dict[str, str]) -> Path:
        for name, body in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(body), encoding="utf-8")
        return tmp_path

    return write
