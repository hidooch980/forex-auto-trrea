import json
from pathlib import Path
import re
import unittest
import tomllib

from mgx.tests.test_market_data_ingest import row as quote_fixture
from mgx.tests.test_mt5_ohlc_ingest import row as ohlc_fixture


ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "mgx" / "contracts"


def validate_schema_subset(instance, schema, location="$"):
    """Validate the JSON Schema keywords used by the MGX CSV contracts."""
    expected_type = schema.get("type")
    if expected_type == "object":
        if not isinstance(instance, dict):
            raise AssertionError(f"{location}: expected object")
        for field in schema.get("required", []):
            if field not in instance:
                raise AssertionError(f"{location}: missing {field}")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            unknown = set(instance) - set(properties)
            if unknown:
                raise AssertionError(f"{location}: unexpected properties {sorted(unknown)}")
        for field, value in instance.items():
            if field in properties:
                validate_schema_subset(value, properties[field], f"{location}.{field}")
        return
    if expected_type == "string" and not isinstance(instance, str):
        raise AssertionError(f"{location}: expected string")
    if "const" in schema and instance != schema["const"]:
        raise AssertionError(f"{location}: expected const {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        raise AssertionError(f"{location}: value not in enum")
    if "pattern" in schema and not re.fullmatch(schema["pattern"], instance):
        raise AssertionError(f"{location}: pattern mismatch for {instance!r}")


def filewrite_calls(source):
    """Return FileWrite argument lists, excluding the file-handle argument."""
    calls = []
    for match in re.finditer(r"\bFileWrite\s*\(", source):
        args = []
        start = match.end()
        token_start = start
        depth = 1
        quoted = False
        escaped = False
        for index in range(start, len(source)):
            char = source[index]
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
                continue
            if char == '"':
                quoted = True
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    args.append(source[token_start:index].strip())
                    break
            elif char == "," and depth == 1:
                args.append(source[token_start:index].strip())
                token_start = index + 1
        if depth != 0:
            raise AssertionError("unterminated FileWrite call")
        if args:
            calls.append(args[1:])
    return calls


def literal_string(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return re.sub(r"\\(.)", r"\1", value[1:-1])
    return None


class MgxEaContractSchemaTests(unittest.TestCase):
    def load_schema(self, name):
        return json.loads((CONTRACTS / name).read_text(encoding="utf-8"))

    def test_inventory_and_pyproject_are_valid_toml_with_required_groups(self):
        inventory = tomllib.loads((ROOT / "mgx_system.toml").read_text(encoding="utf-8"))
        self.assertEqual(inventory["system_name"], "MGX")
        self.assertTrue(inventory["files_moved"])
        self.assertFalse((ROOT / "modules").exists())
        self.assertTrue(all((ROOT / "mgx" / name).is_dir() for name in (
            "agent_contracts", "analytics", "broker_directory", "cognitive_cells",
            "data_pipeline", "ensemble_ai", "erp_api", "ftmo_compliance",
            "market_data_quality", "news_ai", "performance_memory",
            "portfolio_risk_guard", "risk_behavior_guard", "risk_state_store",
            "smart_exit", "xauusd_phantom",
        )))
        self.assertFalse(inventory["execution_authority"])
        required = {"name", "path", "language", "role", "dependencies", "tests", "gate", "execution_path_enabled"}
        self.assertTrue(inventory["component"])
        for component in inventory["component"]:
            self.assertTrue(required.issubset(component), component["name"])
            self.assertFalse(component["execution_path_enabled"], component["name"])
        self.assertEqual(inventory["mql5_dependencies"]["standard_library"], ["Trade/Trade.mqh"])
        pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(
            set(pyproject["project"]["optional-dependencies"]),
            {"core", "control_center", "desktop", "dev", "ensemble_ai"},
        )
        self.assertIn("pywebview>=5.0", pyproject["project"]["optional-dependencies"]["desktop"])
        self.assertIn("pydantic>=2.6", pyproject["project"]["optional-dependencies"]["ensemble_ai"])

    def test_shared_contract_registry_matches_all_platform_versions_and_schemas(self):
        registry = json.loads((CONTRACTS / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual(registry["contract_family"], "MGX_SHARED_CONTRACTS")
        self.assertEqual(registry["contract_version"], "1.0")
        expected_ids = {
            "audit_event", "closed_ohlc_v2", "deal_evidence",
            "order_lifecycle", "quotes_v2", "risk_state_v3", "message_envelope_v1",
            "mt5_account_snapshot_v1", "mt5_ingest_receipt_v1",
            "mt5_snapshot_attestation_v1", "mgx_ea_command_v1",
        }
        self.assertEqual({item["id"] for item in registry["schemas"]}, expected_ids)
        for item in registry["schemas"]:
            schema = json.loads((ROOT / item["path"]).read_text(encoding="utf-8"))
            self.assertEqual(schema["x-mgx-contract-version"], registry["contract_version"])
            self.assertEqual(schema["properties"]["contract_version"]["const"], registry["contract_version"])
            self.assertTrue(item["consumers"])
        desktop = json.loads((ROOT / "apps/control_center/desktop/version.json").read_text(encoding="utf-8"))
        self.assertEqual(desktop["contract_version"], registry["contract_version"])
        android_gradle = (ROOT / "android/app/build.gradle.kts").read_text(encoding="utf-8")
        self.assertIn('rootProject.file("../mgx/contracts/registry.json")', android_gradle)
        self.assertIn('buildConfigField("String", "MGX_CONTRACT_VERSION", "\\"$mgxContractVersion\\"")', android_gradle)
        self.assertEqual(
            {item["contract_version"] for item in registry["consumers"].values()},
            {registry["contract_version"]},
        )

    def test_message_envelope_is_non_execution_and_fails_closed_by_contract(self):
        schema = self.load_schema("message_envelope_v1.schema.json")
        self.assertEqual(schema["x-mgx-execution-enabled"], False)
        self.assertEqual(schema["x-mgx-transport-implemented"], False)
        self.assertNotIn("EXECUTE_ORDER", schema["properties"]["message_type"]["enum"])
        self.assertEqual(
            schema["properties"]["trust"]["properties"]["authentication_status"]["const"],
            "UNVERIFIED",
        )
        self.assertEqual(
            schema["properties"]["trust"]["properties"]["authorization_status"]["const"],
            "NOT_AUTHORIZED",
        )
        self.assertIn("account_fingerprint", schema["properties"]["account_context"]["required"])
        self.assertIn("terminal_instance_id", schema["properties"]["terminal_context"]["required"])
        self.assertIn("idempotency_key", schema["required"])
        self.assertIn("expires_at_utc", schema["required"])
        self.assertEqual(schema["properties"]["account_context"]["additionalProperties"], False)

    def test_mt5_snapshot_and_ingest_receipt_are_read_only_and_non_authoritative(self):
        snapshot = self.load_schema("mt5_account_snapshot_v1.schema.json")
        receipt = self.load_schema("mt5_ingest_receipt_v1.schema.json")
        self.assertEqual(snapshot["properties"]["record_type"]["const"], "MT5_ACCOUNT_SNAPSHOT")
        self.assertEqual(snapshot["properties"]["trust_status"]["const"], "UNVERIFIED")
        self.assertEqual(snapshot["properties"]["execution_authority"]["const"], "MGX_CORE_ONLY")
        self.assertIn("account_fingerprint", snapshot["required"])
        self.assertNotIn("account_login", snapshot["properties"])
        self.assertNotIn("password", snapshot["properties"])
        self.assertNotIn("api_key", snapshot["properties"])
        self.assertEqual(receipt["properties"]["record_type"]["const"], "MT5_INGEST_RECEIPT")
        self.assertEqual(receipt["properties"]["trust_status"]["const"], "UNVERIFIED")
        self.assertEqual(receipt["properties"]["execution_authority"]["const"], "MGX_CORE_ONLY")
        self.assertEqual(
            receipt["properties"]["status"]["enum"],
            ["ACCEPTED", "QUARANTINED", "REJECTED"],
        )
        self.assertNotIn("execute_order", receipt["properties"])
        self.assertNotIn("order_command", receipt["properties"])

    def test_existing_quote_and_ohlc_test_fixtures_validate(self):
        quote_schema = self.load_schema("quotes_v2.schema.json")
        ohlc_schema = self.load_schema("closed_ohlc_v2.schema.json")
        validate_schema_subset(quote_fixture(), quote_schema)
        validate_schema_subset(ohlc_fixture(), ohlc_schema)

    def test_every_schema_declares_contract_version_and_column_order(self):
        for path in sorted(CONTRACTS.glob("*.schema.json")):
            schema = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(schema["x-mgx-contract-version"], "1.0", path.name)
            self.assertIn("contract_version", schema["properties"], path.name)
            self.assertEqual(schema["properties"]["contract_version"]["const"], "1.0")
            if path.name in {"message_envelope_v1.schema.json", "mt5_snapshot_attestation_v1.schema.json"}:
                self.assertNotIn("x-mgx-column-order", schema)
                continue
            self.assertTrue(schema["x-mgx-column-order"], path.name)
            self.assertEqual(schema["required"], schema["x-mgx-column-order"], path.name)

    def test_collector_and_exporter_filewrite_headers_match_schema_column_order(self):
        cases = (
            ("mt5/Experts/MGX_TITAN_FX_Collector.mq5", "quotes_v2.schema.json"),
            ("mt5/Experts/MGX_OHLC_ClosedBar_Exporter.mq5", "closed_ohlc_v2.schema.json"),
        )
        for source_path, schema_name in cases:
            source = (ROOT / source_path).read_text(encoding="utf-8")
            schema = self.load_schema(schema_name)
            calls = filewrite_calls(source)
            headers = [
                [literal_string(arg) for arg in call]
                for call in calls
                if call and all(literal_string(arg) is not None for arg in call)
            ]
            self.assertIn(schema["x-mgx-column-order"], headers, source_path)
            self.assertIn(len(schema["x-mgx-column-order"]), [len(call) for call in calls], source_path)

    def test_audit_header_matches_and_all_mql5_row_widths_match_schemas(self):
        ea = (ROOT / "mt5/Experts/MGX_Risk_Manager.mq5").read_text(encoding="utf-8")
        audit_schema = self.load_schema("audit_event.schema.json")
        audit_calls = filewrite_calls(ea)
        audit_header = [
            [literal_string(arg) for arg in call]
            for call in audit_calls
            if call and all(literal_string(arg) is not None for arg in call)
        ]
        self.assertIn(audit_schema["x-mgx-column-order"], audit_header)
        ea_widths = [len(call) for call in audit_calls]
        for schema_name in ("risk_state_v3.schema.json", "audit_event.schema.json", "deal_evidence.schema.json"):
            width = len(self.load_schema(schema_name)["x-mgx-column-order"])
            self.assertIn(width, ea_widths, schema_name)

        lifecycle = (ROOT / "mt5/Include/MGX_Order_Lifecycle.mqh").read_text(encoding="utf-8")
        self.assertIn(
            len(self.load_schema("order_lifecycle.schema.json")["x-mgx-column-order"]),
            [len(call) for call in filewrite_calls(lifecycle)],
        )

        for source_path in (
            "mt5/Scripts/MGX_Initialize_Risk_State.mq5",
            "mt5/Scripts/MGX_Reset_Drawdown_Lock.mq5",
        ):
            source = (ROOT / source_path).read_text(encoding="utf-8")
            self.assertIn(
                len(self.load_schema("risk_state_v3.schema.json")["x-mgx-column-order"]),
                [len(call) for call in filewrite_calls(source)],
                source_path,
            )


if __name__ == "__main__":
    unittest.main()
