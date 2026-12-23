import asyncio
import html
import json
import logging
import os
import random
from datetime import datetime, timedelta, timezone

import requests
from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

# ───────────────────────── Konfigurasi ─────────────────────────

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("v-quran-bot")

TOKEN = os.getenv("TELEGRAM_TOKEN")
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
API_URL = (
    "https://api.alquran.cloud/v1/ayah/{surah}:{ayat}"
    "/editions/quran-uthmani,id.indonesian"
)
WIB = timezone(timedelta(hours=7))


def esc(teks):
    """Escape HTML untuk Telegram (hanya &, <, >)."""
    return html.escape(str(teks), quote=False)

GARIS = "━━━━━━━━━━━━━━━"

# kunci -> (emoji, judul, deskripsi singkat)
KATEGORI = {
    "kabar_gembira": ("✨", "Kabar Gembira", "Janji indah bagi hamba yang beriman"),
    "azab": ("⚠️", "Peringatan Azab", "Pengingat agar hati tetap waspada"),
    "nasehat": ("🌿", "Nasehat Akhlak", "Bekal adab dan budi pekerti"),
    "ketenangan": ("🕊️", "Ketenangan Hati", "Penenang saat hati gelisah"),
    "sabar": ("🪨", "Sabar & Ujian", "Kekuatan saat sedang diuji"),
    "doa": ("🤲", "Doa Pilihan", "Doa-doa indah dari Al-Qur'an"),
}


def load_data():
    path = os.path.join(BASE_DIR, "data", "ayat.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


database_ayat = load_data()
_cache = {}  # (surah, ayat) -> dict, supaya ayat yang sama tidak diunduh ulang


# ───────────────────────── Data ayat ─────────────────────────

def fetch_ayat(surah, ayat):
    """Ambil teks Arab + terjemahan Indonesia dalam satu permintaan API."""
    key = (surah, ayat)
    if key in _cache:
        return _cache[key]

    res = requests.get(API_URL.format(surah=surah, ayat=ayat), timeout=10)
    res.raise_for_status()
    data = res.json()["data"]

    by_id = {e["edition"]["identifier"]: e for e in data}
    arab = by_id.get("quran-uthmani", data[0])
    indo = by_id.get("id.indonesian", data[-1])

    hasil = {
        "arab": arab["text"],
        "arti": indo["text"],
        "surah": arab["surah"]["englishName"],
    }
    _cache[key] = hasil
    return hasil


def pilih_ayat(kunci, terakhir=None):
    """Pilih ayat acak dari kategori, hindari ayat yang sama dua kali berturut-turut."""
    pilihan = [tuple(a) for a in database_ayat[kunci]]
    if terakhir in pilihan and len(pilihan) > 1:
        pilihan.remove(terakhir)
    return random.choice(pilihan)


# ───────────────────────── Tampilan ─────────────────────────

def salam_waktu():
    jam = datetime.now(WIB).hour
    if jam < 11:
        return "Selamat pagi"
    if jam < 15:
        return "Selamat siang"
    if jam < 18:
        return "Selamat sore"
    return "Selamat malam"


def teks_menu(nama):
    nama = esc(nama or "Sahabat")
    return (
        f"🌙 <b>Assalamu'alaikum, {nama}</b>\n"
        f"<i>{salam_waktu()}, semoga harimu penuh berkah.</i>\n\n"
        f"📖 <b>V-Quran</b> menemani harimu dengan ayat-ayat pilihan "
        f"yang sesuai dengan kondisi hatimu.\n\n"
        f"{GARIS}\n"
        f"👇 <b>Apa yang sedang kamu rasakan?</b>\n"
        f"Pilih tema di bawah ini."
    )


def keyboard_menu():
    tombol = [
        InlineKeyboardButton(f"{emoji} {judul}", callback_data=f"kat:{kunci}")
        for kunci, (emoji, judul, _) in KATEGORI.items()
    ]
    baris = [tombol[i : i + 2] for i in range(0, len(tombol), 2)]
    baris.append([InlineKeyboardButton("🎲 Ayat Acak untuk Hari Ini", callback_data="acak")])
    return InlineKeyboardMarkup(baris)


def teks_ayat(header, subjudul, ayat_data, ayat_no):
    arab = esc(ayat_data["arab"])
    arti = esc(ayat_data["arti"])
    surah = esc(ayat_data["surah"])

    # Batas pesan Telegram 4096 karakter; sisakan ruang untuk header & footer
    if len(arab) + len(arti) > 3400:
        arti = arti[: max(0, 3400 - len(arab))].rstrip() + "…"

    return (
        f"{header}\n"
        f"<i>{esc(subjudul)}</i>\n"
        f"{GARIS}\n\n"
        f"<blockquote>{arab}</blockquote>\n"
        f"📖 <b>Artinya</b>\n"
        f"<blockquote>{arti}</blockquote>\n"
        f"{GARIS}\n"
        f"📍 <b>QS. {surah}</b> · ayat {ayat_no}"
    )


def keyboard_ayat(ulang_data, surah_no, ayat_no):
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🔄 Ayat Lain", callback_data=ulang_data),
                InlineKeyboardButton("🎲 Acak", callback_data="acak"),
            ],
            [
                InlineKeyboardButton(
                    "🌐 Baca Lengkap",
                    url=f"https://quran.com/{surah_no}/{ayat_no}",
                ),
                InlineKeyboardButton("🏠 Menu", callback_data="menu"),
            ],
        ]
    )


def keyboard_error(ulang_data):
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🔄 Coba Lagi", callback_data=ulang_data),
                InlineKeyboardButton("🏠 Menu", callback_data="menu"),
            ]
        ]
    )


async def buat_pesan_ayat(kunci, context, mode_acak=False):
    """Return (teks, markup). Pengambilan API dijalankan di thread agar bot tidak macet."""
    ulang_data = "acak" if mode_acak else f"kat:{kunci}"
    try:
        surah_no, ayat_no = pilih_ayat(kunci, context.user_data.get("terakhir"))
        data = await asyncio.to_thread(fetch_ayat, surah_no, ayat_no)
        context.user_data["terakhir"] = (surah_no, ayat_no)

        emoji, judul, deskripsi = KATEGORI[kunci]
        if mode_acak:
            header = f"🎲 <b>AYAT ACAK</b> · {emoji} {esc(judul)}"
        else:
            header = f"{emoji} <b>{esc(judul.upper())}</b>"

        teks = teks_ayat(header, deskripsi, data, ayat_no)
        return teks, keyboard_ayat(ulang_data, surah_no, ayat_no)
    except Exception as e:
        log.error("Gagal mengambil ayat: %s", e)
        teks = (
            "😔 <b>Maaf, ayat belum bisa dimuat</b>\n\n"
            "Sepertinya koneksi ke server Al-Qur'an sedang bermasalah. "
            "Silakan coba lagi sebentar lagi."
        )
        return teks, keyboard_error(ulang_data)


async def edit_aman(query, teks, markup):
    """Edit pesan; abaikan error 'message is not modified'."""
    try:
        await query.edit_message_text(
            text=teks,
            reply_markup=markup,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            raise


# ───────────────────────── Handler ─────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        teks_menu(update.effective_user.first_name),
        reply_markup=keyboard_menu(),
        parse_mode=ParseMode.HTML,
    )


async def acak_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    teks, markup = await buat_pesan_ayat(
        random.choice(list(KATEGORI)), context, mode_acak=True
    )
    await update.message.reply_text(
        teks,
        reply_markup=markup,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


async def bantuan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    daftar = "\n".join(
        f"{emoji} <b>{esc(judul)}</b>\n    <i>{esc(desk)}</i>"
        for emoji, judul, desk in KATEGORI.values()
    )
    teks = (
        "ℹ️ <b>Panduan V-Quran</b>\n"
        f"{GARIS}\n\n"
        "<b>Perintah</b>\n"
        "/start · tampilkan menu utama\n"
        "/menu · kembali ke menu\n"
        "/acak · ayat acak dari semua tema\n"
        "/bantuan · panduan ini\n\n"
        f"<b>Tema yang tersedia</b>\n{daftar}"
    )
    await update.message.reply_text(teks, parse_mode=ParseMode.HTML)


async def button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data

    if data == "menu":
        await query.answer()
        await edit_aman(
            query, teks_menu(update.effective_user.first_name), keyboard_menu()
        )
        return

    if data == "acak":
        await query.answer("🎲 Mengacak ayat…")
        teks, markup = await buat_pesan_ayat(
            random.choice(list(KATEGORI)), context, mode_acak=True
        )
        await edit_aman(query, teks, markup)
        return

    if data.startswith("kat:"):
        kunci = data.split(":", 1)[1]
        if kunci not in KATEGORI:
            await query.answer("Kategori tidak dikenal", show_alert=True)
            return
        await query.answer("⏳ Memuat ayat…")
        teks, markup = await buat_pesan_ayat(kunci, context)
        await edit_aman(query, teks, markup)
        return

    await query.answer()


async def setelah_start(app: Application):
    """Daftarkan menu perintah (tombol 'Menu' di samping kolom ketik Telegram)."""
    await app.bot.set_my_commands(
        [
            BotCommand("start", "Mulai & tampilkan menu"),
            BotCommand("menu", "Kembali ke menu utama"),
            BotCommand("acak", "Ayat acak untuk hari ini"),
            BotCommand("bantuan", "Panduan penggunaan"),
        ]
    )


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("TELEGRAM_TOKEN belum di-set. Isi dulu environment variable-nya.")

    print("--- V-QURAN BOT LIVE ---")
    app = Application.builder().token(TOKEN).post_init(setelah_start).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", start))
    app.add_handler(CommandHandler("acak", acak_cmd))
    app.add_handler(CommandHandler("bantuan", bantuan))
    app.add_handler(CallbackQueryHandler(button))
    app.run_polling()
