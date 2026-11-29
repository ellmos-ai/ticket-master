"""PR B: the companion dispatch starts a Codex child in `workspace-write`, not in `restricted` (fake-only).

`restricted` starts Codex without sandbox flags (source review A5/finding 3c). `workspace-write` confines writes to the
SDK work tree and switches the network off; extra writable roots exist only through the local config key
`agent_launcher_writable_roots` (default: none) and only if the installed AgentLauncher can honor them.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import companion_dispatch as dispatch  # noqa: E402
import session_boot  # noqa: E402
from test_companion_dispatch import _admission, _file, _fixture  # noqa: E402


def _run(tmp_path, claim, config, monkeypatch):
    monkeypatch.setattr(session_boot, "companion_ack", lambda *a, **k: {"acceptance_evidence": {"pid": 1}})
    return dispatch.dispatch_companion(claim["session_id"], _file(tmp_path, _admission(claim)), config=config)


def _with_writable_roots_support(monkeypatch, calls):
    """The fixture's fake launcher takes **kwargs; give start() an explicit `writable_roots` parameter."""
    plain = dispatch._runtime()
    base = plain[3].AgentLauncher

    class RootsLauncher(base):
        def start(self, name, *, writable_roots=(), **kwargs):
            kwargs["writable_roots"] = writable_roots
            return super().start(name, **kwargs)

    monkeypatch.setattr(dispatch, "_runtime", lambda: (
        *plain[:3], SimpleNamespace(AgentLauncher=RootsLauncher, AgentProcessRegistry=plain[3].AgentProcessRegistry),
        plain[4]))


# ---- permission mode ---------------------------------------------------------------------------

def test_codex_companion_starts_in_workspace_write_without_extra_roots(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    assert _run(tmp_path, claim, config, monkeypatch)["status"] == "accepted"
    kwargs = calls[0][1]
    assert kwargs["permission_mode"] == "workspace-write" and kwargs["headless"] is True
    # negative control: nothing is added to the launcher call that could widen the write scope
    assert "writable_roots" not in kwargs and "cwd" not in kwargs and "allowed_tools" not in kwargs


@pytest.mark.parametrize("provider, mode", [("codex", "workspace-write"), ("claude", "restricted"),
                                           ("agy", "restricted"), ("kimi", "restricted")])
def test_only_codex_is_moved_to_workspace_write(provider, mode):
    assert dispatch._permission_mode(provider) == mode


# ---- writable roots from the local config -----------------------------------------------------

def test_configured_roots_are_validated_resolved_and_passed(tmp_path, monkeypatch):
    extra = tmp_path / "extra"
    extra.mkdir()
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    _with_writable_roots_support(monkeypatch, calls)
    config["agent_launcher_writable_roots"] = [str(extra)]
    assert _run(tmp_path, claim, config, monkeypatch)["status"] == "accepted"
    assert calls[0][1]["writable_roots"] == [str(extra.resolve())]


def test_configured_roots_without_launcher_support_refuse_before_any_attempt(tmp_path, monkeypatch):
    extra = tmp_path / "extra"
    extra.mkdir()
    claim, calls, config = _fixture(tmp_path, monkeypatch)  # fake start(**kwargs) has no named writable_roots
    config["agent_launcher_writable_roots"] = [str(extra)]
    with pytest.raises(ValueError, match="writable_roots"):
        _run(tmp_path, claim, config, monkeypatch)
    assert calls == [] and not list(tmp_path.rglob("*.dispatch-attempt"))


def test_an_empty_roots_list_is_the_default(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    config["agent_launcher_writable_roots"] = []
    assert _run(tmp_path, claim, config, monkeypatch)["status"] == "accepted"
    assert "writable_roots" not in calls[0][1]


@pytest.mark.parametrize("bad", [
    "C:/x", {"a": 1}, 3, [""], [" "], [3], [None], ["relative/dir"], ["<HOME>/does-not-exist-dir"],
])
def test_invalid_roots_are_refused_before_any_attempt(tmp_path, monkeypatch, bad):
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    config["agent_launcher_writable_roots"] = bad
    with pytest.raises(ValueError, match="agent_launcher_writable_roots"):
        _run(tmp_path, claim, config, monkeypatch)
    assert calls == [] and not list(tmp_path.rglob("*.dispatch-attempt"))


def test_home_and_drive_roots_are_refused(tmp_path, monkeypatch):
    claim, calls, config = _fixture(tmp_path, monkeypatch)  # Path.home() is tmp_path here
    for bad in (str(tmp_path), str(Path(tmp_path.anchor))):
        config["agent_launcher_writable_roots"] = [bad]
        with pytest.raises(ValueError, match="agent_launcher_writable_roots"):
            _run(tmp_path, claim, config, monkeypatch)
    assert calls == []


def test_duplicate_roots_are_refused(tmp_path, monkeypatch):
    extra = tmp_path / "extra"
    extra.mkdir()
    claim, calls, config = _fixture(tmp_path, monkeypatch)
    config["agent_launcher_writable_roots"] = [str(extra), str(extra)]
    with pytest.raises(ValueError, match="agent_launcher_writable_roots"):
        _run(tmp_path, claim, config, monkeypatch)


# ---- real AgentLauncher argv (only where agent_launcher is importable) --------------------------

def test_real_launcher_workspace_write_codex_argv_confines_writes_and_network(tmp_path):
    providers = pytest.importorskip("agent_launcher.providers")
    prompt = tmp_path / "role.md"
    prompt.write_text("role", encoding="utf-8")
    try:
        plan = providers.build_provider_plan("codex", prompt_file=prompt, request="go", cwd=tmp_path, model="gpt-6-luna",
                                             effort="high", session_name="x", executable="codex",
                                             workspace_write=True, mcp_servers=())
    except TypeError:
        pytest.skip("installed agent_launcher predates workspace-write")
    argv = list(plan.commands[0])
    assert argv[argv.index("--sandbox") + 1] == "workspace-write"
    assert "sandbox_workspace_write.network_access=false" in argv
    assert "sandbox_workspace_write.writable_roots=[]" in argv
