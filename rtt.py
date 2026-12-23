ALPHA = 0.125
BETA = 0.25
INITIAL_TIMEOUT_MS = 1000.0


class RTTEstimator:
    """Calculate adaptive RTT and timeout estimates."""

    def __init__(self):
        self.estimated_rtt = None
        self.dev_rtt = None
        self.timeout_interval = INITIAL_TIMEOUT_MS
        self.sample_count = 0

    def update(self, sample_rtt):
        """Update estimates using a valid RTT sample."""

        if sample_rtt < 0:
            raise ValueError("RTT cannot be negative.")

        if self.sample_count == 0:
            self.estimated_rtt = sample_rtt
            self.dev_rtt = sample_rtt / 2

        else:
            self.estimated_rtt = (
                (1 - ALPHA) * self.estimated_rtt
                + ALPHA * sample_rtt
            )

            self.dev_rtt = (
                (1 - BETA) * self.dev_rtt
                + BETA * abs(
                    sample_rtt - self.estimated_rtt
                )
            )

        self.timeout_interval = (
            self.estimated_rtt + 4 * self.dev_rtt
        )

        self.sample_count += 1

    def get_timeout_seconds(self):
        """Convert milliseconds to seconds."""

        return self.timeout_interval / 1000