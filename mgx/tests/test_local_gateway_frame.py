import json
import unittest

from mgx.contracts.local_gateway_frame import (
    DEFAULT_MAX_FRAME_BYTES,
    GatewayFrameDecoder,
    GatewayFrameError,
    encode_gateway_frame,
)


class GatewayFrameCodecTests(unittest.TestCase):
    def test_round_trip_and_exact_boundary(self):
        message = {"message_type": "MARKET_TELEMETRY", "symbol": "EURUSD", "label": "آزمایش"}
        frame = encode_gateway_frame(message)
        self.assertEqual(int.from_bytes(frame[:4], "big"), len(frame) - 4)
        decoder = GatewayFrameDecoder()
        self.assertEqual(decoder.feed(frame), [message])
        decoder.finish()

    def test_accepts_header_and_body_split_across_chunks(self):
        frame = encode_gateway_frame({"sequence": 7})
        decoder = GatewayFrameDecoder()
        self.assertEqual(decoder.feed(frame[:2]), [])
        self.assertEqual(decoder.feed(frame[2:4]), [])
        self.assertEqual(decoder.feed(frame[4:6]), [])
        self.assertEqual(decoder.feed(frame[6:]), [{"sequence": 7}])
        decoder.finish()

    def test_accepts_multiple_frames_in_one_chunk(self):
        first = encode_gateway_frame({"sequence": 1})
        second = encode_gateway_frame({"sequence": 2})
        decoder = GatewayFrameDecoder()
        self.assertEqual(decoder.feed(first + second), [{"sequence": 1}, {"sequence": 2}])
        decoder.finish()

    def test_rejects_zero_length_frame(self):
        decoder = GatewayFrameDecoder()
        with self.assertRaisesRegex(GatewayFrameError, "empty_frame"):
            decoder.feed(b"\x00\x00\x00\x00")

    def test_rejects_oversized_length_before_body_arrives(self):
        decoder = GatewayFrameDecoder(max_frame_bytes=8)
        with self.assertRaisesRegex(GatewayFrameError, "frame_too_large"):
            decoder.feed((9).to_bytes(4, "big"))

    def test_rejects_invalid_utf8(self):
        decoder = GatewayFrameDecoder()
        with self.assertRaisesRegex(GatewayFrameError, "invalid_utf8"):
            decoder.feed((1).to_bytes(4, "big") + b"\xff")

    def test_rejects_duplicate_keys_at_any_object_depth(self):
        for body in (b'{"x":1,"x":2}', b'{"outer":{"x":1,"x":2}}'):
            decoder = GatewayFrameDecoder()
            frame = len(body).to_bytes(4, "big") + body
            with self.assertRaisesRegex(GatewayFrameError, "duplicate_json_key"):
                decoder.feed(frame)

    def test_rejects_non_object_json_roots(self):
        for body in (b"[]", b"null", b'"text"', b"7"):
            decoder = GatewayFrameDecoder()
            with self.assertRaisesRegex(GatewayFrameError, "json_root_must_be_object"):
                decoder.feed(len(body).to_bytes(4, "big") + body)

    def test_rejects_trailing_json_data_and_non_finite_numbers(self):
        for body in (b'{"x":1}{"y":2}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e999}'):
            decoder = GatewayFrameDecoder()
            with self.assertRaises(GatewayFrameError):
                decoder.feed(len(body).to_bytes(4, "big") + body)

    def test_rejects_truncated_header_and_body_at_eof(self):
        for partial in (b"\x00\x00", (5).to_bytes(4, "big") + b"{}"):
            decoder = GatewayFrameDecoder()
            decoder.feed(partial)
            with self.assertRaisesRegex(GatewayFrameError, "truncated_frame"):
                decoder.finish()

    def test_decoder_is_poisoned_after_protocol_error(self):
        decoder = GatewayFrameDecoder()
        with self.assertRaises(GatewayFrameError):
            decoder.feed(b"\x00\x00\x00\x00")
        with self.assertRaisesRegex(GatewayFrameError, "decoder_failed"):
            decoder.feed(encode_gateway_frame({"safe": True}))

    def test_encoder_rejects_non_object_non_finite_and_oversized_values(self):
        with self.assertRaisesRegex(GatewayFrameError, "message_must_be_object"):
            encode_gateway_frame([])
        with self.assertRaisesRegex(GatewayFrameError, "non_finite_json_number"):
            encode_gateway_frame({"value": float("nan")})
        with self.assertRaisesRegex(GatewayFrameError, "frame_too_large"):
            encode_gateway_frame({"payload": "x" * 64}, max_frame_bytes=8)

    def test_rejects_invalid_limits_and_chunk_types(self):
        with self.assertRaisesRegex(GatewayFrameError, "max_frame_bytes_invalid"):
            GatewayFrameDecoder(max_frame_bytes=0)
        with self.assertRaisesRegex(GatewayFrameError, "max_frame_bytes_invalid"):
            encode_gateway_frame({"ok": True}, max_frame_bytes=0x1_0000_0000)
        recursive = {}
        recursive["self"] = recursive
        with self.assertRaisesRegex(GatewayFrameError, "json_nesting_too_deep"):
            encode_gateway_frame(recursive)
        decoder = GatewayFrameDecoder()
        with self.assertRaisesRegex(GatewayFrameError, "chunk_must_be_bytes"):
            decoder.feed("not bytes")


if __name__ == "__main__":
    unittest.main()
