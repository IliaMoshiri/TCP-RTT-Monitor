"""
Shared message framing utilities for the TCP protocol.
"""

ENCODING = "utf-8"
BUFFER_SIZE = 4096


class MessageBuffer:
    """Extract complete messages from a TCP byte stream."""

    def __init__(self):
        self.buffer = b""

    def feed(self, data):
        """Add received bytes and return complete messages."""

        self.buffer += data
        messages = []

        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)

            try:
                message = line.decode(ENCODING)
            except UnicodeDecodeError:
                # Mark invalid encoded messages.
                messages.append(None)
                continue

            messages.append(message)

        return messages


def encode_message(message):
    """Encode a single message with a newline delimiter."""

    if "\n" in message or "\r" in message:
        raise ValueError("Message must be a single line.")

    return (message + "\n").encode(ENCODING)


def send_message(sock, message):
    """Send a complete protocol message through a socket."""

    sock.sendall(encode_message(message))
