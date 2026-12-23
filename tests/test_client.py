import socket
import threading
import unittest

from unittest.mock import patch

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

        self.client = TCPClient(
            self.client_sock,
            "c1",
            window_size=4
        )

        # Isolate window tests from adaptive timeout changes.
        self.client.rtt_estimator.get_timeout_seconds = (
            lambda: 5.0
        )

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

        self.assertIn(1, self.client.pending)

        response = self.client.receive_message()
        self.client.process_response(response)

        self.assertIn(1, self.client.completed)
        self.assertNotIn(1, self.client.pending)

    def test_full_session(self):
        self.client.run(20)

        self.assertEqual(len(self.client.completed), 20)
        self.assertEqual(len(self.client.failed), 0)
        self.assertEqual(len(self.client.pending), 0)

    def test_multiple_received_messages(self):
        self.client.handshake()

        self.client_sock.sendall(
            b"PING 1 1\nPING 2 1\n"
        )

        responses = {
            self.client.receive_message(),
            self.client.receive_message()
        }

        self.assertEqual(
            responses,
            {"PONG 1 1", "PONG 2 1"}
        )

    def test_window_limit(self):
        self.client.run(20)

        self.assertEqual(self.client.max_pending, 4)

    def test_window_size_one(self):
        self.client.window_size = 1
        self.client.run(20)

        self.assertEqual(self.client.max_pending, 1)
        self.assertEqual(len(self.client.completed), 20)

    def test_out_of_order_response(self):
        self.client.handshake()

        self.client.send_ping(1)
        self.client.send_ping(2)

        self.client.process_response("PONG 2 1")

        self.assertIn(2, self.client.completed)
        self.assertIn(1, self.client.pending)

        self.client.process_response("PONG 1 1")

        self.assertEqual(self.client.completed, {1, 2})
        self.assertEqual(len(self.client.pending), 0)

    def test_duplicate_response(self):
        self.client.handshake()
        self.client.send_ping(1)

        self.client.process_response("PONG 1 1")
        self.client.process_response("PONG 1 1")

        self.assertEqual(len(self.client.completed), 1)
        self.assertEqual(len(self.client.rtt_samples), 1)

    def test_invalid_attempt(self):
        self.client.handshake()
        self.client.send_ping(1)

        self.client.process_response("PONG 1 2")

        self.assertIn(1, self.client.pending)
        self.assertNotIn(1, self.client.completed)

    def test_independent_timeout(self):
        self.client.handshake()

        self.client.send_ping(1)
        self.client.send_ping(2)

        self.client.pending[1]["deadline"] = 0

        self.client.check_timeouts()

        self.assertIn(1, self.client.failed)
        self.assertNotIn(1, self.client.pending)
        self.assertIn(2, self.client.pending)

    def test_rtt_samples(self):
        self.client.run(20)

        self.assertEqual(len(self.client.rtt_samples), 20)

        for rtt in self.client.rtt_samples.values():
            self.assertGreaterEqual(rtt, 0)

    def test_timeout_with_dropped_responses(self):
        del self.client.rtt_estimator.get_timeout_seconds

        self.client.handshake()

        self.client.rtt_estimator.timeout_interval = 100

        with patch(
            "server.process_ping",
            return_value=None
        ):
            self.client.send_ping(1)
            self.client.send_ping(2)

            while self.client.pending:
                self.client.wait_for_response()
                self.client.check_timeouts()

        self.assertEqual(self.client.failed, {1, 2})
        self.assertEqual(len(self.client.completed), 0)

    def test_adaptive_timeout(self):
        del self.client.rtt_estimator.get_timeout_seconds

        self.client.handshake()

        self.client.rtt_estimator.update(100)

        self.client.send_ping(1)

        self.assertAlmostEqual(
            self.client.pending[1]["timeout"],
            0.3
        )

    def test_timeout_snapshot(self):
        del self.client.rtt_estimator.get_timeout_seconds

        self.client.handshake()

        self.client.rtt_estimator.update(100)
        self.client.send_ping(1)

        old_timeout = self.client.pending[1]["timeout"]

        self.client.rtt_estimator.update(200)
        self.client.send_ping(2)

        self.assertEqual(
            self.client.pending[1]["timeout"],
            old_timeout
        )

        self.assertNotEqual(
            self.client.pending[1]["timeout"],
            self.client.pending[2]["timeout"]
        )


if __name__ == "__main__":
    unittest.main()