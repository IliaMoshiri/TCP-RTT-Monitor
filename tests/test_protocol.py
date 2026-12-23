import unittest
from protocol import MessageBuffer, encode_message


class TestMessageBuffer(unittest.TestCase):

    def test_complete_message(self):
        buffer = MessageBuffer()

        result = buffer.feed(b"HELLO c1\n")

        self.assertEqual(result, ["HELLO c1"])

    def test_partial_message(self):
        buffer = MessageBuffer()

        self.assertEqual(buffer.feed(b"PING 1"), [])
        self.assertEqual(
            buffer.feed(b" 1\n"),
            ["PING 1 1"]
        )

    def test_multiple_messages(self):
        buffer = MessageBuffer()

        result = buffer.feed(
            b"PING 1 1\nPING 2 1\n"
        )

        self.assertEqual(
            result,
            ["PING 1 1", "PING 2 1"]
        )

    def test_remaining_data(self):
        buffer = MessageBuffer()

        result = buffer.feed(b"PING 1 1\nPING 2")

        self.assertEqual(result, ["PING 1 1"])
        self.assertEqual(buffer.buffer, b"PING 2")

        self.assertEqual(
            buffer.feed(b" 1\n"),
            ["PING 2 1"]
        )

    def test_invalid_encoding(self):
        buffer = MessageBuffer()

        result = buffer.feed(b"\xff\nPING 1 1\n")

        self.assertEqual(result, [None, "PING 1 1"])

    def test_split_utf8_character(self):
        buffer = MessageBuffer()
        data = "HELLO \u00e9\n".encode("utf-8")

        self.assertEqual(buffer.feed(data[:-2]), [])
        self.assertEqual(
            buffer.feed(data[-2:]),
            ["HELLO \u00e9"]
        )


class TestEncodeMessage(unittest.TestCase):

    def test_encode_message(self):
        self.assertEqual(
            encode_message("HELLO c1"),
            b"HELLO c1\n"
        )

    def test_multiline_message(self):
        with self.assertRaises(ValueError):
            encode_message("HELLO c1\nPING 1 1")


if __name__ == "__main__":
    unittest.main()