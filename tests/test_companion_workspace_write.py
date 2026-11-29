"""The companion dispatch starts a Codex child in `workspace-write`, not in `restricted` (fake-only).

`restricted` starts Codex without sandbox flags (source review A5/finding 3c). `workspace-write` confines writes to the
SDK work tree (plus the launcher's standard temp directories) and switches the network off. Additional writable
directories are deliberately not offered: that is a rights decision that is still open.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import companion_dispatch as dispatch  # noqa: E402
import session_boot  # noqa: E402
from test_companion_dispatch import _admission, _file, _fixture  # noqa: E402


def _run(tmp_path, claim, config, monkeypatch):
    monkeypatch.setattr(session_boot, "companion_ack", lambda *a, **k: {"acceptance_evidence": {"pid": 1}})
    return dispatch.dispatch_companion(claim["session_id"], _file(tmp_path, _admission(claim)), config=config)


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
