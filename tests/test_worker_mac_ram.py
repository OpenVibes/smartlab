"""macOS has no /proc/meminfo: the worker reads `vm_stat` for the RAM bar instead."""

import importlib.util
from pathlib import Path

VM_STAT = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                                     4482.
Pages active:                                 202102.
Pages inactive:                               197203.
Pages wired down:                             168505.
Pages purgeable:                                 946.
"Translation faults":                      220375813.
Anonymous pages:                              258133.
Pages occupied by compressor:                 428941.
"""


def load_worker():
    p = Path(__file__).resolve().parents[1] / "smartlab_server" / "agent" / "worker.py"
    spec = importlib.util.spec_from_file_location("smartlab_worker_under_test", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_mac_ram_used_counts_app_wired_and_compressed(monkeypatch):
    w = load_worker()
    monkeypatch.setattr(w, "run_out", lambda cmd, timeout=5: VM_STAT if cmd == ["vm_stat"] else "")
    expected = (258133 - 946 + 168505 + 428941) * 16384 / 2**30
    assert abs(w.mac_ram_used() - expected) < 1e-9


def test_mac_ram_used_without_vm_stat(monkeypatch):
    w = load_worker()
    monkeypatch.setattr(w, "run_out", lambda cmd, timeout=5: "")
    assert w.mac_ram_used() == 0.0
