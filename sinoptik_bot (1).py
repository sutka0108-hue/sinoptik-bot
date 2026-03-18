"""
SINOPTIK Pro — Telegram Admin Bot
Використання: pip install aiogram aiosqlite
Запуск: python sinoptik_bot.py
"""

import asyncio
import logging
import aiosqlite
from datetime import datetime
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton
)
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# ══ КОНФІГ ══════════════════════════════════════
BOT_TOKEN   = "8683133942:AAGjbq83LEAzYcmWJi-NwL-l5J9RmrhWyhc"
ADMIN_ID    = 7646376396               # твій Telegram ID
DB_PATH     = "sinoptik.db"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp  = Dispatcher(storage=MemoryStorage())

# ══ FSM СТАНИ ═══════════════════════════════════
class BroadcastState(StatesGroup):
    waiting_text = State()

class SearchState(StatesGroup):
    waiting_query = State()

# ══ БД ══════════════════════════════════════════
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                tg_id     INTEGER PRIMARY KEY,
                username  TEXT,
                full_name TEXT,
                sub       INTEGER DEFAULT 0,
                reg_date  TEXT
            )
        """)
        await db.commit()

async def get_user(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)) as cur:
            return await cur.fetchone()

async def upsert_user(tg_id: int, username: str, full_name: str):
    async with aiosqlite.connect(DB_PATH) as db:
        existing = await get_user(tg_id)
        if not existing:
            await db.execute(
                "INSERT INTO users(tg_id,username,full_name,sub,reg_date) VALUES(?,?,?,0,?)",
                (tg_id, username or "", full_name or "", datetime.now().strftime("%d.%m.%Y %H:%M"))
            )
        else:
            await db.execute(
                "UPDATE users SET username=?, full_name=? WHERE tg_id=?",
                (username or "", full_name or "", tg_id)
            )
        await db.commit()

async def set_sub(tg_id: int, value: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET sub=? WHERE tg_id=?", (value, tg_id))
        await db.commit()

async def get_all_users():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM users ORDER BY reg_date DESC") as cur:
            return await cur.fetchall()

async def get_stats():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM users") as c:
            total = (await c.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM users WHERE sub=1") as c:
            active = (await c.fetchone())[0]
    return total, active

async def search_users(query: str):
    q = f"%{query}%"
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT * FROM users WHERE username LIKE ? OR full_name LIKE ? OR CAST(tg_id AS TEXT) LIKE ?",
            (q, q, q)
        ) as cur:
            return await cur.fetchall()

# ══ КЛАВІАТУРИ ══════════════════════════════════
def admin_main_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="👥 Користувачі", callback_data="admin_users"),
            InlineKeyboardButton(text="📊 Статистика",  callback_data="admin_stats"),
        ],
        [
            InlineKeyboardButton(text="📣 Розсилка",    callback_data="admin_broadcast"),
            InlineKeyboardButton(text="🔍 Пошук",       callback_data="admin_search"),
        ],
    ])

def user_action_kb(tg_id: int, has_sub: bool):
    sub_btn = (
        InlineKeyboardButton(text="❌ Зняти підписку", callback_data=f"deactivate_{tg_id}")
        if has_sub else
        InlineKeyboardButton(text="✅ Дати підписку",  callback_data=f"activate_{tg_id}")
    )
    return InlineKeyboardMarkup(inline_keyboard=[
        [sub_btn],
        [InlineKeyboardButton(text="📩 Написати юзеру", callback_data=f"msg_{tg_id}")],
        [InlineKeyboardButton(text="◀️ Назад",          callback_data="admin_users")],
    ])

def users_list_kb(users, page=0, per_page=8):
    start = page * per_page
    chunk = users[start:start + per_page]
    rows  = []
    for u in chunk:
        tg_id, username, full_name, sub, reg = u
        icon = "✅" if sub else "⭕"
        label = f"{icon} {full_name or username or tg_id}"[:32]
        rows.append([InlineKeyboardButton(text=label, callback_data=f"user_{tg_id}")])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"users_page_{page-1}"))
    if start + per_page < len(users):
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"users_page_{page+1}"))
    if nav:
        rows.append(nav)

    rows.append([InlineKeyboardButton(text="🏠 Головна", callback_data="admin_home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def back_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data="admin_home")]
    ])

# ══ ПЕРЕВІРКА АДМІНА ════════════════════════════
def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID

# ══ ХЕНДЛЕРИ ЮЗЕРІВ ═════════════════════════════
@dp.message(CommandStart())
async def cmd_start(msg: Message):
    await upsert_user(msg.from_user.id, msg.from_user.username, msg.from_user.full_name)
    user = await get_user(msg.from_user.id)
    has_sub = bool(user[3]) if user else False

    if has_sub:
        text = (
            f"☀️ Вітаємо, <b>{msg.from_user.first_name}</b>!\n\n"
            "✅ Твоя підписка <b>SINOPTIK Pro</b> активна.\n"
            "Відкривай застосунок та насолоджуйся погодою! 🌤"
        )
    else:
        text = (
            f"👋 Привіт, <b>{msg.from_user.first_name}</b>!\n\n"
            "🌤 Це бот <b>SINOPTIK Pro</b>.\n\n"
            "💳 Щоб отримати доступ — придбай підписку в застосунку.\n"
            "Після оплати натисни <b>«Я оплатив»</b> — адмін активує доступ."
        )
    await msg.answer(text, parse_mode="HTML")

# ══ ХЕНДЛЕРИ АДМІНА ══════════════════════════════
@dp.message(Command("admin"))
async def cmd_admin(msg: Message):
    if not is_admin(msg.from_user.id):
        return await msg.answer("⛔ Немає доступу")
    total, active = await get_stats()
    text = (
        "👑 <b>Адмін панель SINOPTIK Pro</b>\n\n"
        f"👥 Всього користувачів: <b>{total}</b>\n"
        f"✅ З підпискою: <b>{active}</b>\n"
        f"⭕ Без підписки: <b>{total - active}</b>"
    )
    await msg.answer(text, parse_mode="HTML", reply_markup=admin_main_kb())

# ── Головна ──
@dp.callback_query(F.data == "admin_home")
async def cb_admin_home(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    total, active = await get_stats()
    text = (
        "👑 <b>Адмін панель SINOPTIK Pro</b>\n\n"
        f"👥 Всього: <b>{total}</b>\n"
        f"✅ З підпискою: <b>{active}</b>\n"
        f"⭕ Без підписки: <b>{total - active}</b>"
    )
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=admin_main_kb())

# ── Статистика ──
@dp.callback_query(F.data == "admin_stats")
async def cb_stats(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    total, active = await get_stats()
    users = await get_all_users()
    today = datetime.now().strftime("%d.%m.%Y")
    today_new = sum(1 for u in users if u[4] and u[4].startswith(today))
    text = (
        "📊 <b>Статистика</b>\n\n"
        f"👥 Всього юзерів: <b>{total}</b>\n"
        f"✅ Активних підписок: <b>{active}</b>\n"
        f"⭕ Без підписки: <b>{total - active}</b>\n"
        f"🆕 Нових сьогодні: <b>{today_new}</b>\n\n"
        f"📅 Дата: {today}"
    )
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=back_kb())

# ── Список юзерів ──
@dp.callback_query(F.data == "admin_users")
async def cb_users(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    users = await get_all_users()
    if not users:
        return await cb.message.edit_text("😶 Юзерів ще немає", reply_markup=back_kb())
    total, active = await get_stats()
    text = f"👥 <b>Користувачі</b> ({total} всього, {active} активних)\n\nОбери юзера:"
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=users_list_kb(users))

# ── Пагінація ──
@dp.callback_query(F.data.startswith("users_page_"))
async def cb_users_page(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    page = int(cb.data.split("_")[-1])
    users = await get_all_users()
    total, active = await get_stats()
    text = f"👥 <b>Користувачі</b> ({total} всього, {active} активних)\n\nОбери юзера:"
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=users_list_kb(users, page))

# ── Картка юзера ──
@dp.callback_query(F.data.startswith("user_"))
async def cb_user_card(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    tg_id = int(cb.data.split("_")[1])
    user  = await get_user(tg_id)
    if not user:
        return await cb.answer("Юзера не знайдено", show_alert=True)
    _, username, full_name, sub, reg_date = user
    sub_status = "✅ Активна (назавжди)" if sub else "⭕ Немає підписки"
    text = (
        f"👤 <b>{full_name or 'Без імені'}</b>\n\n"
        f"🆔 ID: <code>{tg_id}</code>\n"
        f"📛 Username: @{username or '—'}\n"
        f"📦 Підписка: {sub_status}\n"
        f"📅 Реєстрація: {reg_date or '—'}"
    )
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=user_action_kb(tg_id, bool(sub)))

# ── Активувати підписку ──
@dp.callback_query(F.data.startswith("activate_"))
async def cb_activate(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    tg_id = int(cb.data.split("_")[1])
    await set_sub(tg_id, 1)
    # Повідомити юзера
    try:
        await bot.send_message(
            tg_id,
            "🎉 <b>Вітаємо!</b>\n\n"
            "✅ Твою підписку <b>SINOPTIK Pro</b> активовано назавжди!\n\n"
            "Відкривай застосунок та насолоджуйся всіма функціями 🌤",
            parse_mode="HTML"
        )
    except Exception:
        pass
    await cb.answer("✅ Підписку активовано!", show_alert=True)
    # Оновити картку
    user = await get_user(tg_id)
    _, username, full_name, sub, reg_date = user
    text = (
        f"👤 <b>{full_name or 'Без імені'}</b>\n\n"
        f"🆔 ID: <code>{tg_id}</code>\n"
        f"📛 Username: @{username or '—'}\n"
        f"📦 Підписка: ✅ Активна (назавжди)\n"
        f"📅 Реєстрація: {reg_date or '—'}"
    )
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=user_action_kb(tg_id, True))

# ── Деактивувати підписку ──
@dp.callback_query(F.data.startswith("deactivate_"))
async def cb_deactivate(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    tg_id = int(cb.data.split("_")[1])
    await set_sub(tg_id, 0)
    try:
        await bot.send_message(
            tg_id,
            "⚠️ Твою підписку <b>SINOPTIK Pro</b> деактивовано.\n\n"
            "Якщо це помилка — звернись до підтримки.",
            parse_mode="HTML"
        )
    except Exception:
        pass
    await cb.answer("❌ Підписку деактивовано", show_alert=True)
    user = await get_user(tg_id)
    _, username, full_name, sub, reg_date = user
    text = (
        f"👤 <b>{full_name or 'Без імені'}</b>\n\n"
        f"🆔 ID: <code>{tg_id}</code>\n"
        f"📛 Username: @{username or '—'}\n"
        f"📦 Підписка: ⭕ Немає підписки\n"
        f"📅 Реєстрація: {reg_date or '—'}"
    )
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=user_action_kb(tg_id, False))

# ── Написати юзеру ──
@dp.callback_query(F.data.startswith("msg_"))
async def cb_msg_user(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id): return
    tg_id = int(cb.data.split("_")[1])
    await state.set_state(BroadcastState.waiting_text)
    await state.update_data(target_id=tg_id)
    await cb.message.edit_text(
        f"✏️ Напиши повідомлення для юзера <code>{tg_id}</code>:\n\n"
        "Надішли текст — я перешлю його юзеру.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Скасувати", callback_data=f"user_{tg_id}")]
        ])
    )

# ── Розсилка ──
@dp.callback_query(F.data == "admin_broadcast")
async def cb_broadcast(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id): return
    await state.set_state(BroadcastState.waiting_text)
    await state.update_data(target_id=None)  # None = всім
    await cb.message.edit_text(
        "📣 <b>Розсилка всім користувачам</b>\n\n"
        "Надішли текст повідомлення — я відправлю його всім юзерам.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Скасувати", callback_data="admin_home")]
        ])
    )

@dp.message(BroadcastState.waiting_text)
async def process_broadcast(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    data = await state.get_data()
    target_id = data.get("target_id")
    await state.clear()

    if target_id:
        # Написати одному юзеру
        try:
            await bot.send_message(target_id, msg.text or msg.caption or "")
            await msg.answer(f"✅ Повідомлення надіслано юзеру <code>{target_id}</code>!", parse_mode="HTML", reply_markup=admin_main_kb())
        except Exception as e:
            await msg.answer(f"❌ Помилка: {e}", reply_markup=admin_main_kb())
    else:
        # Розсилка всім
        users = await get_all_users()
        sent, failed = 0, 0
        status_msg = await msg.answer("📤 Розсилаю…")
        for u in users:
            try:
                await bot.send_message(u[0], msg.text or "")
                sent += 1
            except Exception:
                failed += 1
            await asyncio.sleep(0.05)  # Anti-flood
        await status_msg.edit_text(
            f"✅ <b>Розсилка завершена!</b>\n\n"
            f"📤 Надіслано: <b>{sent}</b>\n"
            f"❌ Помилок: <b>{failed}</b>",
            parse_mode="HTML",
            reply_markup=admin_main_kb()
        )

# ── Пошук ──
@dp.callback_query(F.data == "admin_search")
async def cb_search(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id): return
    await state.set_state(SearchState.waiting_query)
    await cb.message.edit_text(
        "🔍 <b>Пошук юзера</b>\n\n"
        "Введи ім'я, username або Telegram ID:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Скасувати", callback_data="admin_home")]
        ])
    )

@dp.message(SearchState.waiting_query)
async def process_search(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id): return
    await state.clear()
    results = await search_users(msg.text.strip())
    if not results:
        return await msg.answer("😶 Нікого не знайдено", reply_markup=admin_main_kb())
    users_list = "\n".join([
        f"{'✅' if u[3] else '⭕'} <b>{u[2] or '—'}</b> | @{u[1] or '—'} | <code>{u[0]}</code>"
        for u in results[:10]
    ])
    await msg.answer(
        f"🔍 Знайдено {len(results)} юзер(ів):\n\n{users_list}",
        parse_mode="HTML",
        reply_markup=users_list_kb(results)
    )

# ── Сповіщення про оплату (з HTML-сайту) ──
# Коли юзер натискає "Я оплатив" на сайті — Telegram надсилає повідомлення адміну
# Додай обробник для кнопок у тому повідомленні:
@dp.callback_query(F.data.startswith("pay_activate_"))
async def cb_pay_activate(cb: CallbackQuery):
    if not is_admin(cb.from_user.id): return
    tg_id = int(cb.data.split("_")[2])
    # Якщо юзер є в БД — активуємо
    user = await get_user(tg_id)
    if user:
        await set_sub(tg_id, 1)
        try:
            await bot.send_message(tg_id, "🎉 <b>Підписку активовано!</b>\nВідкривай SINOPTIK Pro 🌤", parse_mode="HTML")
        except: pass
        await cb.answer("✅ Активовано!", show_alert=True)
        await cb.message.edit_text(cb.message.text + "\n\n✅ <b>АКТИВОВАНО</b>", parse_mode="HTML")
    else:
        await cb.answer("⚠️ Юзера немає в БД", show_alert=True)

# ══ ЗАПУСК ════════════════════════════════════
async def main():
    await init_db()
    print("🤖 SINOPTIK Bot запущено!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
