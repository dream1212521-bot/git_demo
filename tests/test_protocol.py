"""共用 JSON 訊框的單元測試。"""

import unittest
from types import MappingProxyType

from common.constants import MAX_FRAME_BYTES
from common.protocol import FrameIssue, Message, MessageDecoder, encode_message


class ProtocolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.join = Message(type="join", request_id=1, payload={"name": "小青"})
        self.ready = Message(type="ready", request_id=2, payload={"ready": True})
        self.decoder = MessageDecoder()

    def test_utf8_round_trip_escapes_newline_in_name(self) -> None:
        message = Message(type="join", request_id=1, payload={"name": "小青\n玩家"})
        frame = encode_message(message)
        self.assertTrue(frame.endswith(b"\n"))
        self.assertEqual(frame.count(b"\n"), 1)
        self.assertIn("小青".encode("utf-8"), frame)
        self.assertEqual(self.decoder.feed(frame), [message])
        self.assertIsNone(self.decoder.finish())

    def test_mapping_payload_and_null_request_id(self) -> None:
        payload = MappingProxyType({"state_version": 1, "cards": []})
        message = Message(type="hand", request_id=None, payload=payload)
        self.assertEqual(self.decoder.feed(encode_message(message)), [message])

    def test_waits_for_lf_even_when_json_body_is_complete(self) -> None:
        frame = encode_message(self.join)
        self.assertEqual(self.decoder.feed(frame[:-1]), [])
        self.assertEqual(self.decoder.feed(b""), [])
        self.assertEqual(self.decoder.feed(frame[-1:]), [self.join])

    def test_split_inside_utf8_character(self) -> None:
        frame = encode_message(self.join)
        split = frame.index("青".encode("utf-8")) + 1
        self.assertEqual(self.decoder.feed(frame[:split]), [])
        self.assertEqual(self.decoder.feed(frame[split:]), [self.join])

    def test_combined_frames_keep_order_and_partial_tail(self) -> None:
        join = encode_message(self.join)
        ready = encode_message(self.ready)
        self.assertEqual(self.decoder.feed(join + ready + join[:8]), [self.join, self.ready])
        self.assertEqual(self.decoder.feed(join[8:]), [self.join])
        self.assertIsNone(self.decoder.finish())

    def test_exact_limit_counts_utf8_bytes_and_excludes_lf(self) -> None:
        # 只測共用編解碼的位元組邊界。暱稱長度由請求分派階段驗證。
        name = "青"
        base = Message(type="join", request_id=1, payload={"name": name})
        name += "a" * (MAX_FRAME_BYTES - len(encode_message(base)) + 1)
        message = Message(type="join", request_id=1, payload={"name": name})
        frame = encode_message(message)
        self.assertEqual(len(frame), MAX_FRAME_BYTES + 1)
        self.assertEqual(self.decoder.feed(frame[:-1]), [])
        self.assertEqual(
            self.decoder.feed(b"\n" + encode_message(self.ready)), [message, self.ready]
        )
        too_large = Message(type="join", request_id=1, payload={"name": name + "b"})
        with self.assertRaises(ValueError):
            encode_message(too_large)

    def test_one_byte_over_limit_is_fatal_before_lf(self) -> None:
        too_large = FrameIssue(code="message_too_large", request_id=None, fatal=True)
        self.assertEqual(self.decoder.feed(b" " * MAX_FRAME_BYTES), [])
        self.assertEqual(self.decoder.feed(b" "), [too_large])
        self.assertEqual(self.decoder.feed(b"\n" + encode_message(self.join)), [])
        self.assertIsNone(self.decoder.finish())

    def test_fatal_frame_preserves_earlier_messages_and_drops_trailing_bytes(self) -> None:
        join = encode_message(self.join)
        oversized = b" " * (MAX_FRAME_BYTES + 1) + b"\n"
        too_large = FrameIssue(code="message_too_large", request_id=None, fatal=True)
        self.assertEqual(self.decoder.feed(join + oversized + join), [self.join, too_large])

    def test_invalid_utf8_and_json_recover_in_stream_order(self) -> None:
        invalid = FrameIssue(code="invalid_json", request_id=None, fatal=False)
        stream = encode_message(self.join) + b'{"name":"\xff"}\n{\n\n' + encode_message(self.ready)
        self.assertEqual(
            self.decoder.feed(stream), [self.join, invalid, invalid, invalid, self.ready]
        )

    def test_decoder_rejects_non_finite_numbers(self) -> None:
        invalid = FrameIssue(code="invalid_json", request_id=None, fatal=False)
        for number in (b"NaN", b"Infinity", b"-Infinity", b"1e400"):
            with self.subTest(number=number):
                frame = b'{"type":"ack","request_id":1,"payload":{"value":' + number + b"}}\n"
                self.assertEqual(self.decoder.feed(frame), [invalid])

    def test_invalid_envelopes_recover_usable_request_id(self) -> None:
        cases = (
            (b"[]\n", None),
            (b'{"type":"join","request_id":4}\n', 4),
            (b'{"type":"join","request_id":5,"payload":{},"extra":0}\n', 5),
            (b'{"type":9,"request_id":6,"payload":{}}\n', 6),
            (b'{"type":"join","request_id":7,"payload":null}\n', 7),
            (b'{"type":"join","request_id":true,"payload":{}}\n', None),
            (b'{"type":"join","request_id":1.0,"payload":{}}\n', None),
            (b'{"type":"join","payload":{}}\n', None),
        )
        for frame, request_id in cases:
            with self.subTest(frame=frame):
                invalid = FrameIssue(code="invalid_message", request_id=request_id, fatal=False)
                self.assertEqual(
                    self.decoder.feed(frame + encode_message(self.join)), [invalid, self.join]
                )

    def test_encoder_rejects_invalid_envelopes(self) -> None:
        for field, value in (("request_id", False), ("request_id", 1.0), ("payload", []), ("type", 1)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                encode_message({**self.join, field: value})
        with self.assertRaises(ValueError):
            encode_message({**self.join, "extra": 0})

    def test_encoder_rejects_invalid_nested_json_values(self) -> None:
        for value in (object(), b"data", {1: "value"}, float("nan"), float("inf"), "\ud800"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                encode_message(Message(type="ack", request_id=1, payload={"values": [value]}))

    def test_eof_with_partial_frame_reports_once(self) -> None:
        stream = encode_message(self.join) + encode_message(self.ready)[:-1]
        self.assertEqual(self.decoder.feed(stream), [self.join])
        self.assertEqual(
            self.decoder.finish(), FrameIssue(code="invalid_message", request_id=None, fatal=False)
        )
        self.assertIsNone(self.decoder.finish())
        self.assertEqual(self.decoder.feed(b"\n"), [])


if __name__ == "__main__":
    unittest.main()