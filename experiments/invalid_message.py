import socket


def main():
    with socket.create_connection(
        ("127.0.0.1", 5000),
        timeout=5
    ) as sock:

        with sock.makefile("rb") as reader:

            messages = [
                "PING 1 1",
                "HELLO",
                "HELLO exp7_invalid",
                "PING abc 1",
                "PING 1 0",
                "PING 1",
                "UNKNOWN",
                "STATS invalid_json",
                "STATS {}",
                "PING 1 1"
            ]

            for message in messages:

                print(f"Sent: {message}")

                sock.sendall(
                    (message + "\n").encode("utf-8")
                )

                response = (
                    reader.readline()
                    .decode("utf-8")
                    .strip()
                )

                print(f"Received: {response}")
                print()


if __name__ == "__main__":
    main()