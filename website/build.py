"""Build the website: python build.py template.html menu.json index.html [restaurant.json]

Fills the template with the menu (menu.json) and the restaurant's settings (restaurant.json:
name, bot, branches, hours, loyalty). The same template works for any restaurant."""
import json
import os
import sys
from html import escape

src, menu_path, out = sys.argv[1], sys.argv[2], sys.argv[3]
shop_path = sys.argv[4] if len(sys.argv) > 4 else os.path.join(os.path.dirname(os.path.abspath(menu_path)), "restaurant.json")
m = json.load(open(menu_path, encoding="utf-8"))
r = json.load(open(shop_path, encoding="utf-8"))


def fail(msg):
    sys.exit("build.py: " + msg)


# ---- checks, so a typo never reaches the live site ----
B36 = 36
if not m.get("categories") or len(m["categories"]) > B36:
    fail("menu.json needs between 1 and 36 categories")
for c in m["categories"]:
    if not c.get("items") or len(c["items"]) > B36:
        fail(f"category {c.get('key')} needs between 1 and 36 items")
    for it in c["items"]:
        if len(it.get("ing", [])) > 26:
            fail(f"{it['name']}: at most 26 ingredients")
        for k in it.get("ing", []):
            if k not in m.get("ingredients", {}):
                fail(f"{it['name']}: ingredient '{k}' is missing from the ingredients list")
        if not isinstance(it.get("price", 0), int) or it.get("price", 0) < 0:
            fail(f"{it['name']}: price must be a whole number (0 = price at the branch)")
for k in ("name", "bot_username", "branches"):
    if not r.get(k):
        fail(f"restaurant.json needs '{k}'")

flags = lambda x: {k: True for k in ("hidden", "off") if x.get(k)}   # hidden: never shown; off: sold out
cats = [{"key": c.get("key", ""), "names": c["names"], "emoji": c.get("emoji", "🍽"), **flags(c),
         "items": [{"name": it["name"], "price": it.get("price", 0), "emoji": it.get("emoji", c.get("emoji", "")),
                    "ing": it.get("ing", []), **flags(it)} for it in c["items"]]}
        for c in m["categories"]]

# Ingredient choices and the loyalty discount need bot v9 on the server. Until it runs, keep "bot_v9": false.
v9 = bool(r.get("bot_v9", True))
shop = {"name": r["name"], "slogan": r.get("slogan", ""), "trademark": r.get("trademark", ""), "pitch": r.get("pitch", ""), "bot": r["bot_username"].lstrip("@"), "instagram": r.get("instagram", ""),
        "tz": r.get("timezone", "Asia/Tashkent"), "langs": r.get("languages", ["uz", "ru", "en"]),
        "loyalty": r.get("loyalty") if v9 else None, "mods": v9 and bool(r.get("remove_ingredients", True)),
        "branches": [{"key": b["key"], "name": b["name"], "phone": b["phone"], "hours": b.get("hours", "10:00-22:00"),
                      "delivery_hours": b.get("delivery_hours", ""), "lat": b.get("lat"), "lon": b.get("lon")}
                     for b in r["branches"]]}


def loc(v, lg="uz"):
    return v.get(lg) or next(iter(v.values())) if isinstance(v, dict) else v


def oh(span):
    return "Mo-Su 00:00-23:59" if span in ("24h", "24/7") else f"Mo-Su {span}"


ld = {"@context": "https://schema.org", "@graph": [
    {"@type": "FastFoodRestaurant", "name": f"{r['name']} — {loc(b['name'])}",
     "telephone": "+" + "".join(ch for ch in b["phone"] if ch.isdigit()),
     "openingHours": oh(b.get("hours", "")), "servesCuisine": "Fast food", "paymentAccepted": "Cash",
     **({"geo": {"@type": "GeoCoordinates", "latitude": b["lat"], "longitude": b["lon"]}} if b.get("lat") is not None else {}),
     **({"url": r["site_url"]} if r.get("site_url") else {}),
     **({"sameAs": [f"https://www.instagram.com/{r['instagram']}/"]} if r.get("instagram") else {})}
    for b in r["branches"]]}

dump = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
seo = r.get("seo", {})
html = open(src, encoding="utf-8").read()
once = {"__MENU__": dump(cats), "__ING__": dump(m["ingredients"]), "__SHOP__": dump(shop), "__LDJSON__": dump(ld)}
many = {"__TITLE__": escape(seo.get("title", r["name"])), "__DESC__": escape(seo.get("description", r["name"])),
        "__NAME__": escape(r["name"])}
for k, v in once.items():
    if html.count(k) != 1:
        fail(f"{k} must appear exactly once in the template")
    html = html.replace(k, v)
for k, v in many.items():
    if k not in html:
        fail(f"{k} is missing from the template")
    html = html.replace(k, v)
open(out, "w", encoding="utf-8").write(html)
print("ok", len(html), "bytes,", sum(len(c["items"]) for c in cats), "dishes,", len(shop["branches"]), "branches")
