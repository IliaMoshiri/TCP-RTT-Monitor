import csv
import socket
import threading
import tempfile
import unittest

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from client import TCPClient
from server import handle_client


class TestIntegration(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.filename = (
            Path(self.temp_dir.name) / "results.csv"
        )

        self.listener = socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM
        )

        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.listener.settimeout(0.1)

        self.host, self.port = (
            self.listener.getsockname()
        )

        self.stop_event = threading.Event()
        self.workers = []

        self.server_thread = threading.Thread(
            target=self.accept_clients,
            daemon=True
        )

        self.server_thread.start()

    def accept_clients(self):
        """Accept real TCP connections."""

        while not self.stop_event.is_set():

            try:
                conn, addr = self.listener.accept()

            except socket.timeout:
                continue

            except OSError:
                break

            worker = threading.Thread(
                target=handle_client,
                args=(
                    conn,
                    addr,
                    20,
                    20,
                    0,
                    self.filename
                ),
                daemon=True
            )

            self.workers.append(worker)
            worker.start()

    def tearDown(self):
        self.stop_event.set()
        self.listener.close()

        self.server_thread.join(timeout=2)

        for worker in self.workers:
            worker.join(timeout=2)

        self.temp_dir.cleanup()

    def run_client(
        self,
        client_id,
        total_pings=20,
        window_size=4,
        barrier=None
    ):
        """Run a complete TCP client session."""

        with socket.create_connection(
            (self.host, self.port),
            timeout=5
        ) as sock:

            client = TCPClient(
                sock,
                client_id,
                window_size,
                max_retries=2
            )

            # Isolate integration tests from timing noise.
            original_update = client.rtt_estimator.update

            def update(sample):
                original_update(sample)

                client.rtt_estimator.timeout_interval = 1000

            client.rtt_estimator.update = update

            if barrier is not None:
                barrier.wait(timeout=5)

            client.run(total_pings)
            client.send_stats(total_pings)

            return client

    def read_results(self):
        if not self.filename.exists():
            return []

        with open(
            self.filename,
            newline="",
            encoding="utf-8"
        ) as file:

            return list(csv.DictReader(file))

    def test_real_tcp_connection(self):
        client = self.run_client("c1")

        self.assertEqual(
            len(client.completed),
            20
        )

        self.assertEqual(
            len(client.failed),
            0
        )

        self.assertEqual(
            len(self.read_results()),
            1
        )

    def test_five_concurrent_clients(self):
        barrier = threading.Barrier(5)

        with ThreadPoolExecutor(
            max_workers=5
        ) as executor:

            futures = [
                executor.submit(
                    self.run_client,
                    f"c{i}",
                    20,
                    4,
                    barrier
                )
                for i in range(1, 6)
            ]

            clients = [
                future.result(timeout=30)
                for future in futures
            ]

        for client in clients:

            self.assertEqual(
                len(client.completed),
                20
            )

        rows = self.read_results()

        self.assertEqual(len(rows), 5)

        self.assertEqual(
            {row["client_id"] for row in rows},
            {"c1", "c2", "c3", "c4", "c5"}
        )

    def test_unique_session_ids(self):
        first = self.run_client("c1")
        second = self.run_client("c1")

        self.assertNotEqual(
            first.session_id,
            second.session_id
        )

        self.assertEqual(
            len(self.read_results()),
            2
        )

    def test_window_size_one(self):
        client = self.run_client(
            "window1",
            window_size=1
        )

        self.assertEqual(
            client.max_pending,
            1
        )

        self.assertEqual(
            len(client.completed),
            20
        )

    def test_window_size_ten(self):
        client = self.run_client(
            "window10",
            window_size=10
        )

        self.assertEqual(
            client.max_pending,
            10
        )

        self.assertEqual(
            len(client.completed),
            20
        )

    def test_abrupt_disconnect(self):
        with socket.create_connection(
            (self.host, self.port),
            timeout=5
        ) as sock:

            client = TCPClient(
                sock,
                "disconnected"
            )

            client.handshake()
            client.send_ping(1)

        # The server must remain available.
        client = self.run_client("healthy")

        self.assertEqual(
            len(client.completed),
            20
        )

        rows = self.read_results()

        self.assertEqual(len(rows), 1)

        self.assertEqual(
            rows[0]["client_id"],
            "healthy"
        )

    def test_invalid_message_recovery(self):
        with socket.create_connection(
            (self.host, self.port),
            timeout=5
        ) as sock:

            client = TCPClient(sock, "c1")

            client.handshake()

            sock.sendall(b"PING invalid 1\n")

            response = client.receive_message()

            self.assertEqual(
                response,
                "ERROR INVALID_PING"
            )

            sock.sendall(b"PING 1 1\n")

            response = client.receive_message()

            self.assertEqual(
                response,
                "PONG 1 1"
            )

        self.assertEqual(
            len(self.read_results()),
            0
        )

    def test_saved_statistics_consistency(self):
        client = self.run_client("c1")

        row = self.read_results()[0]

        self.assertEqual(
            int(row["total_pings"]),
            20
        )

        self.assertEqual(
            int(row["successful_pings"])
            + int(row["lost_pings"]),
            20
        )

        self.assertEqual(
            int(row["total_attempts"]),
            20 + int(row["retransmissions"])
        )

        self.assertEqual(
            int(row["valid_rtt_samples"]),
            len(client.rtt_samples)
        )

        self.assertEqual(
            row["session_id"],
            client.session_id
        )


if __name__ == "__main__":
    unittest.main()