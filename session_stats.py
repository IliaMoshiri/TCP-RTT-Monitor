import csv
import math
import threading

from pathlib import Path


RESULTS_FILE = "results.csv"

CSV_LOCK = threading.Lock()

CSV_FIELDS = [
    "client_id",
    "session_id",
    "total_pings",
    "successful_pings",
    "lost_pings",
    "total_attempts",
    "retransmissions",
    "packet_loss_rate",
    "valid_rtt_samples",
    "avg_rtt_ms",
    "min_rtt_ms",
    "max_rtt_ms",
    "jitter_ms",
    "estimated_rtt_ms",
    "dev_rtt_ms",
    "timeout_ms"
]


def calculate_jitter(rtt_samples):
    """Calculate jitter using sequence-ordered RTT samples."""

    samples = [
        rtt_samples[sequence]
        for sequence in sorted(rtt_samples)
    ]

    if len(samples) < 2:
        return None

    differences = [
        abs(samples[i] - samples[i - 1])
        for i in range(1, len(samples))
    ]

    return sum(differences) / len(differences)


def build_stats(client, total_pings):
    """Build the final statistics of a client session."""

    samples = list(client.rtt_samples.values())

    successful = len(client.completed)
    lost = len(client.failed)

    estimator = client.rtt_estimator

    return {
        "client_id": client.client_id,
        "session_id": client.session_id,
        "total_pings": total_pings,
        "successful_pings": successful,
        "lost_pings": lost,
        "total_attempts": client.total_attempts,
        "retransmissions": client.retransmissions,
        "packet_loss_rate": lost / total_pings * 100,
        "valid_rtt_samples": len(samples),
        "avg_rtt_ms": (
            sum(samples) / len(samples)
            if samples else None
        ),
        "min_rtt_ms": min(samples) if samples else None,
        "max_rtt_ms": max(samples) if samples else None,
        "jitter_ms": calculate_jitter(client.rtt_samples),
        "estimated_rtt_ms": estimator.estimated_rtt,
        "dev_rtt_ms": estimator.dev_rtt,
        "timeout_ms": estimator.timeout_interval
    }


def is_valid_number(value):
    """Check for a finite, non-negative number."""

    return (
        type(value) in (int, float)
        and 0 <= value <= float("inf")
        and value != float("inf")
    )


def validate_stats(stats, client_id, session_id):
    """Validate the structure and consistency of statistics."""

    if not isinstance(stats, dict):
        return False

    if set(stats.keys()) != set(CSV_FIELDS):
        return False

    if stats["client_id"] != client_id:
        return False

    if stats["session_id"] != session_id:
        return False

    integer_fields = [
        "total_pings",
        "successful_pings",
        "lost_pings",
        "total_attempts",
        "retransmissions",
        "valid_rtt_samples"
    ]

    for field in integer_fields:
        if type(stats[field]) is not int:
            return False

        if stats[field] < 0:
            return False

    total = stats["total_pings"]
    successful = stats["successful_pings"]
    lost = stats["lost_pings"]
    attempts = stats["total_attempts"]
    retries = stats["retransmissions"]
    valid_samples = stats["valid_rtt_samples"]

    if total < 20:
        return False

    if successful + lost != total:
        return False

    if attempts != total + retries:
        return False

    if valid_samples > successful:
        return False

    if not is_valid_number(stats["packet_loss_rate"]):
        return False

    expected_loss = lost / total * 100

    if not math.isclose(
        stats["packet_loss_rate"],
        expected_loss,
        abs_tol=0.000001
    ):
        return False

    rtt_fields = [
        "avg_rtt_ms",
        "min_rtt_ms",
        "max_rtt_ms",
        "estimated_rtt_ms",
        "dev_rtt_ms"
    ]

    for field in rtt_fields:
        value = stats[field]

        if valid_samples == 0:
            if value is not None:
                return False

        elif not is_valid_number(value):
            return False

    if valid_samples > 0:
        if not (
            stats["min_rtt_ms"]
            <= stats["avg_rtt_ms"]
            <= stats["max_rtt_ms"]
        ):
            return False

    if valid_samples < 2:
        if stats["jitter_ms"] is not None:
            return False

    elif not is_valid_number(stats["jitter_ms"]):
        return False

    if not is_valid_number(stats["timeout_ms"]):
        return False

    if stats["timeout_ms"] <= 0:
        return False

    return True


def initialize_csv(filename=RESULTS_FILE):
    """Create the CSV file and its header if necessary."""

    path = Path(filename)

    with CSV_LOCK:
        if not path.exists() or path.stat().st_size == 0:

            with open(
                path,
                "w",
                newline="",
                encoding="utf-8"
            ) as file:

                writer = csv.DictWriter(
                    file,
                    fieldnames=CSV_FIELDS
                )

                writer.writeheader()


def save_stats(stats, filename=RESULTS_FILE):
    """Safely append statistics to the CSV file."""

    path = Path(filename)

    with CSV_LOCK:

        needs_header = (
            not path.exists()
            or path.stat().st_size == 0
        )

        with open(
            path,
            "a",
            newline="",
            encoding="utf-8"
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=CSV_FIELDS
            )

            if needs_header:
                writer.writeheader()

            writer.writerow(stats)