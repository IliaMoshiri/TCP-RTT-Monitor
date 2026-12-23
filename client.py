import socket
import argparse
import time
import json

from collections import deque

from protocol import MessageBuffer, BUFFER_SIZE, send_message
from rtt import RTTEstimator, INITIAL_TIMEOUT_MS
from session_stats import build_stats


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5000
DEFAULT_WINDOW = 4
DEFAULT_TIMEOUT = INITIAL_TIMEOUT_MS / 1000
DEFAULT_MAX_RETRIES = 3
STATS_TIMEOUT = 5.0


class TCPClient:

    def __init__(
        self,
        sock,
        client_id,
        window_size=DEFAULT_WINDOW,
        max_retries=DEFAULT_MAX_RETRIES
    ):
        self.sock = sock
        self.client_id = client_id
        self.window_size = window_size
        self.max_retries = max_retries
        self.session_id = None

        self.buffer = MessageBuffer()
        self.messages = deque()

        self.pending = {}
        self.completed = set()
        self.failed = set()
        self.rtt_samples = {}

        self.max_pending = 0
        self.total_runtime = 0

        self.total_attempts = 0
        self.retransmissions = 0

        self.rtt_estimator = RTTEstimator()

    def receive_message(self):
        """Receive one complete protocol message."""

        while not self.messages:
            data = self.sock.recv(BUFFER_SIZE)

            if not data:
                raise ConnectionError("Server disconnected.")

            self.messages.extend(self.buffer.feed(data))

        return self.messages.popleft()

    def handshake(self):
        """Establish an application-level session."""

        send_message(
            self.sock,
            f"HELLO {self.client_id}"
        )

        response = self.receive_message()

        if response is None:
            raise ValueError("Invalid server response.")

        parts = response.split()

        if (
            len(parts) != 3
            or parts[0] != "WELCOME"
            or parts[1] != self.client_id
        ):
            raise ValueError(
                f"Handshake failed: {response}"
            )

        self.session_id = parts[2]

        print(f"[CONNECTED] Client: {self.client_id}")
        print(f"[SESSION] {self.session_id}")
        print(f"[WINDOW] {self.window_size}")
        print(f"[MAX RETRIES] {self.max_retries}")

    def send_ping(self, sequence, attempt=1):
        """Send a new or retransmitted PING."""

        if attempt == 1:
            if len(self.pending) >= self.window_size:
                raise ValueError("Transmission window is full.")

        timeout_ms = self.rtt_estimator.timeout_interval
        timeout = timeout_ms / 1000

        self.sock.settimeout(DEFAULT_TIMEOUT)

        sent_at = time.perf_counter()

        send_message(
            self.sock,
            f"PING {sequence} {attempt}"
        )

        self.pending[sequence] = {
            "attempt": attempt,
            "sent_at": sent_at,
            "timeout": timeout,
            "timeout_ms": timeout_ms,
            "deadline": sent_at + timeout
        }

        self.total_attempts += 1

        if attempt > 1:
            self.retransmissions += 1

        self.max_pending = max(
            self.max_pending,
            len(self.pending)
        )

        status = "RETRANSMIT" if attempt > 1 else "SENT"

        print(
            f"[{status}] PING {sequence} {attempt} | "
            f"Timeout: {timeout_ms:.2f} ms | "
            f"Pending: {len(self.pending)}/{self.window_size}"
        )

    def process_response(self, response):
        """Process a PONG and apply Karn's algorithm."""

        if response is None:
            print("[WARNING] Invalid encoding.")
            return

        parts = response.split()

        if parts and parts[0] == "ERROR":
            raise ValueError(response)

        if len(parts) != 3 or parts[0] != "PONG":
            print(f"[IGNORED] {response}")
            return

        try:
            sequence = int(parts[1])
            attempt = int(parts[2])

        except ValueError:
            print(f"[IGNORED] {response}")
            return

        if sequence not in self.pending:
            print(f"[IGNORED] {response}")
            return

        request = self.pending[sequence]

        if not 1 <= attempt <= request["attempt"]:
            print(f"[IGNORED] {response}")
            return

        received_at = time.perf_counter()

        if received_at >= request["deadline"]:
            self.check_timeouts()

            if sequence not in self.pending:
                print(f"[IGNORED] {response}")
                return

            request = self.pending[sequence]

        if request["attempt"] == 1:

            sample_rtt = (
                received_at - request["sent_at"]
            ) * 1000

            self.rtt_samples[sequence] = sample_rtt

            self.rtt_estimator.update(sample_rtt)

            print(
                f"[RECEIVED] {response} | "
                f"SampleRTT: {sample_rtt:.2f} ms"
            )

        else:
            if attempt < request["attempt"]:
                print(f"[LATE RESPONSE] {response}")
            else:
                print(f"[RECEIVED] {response}")

            print("[KARN] RTT sample ignored.")

        self.completed.add(sequence)

        del self.pending[sequence]

        self.print_rtt_status()

        print(
            f"[PENDING] "
            f"{len(self.pending)}/{self.window_size}"
        )

    def print_rtt_status(self):
        """Display current RTT estimates."""

        estimator = self.rtt_estimator

        if estimator.sample_count > 0:
            print(
                f"[RTT] "
                f"EstimatedRTT: "
                f"{estimator.estimated_rtt:.2f} ms | "
                f"DevRTT: "
                f"{estimator.dev_rtt:.2f} ms | "
                f"TimeoutInterval: "
                f"{estimator.timeout_interval:.2f} ms"
            )

        else:
            print(
                f"[RTT] EstimatedRTT: N/A | "
                f"DevRTT: N/A | "
                f"TimeoutInterval: "
                f"{estimator.timeout_interval:.2f} ms"
            )

    def check_timeouts(self):
        """Handle expired requests independently."""

        now = time.perf_counter()

        expired = [
            sequence
            for sequence, request in self.pending.items()
            if now >= request["deadline"]
        ]

        for sequence in expired:

            request = self.pending[sequence]

            print(
                f"[TIMEOUT] PING {sequence} "
                f"{request['attempt']}"
            )

            changed = self.rtt_estimator.backoff(
                request["timeout_ms"]
            )

            if changed:
                print(
                    f"[BACKOFF] TimeoutInterval: "
                    f"{self.rtt_estimator.timeout_interval:.2f} ms"
                )

            if request["attempt"] >= self.max_retries + 1:

                del self.pending[sequence]
                self.failed.add(sequence)

                print(
                    f"[FAILED] PING {sequence} | "
                    f"Attempts: {request['attempt']}"
                )

            else:
                self.send_ping(
                    sequence,
                    request["attempt"] + 1
                )

    def wait_for_response(self):
        """Wait until a response or the nearest deadline."""

        try:
            while not self.messages:

                nearest_deadline = min(
                    request["deadline"]
                    for request in self.pending.values()
                )

                remaining = (
                    nearest_deadline - time.perf_counter()
                )

                if remaining <= 0:
                    return

                self.sock.settimeout(remaining)

                data = self.sock.recv(BUFFER_SIZE)

                if not data:
                    raise ConnectionError(
                        "Server disconnected."
                    )

                self.messages.extend(
                    self.buffer.feed(data)
                )

            response = self.messages.popleft()

            self.process_response(response)

        except socket.timeout:
            pass

    def run(self, total_pings):
        """Execute a window-based session with retransmissions."""

        self.handshake()

        start = time.perf_counter()
        next_sequence = 1

        while next_sequence <= total_pings or self.pending:

            while self.messages:
                self.process_response(
                    self.messages.popleft()
                )

            self.check_timeouts()

            while (
                next_sequence <= total_pings
                and len(self.pending) < self.window_size
            ):
                self.send_ping(next_sequence)
                next_sequence += 1

            if self.pending:
                self.wait_for_response()

        self.total_runtime = time.perf_counter() - start

        self.print_summary(total_pings)

    def get_stats(self, total_pings):
        """Return the final session statistics."""

        if self.pending:
            raise ValueError("Session is not completed.")

        if len(self.completed) + len(self.failed) != total_pings:
            raise ValueError("Session statistics are incomplete.")

        return build_stats(self, total_pings)

    def send_stats(self, total_pings):
        """Send final statistics and wait for confirmation."""

        stats = self.get_stats(total_pings)

        payload = json.dumps(
            stats,
            separators=(",", ":"),
            allow_nan=False
        )

        self.sock.settimeout(STATS_TIMEOUT)

        send_message(
            self.sock,
            f"STATS {payload}"
        )

        print("[STATS SENT] Waiting for confirmation...")

        deadline = time.perf_counter() + STATS_TIMEOUT

        while True:

            if time.perf_counter() >= deadline:
                raise TimeoutError("STATS confirmation timed out.")

            while not self.messages:

                remaining = deadline - time.perf_counter()

                if remaining <= 0:
                    raise TimeoutError(
                        "STATS confirmation timed out."
                    )

                self.sock.settimeout(remaining)

                data = self.sock.recv(BUFFER_SIZE)

                if not data:
                    raise ConnectionError(
                        "Server disconnected before STATS_OK."
                    )

                self.messages.extend(
                    self.buffer.feed(data)
                )

            response = self.messages.popleft()

            if response is None:
                continue

            if response == f"STATS_OK {self.session_id}":

                print("[STATS_OK] Session saved successfully.")

                return

            if response.startswith("ERROR "):
                raise ValueError(response)

            # Ignore delayed PONGs after the session ends.
            print(f"[IGNORED] {response}")

    def print_summary(self, total_pings):
        """Print the final session results."""

        stats = self.get_stats(total_pings)

        print("\n--- Session Summary ---")

        print(f"Client ID: {self.client_id}")
        print(f"Session ID: {self.session_id}")
        print(f"Total requests: {total_pings}")
        print(f"Successful: {len(self.completed)}")
        print(f"Failed: {len(self.failed)}")
        print(f"Total attempts: {self.total_attempts}")
        print(f"Retransmissions: {self.retransmissions}")
        print(f"Valid RTT samples: {len(self.rtt_samples)}")
        print(f"Maximum pending: {self.max_pending}")
        print(f"Runtime: {self.total_runtime:.3f} s")

        print(
            f"Packet loss rate: "
            f"{stats['packet_loss_rate']:.2f}%"
        )

        metrics = [
            ("Average RTT", "avg_rtt_ms"),
            ("Minimum RTT", "min_rtt_ms"),
            ("Maximum RTT", "max_rtt_ms"),
            ("Jitter", "jitter_ms")
        ]

        for label, field in metrics:

            value = stats[field]

            if value is None:
                print(f"{label}: N/A")

            else:
                print(f"{label}: {value:.2f} ms")

        self.print_rtt_status()


def main():
    parser = argparse.ArgumentParser(
        description="TCP RTT Monitor Client"
    )

    parser.add_argument("client_id")
    parser.add_argument("total_pings", type=int)

    parser.add_argument(
        "--host",
        default=DEFAULT_HOST
    )

    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT
    )

    parser.add_argument(
        "--window",
        type=int,
        default=DEFAULT_WINDOW
    )

    parser.add_argument(
        "--max-retries",
        type=int,
        default=DEFAULT_MAX_RETRIES
    )

    args = parser.parse_args()

    if not args.client_id or any(
        char.isspace() for char in args.client_id
    ):
        parser.error("Client ID must not contain whitespace.")

    if args.total_pings < 20:
        parser.error("At least 20 PING requests are required.")

    if args.window < 1:
        parser.error("Window size must be at least 1.")

    if args.max_retries < 0:
        parser.error("Max retries cannot be negative.")

    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")

    try:
        with socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM
        ) as sock:

            sock.settimeout(DEFAULT_TIMEOUT)
            sock.connect((args.host, args.port))

            client = TCPClient(
                sock,
                args.client_id,
                args.window,
                args.max_retries
            )

            client.run(args.total_pings)
            client.send_stats(args.total_pings)

    except (OSError, ValueError) as error:
        print(f"[CLIENT ERROR] {error}")

    except KeyboardInterrupt:
        print("\n[CLIENT] Stopped.")


if __name__ == "__main__":
    main()