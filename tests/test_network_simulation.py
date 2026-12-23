import socket
import threading
import unittest
import time

from unittest.mock import patch
from server import handle_client


class TestNetworkSimulation(unittest.TestCase):

    def setUp(self):
        self.client = None
        self.thread = None
        self.reader = None

    def start_connection(self, min_delay, max_delay, drop_rate):
        self.client, server = socket.socketpair()

        self.client.settimeout(2)

        self.thread = threading.Thread(
            target=handle_client,
            args=(
                server,
                ("test-client", 0),
                min_delay,
                max_delay,
                drop_rate
            ),
            daemon=True
        )

        self.thread.start()

        self.reader = self.client.makefile("rb")

        self.client.sendall(b"HELLO c1\n")

        response = self.reader.readline().decode().strip()

        self.assertTrue(
            response.startswith("WELCOME c1 ")
        )

    def tearDown(self):
        if self.reader is not None:
            self.reader.close()

        if self.client is not None:
            self.client.close()

        if self.thread is not None:
            self.thread.join(timeout=2)

    def test_zero_delay(self):
        self.start_connection(0, 0, 0)

        self.client.sendall(b"PING 1 1\n")

        response = self.reader.readline().decode().strip()

        self.assertEqual(response, "PONG 1 1")

    def test_fixed_delay(self):
        self.start_connection(100, 100, 0)

        start = time.perf_counter()

        self.client.sendall(b"PING 1 1\n")

        response = self.reader.readline().decode().strip()

        elapsed = (time.perf_counter() - start) * 1000

        self.assertEqual(response, "PONG 1 1")
        self.assertGreaterEqual(elapsed, 90)

    def test_full_drop_rate(self):
        self.start_connection(0, 0, 1)

        self.client.settimeout(0.2)

        self.client.sendall(b"PING 1 1\n")

        with self.assertRaises(socket.timeout):
            self.client.recv(4096)

    def test_out_of_order_responses(self):
        self.start_connection(0, 300, 0)

        def controlled_delay(minimum, maximum):
            if threading.current_thread().name == "slow-ping":
                return 300
            return 0

        # Assign delays deterministically by PING sequence.
        from server import process_ping

        def controlled_process(sequence, *args):
            if sequence == 1:
                threading.current_thread().name = "slow-ping"

            process_ping(sequence, *args)

        with patch(
            "server.process_ping",
            side_effect=controlled_process
        ), patch(
            "server.random.uniform",
            side_effect=controlled_delay
        ):
            self.client.sendall(
                b"PING 1 1\nPING 2 1\n"
            )

            first = self.reader.readline().decode().strip()
            second = self.reader.readline().decode().strip()

        self.assertEqual(first, "PONG 2 1")
        self.assertEqual(second, "PONG 1 1")

    def test_disconnect_during_delay(self):
        self.start_connection(5000, 5000, 0)

        self.client.sendall(b"PING 1 1\n")

        self.reader.close()
        self.reader = None

        self.client.close()
        self.client = None

        self.thread.join(timeout=2)

        self.assertFalse(self.thread.is_alive())


if __name__ == "__main__":
    unittest.main()