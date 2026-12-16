import unittest
from pydantic import ValidationError
from app import Payment, features, score


class FraudChecks(unittest.TestCase):
    def test_low_normal_transaction_is_not_flagged(self):
        result = score(Payment(amount_cents=100, recent_count=0))
        self.assertFalse(result['flagged'], result)

    def test_amount_rule_is_preserved(self):
        result = score(Payment(amount_cents=500_000))
        self.assertTrue(result['flagged'])
        self.assertEqual(result['reason'], 'Amount rule')

    def test_ten_prior_attempts_triggers_velocity_rule(self):
        result = score(Payment(amount_cents=100, recent_count=10))
        self.assertTrue(result['flagged'])
        self.assertEqual(result['reason'], 'High payment frequency')

    def test_insufficient_history_does_not_use_mean(self):
        a = Payment(amount_cents=5000, history_count=2, history_mean_cents=1)
        b = Payment(amount_cents=5000, history_count=0, history_mean_cents=0)
        self.assertEqual(features(a), features(b))

    def test_recipient_and_history_affect_features(self):
        a = Payment(amount_cents=100_000, known_recipient=True, history_count=4, history_mean_cents=100_000)
        b = Payment(amount_cents=100_000, known_recipient=False, history_count=4, history_mean_cents=10_000)
        self.assertNotEqual(features(a), features(b))

    def test_invalid_amount_is_rejected(self):
        with self.assertRaises(ValidationError):
            Payment(amount_cents=0)


if __name__ == '__main__':
    unittest.main()
