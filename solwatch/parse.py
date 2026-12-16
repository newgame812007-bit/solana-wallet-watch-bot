"""Turn a Solana transaction (getTransaction, jsonParsed) into what changed for one wallet.

Pure functions, no network: easy to test with saved transactions.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

LAMPORTS_PER_SOL = Decimal(1_000_000_000)
_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

# Token phổ biến: hiển thị tên thay vì địa chỉ mint dài.
KNOWN_MINTS = {
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC",
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "USDT",
    "So11111111111111111111111111111111111111112": "wSOL",
    "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263": "BONK",
    "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN": "JUP",
    "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm": "WIF",
    "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL": "JTO",
    "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3": "PYTH",
}


def b58decode(text: str) -> bytes:
    """Decode base58 (Bitcoin alphabet). Raises ValueError on a bad character."""
    num = 0
    for char in text:
        index = _B58_ALPHABET.find(char)
        if index < 0:
            raise ValueError(f"ký tự không hợp lệ: {char!r}")
        num = num * 58 + index
    raw = num.to_bytes((num.bit_length() + 7) // 8, "big") if num else b""
    pad = len(text) - len(text.lstrip("1"))
    return b"\x00" * pad + raw


def is_valid_address(text: str) -> bool:
    """A Solana address is base58 text that decodes to exactly 32 bytes."""
    text = text.strip()
    if not 32 <= len(text) <= 44:
        return False
    try:
        return len(b58decode(text)) == 32
    except ValueError:
        return False


def short(address: str) -> str:
    return f"{address[:4]}…{address[-4:]}"


@dataclass(frozen=True)
class Change:
    asset: str  # "SOL" hoặc tên token / mint rút gọn
    amount: Decimal  # dương = nhận vào, âm = gửi đi
    mint: str | None = None


@dataclass(frozen=True)
class WalletEvent:
    signature: str
    wallet: str
    changes: tuple[Change, ...]
    fee_sol: Decimal
    fee_paid_by_wallet: bool
    failed: bool
    block_time: int | None


def _account_keys(tx: dict) -> list[str]:
    keys = tx["transaction"]["message"]["accountKeys"]
    out = [k["pubkey"] if isinstance(k, dict) else k for k in keys]
    loaded = (tx.get("meta") or {}).get("loadedAddresses") or {}
    out += loaded.get("writable", []) + loaded.get("readonly", [])
    return out


def _token_amounts(balances: list[dict] | None, wallet: str) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = {}
    for item in balances or []:
        if item.get("owner") != wallet:
            continue
        ui = item.get("uiTokenAmount") or {}
        amount = Decimal(ui.get("amount", "0"))
        decimals = int(ui.get("decimals", 0))
        value = amount / (Decimal(10) ** decimals)
        totals[item["mint"]] = totals.get(item["mint"], Decimal(0)) + value
    return totals


def token_name(mint: str) -> str:
    return KNOWN_MINTS.get(mint, short(mint))


def wallet_event(tx: dict, wallet: str, signature: str) -> WalletEvent | None:
    """What this transaction did to `wallet`. None when nothing changed for it."""
    meta = tx.get("meta") or {}
    keys = _account_keys(tx)
    fee = Decimal(meta.get("fee", 0)) / LAMPORTS_PER_SOL
    fee_payer = keys[0] if keys else None
    changes: list[Change] = []

    if wallet in keys:
        i = keys.index(wallet)
        pre = meta.get("preBalances") or []
        post = meta.get("postBalances") or []
        if i < len(pre) and i < len(post):
            delta = Decimal(post[i] - pre[i]) / LAMPORTS_PER_SOL
            if wallet == fee_payer:
                delta += fee  # tách phí ra, chỉ báo số SOL thực sự chuyển
            if delta != 0:
                changes.append(Change("SOL", delta))

    before = _token_amounts(meta.get("preTokenBalances"), wallet)
    after = _token_amounts(meta.get("postTokenBalances"), wallet)
    for mint in sorted(set(before) | set(after)):
        delta = after.get(mint, Decimal(0)) - before.get(mint, Decimal(0))
        if delta != 0:
            changes.append(Change(token_name(mint), delta, mint))

    paid_fee = wallet == fee_payer
    if not changes and not paid_fee:
        return None
    return WalletEvent(
        signature=signature,
        wallet=wallet,
        changes=tuple(changes),
        fee_sol=fee,
        fee_paid_by_wallet=paid_fee,
        failed=meta.get("err") is not None,
        block_time=tx.get("blockTime"),
    )


def fmt_amount(value: Decimal) -> str:
    value = abs(value)
    if value >= 1000:
        text = f"{value:,.2f}"
    elif value >= 1:
        text = f"{value:,.4f}".rstrip("0").rstrip(".")
    else:
        text = f"{value:.9f}".rstrip("0").rstrip(".")
    return text.replace(",", "X").replace(".", ",").replace("X", ".")  # kiểu Việt Nam: 1.234,5


def format_event(event: WalletEvent, label: str | None) -> str | None:
    """Tin nhắn tiếng Việt cho một sự kiện. None nếu chỉ có phí (không đáng báo)."""
    if not event.changes:
        return None
    name = f"{label} ({short(event.wallet)})" if label else short(event.wallet)
    received = [c for c in event.changes if c.amount > 0]
    sent = [c for c in event.changes if c.amount < 0]
    if received and sent:
        title = "🔄 Hoán đổi / giao dịch"
    elif received:
        title = "📥 Nhận tiền"
    else:
        title = "📤 Gửi tiền đi"
    lines = [f"<b>{title}</b> — ví <b>{name}</b>"]
    if event.failed:
        lines.append("⚠️ Giao dịch THẤT BẠI (tiền không đổi chủ, chỉ mất phí)")
    for c in received:
        lines.append(f"  + {fmt_amount(c.amount)} {c.asset}")
    for c in sent:
        lines.append(f"  − {fmt_amount(c.amount)} {c.asset}")
    if event.fee_paid_by_wallet:
        lines.append(f"Phí mạng: {fmt_amount(event.fee_sol)} SOL")
    lines.append(f'<a href="https://solscan.io/tx/{event.signature}">Xem chi tiết trên Solscan</a>')
    return "\n".join(lines)
