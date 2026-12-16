"""Pure helpers (no Telegram imports): restaurant settings, menu, prices, hours, order text."""
import json
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from texts import SX, TX

B36 = "0123456789abcdefghijklmnopqrstuvwxyz"
AZ = "abcdefghijklmnopqrstuvwxyz"
DEFAULT_CUR = {"uz": "so‘m", "ru": "сум", "en": "UZS"}


def loc(v, lg):
    """Pick a language from a plain string or a {"uz":..,"ru":..,"en":..} dict."""
    if isinstance(v, dict):
        return v.get(lg) or v.get("uz") or next(iter(v.values()), "")
    return v or ""


def parse_price(text):
    """Staff-typed price -> whole so'm, or None. Accepts 12500, 12 500, 12,500, 12.500 and a trailing so'm/сум.
    Refuses decimals (12.5), minus signs, zero and anything above 100 million."""
    s = str(text).strip().lower()
    s = re.sub(r"\s*(so[‘'`’ʻ]?m|som|сум|uzs)\.?$", "", s).strip()
    if not re.fullmatch(r"\d+|\d{1,3}(?:[ .,\u00a0]\d{3})+", s):
        return None
    n = int(re.sub(r"\D", "", s))
    return n if 0 < n <= 100_000_000 else None


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def hm(s):
    h, m = s.strip().split(":")
    return int(h) * 60 + int(m)


def clean_span(text):
    """What staff type -> '10:00-03:00' (or '24h'). Returns None if it is not a valid time range."""
    s = str(text).strip().strip("<>").lower().replace("–", "-").replace("—", "-").replace(".", ":").replace(" ", "")
    if s in ("24h", "24/7"):
        return "24h"
    mt = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?-(\d{1,2})(?::?(\d{2}))?", s)
    if not mt:
        return None
    h1, m1, h2, m2 = int(mt[1]), int(mt[2] or 0), int(mt[3]), int(mt[4] or 0)
    if h2 == 24 and m2 == 0:
        h2 = 0
    if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59:
        return None
    return f"{h1:02d}:{m1:02d}-{h2:02d}:{m2:02d}"


def in_window(minute, span):
    """True if minute-of-day is inside span like "10:00-03:00" (may pass midnight). "24h" = always."""
    if not span:
        return False
    if str(span).lower() in ("24h", "24/7"):
        return True
    a, b = (hm(x) for x in str(span).split("-"))
    if a == b:
        return True
    return a <= minute < b if a < b else (minute >= a or minute < b)


def clean_phone(s, cc="998"):
    digits = "".join(ch for ch in s if ch.isdigit())
    if cc and len(digits) == 9:          # local format without country code
        digits = cc + digits
    return "+" + digits if len(digits) >= 10 else None


def _read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


MAX_QTY = 99  # most of one dish in a cart

class Shop:
    """One restaurant = one folder with restaurant.json and menu.json.
    cfg / menu, when given, come from the website's admin panel instead of those files
    (cfg is then the file's settings with the website's settings on top)."""

    def __init__(self, folder, cfg=None, menu=None):
        self.folder = folder
        self.cfg = cfg = cfg if cfg is not None else _read(os.path.join(folder, "restaurant.json"))
        menu = menu if menu is not None else _read(os.path.join(folder, "menu.json"))
        self.name = cfg["name"]
        self.emoji = cfg.get("emoji", "🍽")
        self.langs = cfg.get("languages", ["uz", "ru", "en"])
        self.staff_lang = cfg.get("staff_language", "uz")
        self.cc = cfg.get("country_code", "998")
        self.fee = cfg.get("delivery_fee")            # None = the branch confirms the fee
        self.tz = ZoneInfo(cfg.get("timezone", "Asia/Tashkent"))
        self.currency = {**DEFAULT_CUR, **cfg.get("currency", {})}
        self.cats = menu["categories"]
        self.ing = menu.get("ingredients", {})
        self.branches = {b["key"]: b for b in cfg["branches"]}
        self.loy = cfg.get("loyalty") or None         # {"min_order", "stamps", "discount", "redeem_min"}
        self.overrides = {}                           # price changes made by staff: {"0-3": 18000}
        self.sx = SX[self.staff_lang]
        self._check()

    def _check(self):
        for lg in self.langs + [self.staff_lang]:
            if lg not in TX:
                raise ValueError(f"Unsupported language '{lg}'. Use uz, ru or en.")
        if not self.branches:
            raise ValueError("restaurant.json needs at least one branch.")
        for k, b in self.branches.items():
            if not re.fullmatch(r"[a-z0-9_]+", k):
                raise ValueError(f"Branch key '{k}' may only use a-z, 0-9 and _.")
            if not b.get("phone"):
                raise ValueError(f"Branch '{k}' needs a phone number.")
        if not self.cats or len(self.cats) > 36:
            raise ValueError("The menu needs between 1 and 36 categories.")
        if sum(len(c["items"]) for c in self.cats) > 100:
            raise ValueError("The menu has more than 100 dishes in total. Please keep it to 100 or fewer.")
        for c in self.cats:
            if not c["items"] or len(c["items"]) > 36:
                raise ValueError(f"Category {c.get('names')} needs between 1 and 36 items.")

    # ----- menu -----
    def cur(self, lg):
        return self.currency.get(lg) or self.currency["uz"]

    def cat_name(self, ci, lg):
        return loc(self.cats[ci]["names"], lg)

    def bname(self, key, lg):
        return loc(self.branches[key]["name"], lg)

    # A cart id is "<cat>-<item>", or "<cat>-<item>.<letters>" when ingredients were removed
    # on the website (a = the dish's 1st ingredient, b = 2nd, ...). Prices and stock use the base id.
    @staticmethod
    def base(iid):
        return iid.split(".")[0]

    # Dishes keep their place for good (website cart links use positions), so the admin panel
    # never deletes one: it sets "hidden" (gone from the menu) or "off" (sold out) on the dish or its category.
    def shown(self, ci, ii=None):
        c = self.cats[ci]
        if c.get("hidden"):
            return False
        if ii is None:
            return any(not it.get("hidden") for it in c["items"])
        return not c["items"][ii].get("hidden")

    def menu_cats(self):
        return [ci for ci in range(len(self.cats)) if self.shown(ci)]

    def menu_items(self, ci):
        return [ii for ii in range(len(self.cats[ci]["items"])) if self.shown(ci, ii)]

    def off_items(self):
        """Dishes marked sold out in the admin panel."""
        return {iid for iid, it in self.all_items() if it.get("off")}

    def item(self, iid):
        ci, ii = (int(x) for x in self.base(iid).split("-"))
        if ci < 0 or ii < 0:
            raise IndexError(iid)
        return self.cats[ci]["items"][ii]

    def removed(self, iid):
        """Ingredient keys taken out of this cart line."""
        ing = self.item(iid).get("ing", [])
        return [ing[AZ.index(ch)] for ch in (iid.split(".")[1] if "." in iid else "")]

    def valid(self, iid):
        try:
            it = self.item(iid)
        except (ValueError, IndexError, KeyError):
            return False
        ci, ii = (int(x) for x in self.base(iid).split("-"))
        if not self.shown(ci, ii):
            return False
        if "." not in iid:
            return True
        mods = iid.split(".", 1)[1]
        ing = it.get("ing", [])
        if not mods or not all(ch in AZ for ch in mods) or list(mods) != sorted(set(mods)) or len(mods) >= len(ing):
            return False
        idx = [AZ.index(ch) for ch in mods]
        return all(i < len(ing) and not self.ing.get(ing[i], {}).get("fixed") for i in idx)

    def price(self, iid):
        return self.overrides.get(self.base(iid), self.item(iid).get("price", 0))

    def iname(self, iid, lg):
        name = loc(self.item(iid)["name"], lg)
        gone = self.removed(iid)
        if gone:
            name += " (" + ", ".join("−" + loc(self.ing.get(k, k), lg) for k in gone) + ")"
        return name

    def emoji_of(self, iid):
        it = self.item(iid)
        return it.get("emoji") or self.cats[int(iid.split("-")[0])].get("emoji", "🍽")

    def ing_text(self, iid, lg):
        it = self.item(iid)
        if it.get("ing_text"):
            return loc(it["ing_text"], lg)
        gone = self.removed(iid)
        return ", ".join(loc(self.ing[c], lg) for c in it.get("ing", []) if c in self.ing and c not in gone)

    def all_items(self):
        return [(f"{ci}-{ii}", it) for ci, c in enumerate(self.cats) for ii, it in enumerate(c["items"]) if self.shown(ci, ii)]

    # ----- carts and totals -----
    def parse_payload(self, p):
        """Website link /start c<cat><item><qty>... : 3 characters per cart line (base 36, qty 1-9 per line).
        Optional tail of removed ingredients, letters and "_" only (older bots skip it):
        "_" + group letter (a = 1st group above) + letters of removed ingredients (a = the dish's 1st ingredient).
        Example: c102611_bd = 2 x dish 1-0 + 1 x dish 6-1 without its 4th ingredient."""
        cart = {}
        if not p or p[0] != "c":
            return cart
        body = p[1:].lower()
        head, _, tail = body.partition("_")
        mods = {}
        for seg in tail.split("_"):
            if len(seg) >= 2 and all(c in AZ for c in seg):
                mods[AZ.index(seg[0])] = "".join(sorted(set(seg[1:])))
        g = 0
        for i in range(0, len(head) - 2, 3):
            ch = head[i:i + 3]
            if not all(c in B36 for c in ch) or not ch[2].isdigit():
                continue
            ci, ii, q = B36.index(ch[0]), B36.index(ch[1]), int(ch[2])
            iid = f"{ci}-{ii}"
            if g in mods and self.valid(f"{iid}.{mods[g]}"):
                iid = f"{iid}.{mods[g]}"
            g += 1
            if q > 0 and self.valid(iid):
                cart[iid] = min(MAX_QTY, cart.get(iid, 0) + q)
        return cart

    def cart_total(self, cart):
        sub = sum(self.price(i) * q for i, q in cart.items())
        return sub, any(not self.price(i) for i in cart)

    def order_totals(self, cart, typ):
        sub, unpriced = self.cart_total(cart)
        fee = self.fee if (typ == "d" and self.fee) else 0
        return {"sub": sub, "unpriced": unpriced, "fee": fee,
                "fee_unknown": typ == "d" and self.fee is None, "total": sub + fee}

    # ----- loyalty card -----
    def loyalty_state(self, rows):
        """rows: (status, data, created) of one customer's orders; data is the order dict or its JSON.
        1 stamp per day with a completed order of at least min_order (counted before the discount).
        Every order that used the discount, unless rejected or failed, spends `stamps` stamps.
        The website's api/_lib.php loyalty_state() uses the same rule."""
        if not self.loy:
            return None
        need = max(1, int(self.loy.get("stamps", 5)))
        days, redeemed = set(), 0
        for status, data, created in rows:
            d = json.loads(data) if isinstance(data, str) else (data or {})
            disc = int(d.get("discount") or 0)
            if status == "done" and int(d.get("total") or 0) + disc >= int(self.loy.get("min_order", 0)):
                days.add(datetime.fromtimestamp(int(created), self.tz).date())
            if disc > 0 and status not in ("rejected", "failed"):
                redeemed += 1
        avail = max(0, len(days) - redeemed * need)
        return {"stamps": min(avail, need), "need": need, "ready": avail >= need, "earned": len(days)}

    def discount_for(self, rows, sub):
        """Discount for a new order with items subtotal `sub`, or 0."""
        st = self.loyalty_state(rows)
        if not st or not st["ready"] or sub < int(self.loy.get("redeem_min", 0)):
            return 0
        return min(int(self.loy.get("discount", 0)), sub)

    # ----- hours -----
    def now_min(self, now=None):
        n = now or datetime.now(self.tz)
        return n.hour * 60 + n.minute

    def has_delivery(self, key):
        return bool(self.branches[key].get("delivery_hours"))

    def delivery_branches(self):
        return [k for k in self.branches if self.has_delivery(k)]

    def open_now(self, key, m):
        return in_window(m, self.branches[key].get("hours", "10:00-22:00"))

    def delivery_ok(self, key, m):
        return self.has_delivery(key) and in_window(m, self.branches[key]["delivery_hours"])

    # ----- staff message -----
    def staff_text(self, o, status="new"):
        x, lg = self.sx, self.staff_lang
        lines = [f"🧾 {x['order']} №{o['id']} — {x['st'][status]}",
                 f"{x['branch']}: {self.bname(o['branch'], lg)}",
                 f"{x['type']}: " + (x["delivery"] if o["type"] == "d" else x["pickup"]),
                 f"{x['customer']}: {o['name']}" + (f" (@{o['username']})" if o.get("username") else ""),
                 f"{x['phone']}: {o['phone']}"]
        if o["type"] == "d":
            if o.get("address"):
                lines.append(f"{x['address']}: {o['address']}")
            if o.get("loc"):
                lines.append(f"{x['location']}: {o['loc']}")
        lines.append("")
        for name, qty, price in o["lines"]:
            lines.append(f"• {name} ×{qty}" + (f" — {fmt(price * qty)}" if price else f" — {x['tbd']}"))
        if o.get("fee"):
            lines.append(f"{x['fee']}: {fmt(o['fee'])}")
        if o.get("discount"):
            lines.append(f"🎁 {x['voucher']}: −{fmt(o['discount'])}")
        total = f"{x['total']}: {fmt(o['total'])} {self.cur(lg)}"
        if o.get("fee_unknown", o["type"] == "d" and self.fee is None):
            total += " " + x["plus_delivery"]
        if o.get("unpriced"):
            total += " " + x["plus_unpriced"]
        lines += ["", total]
        if o.get("note"):
            lines.append(f"{x['note']}: {o['note']}")
        return "\n".join(lines)
