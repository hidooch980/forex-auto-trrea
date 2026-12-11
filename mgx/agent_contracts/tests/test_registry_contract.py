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
