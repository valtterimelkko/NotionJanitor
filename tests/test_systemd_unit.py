"""Regression tests for the service hardening directives (audit finding W6)."""

from pathlib import Path

SYSTEMD_DIR = Path(__file__).resolve().parent.parent / "systemd"

# Step 1: sandboxing that must work with the current root-owned /root layout.
STEP1_REQUIRED = (
    "NoNewPrivileges=yes",
    "PrivateTmp=yes",
    "ProtectKernelTunables=yes",
    "ProtectControlGroups=yes",
    "RestrictSUIDSGID=yes",
    "CapabilityBoundingSet=",
)

# Step 2: the dedicated-user target unit.
STEP2_REQUIRED = (
    "User=notion-janitor",
    "NoNewPrivileges=yes",
    "ProtectSystem=strict",
    "ProtectHome=yes",
    "StateDirectory=notion-janitor",
    "LogsDirectory=notion-janitor",
)


def _unit(name: str) -> str:
    return (SYSTEMD_DIR / name).read_text()


def test_step1_unit_is_sandboxed_without_touching_the_current_layout():
    unit = _unit("notion-janitor.service")

    for directive in STEP1_REQUIRED:
        assert directive in unit, f"missing hardening directive {directive}"
    # Step 1 must stay installable by a plain restart: no migration, no
    # filesystem sandbox that could lock the service out of /root.
    assert "User=root" in unit
    assert "WorkingDirectory=/root/notionjanitor" in unit
    assert "EnvironmentFile=/root/notionjanitor/.env" in unit
    assert "ProtectSystem=strict" not in unit
    assert "ProtectHome=yes" not in unit


def test_units_no_longer_depend_on_pi_web_ui():
    for name in ("notion-janitor.service", "notion-janitor-dedicated.service"):
        unit = _unit(name)
        assert "pi-web-ui.service" not in unit


def test_step2_unit_runs_as_a_dedicated_user_inside_a_filesystem_sandbox():
    unit = _unit("notion-janitor-dedicated.service")

    for directive in STEP2_REQUIRED:
        assert directive in unit, f"missing hardening directive {directive}"
    assert "User=root" not in unit
    assert "ReadWritePaths=/var/lib/notion-janitor /var/log/notion-janitor" in unit
