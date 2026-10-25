"""Zero-process probes for the Linux qualification harness ownership gates."""

import os
from pathlib import Path

import native_acceptance as target
import pytest


def probe(monkeypatch, *, release_at=None, changed_birth=False, wrong_parent=False):
    events, ownership_reads, stat_reads = [], [0], [0]
    binary, workspace = Path("inert-cli"), Path("inert-workspace")

    class ProbePath:
        def __init__(self, value):
            self.value = str(value)

        def __truediv__(self, name):
            return ProbePath(self.value + "/" + str(name))

        def resolve(self):
            events.append(self.value.rsplit("/", 1)[-1])
            return binary if self.value.endswith("/exe") else workspace

        def read_text(self):
            events.append("stat")
            stat_reads[0] += 1
            parent = -1 if wrong_parent else os.getpid()
            birth = 1002 if changed_birth and stat_reads[0] > 1 else 1001
            fields = ["S", str(parent)] + ["0"] * 17 + [str(birth)]
            return "123 (inert fixture) " + " ".join(fields)

    def own():
        ownership_reads[0] += 1
        return set() if release_at and ownership_reads[0] >= release_at else {"123"}

    monkeypatch.setattr(target, "Path", ProbePath)
    monkeypatch.setattr(target, "owned_children", own)
    monkeypatch.setattr(target, "sha", lambda _: "inert-digest")
    return lambda: target.owned_child(binary, workspace), events, ownership_reads


@pytest.mark.parametrize(
    "release_at,allowed_reads",
    [
        (2, []),
        (3, ["stat"]),
        (4, ["stat", "exe"]),
        (5, ["stat", "exe", "cwd"]),
        (6, ["stat", "exe", "cwd", "stat"]),
    ],
)
def test_released_child_is_rejected_before_each_next_metadata_read(monkeypatch, release_at, allowed_reads):
    run, events, checks = probe(monkeypatch, release_at=release_at)
    with pytest.raises(ValueError, match="no longer a direct own child"):
        run()
    assert checks[0] == release_at and events == allowed_reads


def test_live_own_child_requires_parent_and_stable_birth_rechecked_at_end(monkeypatch):
    run, events, checks = probe(monkeypatch)
    receipt = run()
    assert receipt == {
        "pid": 123,
        "parent_pid": os.getpid(),
        "start_ticks": 1001,
        "executable_sha256": "inert-digest",
        "identity_verified": True,
    }
    assert events == ["stat", "exe", "cwd", "stat"] and checks[0] == 6


@pytest.mark.parametrize("arguments", [{"wrong_parent": True}, {"changed_birth": True}])
def test_parent_or_birth_mismatch_never_qualifies_a_process(monkeypatch, arguments):
    run, _, _ = probe(monkeypatch, **arguments)
    with pytest.raises(ValueError, match="identity differs|identity changed"):
        run()
