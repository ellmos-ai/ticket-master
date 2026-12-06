# -*- coding: utf-8 -*-
"""test_metadata.py - Metadata, badge, manifest, and documentation parity tests for ticket-master."""

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TEST_COUNT = 808
LAST_CHECKED = "2026-10-27"


def test_version_consistency():
    """Verify version parity across VERSION, pyproject.toml, README.md, README_de.md, CHANGELOG.md, and llms.txt."""
    version_file = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert version_file, "VERSION file is empty"

    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    version_match = re.search(r'version\s*=\s*"([^"]+)"', pyproject_text)
    assert version_match, "Version not found in pyproject.toml"
    version = version_match.group(1)
    assert version == version_file, f"Version mismatch: VERSION ({version_file}) != pyproject.toml ({version})"

    readme_en = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"version-{version}" in readme_en or f"Version: {version}" in readme_en or f"`{version}`" in readme_en

    readme_de = (REPO_ROOT / "README_de.md").read_text(encoding="utf-8")
    assert f"version-{version}" in readme_de or f"Version: {version}" in readme_de or f"`{version}`" in readme_de

    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## [{version}]" in changelog or "## [Unreleased]" in changelog

    llms_text = (REPO_ROOT / "llms.txt").read_text(encoding="utf-8")
    assert f"Version: `{version}`" in llms_text or f"Version: {version}" in llms_text


def test_badge_parity_and_links():
    """Verify README.md and README_de.md contain matching status badges and ecosystem links."""
    readme_en = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    readme_de = (REPO_ROOT / "README_de.md").read_text(encoding="utf-8")

    for keyword in [
        "License-MIT",
        "actions/workflows/tests.yml",
        "python-3.10",
        "Ecosystem-ellmos--ai",
        "Umbrella-open--bricks",
        "llms.txt",
    ]:
        assert keyword in readme_en, f"Badge keyword '{keyword}' missing in README.md"
        assert keyword in readme_de, f"Badge keyword '{keyword}' missing in README_de.md"

    test_badge = f"pytest-{EXPECTED_TEST_COUNT}%20passed"
    assert test_badge in readme_en
    assert test_badge in readme_de
    for contract_token in (
        "ROUTING_SCHEMA", ".to-", ".via-", ".claim-", "SYSTEM_LEDGER",
        "route_intent", "create_routed_ticket", "Clutch", ".SYNC",
    ):
        assert contract_token in readme_en, contract_token
        assert contract_token in readme_de, contract_token
    assert "Ausführungsauflösung" in readme_de


def test_ci_workflow_integrity():
    """Verify GitHub Actions CI workflow exists, tests across Python 3.10-3.13 on ubuntu and windows, and includes ruff."""
    ci_path = REPO_ROOT / ".github" / "workflows" / "tests.yml"
    assert ci_path.is_file(), "CI workflow .github/workflows/tests.yml missing"
    content = ci_path.read_text(encoding="utf-8")

    assert re.search(r"actions/checkout@v\d+", content)
    assert re.search(r"actions/setup-python@v\d+", content)
    assert "3.10" in content and "3.11" in content and "3.12" in content and "3.13" in content
    assert "ubuntu-latest" in content and "windows-latest" in content
    assert "ruff check ." in content
    assert "pytest" in content
    assert "timeout-minutes: 15" in content
    assert "cancel-in-progress: true" in content


def test_pyproject_pep621_metadata():
    """Verify current PEP 621/639 metadata, classifiers, runtimes, and URLs."""
    pyproject_path = REPO_ROOT / "pyproject.toml"
    assert pyproject_path.is_file()
    content = pyproject_path.read_text(encoding="utf-8")

    for classifier in [
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
    ]:
        assert classifier in content, f"Classifier '{classifier}' missing in pyproject.toml"

    assert 'requires = ["setuptools>=77.0.3"]' in content
    assert 'license = "MIT"' in content
    assert 'license-files = ["LICENSE", "NOTICE", "THIRD_PARTY_LICENSES.md", "THIRD_PARTY_LICENSES.txt"]' in content
    assert 'dependencies = []' in content
    assert "license = {" not in content
    assert '"License ::' not in content
    assert (REPO_ROOT / "LICENSE").read_text(encoding="utf-8").startswith(
        "MIT License\n"
    )

    assert 'Homepage = "https://github.com/open201miles/ticket-master"' in content
    assert 'Repository = "https://github.com/open201miles/ticket-master.git"' in content
    config = json.loads(
        (REPO_ROOT / "config" / "ticket-master.config.example.json").read_text(
            encoding="utf-8"
        )
    )
    assert config["execution_binding"]["default_ttl_days"] == 7


def test_llms_txt_integrity():
    """Verify llms.txt exists, contains required context, entry points, and has up-to-date timestamp."""
    llms_path = REPO_ROOT / "llms.txt"
    assert llms_path.is_file()
    content = llms_path.read_text(encoding="utf-8")

    assert f"Last-checked: {LAST_CHECKED}" in content
    assert f"`{EXPECTED_TEST_COUNT} passed`" in content
    assert "https://github.com/open201miles/ticket-master" in content
    assert "prompts/TICKET-MASTER.en.md" in content or "prompts_dir/TICKET-MASTER.en.md" in content
    assert "config/ticket-master.config.example.json" in content
    assert "bin/ticket_master.py" in content
    assert "tests/test_smoke.py" in content


def test_security_policy_exists():
    """Verify SECURITY.md exists and contains reporting guidelines, SLA, and security scope."""
    sec_path = REPO_ROOT / "SECURITY.md"
    assert sec_path.is_file()
    content = sec_path.read_text(encoding="utf-8")
    assert "Security Policy" in content
    assert "Reporting a Vulnerability" in content
    assert "Scope" in content
    assert "48 hours" in content
    assert "5 business days" in content
    assert "1.12.x" in content
    assert "Sicherheitsrichtlinie" in content


def test_third_party_licenses_inventory_and_zero_dependencies():
    """Verify THIRD_PARTY_LICENSES.md exists, documents zero runtime dependencies and dev tooling."""
    tpl_path = REPO_ROOT / "THIRD_PARTY_LICENSES.md"
    assert tpl_path.is_file(), "THIRD_PARTY_LICENSES.md missing"
    content = tpl_path.read_text(encoding="utf-8")
    assert "Zero-Runtime-Dependency Guarantee" in content
    assert "Python Standard Library" in content
    assert "PSF License" in content
    assert "pytest" in content
    assert "ruff" in content
    assert "MIT License" in content
    assert "Apache License 2.0" in content


def test_gitignore_secret_and_credential_patterns():
    """Verify .gitignore contains patterns for credentials, private keys, queue markers, and multi-host sync conflicts."""
    gitignore_path = REPO_ROOT / ".gitignore"
    assert gitignore_path.is_file(), ".gitignore missing"
    content = gitignore_path.read_text(encoding="utf-8")
    for pattern in [
        ".env",
        "*.pem",
        "*.key",
        "id_rsa",
        "id_ed25519",
        "credentials*.json",
        "token*.json",
        "secrets*.json",
        ".npmrc",
        ".pypirc",
        "tickets/.ticket-master-queue",
        "*.sync-conflict-*",
        "*.conflict",
    ]:
        assert pattern in content, f"Pattern '{pattern}' missing in .gitignore"
    _assert_host_conflict_patterns(content)


def _assert_host_conflict_patterns(content: str, minimum: int = 3) -> None:
    """Host-suffixed sync-conflict guards must exist without naming real hosts in tests."""
    section = content.split("# Multi-Host Sync", 1)
    assert len(section) == 2, "Multi-Host Sync section missing in .gitignore"
    body = section[1].split("\n\n", 1)[0]
    hosts = {
        m.group(1)
        for m in re.finditer(r"^\*-([A-Za-z][A-Za-z0-9 -]*)\.\*$", body, re.MULTILINE)
    }
    assert len(hosts) >= minimum, f"expected >= {minimum} host-suffix patterns, got {sorted(hosts)}"
    for host in hosts:
        assert f"*-{host}*" in body, f"wildcard variant for host pattern '{host}' missing"


def test_gitignore_host_suffix_patterns_form_exact_pairs():
    """Keep host suffix checks independent of a particular machine name."""
    content = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    patterns = set(content.splitlines())
    extension_patterns = {
        pattern for pattern in patterns if re.fullmatch(r"\*-[A-Za-z][A-Za-z0-9 -]*\.\*", pattern)
    }

    assert len(extension_patterns) >= 3, "Expected at least three host suffixes"
    assert all(pattern.removesuffix(".*") + "*" in patterns for pattern in extension_patterns), (
        "Each host suffix with a dotted pattern must also have an exact wildcard pattern"
    )


def test_security_policy_bilingual_sla_and_version():
    """Verify SECURITY.md contains bilingual German policy, 48h/5d SLA, and version 1.12.x support."""
    sec_path = REPO_ROOT / "SECURITY.md"
    assert sec_path.is_file()
    content = sec_path.read_text(encoding="utf-8")
    assert "48 hours" in content
    assert "5 business days" in content
    assert "1.12.x" in content
    assert "Sicherheitsrichtlinie" in content
    assert "48 Stunden" in content
    assert "5 Werktage" in content


def test_ellmos_module_manifest_validity():
    """Verify ellmos-module.v2.json exists, adheres to schema, and specifies correct boundaries."""
    manifest_path = REPO_ROOT / "ellmos-module.v2.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest.get("schema") == "ellmos.module.v2"
    assert manifest.get("id") == "ticket-master"
    assert manifest.get("visibility") == "public"
    assert "control.tickets" in manifest.get("provides", [])
    assert manifest.get("boundaries", {}).get("network") == "none"
    assert manifest.get("boundaries", {}).get("data") == "user-local"


def test_utf8_encoding_cleanliness():
    """Verify all text files in repository are valid UTF-8 without double-encoded mojibake or replacement chars."""
    mojibake_sequences = [b"\xc3\x83\xc2\xa4", b"\xc3\x83\xc2\xb6", b"\xc3\x83\xc2\xbc", b"\xc3\x83\xc2\x9f"]
    for pattern in ["*.md", "*.toml", "bin/*.py", "lib/*.py", "tests/*.py", "llms.txt", "*.json"]:
        for file_path in REPO_ROOT.glob(pattern):
            if file_path.is_file() and file_path.name != "test_metadata.py":
                raw = file_path.read_bytes()
                decoded = raw.decode("utf-8")
                assert "\ufffd" not in decoded, f"Unicode replacement character found in {file_path.name}"
                for seq in mojibake_sequences:
                    assert seq not in raw, f"Double-encoded sequence found in {file_path.name}"


def test_readme_18_point_quick_navigation_and_anchor_parity():
    """Verify README.md and README_de.md have identical 18-point numbered navigation anchors."""
    readme_en = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    readme_de = (REPO_ROOT / "README_de.md").read_text(encoding="utf-8")

    expected_anchors = [
        "1-overview",
        "2-key-capabilities",
        "3-target-personas--discoverability",
        "4-comparative-matrix-vs-alternatives",
        "5-governance--runtime-invariants",
        "6-architecture--routing-flow",
        "7-roles--auditor-bridge",
        "8-informal-intake--boot-menu",
        "9-quick-start--starters",
        "10-configuration--multi-host",
        "11-routing-contract-v2--score-formula",
        "12-cloud-ready-multi-system-claim-convention",
        "13-personal-assistant-expansion--delegation",
        "14-test-suite--verification-gates",
        "15-ecosystem--sibling-tools",
        "16-third-party-licenses--transparency",
        "17-security-policy--sla",
        "18-license--maintainers",
    ]

    for anchor in expected_anchors:
        assert f'href="#{anchor}"' in readme_en or f'(#{anchor})' in readme_en, f"Anchor #{anchor} missing in README.md nav"
        assert f'href="#{anchor}"' in readme_de or f'(#{anchor})' in readme_de, f"Anchor #{anchor} missing in README_de.md nav"
        assert f'id="{anchor}"' in readme_en, f"Anchor id={anchor} missing in README.md body"
        assert f'id="{anchor}"' in readme_de, f"Anchor id={anchor} missing in README_de.md body"


def test_readme_target_personas_and_discoverability():
    """Verify README.md and README_de.md define all 4 personas."""
    readme_en = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    readme_de = (REPO_ROOT / "README_de.md").read_text(encoding="utf-8")

    for persona in ["[PERSONA-01]", "[PERSONA-02]", "[PERSONA-03]", "[PERSONA-04]"]:
        assert persona in readme_en, f"Persona {persona} missing in README.md"
        assert persona in readme_de, f"Persona {persona} missing in README_de.md"


def test_readme_comparative_matrix_and_governance_invariants():
    """Verify README.md and README_de.md contain the 10-dimension comparative matrix and invariants."""
    readme_en = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    readme_de = (REPO_ROOT / "README_de.md").read_text(encoding="utf-8")

    invariants = [
        "INV-LOCAL-01", "INV-WORKFLOW-02", "INV-ROUTING-03", "INV-CLAIM-04", "INV-COMPANION-05",
        "INV-INTAKE-06", "INV-AUDITOR-07", "INV-UNPRIV-08", "INV-PORTABLE-09", "INV-SLA-10",
    ]
    for inv in invariants:
        assert inv in readme_en, f"Invariant {inv} missing in README.md"
        assert inv in readme_de, f"Invariant {inv} missing in README_de.md"


def test_pyproject_pep621_extended_urls():
    """Verify pyproject.toml contains Third-Party Licenses, Marketing Log, and LLM Ready in project.urls."""
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"Third-Party Licenses"' in pyproject_text
    assert '"Marketing Log"' in pyproject_text
    assert '"LLM Ready"' in pyproject_text


def test_marketing_log_structure_and_completeness():
    """Verify MARKETING-LOG.txt exists, contains required sections, personas, and invariants."""
    mkt_file = REPO_ROOT / "MARKETING-LOG.txt"
    assert mkt_file.is_file(), "MARKETING-LOG.txt missing"
    content = mkt_file.read_text(encoding="utf-8")

    assert "2026-09-16" in content
    assert "Pfad B" in content
    for persona in ["[PERSONA-01]", "[PERSONA-02]", "[PERSONA-03]", "[PERSONA-04]"]:
        assert persona in content
    for inv in [
        "INV-LOCAL-01", "INV-WORKFLOW-02", "INV-ROUTING-03", "INV-CLAIM-04", "INV-COMPANION-05",
        "INV-INTAKE-06", "INV-AUDITOR-07", "INV-UNPRIV-08", "INV-PORTABLE-09", "INV-SLA-10",
    ]:
        assert inv in content


def test_third_party_licenses_zero_copyleft_and_invariants():
    """Verify THIRD_PARTY_LICENSES.md contains 2026-09-18 audit date, zero-copyleft guarantee, and invariants."""
    lic_file = REPO_ROOT / "THIRD_PARTY_LICENSES.md"
    assert lic_file.is_file()
    content = lic_file.read_text(encoding="utf-8")
    assert "2026-09-18" in content
    assert "Zero-Copyleft Guarantee" in content
    assert "RunAsInvoker" in content
    assert "INV-LOCAL-01" in content
    assert "INV-SLA-10" in content


def test_ci_workflow_stale_and_welcome_automations():
    """Verify stale.yml and welcome.yml workflows exist with timeouts, concurrency, and least privilege."""
    stale_path = REPO_ROOT / ".github" / "workflows" / "stale.yml"
    assert stale_path.is_file(), "stale.yml workflow missing"
    stale_content = stale_path.read_text(encoding="utf-8")
    assert re.search(r"actions/stale@v\d+", stale_content)
    assert "timeout-minutes: 10" in stale_content
    assert "cancel-in-progress: true" in stale_content
    assert "issues: write" in stale_content
    assert "pull-requests: write" in stale_content
    assert "cron: '30 1 * * *'" in stale_content

    welcome_path = REPO_ROOT / ".github" / "workflows" / "welcome.yml"
    assert welcome_path.is_file(), "welcome.yml workflow missing"
    welcome_content = welcome_path.read_text(encoding="utf-8")
    assert "actions/first-interaction@v3" in welcome_content
    assert "timeout-minutes: 5" in welcome_content
    assert "cancel-in-progress: true" in welcome_content
    assert "issues: write" in welcome_content
    assert "pull-requests: write" in welcome_content


def test_extended_gitignore_multi_host_and_lock_defense():
    """Verify .gitignore contains patterns for conflict copies, host tokens, canonical locks, and caches."""
    gitignore_path = REPO_ROOT / ".gitignore"
    assert gitignore_path.is_file()
    content = gitignore_path.read_text(encoding="utf-8")
    for pattern in [
        "*conflicted copy*",
        "* (Kopie)*",
        "* (Copy)*",
        "*-WORKSTATION*",
        "*-ASUS*",
        "*-LAPTOP*",
        "*-Mac Studio*",
        "LOCK",
        "LOCK.*",
        "LOCK.permissions.json",
        "uv.lock",
        "!package-lock.json",
        ".coverage",
        ".coverage.*",
        "htmlcov/",
        ".hypothesis/",
        ".mypy_cache/",
    ]:
        assert pattern in content, f"Extended pattern '{pattern}' missing in .gitignore"


def test_pyproject_pytest_guardrails():
    """Verify pyproject.toml enforces minversion and norecursedirs in pytest.ini_options."""
    pyproject_path = REPO_ROOT / "pyproject.toml"
    assert pyproject_path.is_file()
    content = pyproject_path.read_text(encoding="utf-8")
    assert 'minversion = "7.0"' in content
    assert "norecursedirs" in content
    assert '".pytest_cache"' in content or "'.pytest_cache'" in content


def test_changelog_recent_pfad_a_entry():
    """Verify CHANGELOG.md contains the 2026-09-18 Pfad A technical hygiene entry."""
    changelog_path = REPO_ROOT / "CHANGELOG.md"
    assert changelog_path.is_file()
    content = changelog_path.read_text(encoding="utf-8")
    assert "Pfad A: Technische Hygiene" in content
    assert "2026-09-18" in content


def test_marketing_log_recent_hygiene_entry():
    """Verify MARKETING-LOG.txt contains the 2026-09-18 Pfad A technical hygiene audit entry."""
    mkt_path = REPO_ROOT / "MARKETING-LOG.txt"
    assert mkt_path.is_file()
    content = mkt_path.read_text(encoding="utf-8")
    assert "2026-09-18 — Pfad A" in content
    assert "CI-Workflow Bereitstellung & Härtung" in content

def test_canonical_notice_attribution():
    """Verify NOTICE file exists and declares Lukas Geiger, ellmos-ai family, open-bricks umbrella, and MIT license."""
    notice_path = REPO_ROOT / "NOTICE"
    assert notice_path.is_file(), "Root NOTICE file missing"
    content = notice_path.read_text(encoding="utf-8")
    assert "ticket-master" in content
    assert "Copyright (c) 2026 Lukas Geiger" in content
    assert "ellmos-ai" in content
    assert "open-bricks" in content
    assert "MIT License" in content


def test_readme_reciprocal_dual_html_anchors_sec01_sec18():
    """Verify README.md and README_de.md both define dual reciprocal anchors sec-01 through sec-18."""
    readme_en = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    readme_de = (REPO_ROOT / "README_de.md").read_text(encoding="utf-8")

    for i in range(1, 19):
        sec_anchor = f'id="sec-{i:02d}"'
        assert sec_anchor in readme_en, f"Anchor {sec_anchor} missing in README.md"
        assert sec_anchor in readme_de, f"Anchor {sec_anchor} missing in README_de.md"


def test_pep621_20_keywords_saturation():
    """Verify pyproject.toml saturates 20 keywords matching remote GitHub repository topics and defines Notice URL."""
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    expected_keywords = [
        "agent-orchestration",
        "ai-agents",
        "automation",
        "claude",
        "claude-code",
        "cli",
        "cloud-sync",
        "codex",
        "codex-cli",
        "cross-platform",
        "developer-tools",
        "gemini-cli",
        "llm",
        "multi-agent",
        "multi-system",
        "routing",
        "task-routing",
        "ticket-system",
        "triage",
        "workflow",
    ]
    for kw in expected_keywords:
        assert f'"{kw}"' in pyproject_text, f"Keyword '{kw}' missing in pyproject.toml"

    assert 'Notice = "https://github.com/open201miles/ticket-master/blob/main/NOTICE"' in pyproject_text


def test_third_party_licenses_audit_recency_and_notice_cross_reference():
    """Verify THIRD_PARTY_LICENSES.md contains 2026-09-26 audit date and links to NOTICE."""
    tpl_path = REPO_ROOT / "THIRD_PARTY_LICENSES.md"
    assert tpl_path.is_file()
    content = tpl_path.read_text(encoding="utf-8")
    assert "2026-09-26" in content
    assert "[NOTICE](NOTICE)" in content


def test_marketing_log_recent_pfad_b_entry():
    """Verify MARKETING-LOG.txt contains the 2026-09-26 Pfad B audit entry."""
    mkt_path = REPO_ROOT / "MARKETING-LOG.txt"
    assert mkt_path.is_file()
    content = mkt_path.read_text(encoding="utf-8")
    assert "2026-09-26 — Pfad B" in content
    assert "Discoverability, Visual Architecture, Canonical NOTICE & Metadata Saturation" in content


def test_changelog_recent_pfad_b_entry():
    """Verify CHANGELOG.md contains the 2026-09-26 Pfad B entry under ## [Unreleased]."""
    changelog_path = REPO_ROOT / "CHANGELOG.md"
    assert changelog_path.is_file()
    content = changelog_path.read_text(encoding="utf-8")
    assert "### Pfad B: Discoverability, Visual Architecture, Canonical NOTICE & 20/20 Metadata Saturation (2026-09-26)" in content


def test_ci_lifecycle_auto_assign_and_label_sync():
    """Verify auto-assign and label-sync workflows exist with least privilege and standard labels."""
    assign_path = REPO_ROOT / ".github" / "workflows" / "auto-assign.yml"
    assert assign_path.is_file(), "auto-assign.yml workflow missing"
    assign_content = assign_path.read_text(encoding="utf-8")
    assert re.search(r"actions/github-script@v\d+", assign_content)
    assert "timeout-minutes: 5" in assign_content
    assert "cancel-in-progress: true" in assign_content
    assert "issues: write" in assign_content
    assert "pull-requests: write" in assign_content

    label_sync_path = REPO_ROOT / ".github" / "workflows" / "label-sync.yml"
    assert label_sync_path.is_file(), "label-sync.yml workflow missing"
    sync_content = label_sync_path.read_text(encoding="utf-8")
    assert "EndBug/label-sync@v2" in sync_content
    assert "timeout-minutes: 5" in sync_content
    assert "cancel-in-progress: true" in sync_content
    assert "issues: write" in sync_content
    assert "config-file: .github/labels.yml" in sync_content

    labels_path = REPO_ROOT / ".github" / "labels.yml"
    assert labels_path.is_file(), "labels.yml missing"
    labels_content = labels_path.read_text(encoding="utf-8")
    for expected_label in [
        "bug", "enhancement", "good first issue", "help wanted", "documentation",
        "duplicate", "wontfix", "priority: high", "priority: low", "needs-triage", "stale"
    ]:
        assert f"name: {expected_label}" in labels_content or f"name: '{expected_label}'" in labels_content


def test_plain_text_level1_sbom_inventory():
    """Verify THIRD_PARTY_LICENSES.txt exists, contains Level 1 SBOM, invariants, and NOTICE cross-references."""
    txt_path = REPO_ROOT / "THIRD_PARTY_LICENSES.txt"
    assert txt_path.is_file(), "THIRD_PARTY_LICENSES.txt missing"
    content = txt_path.read_text(encoding="utf-8")
    assert "Level 1 SBOM" in content
    assert "Zero-Copyleft Guarantee" in content
    assert "RunAsInvoker" in content
    assert "INV-LOCAL-01" in content
    assert "INV-SLA-10" in content

    notice_path = REPO_ROOT / "NOTICE"
    assert notice_path.is_file()
    notice_content = notice_path.read_text(encoding="utf-8")
    assert "THIRD_PARTY_LICENSES.txt" in notice_content


def test_extended_gitignore_multi_host_and_lock_guards():
    """Verify .gitignore includes IDEAPAD, WORKSTATION wildcards, Desktop.ini, swap files, and automation-lock."""
    gitignore_path = REPO_ROOT / ".gitignore"
    assert gitignore_path.is_file()
    content = gitignore_path.read_text(encoding="utf-8")
    for pattern in [
        "*-IDEAPAD*",
        "*_WORKSTATION*",
        "Desktop.ini",
        "*.swp",
        "*.swo",
        ".automation-lock",
        "pytestdebug.log",
    ]:
        assert pattern in content, f"Pattern '{pattern}' missing in .gitignore"


def test_pyproject_third_party_text_url_and_license_files():
    """Verify pyproject.toml contains Third-Party Licenses (Text) URL, includes txt in license-files, and has .hypothesis."""
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"Third-Party Licenses (Text)"' in pyproject_text
    assert '"THIRD_PARTY_LICENSES.txt"' in pyproject_text
    assert '".hypothesis"' in pyproject_text


def test_changelog_recent_pfad_a_hygiene_entry():
    """Verify CHANGELOG.md contains the 2026-09-28 Pfad A technical hygiene entry."""
    changelog_path = REPO_ROOT / "CHANGELOG.md"
    assert changelog_path.is_file()
    content = changelog_path.read_text(encoding="utf-8")
    assert "### Pfad A: Technische Hygiene, CI-Workflow-Härtung (auto-assign, label-sync), Level 1 SBOM (TXT) & Gitignore-Defense (2026-09-28)" in content


def test_marketing_log_recent_pfad_a_entry():
    """Verify MARKETING-LOG.txt contains the 2026-09-28 Pfad A audit entry."""
    mkt_path = REPO_ROOT / "MARKETING-LOG.txt"
    assert mkt_path.is_file()
    content = mkt_path.read_text(encoding="utf-8")
    assert "## 2026-09-28 — Pfad A: Technische Hygiene" in content
    assert "Level 1 SBOM (TXT)" in content


def test_ascii_four_view_architectural_topology_parity():
    """Verify README.md and README_de.md both define the 4-View ASCII Architectural Topology projection."""
    readme_en = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    readme_de = (REPO_ROOT / "README_de.md").read_text(encoding="utf-8")

    en_views = [
        "VIEW 1: CALLER RUNTIMES, CLI ENTRYPOINTS & INTAKE ADAPTERS",
        "VIEW 2: TICKET-MASTER SOVEREIGN TRIAGE ENGINE & ROUTING ORCHESTRATOR",
        "VIEW 3: RUNTIME PERSISTENCE, LIFECYCLE LEDGERS & AUDIT DIRECTORIES",
        "VIEW 4: AIR-GAP DEFENSE PERIMETER, RUNASINVOKER & ZERO-EGRESS BOUNDARY",
    ]
    for view in en_views:
        assert view in readme_en, f"English view '{view}' missing in README.md"

    de_views = [
        "SICHT 1: AUFRUFER-LAUFZEITEN, CLI-EINTRITTSPUNKTE & INTAKE-ADAPTER",
        "SICHT 2: TICKET-MASTER SOUVERÄNE TRIAGE-ENGINE & ROUTING-ORCHESTRATOR",
        "SICHT 3: LAUFZEIT-PERSISTENZ, LEBENSZYKLUS-LEDGER & AUDIT-VERZEICHNISSE",
        "SICHT 4: AIR-GAP SICHERHEITSPERIMETER, RUNASINVOKER & ZERO-EGRESS GRENZE",
    ]
    for view in de_views:
        assert view in readme_de, f"German view '{view}' missing in README_de.md"


def test_level1_sbom_text_companion_and_pyproject_urls():
    """Verify pyproject.toml defines Level 1 SBOM and Plain-Text License endpoints in project.urls."""
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"Level 1 SBOM"' in pyproject_text
    assert '"Level 1 SBOM (Text)"' in pyproject_text
    assert '"Plain-Text License"' in pyproject_text


def test_third_party_licenses_audit_recency_2026_10_02():
    """Verify THIRD_PARTY_LICENSES.md and THIRD_PARTY_LICENSES.txt both contain 2026-10-02 audit date and § 521 BGB disclaimer."""
    tpl_md = (REPO_ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
    tpl_txt = (REPO_ROOT / "THIRD_PARTY_LICENSES.txt").read_text(encoding="utf-8")

    assert "2026-10-02" in tpl_md
    assert "§ 521 BGB" in tpl_md
    assert "2026-10-02" in tpl_txt
    assert "§ 521 BGB" in tpl_txt


def test_marketing_log_recent_pfad_b_2026_10_02_entry():
    """Verify MARKETING-LOG.txt contains the 2026-10-02 Pfad B audit entry."""
    mkt_path = REPO_ROOT / "MARKETING-LOG.txt"
    assert mkt_path.is_file()
    content = mkt_path.read_text(encoding="utf-8")
    assert "## 2026-10-02 — Pfad B: Discoverability, Visual Architecture" in content
    assert "ASCII Four-View Architectural Topology" in content
    assert "Level 1 SBOM Re-Audit Stand 2026-10-02" in content


def test_changelog_recent_pfad_b_2026_10_02_entry():
    """Verify CHANGELOG.md contains the 2026-10-02 Pfad B entry under ## [Unreleased]."""
    changelog_path = REPO_ROOT / "CHANGELOG.md"
    assert changelog_path.is_file()
    content = changelog_path.read_text(encoding="utf-8")
    assert "### Pfad B: Discoverability, Visual Architecture, ASCII 4-View Topology & Level 1 SBOM Stand 2026-10-02 (2026-10-02)" in content


def test_contributing_guidelines_bilingual():
    """Verify CONTRIBUTING.md exists with English and German sections, invariants, and quality gates."""
    contrib_path = REPO_ROOT / "CONTRIBUTING.md"
    assert contrib_path.is_file(), "CONTRIBUTING.md missing"
    content = contrib_path.read_text(encoding="utf-8")
    assert "Contributing to ticket-master" in content
    assert "English" in content
    assert "Deutsch" in content
    assert "Plan D" in content
    assert "RunAsInvoker" in content
    assert "INV-LOCAL-01" in content
    assert "INV-SLA-10" in content
    assert "T-20260920-167562623" in content
    assert "pytest" in content
    assert "ruff check" in content
    assert "SECURITY.md" in content


def test_pyproject_contributing_url_and_norecursedirs():
    """Verify pyproject.toml defines Contributing URL and hardened norecursedirs."""
    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'Contributing = "https://github.com/open201miles/ticket-master/blob/main/CONTRIBUTING.md"' in pyproject_text
    assert '".turbo"' in pyproject_text
    assert '".nyc_output"' in pyproject_text
    assert '".tox"' in pyproject_text


def test_dependabot_lifecycle_hardening():
    """Verify .github/dependabot.yml exists and configures github-actions and pip ecosystems."""
    dependabot_path = REPO_ROOT / ".github" / "dependabot.yml"
    assert dependabot_path.is_file(), "dependabot.yml missing"
    content = dependabot_path.read_text(encoding="utf-8")
    assert 'package-ecosystem: "github-actions"' in content
    assert 'package-ecosystem: "pip"' in content
    assert 'interval: "weekly"' in content
    assert 'timezone: "Europe/Berlin"' in content


def test_labels_yml_includes_dependabot_labels():
    """Verify .github/labels.yml contains labels for automated dependabot PR triage."""
    labels_path = REPO_ROOT / ".github" / "labels.yml"
    assert labels_path.is_file()
    content = labels_path.read_text(encoding="utf-8")
    for expected_label in ["dependencies", "github-actions", "python"]:
        assert f"name: {expected_label}" in content or f"name: '{expected_label}'" in content


def test_extended_lock_defense_in_gitignore():
    """Verify .gitignore includes host-suffix guards, ehthumbs, and specialized lock patterns."""
    gitignore_path = REPO_ROOT / ".gitignore"
    assert gitignore_path.is_file()
    content = gitignore_path.read_text(encoding="utf-8")
    for pattern in [
        "ehthumbs.db",
        "TASKPLAN_*.md",
        "LOCK.dev.*",
        "LOCK.antigravity.*",
        "LOCK.bugsearch.*",
    ]:
        assert pattern in content, f"Pattern '{pattern}' missing in .gitignore"
    _assert_host_conflict_patterns(content)


def test_third_party_licenses_audit_recency_2026_10_09():
    """Verify THIRD_PARTY_LICENSES.md and THIRD_PARTY_LICENSES.txt both contain 2026-10-09 audit date and § 521 BGB disclaimer."""
    tpl_md = (REPO_ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
    tpl_txt = (REPO_ROOT / "THIRD_PARTY_LICENSES.txt").read_text(encoding="utf-8")

    assert "2026-10-09" in tpl_md
    assert "§ 521 BGB" in tpl_md
    assert "2026-10-09" in tpl_txt
    assert "§ 521 BGB" in tpl_txt
    assert "jsonschema" in tpl_txt
    assert "rfc3339-validator" in tpl_txt


def test_changelog_recent_pfad_a_2026_10_09_entry():
    """Verify CHANGELOG.md contains the 2026-10-09 Pfad A entry under ## [Unreleased]."""
    changelog_path = REPO_ROOT / "CHANGELOG.md"
    assert changelog_path.is_file()
    content = changelog_path.read_text(encoding="utf-8")
    assert "### Pfad A: Technische Hygiene, Bilingual CONTRIBUTING, CI Lifecycle & Dependabot Guard, Level 1 SBOM Re-Audit & Contract Tests (2026-10-09)" in content


def test_marketing_log_recent_pfad_a_2026_10_09_entry():
    """Verify MARKETING-LOG.txt contains the 2026-10-09 Pfad A audit entry."""
    mkt_path = REPO_ROOT / "MARKETING-LOG.txt"
    assert mkt_path.is_file()
    content = mkt_path.read_text(encoding="utf-8")
    assert "## 2026-10-09 — Pfad A: Technische Hygiene, Bilingual CONTRIBUTING" in content
