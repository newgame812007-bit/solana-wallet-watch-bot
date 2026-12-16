import asyncio
import tempfile
import unittest
from pathlib import Path

from solwatch.bot import WatchBot
from solwatch.store import Store

W = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM"
OTHER = "DRpbCBMxVnDK7maPM5tGv6MvB3v1sRMC86PZ8okm21hy"


def sol_tx(amount_lamports):
    return {"blockTime": 1, "transaction": {"message": {"accountKeys": [OTHER, W]}},
            "meta": {"fee": 5000, "preBalances": [10**10, 0], "postBalances": [10**10 - amount_lamports - 5000, amount_lamports],
                     "preTokenBalances": [], "postTokenBalances": [], "err": None}}


class FakeRpc:
    def __init__(self):
        self.sigs = []
        self.txs = {}

    async def signatures(self, wallet, until, limit=20):
        out = []
        for s in self.sigs:  # newest first
            if s == until:
                break
            out.append({"signature": s})
        return out[:limit]

    async def transaction(self, sig):
        return self.txs.get(sig)


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text))


class FakeApp:
    def __init__(self):
        self.bot = FakeBot()


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "t.db")
        self.rpc = FakeRpc()
        self.wb = WatchBot(self.store, self.rpc, 30, 5, None)
        self.app = FakeApp()
        self.store.add(1, W, "Ví A")
        self.store.add(2, W, None)

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self):
        return asyncio.run(self.wb.check_wallet(self.app, W))

    def test_history_is_not_replayed_on_first_check(self):
        self.rpc.sigs = ["old2", "old1"]
        self.rpc.txs = {"old1": sol_tx(10**9), "old2": sol_tx(10**9)}
        self.assertEqual(self.run_check(), 0)
        self.assertEqual(self.store.cursor(W), "old2")
        self.assertEqual(self.run_check(), 0)

    def test_new_transactions_notify_every_watcher_in_order(self):
        self.store.set_cursor(W, "old")
        self.rpc.sigs = ["new2", "new1", "old"]
        self.rpc.txs = {"new1": sol_tx(10**9), "new2": sol_tx(2 * 10**9)}
        self.assertEqual(self.run_check(), 4)
        chat1 = [t for c, t in self.app.bot.sent if c == 1]
        self.assertIn("+ 1 SOL", chat1[0])
        self.assertIn("+ 2 SOL", chat1[1])
        self.assertIn("Ví A", chat1[0])
        self.assertEqual(self.store.cursor(W), "new2")

    def test_threshold_filters_dust_per_user(self):
        self.store.set_cursor(W, "old")
        self.store.set_min_sol(1, 0.01)
        self.rpc.sigs = ["dust", "old"]
        self.rpc.txs = {"dust": sol_tx(1000)}
        self.assertEqual(self.run_check(), 1)
        self.assertEqual([c for c, _ in self.app.bot.sent], [2])

    def test_store_limits_and_remove(self):
        self.assertEqual(self.store.count(1), 1)
        self.assertTrue(self.store.remove(1, W))
        self.assertFalse(self.store.remove(1, W))
        self.assertEqual(self.store.watchers(W), [(2, None)])


if __name__ == "__main__":
    unittest.main()
