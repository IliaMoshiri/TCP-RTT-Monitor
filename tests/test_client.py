import socket
import threading
import unittest

from client import TCPClient
from server import handle_client


class TestClient(unittest.TestCase):

    def setUp(self):
        self.client_sock, self.server_sock = socket.socketpair()
        self.client_sock.settimeout(2)

        self.thread = threading.Thread(
            target=handle_client,
            args=(self.server_sock, ("test-client", 0)),
            daemon=True
        )

        self.thread.start()

        self.client = TCPClient(self.client_sock, "c1")

    def tearDown(self):
        self.client_sock.close()
        self.thread.join(timeout=2)

    def test_handshake(self):
        self.client.handshake()

        self.assertIsNotNone(self.client.session_id)
        self.assertEqual(len(self.client.session_id), 32)

    def test_single_ping(self):
        self.client.handshake()
        self.client.send_ping(1)

    def test_full_session(self):
        self.client.run(20)

        self.assertIsNotNone(self.client.session_id)

    def test_multiple_received_messages(self):
        self.client.handshake()

        self.client_sock.sendall(
            b"PING 1 1\nPING 2 1\n"
        )

        self.assertEqual(
            self.client.receive_message(),
            "PONG 1 1"
        )

        self.assertEqual(
            self.client.receive_message(),
            "PONG 2 1"
        )


if __name__ == "__main__":
    unittest.main()