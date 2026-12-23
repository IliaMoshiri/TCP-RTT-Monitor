import tempfile
import unittest
import pandas as pd

from pathlib import Path
from unittest.mock import patch

from dashboard import (
    load_results,
    filter_results,
    sort_results,
    aggregate_clients
)

from session_stats import CSV_FIELDS


class TestDashboard(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.filename = (
            Path(self.temp_dir.name) / "results.csv"
        )

        self.data = pd.DataFrame([
            {
                "client_id": "c1",
                "session_id": "s1",
                "total_pings": 20,
                "successful_pings": 18,
                "lost_pings": 2,
                "retransmissions": 4,
                "valid_rtt_samples": 10,
                "avg_rtt_ms": 40,
                "packet_loss_rate": 10,
                "jitter_ms": 15
            },
            {
                "client_id": "c2",
                "session_id": "s2",
                "total_pings": 20,
                "successful_pings": 20,
                "lost_pings": 0,
                "retransmissions": 0,
                "valid_rtt_samples": 20,
                "avg_rtt_ms": 80,
                "packet_loss_rate": 0,
                "jitter_ms": 25
            },
            {
                "client_id": "c1",
                "session_id": "s3",
                "total_pings": 40,
                "successful_pings": 36,
                "lost_pings": 4,
                "retransmissions": 8,
                "valid_rtt_samples": 20,
                "avg_rtt_ms": 70,
                "packet_loss_rate": 10,
                "jitter_ms": 20
            }
        ])

        self.data = self.data.reindex(
            columns=CSV_FIELDS
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_missing_csv(self):
        with patch(
            "dashboard.RESULTS_FILE",
            self.filename
        ):
            data = load_results()

        self.assertTrue(data.empty)

    def test_empty_csv(self):
        self.filename.touch()

        with patch(
            "dashboard.RESULTS_FILE",
            self.filename
        ):
            data = load_results()

        self.assertTrue(data.empty)

    def test_load_results(self):
        self.data.to_csv(
            self.filename,
            index=False
        )

        with patch(
            "dashboard.RESULTS_FILE",
            self.filename
        ):
            data = load_results()

        self.assertEqual(len(data), 3)

        self.assertEqual(
            list(data.columns),
            CSV_FIELDS
        )

    def test_invalid_csv_header(self):
        self.filename.write_text(
            "invalid_column\n123\n",
            encoding="utf-8"
        )

        with patch(
            "dashboard.RESULTS_FILE",
            self.filename
        ):
            data = load_results()

        self.assertTrue(data.empty)

    def test_filter_all_clients(self):
        result = filter_results(
            self.data,
            None
        )

        self.assertEqual(len(result), 3)

    def test_filter_single_client(self):
        result = filter_results(
            self.data,
            "c1"
        )

        self.assertEqual(len(result), 2)

        self.assertTrue(
            all(result["client_id"] == "c1")
        )

    def test_filter_unknown_client(self):
        result = filter_results(
            self.data,
            "unknown"
        )

        self.assertTrue(result.empty)

    def test_sort_ascending(self):
        result = sort_results(
            self.data,
            "Lowest RTT first"
        )

        self.assertEqual(
            result["avg_rtt_ms"].tolist(),
            [40, 70, 80]
        )

    def test_sort_descending(self):
        result = sort_results(
            self.data,
            "Highest RTT first"
        )

        self.assertEqual(
            result["avg_rtt_ms"].tolist(),
            [80, 70, 40]
        )

    def test_sort_missing_rtt(self):
        data = self.data.copy()

        data.loc[0, "avg_rtt_ms"] = float("nan")

        result = sort_results(
            data,
            "Lowest RTT first"
        )

        self.assertTrue(
            pd.isna(
                result.iloc[-1]["avg_rtt_ms"]
            )
        )

    def test_aggregate_clients(self):
        result = aggregate_clients(self.data)

        self.assertEqual(len(result), 2)

    def test_weighted_average_rtt(self):
        result = aggregate_clients(self.data)

        client = result[
            result["client_id"] == "c1"
        ].iloc[0]

        self.assertAlmostEqual(
            client["avg_rtt_ms"],
            60
        )

    def test_aggregate_loss_rate(self):
        result = aggregate_clients(self.data)

        client = result[
            result["client_id"] == "c1"
        ].iloc[0]

        self.assertAlmostEqual(
            client["packet_loss_rate"],
            10
        )

    def test_no_valid_rtt_samples(self):
        data = self.data.copy()

        data["valid_rtt_samples"] = 0
        data["avg_rtt_ms"] = float("nan")

        result = aggregate_clients(data)

        self.assertTrue(
            result["avg_rtt_ms"].isna().all()
        )

    def test_updated_csv(self):
        self.data.iloc[:1].to_csv(
            self.filename,
            index=False
        )

        with patch(
            "dashboard.RESULTS_FILE",
            self.filename
        ):
            first = load_results()

            self.data.to_csv(
                self.filename,
                index=False
            )

            second = load_results()

        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 3)


if __name__ == "__main__":
    unittest.main()