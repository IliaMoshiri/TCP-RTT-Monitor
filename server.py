import socket
import threading
import argparse
import uuid
import random
import json

from protocol import MessageBuffer, BUFFER_SIZE, send_message

from session_stats import (
    RESULTS_FILE,
    initialize_csv,
    validate_stats,
    save_stats
)


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5000
DEFAULT_MIN_DELAY = 0
DEFAULT_MAX_DELAY = 0
DEFAULT_DROP_RATE = 0.0


def process_ping(
    sequence,
    attempt,
    client_id,
    min_delay,
    max_delay,
    drop_rate,
    send_response,
    stop_event
):
    """Simulate network delay and response loss."""

    delay = random.uniform(min_delay, max_delay)

    if stop_event.wait(delay / 1000):
        return

    if random.random() < drop_rate:
        print(
            f"[DROPPED] Client: {client_id} | "
            f"Sequence: {sequence} | Attempt: {attempt}"
        )
        return

    if send_response(f"PONG {sequence} {attempt}"):
        print(
            f"[PONG] Client: {client_id} | "
            f"Sequence: {sequence} | "
            f"Attempt: {attempt} | "
            f"Delay: {delay:.2f} ms"
        )


def handle_client(
    conn,
    addr,
    min_delay=DEFAULT_MIN_DELAY,
    max_delay=DEFAULT_MAX_DELAY,
    drop_rate=DEFAULT_DROP_RATE,
    results_file=RESULTS_FILE
):
    """Handle an individual client connection."""

    client_id = None
    session_id = None
    stats_saved = False

    buffer = MessageBuffer()

    send_lock = threading.Lock()
    stop_event = threading.Event()

    workers = []

    def send_response(message):
        """Send a response safely from any worker thread."""

        with send_lock:
            if stop_event.is_set():
                return False

            try:
                send_message(conn, message)
                return True

            except OSError:
                stop_event.set()

                try:
                    conn.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

                return False

    print(f"[CONNECTED] {addr}")

    try:
        while not stop_event.is_set():

            data = conn.recv(BUFFER_SIZE)

            if not data:
                break

            messages = buffer.feed(data)

            for message in messages:

                if stop_event.is_set():
                    break

                if message is None or not message.strip():
                    send_response("ERROR INVALID_MESSAGE")
                    continue

                parts = message.split()
                command = parts[0]

                if command == "HELLO":

                    if len(parts) != 2:
                        send_response("ERROR INVALID_HELLO")
                        continue

                    if session_id is not None:
                        send_response("ERROR ALREADY_CONNECTED")
                        continue

                    client_id = parts[1]
                    session_id = uuid.uuid4().hex

                    send_response(
                        f"WELCOME {client_id} {session_id}"
                    )

                    print(
                        f"[HANDSHAKE] Client: {client_id} | "
                        f"Session: {session_id}"
                    )

                elif session_id is None:
                    send_response("ERROR HANDSHAKE_REQUIRED")

                elif command == "PING":

                    if stats_saved:
                        send_response("ERROR SESSION_COMPLETED")
                        continue

                    if len(parts) != 3:
                        send_response("ERROR INVALID_PING")
                        continue

                    try:
                        sequence = int(parts[1])
                        attempt = int(parts[2])

                        if sequence < 1 or attempt < 1:
                            raise ValueError

                    except ValueError:
                        send_response("ERROR INVALID_PING")
                        continue

                    workers = [
                        worker for worker in workers
                        if worker.is_alive()
                    ]

                    worker = threading.Thread(
                        target=process_ping,
                        args=(
                            sequence,
                            attempt,
                            client_id,
                            min_delay,
                            max_delay,
                            drop_rate,
                            send_response,
                            stop_event
                        ),
                        daemon=True
                    )

                    workers.append(worker)
                    worker.start()

                elif command == "STATS":

                    # Prevent duplicate session records.
                    if stats_saved:
                        send_response("ERROR DUPLICATE_STATS")
                        continue

                    try:
                        payload = message.split(None, 1)[1]
                        stats = json.loads(payload)

                    except (IndexError, ValueError):
                        send_response("ERROR INVALID_STATS")
                        continue

                    if not validate_stats(
                        stats,
                        client_id,
                        session_id
                    ):
                        send_response("ERROR INVALID_STATS")
                        continue

                    try:
                        save_stats(stats, results_file)

                    except OSError as error:
                        print(f"[CSV ERROR] {error}")

                        send_response("ERROR STORAGE_FAILED")
                        continue

                    stats_saved = True

                    send_response(
                        f"STATS_OK {session_id}"
                    )

                    print(
                        f"[STATS SAVED] Client: {client_id} | "
                        f"Session: {session_id}"
                    )

                else:
                    send_response("ERROR UNKNOWN_COMMAND")

    except OSError as error:
        print(f"[CONNECTION ERROR] {addr}: {error}")

    finally:
        stop_event.set()

        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

        for worker in workers:
            worker.join()

        conn.close()

        print(
            f"[DISCONNECTED] {addr} | "
            f"Client: {client_id}"
        )


def start_server(
    host,
    port,
    min_delay,
    max_delay,
    drop_rate
):
    """Start the multi-threaded TCP server."""

    initialize_csv()

    with socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    ) as server_socket:

        server_socket.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_REUSEADDR,
            1
        )

        server_socket.bind((host, port))
        server_socket.listen()

        print(f"[SERVER] Listening on {host}:{port}")
        print(f"[CONFIG] Delay: {min_delay}-{max_delay} ms")
        print(f"[CONFIG] Drop rate: {drop_rate * 100:.1f}%")
        print(f"[CSV] {RESULTS_FILE}")

        try:
            while True:
                conn, addr = server_socket.accept()

                client_thread = threading.Thread(
                    target=handle_client,
                    args=(
                        conn,
                        addr,
                        min_delay,
                        max_delay,
                        drop_rate
                    ),
                    daemon=True
                )

                client_thread.start()

        except KeyboardInterrupt:
            print("\n[SERVER] Shutting down...")


def main():
    parser = argparse.ArgumentParser(
        description="TCP RTT Monitor Server"
    )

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
        "--min-delay",
        type=float,
        default=DEFAULT_MIN_DELAY
    )

    parser.add_argument(
        "--max-delay",
        type=float,
        default=DEFAULT_MAX_DELAY
    )

    parser.add_argument(
        "--drop-rate",
        type=float,
        default=DEFAULT_DROP_RATE
    )

    args = parser.parse_args()

    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")

    if not 0 <= args.min_delay <= args.max_delay < float("inf"):
        parser.error("Invalid delay range.")

    if not 0 <= args.drop_rate <= 1:
        parser.error("Drop rate must be between 0 and 1.")

    try:
        start_server(
            args.host,
            args.port,
            args.min_delay,
            args.max_delay,
            args.drop_rate
        )

    except OSError as error:
        print(f"[SERVER ERROR] {error}")


if __name__ == "__main__":
    main()