import csv
import json
import socket
import threading
import tempfile
import unittest

from pathlib import Path
from types import SimpleNamespace

from client import TCPClient
from server import handle_client
from rtt import RTTEstimator

from session_stats import (
    CSV_FIELDS,
    calculate_jitter,
    build_stats,
    validate_stats,
    initialize_csv,
    save_stats
)


def sample_stats(client_id="c1", session_id="s1"):
    """Create consistent sample statistics for unit tests."""

    estimator = RTTEstimator()

    estimator.update(40)
    estimator.update(70)
    estimator.update(50)

    client = SimpleNamespace(
        client_id=client_id,
        session_id=session_id,
        completed=set(range(1, 19)),
        failed={19, 20},
        total_attempts=25,
        retransmissions=5,
        rtt_samples={
            3: 50,
            1: 40,
            2: 70
        },
        rtt_estimator=estimator
    )

    return build_stats(client, 20)


class TestStatistics(unittest.TestCase):

    def test_jitter(self):
        samples = {
            1: 40,
            2: 70,
            3: 50,
            4: 90
        }

        self.assertAlmostEqual(
            calculate_jitter(samples),
            30
        )

    def test_jitter_sequence_order(self):
        samples = {
            3: 50,
            1: 40,
            2: 70
        }

        self.assertAlmostEqual(
            calculate_jitter(samples),
            25
        )

    def test_empty_jitter(self):
        self.assertIsNone(calculate_jitter({}))

    def test_single_sample_jitter(self):
        self.assertIsNone(
            calculate_jitter({1: 50})
        )

    def test_build_stats(self):
        stats = sample_stats()

        self.assertEqual(
            list(stats.keys()),
            CSV_FIELDS
        )

        self.assertEqual(stats["total_pings"], 20)
        self.assertEqual(stats["successful_pings"], 18)
        self.assertEqual(stats["lost_pings"], 2)
        self.assertEqual(stats["total_attempts"], 25)
        self.assertEqual(stats["retransmissions"], 5)
        self.assertEqual(stats["valid_rtt_samples"], 3)

        self.assertAlmostEqual(
            stats["packet_loss_rate"], 10
        )

        self.assertAlmostEqual(
            stats["avg_rtt_ms"], 160 / 3
        )

        self.assertEqual(stats["min_rtt_ms"], 40)
        self.assertEqual(stats["max_rtt_ms"], 70)

    def test_no_valid_samples(self):
        client = SimpleNamespace(
            client_id="c1",
            session_id="s1",
            completed=set(),
            failed=set(range(1, 21)),
            total_attempts=20,
            retransmissions=0,
            rtt_samples={},
            rtt_estimator=RTTEstimator()
        )

        stats = build_stats(client, 20)

        self.assertIsNone(stats["avg_rtt_ms"])
        self.assertIsNone(stats["min_rtt_ms"])
        self.assertIsNone(stats["max_rtt_ms"])
        self.assertIsNone(stats["jitter_ms"])

        self.assertEqual(
            stats["packet_loss_rate"], 100
        )

        self.assertTrue(
            validate_stats(stats, "c1", "s1")
        )

    def test_valid_stats(self):
        self.assertTrue(
            validate_stats(
                sample_stats(), "c1", "s1"
            )
        )

    def test_missing_field(self):
        stats = sample_stats()

        del stats["jitter_ms"]

        self.assertFalse(
            validate_stats(stats, "c1", "s1")
        )

    def test_invalid_session(self):
        self.assertFalse(
            validate_stats(
                sample_stats(), "c1", "wrong"
            )
        )

    def test_invalid_totals(self):
        stats = sample_stats()

        stats["successful_pings"] = 30

        self.assertFalse(
            validate_stats(stats, "c1", "s1")
        )

    def test_invalid_loss_rate(self):
        stats = sample_stats()

        stats["packet_loss_rate"] = 50

        self.assertFalse(
            validate_stats(stats, "c1", "s1")
        )


class TestCSVStorage(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.filename = (
            Path(self.temp_dir.name) / "results.csv"
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def read_rows(self):
        with open(
            self.filename,
            newline="",
            encoding="utf-8"
        ) as file:

            return list(csv.DictReader(file))

    def test_csv_header(self):
        initialize_csv(self.filename)

        with open(
            self.filename,
            newline="",
            encoding="utf-8"
        ) as file:

            reader = csv.reader(file)

            self.assertEqual(
                next(reader),
                CSV_FIELDS
            )

    def test_save_stats(self):
        save_stats(
            sample_stats(),
            self.filename
        )

        rows = self.read_rows()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["client_id"], "c1")

    def test_multiple_sessions(self):
        for i in range(3):

            save_stats(
                sample_stats(f"c{i}", f"s{i}"),
                self.filename
            )

        self.assertEqual(
            len(self.read_rows()), 3
        )

    def test_concurrent_writes(self):
        threads = []

        for i in range(5):

            worker = threading.Thread(
                target=save_stats,
                args=(
                    sample_stats(f"c{i}", f"s{i}"),
                    self.filename
                )
            )

            threads.append(worker)
            worker.start()

        for worker in threads:
            worker.join()

        rows = self.read_rows()

        self.assertEqual(len(rows), 5)

        self.assertEqual(
            {row["session_id"] for row in rows},
            {"s0", "s1", "s2", "s3", "s4"}
        )


class TestStatsProtocol(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.filename = (
            Path(self.temp_dir.name) / "results.csv"
        )

        self.client_sock, server_sock = socket.socketpair()

        self.client_sock.settimeout(2)

        self.thread = threading.Thread(
            target=handle_client,
            args=(
                server_sock,
                ("test-client", 0),
                0,
                0,
                0,
                self.filename
            ),
            daemon=True
        )

        self.thread.start()

        self.client = TCPClient(
            self.client_sock,
            "c1",
            window_size=4
        )

    def tearDown(self):
        self.client_sock.close()
        self.thread.join(timeout=2)
        self.temp_dir.cleanup()

    def send_request(self, message):
        self.client_sock.sendall(
            (message + "\n").encode("utf-8")
        )

        return self.client.receive_message()

    def send_sample_stats(self):
        stats = sample_stats(
            "c1",
            self.client.session_id
        )

        return self.send_request(
            "STATS " + json.dumps(stats)
        )

    def read_rows(self):
        with open(
            self.filename,
            newline="",
            encoding="utf-8"
        ) as file:

            return list(csv.DictReader(file))

    def test_valid_stats_message(self):
        self.client.handshake()

        response = self.send_sample_stats()

        self.assertEqual(
            response,
            f"STATS_OK {self.client.session_id}"
        )

        self.assertEqual(
            len(self.read_rows()), 1
        )

    def test_invalid_json(self):
        self.client.handshake()

        response = self.send_request(
            "STATS invalid_json"
        )

        self.assertEqual(
            response,
            "ERROR INVALID_STATS"
        )

        self.assertFalse(self.filename.exists())

    def test_invalid_stats_fields(self):
        self.client.handshake()

        response = self.send_request("STATS {}")

        self.assertEqual(
            response,
            "ERROR INVALID_STATS"
        )

        self.assertFalse(self.filename.exists())

    def test_duplicate_stats(self):
        self.client.handshake()

        self.send_sample_stats()

        response = self.send_sample_stats()

        self.assertEqual(
            response,
            "ERROR DUPLICATE_STATS"
        )

        self.assertEqual(
            len(self.read_rows()), 1
        )

    def test_stats_before_handshake(self):
        response = self.send_request("STATS {}")

        self.assertEqual(
            response,
            "ERROR HANDSHAKE_REQUIRED"
        )

        self.assertFalse(self.filename.exists())

    def test_disconnect_without_stats(self):
        self.client.handshake()

        self.client_sock.close()

        self.thread.join(timeout=2)

        self.assertFalse(self.thread.is_alive())
        self.assertFalse(self.filename.exists())

    def test_complete_session(self):
        # Keep the integration test independent of timing noise.
        original_update = self.client.rtt_estimator.update

        def update(sample):
            original_update(sample)
            self.client.rtt_estimator.timeout_interval = 5000

        self.client.rtt_estimator.update = update

        self.client.run(20)
        self.client.send_stats(20)

        rows = self.read_rows()

        self.assertEqual(len(rows), 1)

        self.assertEqual(
            rows[0]["total_pings"], "20"
        )

        self.assertEqual(
            rows[0]["successful_pings"], "20"
        )

        self.assertEqual(
            rows[0]["lost_pings"], "0"
        )


if __name__ == "__main__":
    unittest.main()