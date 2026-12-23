import socket
import threading
import unittest

from server import handle_client


class TestServer(unittest.TestCase):

    def setUp(self):
        # Create a connected pair of sockets.
        self.client, self.server = socket.socketpair()

        self.client.settimeout(2)

        self.thread = threading.Thread(
            target=handle_client,
            args=(self.server, ("test-client", 0)),
            daemon=True
        )

        self.thread.start()

        self.reader = self.client.makefile("rb")

    def tearDown(self):
        self.reader.close()
        self.client.close()
        self.thread.join(timeout=2)

    def request(self, message):
        self.client.sendall(
            (message + "\n").encode("utf-8")
        )

        return self.reader.readline().decode().strip()

    def test_handshake(self):
        response = self.request("HELLO c1")
        parts = response.split()

        self.assertEqual(len(parts), 3)
        self.assertEqual(parts[0], "WELCOME")
        self.assertEqual(parts[1], "c1")
        self.assertEqual(len(parts[2]), 32)

    def test_invalid_hello(self):
        response = self.request("HELLO")

        self.assertEqual(
            response,
            "ERROR INVALID_HELLO"
        )

    def test_ping_before_handshake(self):
        response = self.request("PING 1 1")

        self.assertEqual(
            response,
            "ERROR HANDSHAKE_REQUIRED"
        )

    def test_duplicate_hello(self):
        self.request("HELLO c1")
        response = self.request("HELLO c1")

        self.assertEqual(
            response,
            "ERROR ALREADY_CONNECTED"
        )

    def test_unknown_command(self):
        self.request("HELLO c1")
        response = self.request("ABC")

        self.assertEqual(
            response,
            "ERROR UNKNOWN_COMMAND"
        )

    def test_empty_message(self):
        response = self.request("")

        self.assertEqual(
            response,
            "ERROR INVALID_MESSAGE"
        )

    def test_fragmented_hello(self):
        self.client.sendall(b"HEL")
        self.client.sendall(b"LO c1\n")

        response = self.reader.readline().decode().strip()

        self.assertTrue(
            response.startswith("WELCOME c1 ")
        )

    def test_multiple_messages(self):
        self.client.sendall(b"HELLO c1\nABC\n")

        first = self.reader.readline().decode().strip()
        second = self.reader.readline().decode().strip()

        self.assertTrue(first.startswith("WELCOME c1 "))
        self.assertEqual(second, "ERROR UNKNOWN_COMMAND")

    def test_valid_ping(self):
        self.request("HELLO c1")

        self.assertEqual(
            self.request("PING 1 1"),
            "PONG 1 1"
        )

    def test_ping_attempt(self):
        self.request("HELLO c1")

        self.assertEqual(
            self.request("PING 5 3"),
            "PONG 5 3"
        )

    def test_invalid_ping_format(self):
        self.request("HELLO c1")

        self.assertEqual(
            self.request("PING 1"),
            "ERROR INVALID_PING"
        )

    def test_invalid_ping_values(self):
        self.request("HELLO c1")

        for message in [
            "PING 0 1",
            "PING 1 0",
            "PING -1 1",
            "PING abc 1"
        ]:
            self.assertEqual(
                self.request(message),
                "ERROR INVALID_PING"
            )



if __name__ == "__main__":
    unittest.main()