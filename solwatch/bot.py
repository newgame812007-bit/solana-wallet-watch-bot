"""Solana Wallet Watch Bot — bot Telegram tiếng Việt báo biến động ví Solana."""
from __future__ import annotations

import asyncio
import html
import logging
import os
from pathlib import Path

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .parse import format_event, is_valid_address, short, wallet_event
from .rpc import SolanaRpc
from .store import Store

log = logging.getLogger("solwatch")

WELCOME = (
    "Xin chào! 👋 Mình là <b>bot theo dõi ví Solana</b>.\n\n"
    "Mỗi khi ví bạn theo dõi <b>nhận</b> hoặc <b>gửi</b> SOL / token (USDC, USDT, BONK…), "
    "mình sẽ nhắn ngay cho bạn — bằng tiếng Việt, kèm link kiểm tra.\n\n"
    "<b>Bắt đầu chỉ 1 bước:</b>\n"
    "👉 Dán <b>địa chỉ ví Solana</b> vào đây (có thể thêm tên phía sau).\n"
    "Ví dụ:\n<code>9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM Ví chính</code>\n\n"
    "🔒 Mình <b>chỉ đọc</b> dữ liệu công khai trên blockchain. "
    "Mình <b>không bao giờ</b> hỏi cụm từ khôi phục (seed phrase) hay khoá riêng. "
    "Ai hỏi những thứ đó là lừa đảo.\n\n"
    "Không biết địa chỉ ví ở đâu? Gõ /huongdan"
)

GUIDE = (
    "<b>Lấy địa chỉ ví ở đâu?</b>\n"
    "• <b>Phantom</b>: mở ví → bấm tên ví ở trên cùng → <i>Copy</i> dòng Solana.\n"
    "• <b>Solflare / Backpack</b>: bấm nút <i>Nhận (Receive)</i> → sao chép địa chỉ.\n"
    "• <b>Sàn (Binance, OKX…)</b>: Nạp tiền → chọn SOL, mạng Solana → sao chép địa chỉ.\n\n"
    "Địa chỉ ví Solana dài 32–44 ký tự, chỉ gồm chữ và số. Đây là thông tin <b>công khai</b>, "
    "chia sẻ không sao.\n\n"
    "<b>Các lệnh</b>\n"
    "/danhsach — xem các ví đang theo dõi, số dư, xoá ví\n"
    "/nguong 0.01 — bỏ qua các giao dịch SOL nhỏ hơn 0,01 SOL (lọc spam bụi)\n"
    "/xoa &lt;địa chỉ&gt; — ngừng theo dõi một ví\n"
    "/huongdan — xem lại hướng dẫn này"
)


class WatchBot:
    def __init__(self, store: Store, rpc: SolanaRpc, poll_seconds: int, max_wallets: int, admin_chat: int | None):
        self.store = store
        self.rpc = rpc
        self.poll_seconds = poll_seconds
        self.max_wallets = max_wallets
        self.admin_chat = admin_chat
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------ commands
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id = update.effective_chat.id
        if self.store.touch_user(chat_id):
            log.info("new user %s (total %s)", chat_id, self.store.user_count())
        await update.message.reply_html(WELCOME, link_preview_options=LinkPreviewOptions(is_disabled=True))

    async def guide(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.message.reply_html(GUIDE)

    async def add_from_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id = update.effective_chat.id
        self.store.touch_user(chat_id)
        text = (update.message.text or "").strip()
        parts = text.split(maxsplit=1)
        address = parts[0] if parts else ""
        label = parts[1].strip()[:40] if len(parts) > 1 else None
        if not is_valid_address(address):
            await update.message.reply_html(
                "Mình chưa nhận ra địa chỉ ví Solana trong tin nhắn này 🤔\n"
                "Hãy dán đúng địa chỉ (32–44 ký tự), ví dụ:\n"
                "<code>9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM Ví chính</code>\n"
                "Cần giúp? Gõ /huongdan"
            )
            return
        existing = {w for w, _ in self.store.list(chat_id)}
        if address not in existing and self.store.count(chat_id) >= self.max_wallets:
            await update.message.reply_html(
                f"Bạn đang theo dõi tối đa {self.max_wallets} ví. Xoá bớt bằng /danhsach rồi thêm lại nhé."
            )
            return
        self.store.add(chat_id, address, label)
        if self.store.cursor(address) is None:
            await self._init_cursor(address)
        name = f"<b>{html.escape(label)}</b> " if label else ""
        try:
            balance = await self.rpc.balance_sol(address)
            bal_text = f"\nSố dư hiện tại: <b>{balance:,.4f} SOL</b>".replace(",", "X").replace(".", ",").replace("X", ".")
        except Exception:  # noqa: BLE001 - số dư chỉ để tham khảo
            bal_text = ""
        await update.message.reply_html(
            f"✅ Đã theo dõi ví {name}<code>{short(address)}</code>.{bal_text}\n\n"
            "Từ giờ mỗi khi ví nhận hoặc gửi tiền, mình sẽ báo ngay. "
            "Thêm ví khác: cứ dán tiếp địa chỉ. Xem danh sách: /danhsach"
        )

    async def list_wallets(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id = update.effective_chat.id
        rows = self.store.list(chat_id)
        if not rows:
            await update.message.reply_html("Bạn chưa theo dõi ví nào. Dán một địa chỉ ví Solana vào đây để bắt đầu.")
            return
        lines = ["<b>Ví đang theo dõi</b>"]
        buttons = []
        for i, (wallet, label) in enumerate(rows, 1):
            name = html.escape(label) if label else "(chưa đặt tên)"
            lines.append(f"{i}. {name} — <code>{wallet}</code>")
            buttons.append(
                [
                    InlineKeyboardButton(f"💰 Số dư #{i}", callback_data=f"bal:{wallet}"),
                    InlineKeyboardButton(f"🗑 Xoá #{i}", callback_data=f"del:{wallet}"),
                ]
            )
        min_sol = self.store.min_sol(chat_id)
        if min_sol:
            lines.append(f"\nĐang bỏ qua giao dịch SOL nhỏ hơn {min_sol:g} SOL (/nguong 0 để tắt).")
        await update.message.reply_html("\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons))

    async def remove(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id = update.effective_chat.id
        if not context.args:
            await update.message.reply_html("Cách dùng: /xoa &lt;địa chỉ ví&gt; — hoặc dùng nút Xoá trong /danhsach")
            return
        ok = self.store.remove(chat_id, context.args[0])
        await update.message.reply_html("🗑 Đã ngừng theo dõi ví." if ok else "Không thấy ví này trong danh sách của bạn.")

    async def threshold(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat_id = update.effective_chat.id
        try:
            value = float((context.args or ["x"])[0].replace(",", "."))
            if value < 0 or value > 1_000_000:
                raise ValueError
        except ValueError:
            await update.message.reply_html("Cách dùng: /nguong 0.01 (đơn vị SOL). /nguong 0 để nhận mọi giao dịch.")
            return
        self.store.set_min_sol(chat_id, value)
        await update.message.reply_html(
            f"Đã đặt ngưỡng: chỉ báo giao dịch SOL từ {value:g} SOL trở lên." if value else "Đã tắt ngưỡng: báo mọi giao dịch."
        )

    async def stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if self.admin_chat is None or update.effective_chat.id != self.admin_chat:
            return
        await update.message.reply_html(
            f"Người dùng: {self.store.user_count()}\nVí đang theo dõi: {len(self.store.watched_wallets())}"
        )

    async def on_button(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        await query.answer()
        action, _, wallet = (query.data or "").partition(":")
        chat_id = query.message.chat.id
        if action == "del":
            self.store.remove(chat_id, wallet)
            await query.message.reply_html(f"🗑 Đã ngừng theo dõi <code>{short(wallet)}</code>.")
        elif action == "bal":
            try:
                balance = await self.rpc.balance_sol(wallet)
                text = f"💰 <code>{short(wallet)}</code>: <b>{balance:,.4f} SOL</b>".replace(",", "X").replace(".", ",").replace("X", ".")
            except Exception:  # noqa: BLE001
                text = "Chưa lấy được số dư, thử lại sau ít phút nhé."
            await query.message.reply_html(text)

    # ------------------------------------------------------------ watcher
    async def _init_cursor(self, wallet: str) -> None:
        """Bắt đầu từ giao dịch mới nhất: không báo lại lịch sử cũ."""
        try:
            sigs = await self.rpc.signatures(wallet, None, limit=1)
        except Exception:  # noqa: BLE001
            log.warning("could not init cursor for %s", wallet)
            return
        self.store.set_cursor(wallet, sigs[0]["signature"] if sigs else "")

    async def check_wallet(self, app: Application, wallet: str) -> int:
        """Gửi thông báo cho các giao dịch mới của một ví. Trả về số tin đã gửi."""
        cursor = self.store.cursor(wallet)
        if cursor is None:
            await self._init_cursor(wallet)
            return 0
        sigs = await self.rpc.signatures(wallet, cursor or None)
        if not sigs:
            return 0
        sent = 0
        for item in reversed(sigs):  # cũ → mới
            tx = await self.rpc.transaction(item["signature"])
            if tx is None:
                continue
            event = wallet_event(tx, wallet, item["signature"])
            if event is None:
                continue
            for chat_id, label in self.store.watchers(wallet):
                if self._below_threshold(event, chat_id):
                    continue
                text = format_event(event, html.escape(label) if label else None)
                if not text:
                    continue
                try:
                    await app.bot.send_message(
                        chat_id, text, parse_mode=ParseMode.HTML,
                        link_preview_options=LinkPreviewOptions(is_disabled=True),
                    )
                    sent += 1
                except Exception:
                    log.warning("send to %s failed", chat_id, exc_info=True)
        self.store.set_cursor(wallet, sigs[0]["signature"])
        return sent

    def _below_threshold(self, event, chat_id: int) -> bool:
        min_sol = self.store.min_sol(chat_id)
        if not min_sol:
            return False
        sol_only = all(c.asset == "SOL" for c in event.changes)
        return sol_only and all(abs(c.amount) < min_sol for c in event.changes)

    async def poll_forever(self, app: Application) -> None:
        while True:
            for wallet in self.store.watched_wallets():
                try:
                    await self.check_wallet(app, wallet)
                except Exception:
                    log.warning("check %s failed", wallet, exc_info=True)
                await asyncio.sleep(0.3)  # nhẹ tay với RPC công khai
            await asyncio.sleep(self.poll_seconds)

    async def post_init(self, app: Application) -> None:
        self._task = asyncio.create_task(self.poll_forever(app))

    async def post_shutdown(self, app: Application) -> None:
        if self._task:
            self._task.cancel()
        await self.rpc.close()


def load_env(path: Path) -> None:
    """Đọc file .env đơn giản (KEY=VALUE) mà không cần thư viện ngoài."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # không in URL có token ra log
    load_env(Path(__file__).resolve().parent.parent / ".env")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Thiếu TELEGRAM_BOT_TOKEN trong file .env (lấy từ @BotFather).")
    admin = os.environ.get("ADMIN_CHAT_ID", "").strip()
    watch = WatchBot(
        store=Store(os.environ.get("DB_PATH", "solwatch.db")),
        rpc=SolanaRpc(os.environ.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")),
        poll_seconds=int(os.environ.get("POLL_SECONDS", "30")),
        max_wallets=int(os.environ.get("MAX_WALLETS_PER_USER", "5")),
        admin_chat=int(admin) if admin else None,
    )
    app = (
        Application.builder().token(token)
        .post_init(watch.post_init).post_shutdown(watch.post_shutdown).build()
    )
    app.add_handler(CommandHandler("start", watch.start))
    app.add_handler(CommandHandler(["huongdan", "help"], watch.guide))
    app.add_handler(CommandHandler(["danhsach", "list"], watch.list_wallets))
    app.add_handler(CommandHandler(["xoa", "remove"], watch.remove))
    app.add_handler(CommandHandler(["nguong", "min"], watch.threshold))
    app.add_handler(CommandHandler("stats", watch.stats))
    app.add_handler(CallbackQueryHandler(watch.on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, watch.add_from_text))
    log.info("bot started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
