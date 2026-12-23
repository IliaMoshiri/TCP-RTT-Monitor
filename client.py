import socket
import argparse
import time

from collections import deque
from protocol import MessageBuffer, BUFFER_SIZE, send_message
from rtt import RTTEstimator, INITIAL_TIMEOUT_MS


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5000
DEFAULT_WINDOW = 4
DEFAULT_TIMEOUT = INITIAL_TIMEOUT_MS / 1000


class TCPClient:

    def __init__(
        self,
        sock,
        client_id,
        window_size=DEFAULT_WINDOW
    ):
        self.sock = sock
        self.client_id = client_id
        self.window_size = window_size
        self.session_id = None

        self.buffer = MessageBuffer()
        self.messages = deque()

        self.pending = {}
        self.completed = set()
        self.failed = set()
        self.rtt_samples = {}

        self.max_pending = 0
        self.total_runtime = 0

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

    def send_ping(self, sequence):
        """Send a PING using the current adaptive timeout."""

        if len(self.pending) >= self.window_size:
            raise ValueError("Transmission window is full.")

        attempt = 1
        timeout = self.rtt_estimator.get_timeout_seconds()
        sent_at = time.perf_counter()

        send_message(
            self.sock,
            f"PING {sequence} {attempt}"
        )

        self.pending[sequence] = {
            "attempt": attempt,
            "sent_at": sent_at,
            "timeout": timeout,
            "deadline": sent_at + timeout
        }

        self.max_pending = max(
            self.max_pending,
            len(self.pending)
        )

        print(
            f"[SENT] PING {sequence} {attempt} | "
            f"Timeout: {timeout * 1000:.2f} ms | "
            f"Pending: {len(self.pending)}/{self.window_size}"
        )

    def process_response(self, response):
        """Process a PONG and update RTT estimates."""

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

        if attempt != request["attempt"]:
            print(f"[IGNORED] {response}")
            return

        received_at = time.perf_counter()

        if received_at >= request["deadline"]:
            print(f"[LATE] {response}")
            return

        sample_rtt = (
            received_at - request["sent_at"]
        ) * 1000

        self.rtt_samples[sequence] = sample_rtt

        self.rtt_estimator.update(sample_rtt)

        self.completed.add(sequence)

        del self.pending[sequence]

        print(
            f"[RECEIVED] {response} | "
            f"SampleRTT: {sample_rtt:.2f} ms | "
            f"Pending: {len(self.pending)}/{self.window_size}"
        )

        print(
            f"[RTT] "
            f"EstimatedRTT: "
            f"{self.rtt_estimator.estimated_rtt:.2f} ms | "
            f"DevRTT: "
            f"{self.rtt_estimator.dev_rtt:.2f} ms | "
            f"TimeoutInterval: "
            f"{self.rtt_estimator.timeout_interval:.2f} ms"
        )

    def check_timeouts(self):
        """Finalize requests whose deadlines have expired."""

        now = time.perf_counter()

        expired = [
            sequence
            for sequence, request in self.pending.items()
            if now >= request["deadline"]
        ]

        for sequence in expired:
            del self.pending[sequence]
            self.failed.add(sequence)

            print(f"[TIMEOUT] PING {sequence}")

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
        """Execute a window-based ping-pong session."""

        self.handshake()

        start = time.perf_counter()
        next_sequence = 1

        while next_sequence <= total_pings or self.pending:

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

    def print_summary(self, total_pings):
        """Print session results and RTT estimates."""

        print("\n--- Session Summary ---")
        print(f"Total requests: {total_pings}")
        print(f"Successful: {len(self.completed)}")
        print(f"Failed: {len(self.failed)}")
        print(f"Maximum pending: {self.max_pending}")
        print(f"Runtime: {self.total_runtime:.3f} s")

        if self.rtt_samples:
            average = (
                sum(self.rtt_samples.values())
                / len(self.rtt_samples)
            )

            print(f"Average RTT: {average:.2f} ms")

        if self.rtt_estimator.sample_count > 0:

            print(
                f"EstimatedRTT: "
                f"{self.rtt_estimator.estimated_rtt:.2f} ms"
            )

            print(
                f"DevRTT: "
                f"{self.rtt_estimator.dev_rtt:.2f} ms"
            )

        print(
            f"TimeoutInterval: "
            f"{self.rtt_estimator.timeout_interval:.2f} ms"
        )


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

    args = parser.parse_args()

    if not args.client_id or any(
        char.isspace() for char in args.client_id
    ):
        parser.error("Client ID must not contain whitespace.")

    if args.total_pings < 20:
        parser.error("At least 20 PING requests are required.")

    if args.window < 1:
        parser.error("Window size must be at least 1.")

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
                args.window
            )

            client.run(args.total_pings)

    except (OSError, ValueError) as error:
        print(f"[CLIENT ERROR] {error}")

    except KeyboardInterrupt:
        print("\n[CLIENT] Stopped.")


if __name__ == "__main__":
    main()