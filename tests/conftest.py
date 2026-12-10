from __future__ import annotations

import socket
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def human_output(monkeypatch):
    """pytest captures stdout, so it is never a terminal: without this every test would get AXI output."""
    monkeypatch.setenv("PLT_OUTPUT", "human")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never reach the network; a real connection attempt fails loudly."""

    def refuse(*args, **kwargs):
        raise RuntimeError("tests must not use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture
def make_show(tmp_path):
    """Build a show folder with empty files: make_show("Name", ["S01E01.mkv", "Season 2/x.mkv"])."""

    def build(name: str, files=()) -> Path:
        root = tmp_path / name
        root.mkdir(parents=True)
        for rel in files:
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        return root

    return build
