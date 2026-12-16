"""Restaurant order bot (aiogram 3).

Run:  python bot.py restaurants/<restaurant-folder>
Each restaurant = one folder (restaurant.json, menu.json, config.env) and one bot token.
"""
import asyncio
import json
import logging
import os
import re
import socket
import sqlite3
import sys
import hashlib
import hmac
import time
from datetime import datetime

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (BotCommand, CallbackQuery, ErrorEvent, InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove)

import logic as L
from texts import TX

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
BASE = os.path.dirname(os.path.abspath(__file__))


def resolve(path):
    if os.path.isabs(path) or os.path.exists(path):
        return os.path.abspath(path)
    return os.path.join(BASE, path)


def load_env(path):
    """Read KEY=VALUE lines from config.env into the environment."""
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:      # utf-8-sig: Notepad may add a hidden marker
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


FOLDER = resolve(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("RESTAURANT_DIR", "restaurants/chogburger"))
if not os.path.isdir(FOLDER):
    raise SystemExit(f"Restaurant folder not found: {FOLDER}")
load_env(os.path.join(FOLDER, "config.env"))
SHOP = L.Shop(FOLDER)

DATA = os.path.join(FOLDER, "data")
os.makedirs(DATA, exist_ok=True)
DB = sqlite3.connect(os.path.join(DATA, "orders.db"), check_same_thread=False)
DB.executescript("""
create table if not exists users(id integer primary key, lang text);
create table if not exists soldout(item text primary key);
create table if not exists prices(item text primary key, price integer);
create table if not exists carts(user_id integer primary key, data text);
create table if not exists hours(branch text, kind text, value text, primary key(branch, kind));
create table if not exists newitems(id integer primary key autoincrement, cat integer, name text, price integer, ing text);
create table if not exists orders(id integer primary key autoincrement, user_id integer,
                                  data text, status text, created integer);
""")
DB.execute("pragma journal_mode=WAL")          # faster saves, still safe
DB.execute("pragma synchronous=NORMAL")
for _cat, _name, _price, _ing in DB.execute("select cat, name, price, ing from newitems order by id"):   # dishes added by staff
    if 0 <= _cat < len(SHOP.cats) and len(SHOP.cats[_cat]["items"]) < 36:
        SHOP.cats[_cat]["items"].append({"name": _name, "price": _price, "ing_text": _ing})
SHOP.overrides = {k: v for k, v in DB.execute("select item, price from prices") if SHOP.valid(k)}
HOURS_FILE = {k: (b.get("hours"), b.get("delivery_hours")) for k, b in SHOP.branches.items()}   # as written in restaurant.json
for _b, _kind, _v in DB.execute("select branch, kind, value from hours"):                       # hours changed by staff win
    if _b in SHOP.branches and _kind in ("hours", "delivery_hours"):
        SHOP.branches[_b][_kind] = _v

STAFF = {k: int(os.environ.get("STAFF_" + k.upper(), "0")) for k in SHOP.branches}
STAFF_IDS = {v for v in STAFF.values() if v}
ADMIN = int(os.environ.get("ADMIN_CHAT_ID", "0"))
SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")         # website with customer accounts, e.g. https://chogburger.com
SITE_SECRET = os.environ.get("SITE_SECRET", "")               # shared with the website's api/config.php
BOT = None
TASKS = []          # keeps background tasks alive
SX = SHOP.sx
r = Router()


class LoginSt(StatesGroup):
    phone = State()


class Co(StatesGroup):
    type = State()
    branch = State()
    phone = State()
    addr = State()
    note = State()
    confirm = State()


# ---------- helpers ----------
LANG_CACHE = {}


def lang_of(uid):
    if uid in LANG_CACHE:
        return LANG_CACHE[uid]
    row = DB.execute("select lang from users where id=?", (uid,)).fetchone()
    if row:
        LANG_CACHE[uid] = row[0]
    return row[0] if row else None


def save_lang(uid, code):
    DB.execute("insert or replace into users(id, lang) values(?,?)", (uid, code))
    DB.commit()
    LANG_CACHE[uid] = code


def lg(uid):
    x = lang_of(uid)
    return x if x in SHOP.langs else SHOP.langs[0]


def tx(uid, key, **kw):
    return TX[lg(uid)][key].format(name=SHOP.name, cur=SHOP.cur(lg(uid)), **kw)


def kb(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)


def btn(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)


def sold_out():
    if site_mode():
        return SHOP.off_items()
    return {row[0] for row in DB.execute("select item from soldout")}


def get_cart(uid):
    row = DB.execute("select data from carts where user_id=?", (uid,)).fetchone()
    cart = json.loads(row[0]) if row else {}
    return {i: q for i, q in cart.items() if SHOP.valid(i) and q > 0}


def put_cart(uid, cart):
    if cart:
        DB.execute("insert or replace into carts(user_id, data) values(?,?)", (uid, json.dumps(cart)))
    else:
        DB.execute("delete from carts where user_id=?", (uid,))
    DB.commit()


async def alert_admin(text):
    if ADMIN and BOT:
        try:
            await BOT.send_message(ADMIN, f"[{SHOP.name}] {text}"[:4000])
        except Exception:
            logging.exception("could not alert admin")


async def quiet_answer(cb):
    try:
        await cb.answer()
    except Exception:
        pass


async def show(ev, text, markup=None):
    """Edit the message if this came from a button, otherwise send a new one."""
    if isinstance(ev, CallbackQuery):
        ack = asyncio.ensure_future(quiet_answer(ev))        # stops the button's loading spinner right away
        try:
            await ev.message.edit_text(text, reply_markup=markup)
        except Exception as e:
            if "not modified" not in str(e):
                await ev.message.answer(text, reply_markup=markup)
        await ack
    else:
        await ev.answer(text, reply_markup=markup)


LANG_PROMPT = "🌐 Tilni tanlang / Выберите язык / Choose your language"


def lang_kb():
    return kb([[btn(TX[x]["lang_name"], f"setlang:{x}") for x in SHOP.langs]])


def home_btn(uid):
    return btn(tx(uid, "b_home"), "home")


def home_kb(uid):
    rows = [[btn(tx(uid, "b_menu"), "menu"), btn(tx(uid, "b_cart"), "cart")]]
    if len(SHOP.langs) > 1:
        rows.append([btn(tx(uid, "b_lang"), "lang")])
    return kb(rows)


def closed_msg(uid, key, typ):
    """Text explaining why the branch can't take this order now, or None if it can."""
    m, b = SHOP.now_min(), SHOP.branches[key]
    if not SHOP.open_now(key, m):
        return tx(uid, "closed", b=SHOP.bname(key, lg(uid)), hours=b.get("hours", "10:00-22:00"))
    if typ == "d" and not SHOP.has_delivery(key):
        return tx(uid, "deliv_none")
    if typ == "d" and not SHOP.delivery_ok(key, m):
        return tx(uid, "deliv_closed", hours=b.get("delivery_hours", ""))
    return None


# ---------- start / language ----------
@r.message(Command("chatid"))
async def chatid(m: Message):
    await m.answer(f"Chat ID: {m.chat.id}\nYour ID: {m.from_user.id}")


@r.message(CommandStart())
async def start(m: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    uid = m.from_user.id
    arg = command.args or ""
    if len(arg) == 33 and arg[0] == "L" and all(ch in "0123456789abcdef" for ch in arg[1:]):
        await ask_login_phone(m, state, arg[1:])         # "Log in" on the website
        return
    cart = SHOP.parse_payload(command.args)          # cart coming from the website
    if cart:
        put_cart(uid, cart)
    if not lang_of(uid):
        if len(SHOP.langs) == 1:
            save_lang(uid, SHOP.langs[0])
        else:
            await m.answer(LANG_PROMPT, reply_markup=lang_kb())
            return
    if cart:
        await show_cart(m)
    else:
        await m.answer(tx(uid, "welcome"), reply_markup=home_kb(uid))


@r.callback_query(F.data == "lang")
async def lang_pick(cb: CallbackQuery):
    await show(cb, LANG_PROMPT, lang_kb())


@r.callback_query(F.data.startswith("setlang:"))
async def set_lang(cb: CallbackQuery):
    code = cb.data.split(":")[1]
    if code in SHOP.langs:
        save_lang(cb.from_user.id, code)
    if get_cart(cb.from_user.id):
        await show_cart(cb)
    else:
        await show(cb, tx(cb.from_user.id, "welcome"), home_kb(cb.from_user.id))


@r.callback_query(F.data == "home")
async def home(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await show(cb, tx(cb.from_user.id, "welcome"), home_kb(cb.from_user.id))


@r.callback_query(F.data == "noop")
async def noop(cb: CallbackQuery):
    await cb.answer()


# ---------- menu ----------
async def show_categories(ev):
    uid, rows, row = ev.from_user.id, [], []
    for ci in SHOP.menu_cats():
        row.append(btn(f"{SHOP.cats[ci].get('emoji', '🍽')} {SHOP.cat_name(ci, lg(uid))}", f"cat:{ci}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([btn(tx(uid, "b_cart"), "cart"), btn(tx(uid, "b_home"), "home")])
    await show(ev, tx(uid, "pick_cat"), kb(rows))


@r.message(Command("menu"))
async def cmd_menu(m: Message, state: FSMContext):
    await state.clear()
    if lang_of(m.from_user.id):
        await show_categories(m)


@r.callback_query(F.data == "menu")
async def menu(cb: CallbackQuery):
    await show_categories(cb)


@r.callback_query(F.data.startswith("cat:"))
async def category(cb: CallbackQuery):
    uid, ci = cb.from_user.id, int(cb.data.split(":")[1])
    if ci not in SHOP.menu_cats():          # an old button after the menu changed
        await show_categories(cb)
        return
    off, rows = sold_out(), []
    for ii in SHOP.menu_items(ci):
        iid = f"{ci}-{ii}"
        if iid in off:
            continue
        p = SHOP.price(iid)
        rows.append([btn(SHOP.iname(iid, lg(uid)) + (f" — {L.fmt(p)}" if p else ""), f"item:{iid}")])
    rows.append([btn(tx(uid, "b_back"), "menu"), btn(tx(uid, "b_cart"), "cart")])
    rows.append([home_btn(uid)])
    await show(cb, f"{SHOP.cats[ci].get('emoji', '🍽')} {SHOP.cat_name(ci, lg(uid))}", kb(rows))


@r.callback_query(F.data.startswith("item:"))
async def item_card(cb: CallbackQuery):
    uid, iid = cb.from_user.id, cb.data.split(":")[1]
    text = f"{SHOP.emoji_of(iid)} {SHOP.iname(iid, lg(uid))}\n"
    if SHOP.price(iid):
        text += f"💰 {L.fmt(SHOP.price(iid))} {SHOP.cur(lg(uid))}\n"
    ing = SHOP.ing_text(iid, lg(uid))
    if ing:
        text += f"\n{TX[lg(uid)]['ing']}: {ing}"
    await show(cb, text, kb([[btn(tx(uid, "add"), f"add:{iid}")],
                             [btn(tx(uid, "b_back"), f"cat:{iid.split('-')[0]}"), btn(tx(uid, "b_cart"), "cart")],
                             [home_btn(uid)]]))


@r.callback_query(F.data.startswith("add:"))
async def add(cb: CallbackQuery):
    uid, iid = cb.from_user.id, cb.data.split(":")[1]
    cart = get_cart(uid)
    cart[iid] = min(L.MAX_QTY, cart.get(iid, 0) + 1)
    put_cart(uid, cart)
    await cb.answer(tx(uid, "added"))


# ---------- cart ----------
async def show_cart(ev):
    uid, cart = ev.from_user.id, get_cart(ev.from_user.id)
    if not cart:
        await show(ev, tx(uid, "cart_empty"), kb([[btn(tx(uid, "b_menu"), "menu")], [home_btn(uid)]]))
        return
    rows, lines = [], [tx(uid, "cart_title"), ""]
    for iid, q in cart.items():
        nm, p = SHOP.iname(iid, lg(uid)), SHOP.price(iid)
        lines.append(f"• {nm} ×{q}" + (f" — {L.fmt(p * q)}" if p else ""))
        rows.append([btn("➖", f"dec:{iid}"), btn(f"{nm} ×{q}", "noop"), btn("➕", f"inc:{iid}")])
    sub, unpriced = SHOP.cart_total(cart)
    lines += ["", f"{tx(uid, 'total')}: {L.fmt(sub)} {SHOP.cur(lg(uid))}"]
    if SHOP.delivery_branches():
        if SHOP.fee is None:
            lines.append(tx(uid, "fee_unknown"))
        elif SHOP.fee:
            lines.append(tx(uid, "fee_amount", fee=L.fmt(SHOP.fee)))
    if unpriced:
        lines.append(tx(uid, "unpriced"))
    rows.append([btn(tx(uid, "checkout"), "co")])
    rows.append([btn(tx(uid, "clear"), "clear"), btn(tx(uid, "b_menu"), "menu")])
    rows.append([home_btn(uid)])
    await show(ev, "\n".join(lines), kb(rows))


@r.message(Command("cart"))
async def cmd_cart(m: Message, state: FSMContext):
    await state.clear()
    if lang_of(m.from_user.id):
        await show_cart(m)


@r.callback_query(F.data == "cart")
async def cart_view(cb: CallbackQuery):
    await show_cart(cb)


@r.callback_query(F.data.regexp(r"^(inc|dec):"))
async def change_qty(cb: CallbackQuery):
    uid = cb.from_user.id
    op, iid = cb.data.split(":")
    cart = get_cart(uid)
    if iid in cart:
        q = cart[iid] + (1 if op == "inc" else -1)
        if q <= 0:
            del cart[iid]
        else:
            cart[iid] = min(L.MAX_QTY, q)
        put_cart(uid, cart)
    await show_cart(cb)


@r.callback_query(F.data == "clear")
async def clear_cart(cb: CallbackQuery):
    put_cart(cb.from_user.id, {})
    await show_cart(cb)


# ---------- checkout ----------
@r.callback_query(F.data == "co")
async def checkout(cb: CallbackQuery, state: FSMContext):
    uid, cart = cb.from_user.id, get_cart(cb.from_user.id)
    off = sold_out()
    gone = [i for i in cart if SHOP.base(i) in off]
    if gone:
        for i in gone:
            del cart[i]
        put_cart(uid, cart)
        await cb.message.answer(tx(uid, "soldout_removed", items=", ".join(SHOP.iname(i, lg(uid)) for i in gone)))
    if not cart:
        await show_cart(cb)
        return
    await state.set_state(Co.type)
    rows = []
    if SHOP.delivery_branches():
        rows.append(btn(tx(uid, "delivery"), "type:d"))
    rows.append(btn(tx(uid, "pickup"), "type:p"))
    await show(cb, tx(uid, "type_q"), kb([rows, [home_btn(uid)]]))


async def ask_branch(cb: CallbackQuery, state: FSMContext, typ):
    uid = cb.from_user.id
    keys = SHOP.delivery_branches() if typ == "d" else list(SHOP.branches)
    if not keys:
        await cb.answer(tx(uid, "no_delivery"), show_alert=True)
        return
    if len(keys) == 1:
        await choose_branch(cb, state, keys[0])
        return
    await state.set_state(Co.branch)
    await show(cb, tx(uid, "branch_q"), kb([[btn(SHOP.bname(k, lg(uid)), f"br:{k}")] for k in keys] + [[home_btn(uid)]]))


@r.callback_query(Co.type, F.data.startswith("type:"))
async def pick_type(cb: CallbackQuery, state: FSMContext):
    typ = cb.data.split(":")[1]
    await state.update_data(type=typ)
    await ask_branch(cb, state, typ)


async def choose_branch(cb: CallbackQuery, state: FSMContext, key):
    uid = cb.from_user.id
    d = await state.get_data()
    why = closed_msg(uid, key, d.get("type", "p"))
    if why:
        await cb.answer(why, show_alert=True)
        return
    await state.update_data(branch=key)
    await state.set_state(Co.phone)
    await cb.message.answer(tx(uid, "phone_q"), reply_markup=ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=tx(uid, "share_phone"), request_contact=True)]],
        resize_keyboard=True, one_time_keyboard=True))
    await cb.answer()


@r.callback_query(Co.branch, F.data.startswith("br:"))
async def pick_branch(cb: CallbackQuery, state: FSMContext):
    key = cb.data.split(":")[1]
    if key in SHOP.branches:
        await choose_branch(cb, state, key)


@r.message(Co.phone)
async def got_phone(m: Message, state: FSMContext):
    uid = m.from_user.id
    phone = L.clean_phone(m.contact.phone_number if m.contact else (m.text or ""), SHOP.cc)
    if not phone:
        await m.answer(tx(uid, "bad_phone"))
        return
    await state.update_data(phone=phone)
    if (await state.get_data()).get("type") == "d":
        await state.set_state(Co.addr)
        await m.answer(tx(uid, "addr_q"), reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text=tx(uid, "share_loc"), request_location=True)]],
            resize_keyboard=True, one_time_keyboard=True))
    else:
        await ask_note(m, state)


@r.message(Co.addr)
async def got_addr(m: Message, state: FSMContext):
    if m.location:
        await state.update_data(loc=f"https://yandex.com/maps/?pt={m.location.longitude},{m.location.latitude}&z=17&l=map")
    elif m.text:
        await state.update_data(address=m.text.strip())
    else:
        return
    await ask_note(m, state)


async def ask_note(m: Message, state: FSMContext):
    uid = m.from_user.id
    await state.set_state(Co.note)
    await m.answer(tx(uid, "note_q"), reply_markup=ReplyKeyboardRemove())
    await m.answer("…", reply_markup=kb([[btn(tx(uid, "skip"), "skip")]]))


@r.message(Co.note)
async def got_note(m: Message, state: FSMContext):
    await state.update_data(note=(m.text or "").strip())
    await confirm_screen(m, state)


@r.callback_query(Co.note, F.data == "skip")
async def skip_note(cb: CallbackQuery, state: FSMContext):
    await state.update_data(note="")
    await confirm_screen(cb, state)


def build_order(uid, d, user):
    cart, typ = get_cart(uid), d["type"]
    tt = SHOP.order_totals(cart, typ)
    rows = DB.execute("select status, data, created from orders where user_id=?", (uid,)).fetchall()
    disc = SHOP.discount_for(rows, tt["sub"])
    return {"user_id": uid, "username": user.username, "name": user.full_name, "phone": d["phone"],
            "branch": d["branch"], "type": typ, "address": d.get("address", ""), "loc": d.get("loc", ""),
            "note": d.get("note", ""), "lang": lg(uid),
            "lines": [[SHOP.iname(i, SHOP.staff_lang), q, SHOP.price(i)] for i, q in cart.items()],
            "sub": tt["sub"], "fee": tt["fee"], "fee_unknown": tt["fee_unknown"],
            "unpriced": tt["unpriced"], "discount": disc, "total": tt["total"] - disc}


async def confirm_screen(ev, state: FSMContext):
    uid, t, cur = ev.from_user.id, TX[lg(ev.from_user.id)], SHOP.cur(lg(ev.from_user.id))
    d = await state.get_data()
    cart, o = get_cart(uid), build_order(uid, d, ev.from_user)
    out = [f"{t['s_type']}: " + (t["delivery"] if o["type"] == "d" else t["pickup"]),
           f"{t['s_branch']}: {SHOP.bname(o['branch'], lg(uid))}", f"{t['s_phone']}: {o['phone']}"]
    if o["address"]:
        out.append(f"{t['s_addr']}: {o['address']}")
    if o["loc"]:
        out.append(f"📍 {o['loc']}")
    out.append("")
    for i, q in cart.items():
        p = SHOP.price(i)
        out.append(f"• {SHOP.iname(i, lg(uid))} ×{q}" + (f" — {L.fmt(p * q)}" if p else ""))
    if o["fee"]:
        out.append(tx(uid, "fee_amount", fee=L.fmt(o["fee"])))
    if o.get("discount"):
        out.append(f"🎁 {t['voucher']}: −{L.fmt(o['discount'])} {cur}")
    out += ["", f"{t['total']}: {L.fmt(o['total'])} {cur}"]
    if o["fee_unknown"]:
        out.append(t["fee_unknown"])
    if o["unpriced"]:
        out.append(t["unpriced"])
    if o["note"]:
        out.append(f"{t['s_note']}: {o['note']}")
    out += ["", t["confirm_q"], t["privacy"]]
    await state.set_state(Co.confirm)
    await show(ev, "\n".join(out), kb([[btn(t["confirm"], "ok"), btn(t["cancel"], "no")]]))


@r.callback_query(Co.confirm, F.data == "no")
async def cancel(cb: CallbackQuery, state: FSMContext):
    await state.set_state(None)
    await show(cb, tx(cb.from_user.id, "cancelled"), home_kb(cb.from_user.id))


def staff_kb(oid, status, typ):
    nxt = {"new": [(SX["b_accept"], "accepted"), (SX["b_reject"], "rejected")],
           "accepted": [(SX["b_delivering"], "delivering")] if typ == "d" else [(SX["b_ready"], "ready")],
           "delivering": [(SX["b_done"], "done")], "ready": [(SX["b_done"], "done")]}.get(status, [])
    return kb([[btn(t, f"st:{oid}:{a}") for t, a in nxt]]) if nxt else None


@r.callback_query(Co.confirm, F.data == "ok")
async def place_order(cb: CallbackQuery, state: FSMContext):
    uid, d = cb.from_user.id, await state.get_data()
    key = d["branch"]
    why = closed_msg(uid, key, d["type"])
    if why:
        await cb.answer(why, show_alert=True)
        return
    o = build_order(uid, d, cb.from_user)
    if not o["lines"]:
        await state.clear()
        await show_cart(cb)
        return
    cur = DB.execute("insert into orders(user_id, data, status, created) values(?,?,?,?)",
                     (uid, "{}", "new", int(time.time())))
    o["id"] = cur.lastrowid
    DB.execute("update orders set data=? where id=?", (json.dumps(o, ensure_ascii=False), o["id"]))
    DB.commit()
    try:
        if not STAFF[key]:
            raise RuntimeError(f"STAFF_{key.upper()} group is not set in config.env")
        await cb.bot.send_message(STAFF[key], SHOP.staff_text(o), reply_markup=staff_kb(o["id"], "new", o["type"]))
    except Exception as e:
        logging.exception("could not send order to staff group")
        DB.execute("update orders set status='failed' where id=?", (o["id"],))
        DB.commit()
        await alert_admin(f"⚠️ Order #{o['id']} could not be sent to the {key} staff group: {e}")
        await state.clear()
        await show(cb, tx(uid, "order_failed", phone=SHOP.branches[key]["phone"]), home_kb(uid))
        return
    put_cart(uid, {})
    await state.clear()
    site_order(o, "new")
    await show(cb, tx(uid, "placed", id=o["id"]), home_kb(uid))


# ---------- website accounts ----------
async def post_site(msg):
    """Send a signed message to the website. Returns its JSON answer, or None if it could not be reached."""
    if not SITE_URL or len(SITE_SECRET) < 32:
        return None
    import aiohttp
    raw = json.dumps({**msg, "ts": int(time.time())}, ensure_ascii=False).encode()
    sig = hmac.new(SITE_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as s:
            async with s.post(SITE_URL + "/api/bot.php", data=raw,
                              headers={"Content-Type": "application/json", "X-Signature": sig}) as resp:
                if resp.status != 200:
                    logging.warning("website answered %s for %s", resp.status, msg.get("kind"))
                    return None
                return await resp.json(content_type=None)
    except Exception as e:
        logging.warning("could not reach the website: %s", e)
        return None


def site_order(o, status):
    """Copy an order and its status to the customer's account on the website, in the background."""
    if not SITE_URL:
        return
    msg = {"kind": "order", "tg_id": o["user_id"], "order": {
        "id": o["id"], "status": status, "total": o.get("total", 0), "type": o.get("type", "p"),
        "branch": SHOP.bname(o["branch"], o.get("lang", SHOP.langs[0])), "lines": o.get("lines", []),
        "phone": o.get("phone", ""), "name": o.get("name", ""), "address": o.get("address", ""),
        "loc": o.get("loc", ""), "note": o.get("note", ""), "discount": o.get("discount", 0),
        "created": o.get("created", int(time.time()))}}
    task = asyncio.create_task(post_site(msg))
    TASKS.append(task)
    task.add_done_callback(lambda t: TASKS.remove(t) if t in TASKS else None)


# ---------- menu and settings from the website's admin panel ----------
# Once the website answers, it holds the menu, prices, sold-out dishes, hours and loyalty settings:
# the bot fetches them every minute, and staff commands (/soldout, /setprice, /sethours, /setdelivery,
# /additem) change them on the website. The last copy is kept in data/site.json for when the website is down.
SITE_FILE = os.path.join(DATA, "site.json")
SITE = {"rev": 0, "on": False}
LOCAL_CFG = SHOP.cfg
DB.execute("create table if not exists meta(k text primary key, v text)")


def site_mode():
    return SITE["on"] and bool(SITE_URL)


def apply_site(res, save=True):
    """Use the website's menu and settings. Keeps the current ones (and returns False) if they don't fit this bot."""
    global SHOP
    try:
        rcfg, menu = res["restaurant"], res["menu"]
        keys = {b["key"] for b in rcfg["branches"]}
        if keys != set(STAFF):
            logging.warning("The website's branches %s differ from this bot's %s; not using the website's menu.", sorted(keys), sorted(STAFF))
            return False
        shop = L.Shop(FOLDER, {**LOCAL_CFG, **rcfg}, menu)
    except Exception as e:
        logging.warning("The website's menu could not be used: %s", e)
        return False
    SHOP = shop
    SITE.update(rev=int(res.get("rev", 0)), on=True)
    if save:
        try:
            tmp = SITE_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"rev": SITE["rev"], "restaurant": rcfg, "menu": menu}, f, ensure_ascii=False)
            os.replace(tmp, SITE_FILE)
        except OSError as e:
            logging.warning("Could not save %s: %s", SITE_FILE, e)
    return True


def load_site_copy():
    if SITE_URL and os.path.exists(SITE_FILE):
        try:
            with open(SITE_FILE, encoding="utf-8") as f:
                if apply_site(json.load(f), save=False):
                    logging.info("Using the saved copy of the website's menu (version %s).", SITE["rev"])
        except (OSError, ValueError) as e:
            logging.warning("Could not read %s: %s", SITE_FILE, e)


async def site_change(msg):
    """Send a staff change to the website and use its answer. False if the website did not take it."""
    res = await post_site(msg)
    return bool(res and res.get("ok") and apply_site(res))


async def migrate_once():
    """The first time the website answers, copy what staff changed in Telegram so far (dishes added with
    /additem, /setprice prices, sold-out dishes, /sethours hours) to it, so nothing is lost. True once done."""
    if DB.execute("select 1 from meta where k='site_migrated'").fetchone():
        return True
    res = await post_site({"kind": "sync"})
    if not res or not res.get("ok"):
        return False
    local, n = SHOP, 0
    for ci, name, price, ing in DB.execute("select cat, name, price, ing from newitems order by id").fetchall():
        cats = res["menu"]["categories"]
        if ci < len(cats) and not any(L.loc(it["name"], "uz").casefold() == name.casefold() for it in cats[ci]["items"]):
            r2 = await post_site({"kind": "additem", "cat": ci, "name": name, "price": price, "ing_text": ing or "", "tg_id": ADMIN})
            if not r2 or not r2.get("ok"):
                return False
            res, n = r2, n + 1

    def site_item(iid):
        ci, ii = (int(x) for x in iid.split("-"))
        try:
            return res["menu"]["categories"][ci]["items"][ii]
        except (IndexError, KeyError):
            return None

    def same(iid):          # the same dish at this place on both sides
        it = site_item(iid)
        try:
            return it is not None and L.loc(it["name"], "uz").casefold() == L.loc(local.item(iid)["name"], "uz").casefold()
        except (ValueError, IndexError, KeyError):
            return False
    msgs = [{"kind": "price", "item": i, "price": p} for i, p in DB.execute("select item, price from prices").fetchall()
            if same(i) and site_item(i).get("price") != p]
    msgs += [{"kind": "soldout", "item": i, "off": True} for (i,) in DB.execute("select item from soldout").fetchall()
             if same(i) and not site_item(i).get("off")]
    branches = {b["key"]: b for b in res["restaurant"]["branches"]}
    msgs += [{"kind": "hours", "branch": b, "field": k, "value": v} for b, k, v in DB.execute("select branch, kind, value from hours").fetchall()
             if b in branches and k in ("hours", "delivery_hours") and (branches[b].get(k) or "") != (v or "")]
    for msg in msgs:
        r2 = await post_site({**msg, "tg_id": ADMIN})
        if not r2 or not r2.get("ok"):
            return False
        n += 1
    DB.execute("insert or replace into meta(k, v) values('site_migrated', ?)", (str(int(time.time())),))
    DB.commit()
    logging.info("Connected to the website's admin panel; copied %d staff changes to it.", n)
    return True


async def site_loop():
    while True:
        try:
            if await migrate_once():
                res = await post_site({"kind": "sync"})
                if res and res.get("ok") and (int(res["rev"]) != SITE["rev"] or not SITE["on"]):
                    if apply_site(res):
                        logging.info("Menu and settings from the website: version %s", SITE["rev"])
        except Exception:
            logging.exception("website sync failed")
        await asyncio.sleep(60)


async def site_role(bot, uid):
    """'admin' for the owner (ADMIN_CHAT_ID) and for admins of any branch staff group; everyone else is a customer."""
    if ADMIN and uid == ADMIN:
        return "admin"
    for chat in STAFF_IDS:
        try:
            member = await bot.get_chat_member(chat, uid)
            if member.status in ("administrator", "creator"):
                return "admin"
        except Exception:
            pass
    return "customer"


async def ask_login_phone(m: Message, state: FSMContext, nonce):
    uid = m.from_user.id
    if not lang_of(uid):
        save_lang(uid, SHOP.langs[0])
    await state.set_state(LoginSt.phone)
    await state.update_data(nonce=nonce)
    await m.answer(tx(uid, "login_ask"), reply_markup=ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=tx(uid, "share_phone"), request_contact=True)]],
        resize_keyboard=True, one_time_keyboard=True))


@r.message(LoginSt.phone)
async def got_login_phone(m: Message, state: FSMContext):
    uid = m.from_user.id
    # Only a contact shared with the button proves the number belongs to this Telegram account.
    if not m.contact or m.contact.user_id != uid:
        await m.answer(tx(uid, "login_own"))
        return
    nonce = (await state.get_data()).get("nonce", "")
    await state.clear()
    res = await post_site({"kind": "login", "tg_id": uid, "nonce": nonce, "phone": m.contact.phone_number,
                           "name": m.from_user.full_name or "", "role": await site_role(m.bot, uid)})
    if res and res.get("ok"):
        text = tx(uid, "login_ok")
    elif res and res.get("reason") == "expired":
        text = tx(uid, "login_expired")
    else:
        text = tx(uid, "login_fail")
    await m.answer(text, reply_markup=ReplyKeyboardRemove())
    await m.answer(tx(uid, "welcome"), reply_markup=home_kb(uid))


# ---------- staff actions (only inside that branch's staff group) ----------
@r.callback_query(F.data.startswith("st:"))
async def staff_action(cb: CallbackQuery):
    if cb.message.chat.id not in STAFF_IDS:
        await cb.answer()
        return
    _, oid, action = cb.data.split(":")
    row = DB.execute("select data, status from orders where id=?", (int(oid),)).fetchone()
    if not row:
        await cb.answer("?")
        return
    o, status = json.loads(row[0]), row[1]
    if STAFF.get(o["branch"]) != cb.message.chat.id:
        await cb.answer()
        return
    current = staff_kb(int(oid), status, o["type"])
    allowed = [b.callback_data.split(":")[2] for b in current.inline_keyboard[0]] if current else []
    if action not in allowed:
        await cb.answer(SX["already"])
        return
    before = None
    if action == "done" and SHOP.loy:
        before = SHOP.loyalty_state(DB.execute("select status, data, created from orders where user_id=?", (o["user_id"],)).fetchall())
    DB.execute("update orders set status=? where id=?", (action, int(oid)))
    DB.commit()
    await cb.message.edit_text(SHOP.staff_text(o, action), reply_markup=staff_kb(int(oid), action, o["type"]))
    site_order(o, action)
    try:
        phone = SHOP.branches[o["branch"]]["phone"]
        await cb.bot.send_message(o["user_id"], TX[o["lang"]][f"st_{action}"].format(id=oid, phone=phone))
        if before is not None:                           # tell the customer about a new loyalty stamp
            after = SHOP.loyalty_state(DB.execute("select status, data, created from orders where user_id=?", (o["user_id"],)).fetchall())
            if after["earned"] > before["earned"]:
                key = "stamp_ready" if after["ready"] else "stamp_got"
                await cb.bot.send_message(o["user_id"], tx(o["user_id"], key, s=after["stamps"], n=after["need"],
                                                           d=L.fmt(SHOP.loy.get("discount", 0))))
        if action in ("done", "rejected"):               # ready for the customer's next order
            await cb.bot.send_message(o["user_id"], tx(o["user_id"], "welcome"), reply_markup=home_kb(o["user_id"]))
    except Exception:
        logging.exception("could not notify customer")
    await cb.answer()


async def is_group_admin(m: Message):
    """True = admin, False = not an admin, None = Telegram would not tell us (make the bot an admin of the group)."""
    if ADMIN and m.from_user and m.from_user.id == ADMIN:
        return True
    if m.sender_chat and m.sender_chat.id == m.chat.id:     # an admin writing anonymously "as the group"
        return True
    try:
        member = await m.bot.get_chat_member(m.chat.id, m.from_user.id)
        return member.status in ("administrator", "creator")
    except Exception:
        logging.warning("get_chat_member failed in chat %s", m.chat.id, exc_info=True)
    try:
        admins = await m.bot.get_chat_administrators(m.chat.id)
        return any(a.user.id == m.from_user.id for a in admins)
    except Exception:
        logging.warning("get_chat_administrators failed in chat %s", m.chat.id, exc_info=True)
        return None


@r.message(Command("help"))
async def staff_help(m: Message):
    if m.chat.id in STAFF_IDS:
        await m.answer(SX["help"])


def soldout_kb():
    off, rows = sold_out(), []
    for iid, _ in SHOP.all_items():
        rows.append([btn(("🚫 " if iid in off else "✅ ") + SHOP.iname(iid, SHOP.staff_lang), f"so:{iid}")])
    return kb(rows)


@r.message(Command("soldout"))
async def soldout_cmd(m: Message):
    if m.chat.id in STAFF_IDS:
        await m.answer(SX["soldout_title"], reply_markup=soldout_kb())


@r.callback_query(F.data.startswith("so:"))
async def soldout_toggle(cb: CallbackQuery):
    if cb.message.chat.id not in STAFF_IDS:
        await cb.answer()
        return
    iid = cb.data.split(":")[1]
    if site_mode():
        if not SHOP.valid(iid) or not await site_change({"kind": "soldout", "item": iid, "off": iid not in sold_out(), "tg_id": cb.from_user.id}):
            await cb.answer(SX["site_fail"], show_alert=True)
            return
    elif iid in sold_out():
        DB.execute("delete from soldout where item=?", (iid,))
    else:
        DB.execute("insert into soldout(item) values(?)", (iid,))
    DB.commit()
    await cb.message.edit_reply_markup(reply_markup=soldout_kb())
    await cb.answer()


@r.message(Command("prices"))
async def prices_cmd(m: Message):
    if m.chat.id not in STAFF_IDS:
        return
    chunk = SX["prices_title"] + "\n"
    for n, (iid, _) in enumerate(SHOP.all_items(), 1):
        line = f"{n}. {SHOP.iname(iid, SHOP.staff_lang)} — {L.fmt(SHOP.price(iid))}\n"
        if len(chunk) + len(line) > 3500:
            await m.answer(chunk)
            chunk = ""
        chunk += line
    await m.answer(chunk)


@r.message(Command("setprice"))
async def setprice_cmd(m: Message, command: CommandObject):
    if m.chat.id not in STAFF_IDS:
        if m.chat.type != "private":
            logging.warning("/setprice from chat %s which is not a staff group (send /chatid there and check config.env)", m.chat.id)
        return
    allowed = await is_group_admin(m)
    if allowed is None:
        await m.answer(SX["admin_check_failed"])
        return
    if not allowed:
        await m.answer(SX["not_admin"])
        return
    args = (command.args or "").replace("<", " ").replace(">", " ")      # people often type the <number> <price> brackets
    parts = args.split(None, 1)
    num = "".join(ch for ch in (parts[0] if parts else "") if ch.isdigit())
    new_price = L.parse_price(parts[1]) if len(parts) > 1 else None
    if len(parts) < 2 or not num or not new_price:
        await m.answer(SX["setprice_usage"])
        return
    items = SHOP.all_items()
    n = int(num)
    if not 1 <= n <= len(items):
        await m.answer(SX["bad_item"])
        return
    iid, price = items[n - 1][0], new_price
    if site_mode():
        if not await site_change({"kind": "price", "item": iid, "price": price, "tg_id": m.from_user.id}):
            await m.answer(SX["site_fail"])
            return
    else:
        DB.execute("insert or replace into prices(item, price) values(?,?)", (iid, price))
        DB.commit()
        SHOP.overrides[iid] = price
    await m.answer(SX["setprice_ok"].format(item=SHOP.iname(iid, SHOP.staff_lang), price=L.fmt(price)))


def branches_of(chat_id):
    return [k for k, v in STAFF.items() if v == chat_id]


def hours_line(key):
    b = SHOP.branches[key]
    return SX["hours_show"].format(b=SHOP.bname(key, SHOP.staff_lang), hours=b.get("hours", "10:00-22:00"),
                                   deliv=b.get("delivery_hours") or SX["deliv_off"])


@r.message(Command("hours"))
async def hours_cmd(m: Message):
    if m.chat.id in STAFF_IDS:
        await m.answer("\n".join(hours_line(k) for k in branches_of(m.chat.id)))


async def change_hours(m: Message, command: CommandObject, kind: str):
    if m.chat.id not in STAFF_IDS:
        if m.chat.type != "private":
            logging.warning("hours command from chat %s which is not a staff group", m.chat.id)
        return
    allowed = await is_group_admin(m)
    if allowed is None:
        await m.answer(SX["admin_check_failed"])
        return
    if not allowed:
        await m.answer(SX["not_admin"])
        return
    keys = branches_of(m.chat.id)
    words = (command.args or "").replace("<", " ").replace(">", " ").split()
    if words and words[0].lower() in keys:
        key = words.pop(0).lower()
    else:
        key = keys[0] if len(keys) == 1 else None
    rest = " ".join(words).strip()
    if not key or not rest:
        await m.answer(SX["hours_usage"] + ("\n" + ", ".join(keys) if len(keys) > 1 else ""))
        return
    word = rest.lower()
    if site_mode():
        if word in ("reset", "default", "сброс", "asl"):
            value = HOURS_FILE[key][0 if kind == "hours" else 1] or ""
        elif kind == "delivery_hours" and word in ("off", "no", "none", "0", "yoq", "yo‘q", "yo'q", "нет", "выкл"):
            value = ""
        else:
            value = L.clean_span(rest)
        if value is None or (kind == "hours" and not value):
            await m.answer(SX["hours_bad"])
            return
        if not await site_change({"kind": "hours", "branch": key, "field": kind, "value": value, "tg_id": m.from_user.id}):
            await m.answer(SX["site_fail"])
            return
    elif word in ("reset", "default", "сброс", "asl"):
        DB.execute("delete from hours where branch=? and kind=?", (key, kind))
        DB.commit()
        value = HOURS_FILE[key][0 if kind == "hours" else 1]
        if value is None:
            SHOP.branches[key].pop(kind, None)
        else:
            SHOP.branches[key][kind] = value
    else:
        if kind == "delivery_hours" and word in ("off", "no", "none", "0", "yoq", "yo‘q", "yo'q", "нет", "выкл"):
            value = ""
        else:
            value = L.clean_span(rest)
            if value is None:
                await m.answer(SX["hours_bad"])
                return
        DB.execute("insert or replace into hours(branch, kind, value) values(?,?,?)", (key, kind, value))
        DB.commit()
        SHOP.branches[key][kind] = value
    await m.answer(SX["hours_ok"] + "\n" + hours_line(key))


@r.message(Command("sethours"))
async def sethours_cmd(m: Message, command: CommandObject):
    await change_hours(m, command, "hours")


@r.message(Command("setdelivery"))
async def setdelivery_cmd(m: Message, command: CommandObject):
    await change_hours(m, command, "delivery_hours")


@r.message(Command("additem"))
async def additem_cmd(m: Message, command: CommandObject):
    if m.chat.id not in STAFF_IDS:
        if m.chat.type != "private":
            logging.warning("/additem from chat %s which is not a staff group", m.chat.id)
        return
    allowed = await is_group_admin(m)
    if allowed is None:
        await m.answer(SX["admin_check_failed"])
        return
    if not allowed:
        await m.answer(SX["not_admin"])
        return
    lang = SHOP.staff_lang
    cats = "\n".join(f"{i + 1}. {SHOP.cats[i].get('emoji', '')} {SHOP.cat_name(i, lang)}" for i in range(len(SHOP.cats)))
    usage = SX["additem_usage"].format(cats=cats)
    parts = [p.strip() for p in re.split(r"[|;\n]", (command.args or "").replace("<", " ").replace(">", " "))]
    if len(parts) < 3 or not parts[0] or not parts[1]:
        await m.answer(usage)
        return
    cnum = "".join(ch for ch in parts[0] if ch.isdigit())
    if not cnum or not 1 <= int(cnum) <= len(SHOP.cats):
        await m.answer(SX["additem_bad_cat"] + "\n\n" + cats)
        return
    ci = int(cnum) - 1
    name = " ".join(parts[1].split())
    price = L.parse_price(parts[2])
    ing = " ".join(parts[3].split()) if len(parts) > 3 else ""
    if not name or len(name) > 60 or name.startswith("/") or not price or len(ing) > 200:
        await m.answer(SX["additem_bad"])
        return
    items = SHOP.cats[ci]["items"]
    if len(items) >= 36 or sum(len(c["items"]) for c in SHOP.cats) >= 100:
        await m.answer(SX["additem_full"])
        return
    if any(SHOP.iname(f"{ci}-{i}", lang).casefold() == name.casefold() for i in range(len(items))):
        await m.answer(SX["additem_dup"])
        return
    if site_mode():
        if not await site_change({"kind": "additem", "cat": ci, "name": name, "price": price, "ing_text": ing, "tg_id": m.from_user.id}):
            await m.answer(SX["site_fail"])
            return
        items = SHOP.cats[ci]["items"]
    else:
        DB.execute("insert into newitems(cat, name, price, ing) values(?,?,?,?)", (ci, name, price, ing))
        DB.commit()
        items.append({"name": name, "price": price, "ing_text": ing})
    iid = f"{ci}-{len(items) - 1}"
    n = [k for k, _ in SHOP.all_items()].index(iid) + 1
    await m.answer(SX["additem_ok"].format(line=f"{SHOP.emoji_of(iid)} {name} — {L.fmt(price)} {SHOP.cur(lang)}",
                                           cat=SHOP.cat_name(ci, lang), n=n))


@r.message(Command("today"))
async def today_cmd(m: Message):
    if m.chat.id not in STAFF_IDS:
        return
    since = int(datetime.now(SHOP.tz).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    stats = {}
    for data, status in DB.execute("select data, status from orders where created>=?", (since,)):
        o = json.loads(data)
        if status in ("rejected", "failed"):
            continue
        s = stats.setdefault(o["branch"], [0, 0])
        s[0] += 1
        s[1] += o.get("total", 0)
    if not stats:
        await m.answer(f"{SX['today_title']}\n{SX['none']}")
        return
    lines = [SX["today_title"]]
    for k, (n, total) in stats.items():
        lines.append(f"{SHOP.bname(k, SHOP.staff_lang)}: {n} {SX['orders']}, {L.fmt(total)} {SHOP.cur(SHOP.staff_lang)}")
    if len(stats) > 1:
        lines.append(f"= {sum(v[0] for v in stats.values())} {SX['orders']}, "
                     f"{L.fmt(sum(v[1] for v in stats.values()))} {SHOP.cur(SHOP.staff_lang)}")
    await m.answer("\n".join(lines))


# ---------- errors and fallbacks ----------
@r.errors()
async def on_error(event: ErrorEvent):
    logging.error("handler error", exc_info=event.exception)
    await alert_admin(f"❗ Error: {type(event.exception).__name__}: {event.exception}")


@r.callback_query()
async def stale_button(cb: CallbackQuery):
    """Buttons from an old session (for example after a restart)."""
    await cb.answer(tx(cb.from_user.id, "expired"), show_alert=True)


# ---------- background jobs ----------
def do_backup():
    folder = os.path.join(DATA, "backups")
    os.makedirs(folder, exist_ok=True)
    dst = sqlite3.connect(os.path.join(folder, time.strftime("orders-%Y%m%d-%H%M.db")))
    DB.backup(dst)
    dst.close()
    for old in sorted(os.listdir(folder))[:-28]:          # keep the newest 28 copies
        os.remove(os.path.join(folder, old))


async def backup_loop():
    while True:
        try:
            do_backup()
        except Exception:
            logging.exception("backup failed")
        await asyncio.sleep(6 * 3600)


def make_session():
    """Connect to Telegram over IPv4 only. On some Windows PCs IPv6 is slow and makes every reply lag."""
    try:
        from aiogram.client.session.aiohttp import AiohttpSession
        session = AiohttpSession()
        session._connector_init["family"] = socket.AF_INET
        return session
    except Exception:
        logging.warning("Could not force IPv4; using the default connection.")
        return None


async def main():
    global BOT
    token = os.environ.get("BOT_TOKEN", "")
    if not token or token.startswith("PASTE"):
        raise SystemExit(f"BOT_TOKEN is missing. Open {os.path.join(FOLDER, 'config.env')} and paste your token from @BotFather.")
    BOT = Bot(token, session=make_session())
    try:
        me = await BOT.get_me()
    except Exception as e:
        raise SystemExit(f"Telegram rejected the token ({e}). Copy it again from @BotFather.")
    logging.info("Running %s as @%s", SHOP.name, me.username)
    for k, v in STAFF.items():
        if not v:
            logging.warning("STAFF_%s is not set. Send /chatid in that branch's group and put the ID in config.env.", k.upper())
    for cid in STAFF_IDS:
        try:
            await BOT.send_message(cid, SX["started"].format(name=SHOP.name) + "\n\n" + SX["help"])
        except Exception as e:
            logging.warning("Cannot post to staff group %s: %s", cid, e)
            await alert_admin(f"Cannot post to staff group {cid}: {e}")
    try:                                              # the blue Menu button next to the message box
        t = TX[SHOP.langs[0]]
        label = lambda key: t[key].split(" ", 1)[-1]
        await BOT.set_my_commands([BotCommand(command="start", description=label("b_home")),
                                   BotCommand(command="menu", description=label("b_menu")),
                                   BotCommand(command="cart", description=label("b_cart"))])
    except Exception:
        logging.warning("Could not set the command list")
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(r)
    TASKS.append(asyncio.create_task(backup_loop()))
    if SITE_URL and len(SITE_SECRET) >= 32:
        load_site_copy()
        TASKS.append(asyncio.create_task(site_loop()))
    await dp.start_polling(BOT)


if __name__ == "__main__":
    asyncio.run(main())
