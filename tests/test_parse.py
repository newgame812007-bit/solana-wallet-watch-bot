import unittest
from decimal import Decimal

from solwatch.parse import (
    b58decode,
    fmt_amount,
    format_event,
    is_valid_address,
    wallet_event,
)

W = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM"
OTHER = "DRpbCBMxVnDK7maPM5tGv6MvB3v1sRMC86PZ8okm21hy"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


def tx(keys, pre, post, fee=5000, pre_tok=None, post_tok=None, err=None):
    return {
        "blockTime": 1_800_000_000,
        "transaction": {"message": {"accountKeys": [{"pubkey": k} for k in keys]}},
        "meta": {"fee": fee, "preBalances": pre, "postBalances": post,
                 "preTokenBalances": pre_tok or [], "postTokenBalances": post_tok or [], "err": err},
    }


def tok(owner, mint, raw, decimals=6):
    return {"owner": owner, "mint": mint, "uiTokenAmount": {"amount": str(raw), "decimals": decimals}}


class AddressTests(unittest.TestCase):
    def test_valid(self):
        self.assertTrue(is_valid_address(W))
        self.assertTrue(is_valid_address("11111111111111111111111111111111"))

    def test_invalid(self):
        for bad in ("", "abc", W + "x", W.replace("9", "0"), "I" * 44, "hello world"):
            self.assertFalse(is_valid_address(bad), bad)

    def test_b58_known(self):
        self.assertEqual(b58decode("11111111111111111111111111111111"), b"\0" * 32)


class EventTests(unittest.TestCase):
    def test_receive_sol(self):
        e = wallet_event(tx([OTHER, W], [5_000_005_000, 1_000_000_000], [3_500_000_000, 2_500_000_000]), W, "sig")
        self.assertEqual([(c.asset, c.amount) for c in e.changes], [("SOL", Decimal("1.5"))])
        self.assertFalse(e.fee_paid_by_wallet)
        msg = format_event(e, "Ví chính")
        self.assertIn("Nhận tiền", msg)
        self.assertIn("+ 1,5 SOL", msg)
        self.assertIn("solscan.io/tx/sig", msg)

    def test_send_sol_fee_separated(self):
        e = wallet_event(tx([W, OTHER], [2_000_005_000, 0], [1_000_000_000, 1_000_000_000]), W, "s")
        self.assertEqual(e.changes[0].amount, Decimal(-1))
        self.assertTrue(e.fee_paid_by_wallet)
        msg = format_event(e, None)
        self.assertIn("Gửi tiền đi", msg)
        self.assertIn("− 1 SOL", msg)
        self.assertIn("Phí mạng: 0,000005 SOL", msg)

    def test_token_receive(self):
        e = wallet_event(tx([OTHER, W], [10**9, 10**9], [10**9 - 5000, 10**9],
                            pre_tok=[tok(W, USDC, 0)], post_tok=[tok(W, USDC, 25_500_000)]), W, "s")
        self.assertEqual([(c.asset, c.amount) for c in e.changes], [("USDC", Decimal("25.5"))])

    def test_swap(self):
        e = wallet_event(tx([W], [3_000_005_000], [2_000_000_000],
                            pre_tok=[tok(W, USDC, 0)], post_tok=[tok(W, USDC, 150_000_000)]), W, "s")
        msg = format_event(e, None)
        self.assertIn("Hoán đổi", msg)
        self.assertIn("+ 150 USDC", msg)
        self.assertIn("− 1 SOL", msg)

    def test_unrelated_wallet(self):
        self.assertIsNone(wallet_event(tx([OTHER], [1], [1]), W, "s"))

    def test_fee_only_is_not_announced(self):
        e = wallet_event(tx([W], [10_000], [5_000], err={"InstructionError": [0, "x"]}), W, "s")
        self.assertTrue(e.failed)
        self.assertEqual(e.changes, ())
        self.assertIsNone(format_event(e, None))

    def test_unknown_mint_shortened(self):
        mint = "So1endDq2YkqhipRh3WViPa8hdiSpxWy6z3Z6tMCpAo"
        e = wallet_event(tx([OTHER, W], [1, 1], [1, 1], post_tok=[tok(W, mint, 7, 0)]), W, "s")
        self.assertEqual(e.changes[0].asset, "So1e…CpAo")

    def test_label_with_html_is_escaped_by_caller(self):
        import html
        e = wallet_event(tx([OTHER, W], [2, 1], [1, 2]), W, "s")
        self.assertIn("&lt;b&gt;", format_event(e, html.escape("<b>")))


class FormatTests(unittest.TestCase):
    def test_vietnamese_number_format(self):
        self.assertEqual(fmt_amount(Decimal("1234.5")), "1.234,50")
        self.assertEqual(fmt_amount(Decimal("-0.000005")), "0,000005")
        self.assertEqual(fmt_amount(Decimal(2)), "2")


if __name__ == "__main__":
    unittest.main()
