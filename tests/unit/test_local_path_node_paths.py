"""Regression checks for node-local storage bind mounts in Gen-2 Butane configs."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUTANE_DIR = ROOT / "clusters/exo-prime/butane"


def test_local_path_uses_each_nodes_data_mount():
    for node in ("exo-prime", "exo-0", "exo-1"):
        text = (BUTANE_DIR / f"{node}.bu").read_text(encoding="utf-8")
        assert "/var/mnt/data/local-path" in text, f"{node}.bu missing /var/mnt/data/local-path"
        assert "/var/lib/local-path-provisioner" in text, f"{node}.bu missing local-path-provisioner mount"
