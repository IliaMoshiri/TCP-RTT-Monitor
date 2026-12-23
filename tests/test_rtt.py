import unittest

from rtt import RTTEstimator, INITIAL_TIMEOUT_MS


class TestRTTEstimator(unittest.TestCase):

    def setUp(self):
        self.estimator = RTTEstimator()

    def test_initial_timeout(self):
        self.assertEqual(
            self.estimator.timeout_interval,
            INITIAL_TIMEOUT_MS
        )

        self.assertEqual(
            self.estimator.sample_count, 0
        )

    def test_first_sample(self):
        self.estimator.update(100)

        self.assertAlmostEqual(
            self.estimator.estimated_rtt, 100
        )

        self.assertAlmostEqual(
            self.estimator.dev_rtt, 50
        )

        self.assertAlmostEqual(
            self.estimator.timeout_interval, 300
        )

    def test_second_sample(self):
        self.estimator.update(100)
        self.estimator.update(140)

        self.assertAlmostEqual(
            self.estimator.estimated_rtt, 105
        )

        self.assertAlmostEqual(
            self.estimator.dev_rtt, 46.25
        )

        self.assertAlmostEqual(
            self.estimator.timeout_interval, 290
        )

    def test_constant_rtt(self):
        for _ in range(20):
            self.estimator.update(100)

        self.assertAlmostEqual(
            self.estimator.estimated_rtt, 100
        )

        self.assertLess(
            self.estimator.dev_rtt, 1
        )

    def test_timeout_formula(self):
        for sample in [100, 120, 80, 150, 200]:
            self.estimator.update(sample)

            expected = (
                self.estimator.estimated_rtt
                + 4 * self.estimator.dev_rtt
            )

            self.assertAlmostEqual(
                self.estimator.timeout_interval,
                expected
            )

    def test_timeout_conversion(self):
        self.estimator.update(100)

        self.assertAlmostEqual(
            self.estimator.get_timeout_seconds(),
            0.3
        )

    def test_invalid_sample(self):
        with self.assertRaises(ValueError):
            self.estimator.update(-10)

    def test_sample_count(self):
        self.estimator.update(100)
        self.estimator.update(120)
        self.estimator.update(150)

        self.assertEqual(
            self.estimator.sample_count, 3
        )

    def test_backoff(self):
        self.estimator.backoff(1000)

        self.assertEqual(
            self.estimator.timeout_interval,
            2000
        )

    def test_duplicate_backoff(self):
        self.estimator.backoff(1000)
        self.estimator.backoff(1000)

        self.assertEqual(
            self.estimator.timeout_interval,
            2000
        )

    def test_multiple_backoffs(self):
        self.estimator.backoff(1000)
        self.estimator.backoff(2000)

        self.assertEqual(
            self.estimator.timeout_interval,
            4000
        )

    def test_backoff_reset(self):
        self.estimator.backoff(1000)

        self.estimator.update(100)

        self.assertAlmostEqual(
            self.estimator.timeout_interval,
            300
        )

        self.assertEqual(
            len(self.estimator.backed_off_timeouts),
            0
        )


if __name__ == "__main__":
    unittest.main()