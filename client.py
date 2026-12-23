import socket
import argparse

from collections import deque
from protocol import MessageBuffer, BUFFER_SIZE, send_message


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5000


class TCPClient:

    def __init__(self, sock, client_id):
        self.sock = sock
        self.client_id = client_id
        self.session_id = None
        self.buffer = MessageBuffer()
        self.messages = deque()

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

    def send_ping(self, sequence):
        """Send a PING and wait for its matching PONG."""

        attempt = 1

        send_message(
            self.sock,
            f"PING {sequence} {attempt}"
        )

        print(f"[SENT] PING {sequence} {attempt}")

        while True:
            response = self.receive_message()

            if response is None:
                print("[WARNING] Invalid encoding.")
                continue

            parts = response.split()

            if parts and parts[0] == "ERROR":
                raise ValueError(response)

            if parts == ["PONG", str(sequence), str(attempt)]:
                print(f"[RECEIVED] {response}")
                return

            print(f"[IGNORED] {response}")

    def run(self, total_pings):
        """Execute a complete basic ping-pong session."""

        self.handshake()

        for sequence in range(1, total_pings + 1):
            self.send_ping(sequence)

        print(f"[COMPLETED] {total_pings} requests.")


def main():
    parser = argparse.ArgumentParser(
        description="TCP RTT Monitor Client"
    )

    parser.add_argument("client_id")
    parser.add_argument("total_pings", type=int)
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)

    args = parser.parse_args()

    if not args.client_id or any(
        char.isspace() for char in args.client_id
    ):
        parser.error("Client ID must not contain whitespace.")

    if args.total_pings < 20:
        parser.error("At least 20 PING requests are required.")

    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")

    try:
        with socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM
        ) as sock:

            sock.settimeout(5)
            sock.connect((args.host, args.port))

            client = TCPClient(sock, args.client_id)
            client.run(args.total_pings)

    except (OSError, ValueError) as error:
        print(f"[CLIENT ERROR] {error}")

    except KeyboardInterrupt:
        print("\n[CLIENT] Stopped.")


if __name__ == "__main__":
    main()