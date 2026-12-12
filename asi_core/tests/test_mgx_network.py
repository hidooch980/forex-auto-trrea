import unittest

from asi_core.mgx_network import envelope_from_wire, packet_from_wire


class MGXNetworkCodecTests(unittest.TestCase):
    def test_packet_wire_schema_decodes_typed_evidence(self):
        packet = packet_from_wire({
            "packet_id": "packet-wire-1",
            "asset_class": "FOREX",
            "symbol": "EURUSD",
            "observed_at": "2026-12-12T08:00:00+00:00",
            "source": "MGX",
            "summary": "WAIT pending evidence",
            "uncertainty": "medium",
            "disposition": "WAIT",
            "evidence": [{
                "evidence_id": "quote-1",
                "source": "fixture",
                "label": "OBSERVED",
                "observed_at": "2026-12-12T07:59:00+00:00",
                "content": "offline test fixture",
            }],
        })
        self.assertEqual(packet.symbol, "EURUSD")
        self.assertEqual(packet.evidence[0].label.value, "OBSERVED")

    def test_packet_wire_rejects_unknown_fields_and_oversized_evidence(self):
        base = {
            "packet_id": "packet-wire-2",
            "asset_class": "FOREX",
            "symbol": "EURUSD",
            "observed_at": "2026-12-12T08:00:00+00:00",
            "source": "MGX",
            "summary": "WAIT",
            "uncertainty": "medium",
            "disposition": "WAIT",
            "evidence": [{
                "evidence_id": "quote-1", "source": "fixture",
                "label": "OBSERVED", "observed_at": "2026-12-12T07:59:00+00:00",
                "content": "test",
            }],
        }
        malformed = dict(base, extra="not-allowed")
        with self.assertRaises(ValueError):
            packet_from_wire(malformed)
        too_many = dict(base, evidence=base["evidence"] * 33)
        with self.assertRaises(ValueError):
            packet_from_wire(too_many)

    def test_signed_envelope_wire_schema_is_strict(self):
        envelope = envelope_from_wire({
            "specialist_id": "MGX",
            "key_id": "mgx-key",
            "proposal_id": "packet-1",
            "nonce": "nonce-1",
            "issued_at": "2026-12-12T08:00:00+00:00",
            "summary": "signed manifest",
            "evidence_ids": ["quote-1"],
            "signature_hex": "a" * 128,
        })
        self.assertEqual(envelope.specialist_id, "MGX")
        self.assertEqual(envelope.evidence_ids, ("quote-1",))
        invalid = {
            "specialist_id": "MGX", "key_id": "mgx-key",
            "proposal_id": "packet-1", "nonce": "nonce-1",
            "issued_at": "2026-12-12T08:00:00+00:00",
            "summary": "signed manifest", "evidence_ids": [],
            "signature_hex": "a" * 128,
        }
        with self.assertRaises(ValueError):
            envelope_from_wire(invalid)


if __name__ == "__main__":
    unittest.main()
