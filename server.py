import socket
import threading
import argparse
import uuid

from protocol import MessageBuffer, BUFFER_SIZE, send_message


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5000


def handle_client(conn, addr):
    """Handle an individual client connection."""

    client_id = None
    session_id = None
    buffer = MessageBuffer()

    print(f"[CONNECTED] {addr}")

    try:
        while True:
            data = conn.recv(BUFFER_SIZE)

            if not data:
                break

            messages = buffer.feed(data)

            for message in messages:

                if message is None or not message.strip():
                    send_message(conn, "ERROR INVALID_MESSAGE")
                    continue

                parts = message.split()
                command = parts[0]

                # Handle the application-level handshake.
                if command == "HELLO":

                    if len(parts) != 2:
                        send_message(conn, "ERROR INVALID_HELLO")
                        continue

                    if session_id is not None:
                        send_message(conn, "ERROR ALREADY_CONNECTED")
                        continue

                    client_id = parts[1]
                    session_id = uuid.uuid4().hex

                    send_message(
                        conn,
                        f"WELCOME {client_id} {session_id}"
                    )

                    print(
                        f"[HANDSHAKE] Client: {client_id} | "
                        f"Session: {session_id}"
                    )

                # Reject requests before the handshake.
                elif session_id is None:
                    send_message(conn, "ERROR HANDSHAKE_REQUIRED")

                # Handle PING requests.
                elif command == "PING":

                    if len(parts) != 3:
                        send_message(conn, "ERROR INVALID_PING")
                        continue

                    try:
                        sequence = int(parts[1])
                        attempt = int(parts[2])

                        if sequence < 1 or attempt < 1:
                            raise ValueError

                    except ValueError:
                        send_message(conn, "ERROR INVALID_PING")
                        continue

                    send_message(
                        conn,
                        f"PONG {sequence} {attempt}"
                    )

                    print(
                        f"[PING] Client: {client_id} | "
                        f"Sequence: {sequence} | "
                        f"Attempt: {attempt}"
                    )

                else:
                    send_message(conn, "ERROR UNKNOWN_COMMAND")


    except OSError as error:
        print(f"[CONNECTION ERROR] {addr}: {error}")

    finally:
        conn.close()

        print(
            f"[DISCONNECTED] {addr} | "
            f"Client: {client_id}"
        )


def start_server(host, port):
    """Start the multi-threaded TCP server."""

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

        try:
            while True:
                conn, addr = server_socket.accept()

                client_thread = threading.Thread(
                    target=handle_client,
                    args=(conn, addr),
                    daemon=True
                )

                client_thread.start()

        except KeyboardInterrupt:
            print("\n[SERVER] Shutting down...")


def main():
    """Parse command-line arguments and start the server."""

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

    args = parser.parse_args()

    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")

    try:
        start_server(args.host, args.port)

    except OSError as error:
        print(f"[SERVER ERROR] {error}")


if __name__ == "__main__":
    main()