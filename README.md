# Solana Wallet Watch Bot 🇻🇳

Bot Telegram **tiếng Việt** báo ngay khi một ví Solana **nhận** hoặc **gửi** SOL / token (USDC, USDT, BONK, JUP…).
Làm cho người mới: không cần kết nối ví, không cần đăng ký, chỉ dán địa chỉ ví là xong.

## Khác gì các bot báo ví khác?

- **Toàn bộ bằng tiếng Việt**, số hiển thị kiểu Việt Nam (`1.234,5 SOL`), hướng dẫn lấy địa chỉ ví trong Phantom / Solflare / sàn.
- **Một bước để bắt đầu**: dán địa chỉ (có thể kèm tên, ví dụ `… Ví chính`) — không cần lệnh, không cần biết blockchain.
- **Chỉ đọc dữ liệu công khai**: bot không bao giờ hỏi seed phrase hay khoá riêng, và nhắc người dùng điều đó ngay từ đầu.
- **Lọc giao dịch rác**: `/nguong 0.01` bỏ qua các lần "rải bụi" SOL nhỏ dùng để spam/lừa đảo.
- **Tách phí mạng** khỏi số tiền chuyển; nhận biết **hoán đổi** (swap) khi ví vừa gửi vừa nhận; cảnh báo giao dịch **thất bại**.

## Lệnh

| Lệnh | Việc |
|---|---|
| *(dán địa chỉ ví)* | Bắt đầu theo dõi ví (tối đa 5 ví/người) |
| `/danhsach` | Xem ví đang theo dõi, nút xem số dư / xoá |
| `/nguong 0.01` | Chỉ báo giao dịch SOL ≥ 0,01 SOL (`/nguong 0` để tắt) |
| `/xoa <địa chỉ>` | Ngừng theo dõi |
| `/huongdan` | Cách lấy địa chỉ ví |

## Chạy bot

Cần Python 3.11+.

1. Trên Telegram, nhắn [@BotFather](https://t.me/BotFather) → `/newbot` → lấy **token**.
2. Sao chép `.env.example` thành `.env`, dán token vào `TELEGRAM_BOT_TOKEN=` (không đưa file `.env` cho ai, không commit lên Git).
3. Windows: bấm đúp `run.bat`. Linux/macOS:
   ```bash
   python3 -m venv .venv && . .venv/bin/activate
   pip install -r requirements.txt
   python -m solwatch.bot
   ```

RPC mặc định là `api.mainnet-beta.solana.com` (công khai, giới hạn tốc độ). Khi có nhiều người dùng, đổi `SOLANA_RPC_URL` sang RPC miễn phí của Helius hoặc QuickNode.

## Cách hoạt động

Mỗi `POLL_SECONDS` giây bot hỏi RPC các chữ ký giao dịch mới của từng ví (`getSignaturesForAddress` với `until` = chữ ký đã thấy), đọc từng giao dịch (`getTransaction`, `jsonParsed`) và so số dư SOL / token **của chính ví đó** trước và sau giao dịch. Ví mới thêm bắt đầu từ giao dịch mới nhất, nên không bị dội lịch sử cũ. Dữ liệu lưu trong SQLite (`solwatch.db`): chỉ gồm chat id, địa chỉ ví công khai và tên ví người dùng đặt.

## Kiểm thử

```bash
python -m unittest discover -s tests -t .
```

16 test bao phủ: kiểm tra địa chỉ, nhận/gửi SOL, nhận token, swap, giao dịch thất bại, lọc bụi theo từng người dùng, không phát lại lịch sử, thứ tự thông báo.

## Giấy phép

MIT
