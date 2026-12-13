"""Guard the 12-role catalogue against accidental execution permissions."""
from pathlib import Path
import re

from mgx.agent_contracts.council import REQUIRED_SPECIALISTS


ROOT = Path(__file__).resolve().parents[3]
REGISTRY = ROOT / "agents" / "registry.yaml"


def test_registry_has_exactly_the_twelve_expected_unique_roles():
    source = REGISTRY.read_text(encoding="utf-8")
    ids = re.findall(r"^  - id: ([a-z0-9_]+)$", source, flags=re.MULTILINE)
    assert len(ids) == 12
    assert len(ids) == len(set(ids))
    assert set(REQUIRED_SPECIALISTS).issubset(set(ids))


def test_registry_remains_research_only_and_has_no_order_send_permission():
    source = REGISTRY.read_text(encoding="utf-8")
    assert re.search(r'^default_mode: research_only$', source, flags=re.MULTILINE)
    assert re.search(r'^live_execution_enabled: false$', source, flags=re.MULTILINE)
    assert not re.search(r'^\s+order_send: true\s*$', source, flags=re.MULTILINE)


def test_every_registry_role_declares_fail_closed_true():
    source = REGISTRY.read_text(encoding="utf-8")
    role_blocks = re.split(r"^  - id: ", source, flags=re.MULTILINE)[1:]
    assert len(role_blocks) == 12
    assert all(re.search(r"^    fail_closed: true$", block, flags=re.MULTILINE) for block in role_blocks)


def test_registry_permissions_stay_inside_read_and_research_allowlist():
    source = REGISTRY.read_text(encoding="utf-8")
    permission_lines = re.findall(r"^    permissions: \[(.*?)\]$", source, flags=re.MULTILINE)
    assert len(permission_lines) == 12
    allowed = {
        "read_market_data", "read_agent_outputs", "read_source_evidence",
        "read_validated_market_data", "read_external_evidence",
        "read_research_data", "write_candidate_artifacts", "read_mt5",
        "evaluate_behavior_metrics", "evaluate_policy", "fuse_research_outputs",
    }
    for line in permission_lines:
        permissions = {item.strip() for item in line.split(",") if item.strip()}
        assert permissions
        assert permissions <= allowed
