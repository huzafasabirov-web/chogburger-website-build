"""Create a new restaurant folder from a few questions.
Run:  python new_restaurant.py
"""
import json
import os
import re
import shutil

BASE = os.path.dirname(os.path.abspath(__file__))


def ask(question, default=""):
    suffix = f" [{default}]" if default else ""
    answer = input(f"{question}{suffix}: ").strip()
    return answer or default


def slug(text):
    return re.sub(r"[^a-z0-9]+", "", text.lower()) or "restaurant"


def main():
    print("\n=== New restaurant ===\n")
    name = ask("Restaurant name (as customers should see it)")
    while not name:
        name = ask("Restaurant name (required)")
    folder = slug(ask("Folder name (letters and numbers only)", slug(name)))
    target = os.path.join(BASE, "restaurants", folder)
    if os.path.exists(target):
        raise SystemExit(f"restaurants/{folder} already exists. Choose another folder name.")
    langs = [x.strip() for x in ask("Languages (uz, ru, en — comma separated)", "uz,ru,en").split(",") if x.strip()]
    staff_lang = ask("Language for staff messages", langs[0])
    emoji = ask("Emoji for the restaurant", "🍽")
    cc = ask("Phone country code", "998")
    tz = ask("Time zone", "Asia/Tashkent")
    fee_raw = ask("Delivery fee in so'm (blank = branch confirms, 0 = free)", "")
    fee = int(re.sub(r"\D", "", fee_raw)) if fee_raw.strip() else None

    branches, used = [], set()
    count_raw = re.sub(r"\D", "", ask("How many branches", "1"))
    count = max(1, int(count_raw or 1))
    for n in range(1, count + 1):
        print(f"\n-- Branch {n} --")
        bname = ask("Branch name")
        while not bname:
            bname = ask("Branch name (required)")
        key = slug(bname) if count > 1 else "main"
        key = re.sub(r"[^a-z0-9_]", "", key) or f"branch{n}"
        if key in used:
            key = f"{key}{n}"
        used.add(key)
        phone = ask("Branch phone (for customers to call)")
        while not phone:
            phone = ask("Branch phone (required)")
        hours = ask("Opening hours (HH:MM-HH:MM, may pass midnight)", "10:00-22:00")
        dh = ask("Delivery hours (blank = no delivery at this branch)", "")
        b = {"key": key, "name": bname, "phone": phone, "hours": hours}
        if dh:
            b["delivery_hours"] = dh
        branches.append(b)

    os.makedirs(target)
    cfg = {"name": name, "emoji": emoji, "languages": langs, "staff_language": staff_lang, "timezone": tz,
           "country_code": cc, "delivery_fee": fee, "branches": branches}
    with open(os.path.join(target, "restaurant.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    shutil.copy(os.path.join(BASE, "templates", "menu.example.json"), os.path.join(target, "menu.json"))
    env = ["# Paste values after the = sign (no quotes, no spaces).",
           "# Token: Telegram -> @BotFather -> /mybots -> the restaurant's bot -> API Token",
           "BOT_TOKEN=PASTE_TOKEN_HERE",
           "# Staff group IDs: send /chatid inside each staff group. Use 0 until you have them."]
    env += [f"STAFF_{b['key'].upper()}=0" for b in branches]
    env += ["# Optional: your own Telegram user ID to receive error alerts. 0 = off.", "ADMIN_CHAT_ID=0"]
    with open(os.path.join(target, "config.env"), "w", encoding="utf-8") as f:
        f.write("\n".join(env) + "\n")

    print(f"\n✅ Created restaurants/{folder}/")
    print("Next steps:")
    print(f"  1. Replace the sample menu: put the real dishes in a spreadsheet (see templates/menu.example.csv),")
    print(f"     save it as CSV and run:  python menu_from_csv.py {folder} your-menu.csv")
    print(f"  2. Create the restaurant's bot in @BotFather and paste the token into restaurants/{folder}/config.env")
    print(f"  3. Make a staff group per branch, add the bot, send /chatid, put the IDs in config.env")
    print(f"  4. Start it:  python bot.py restaurants/{folder}   (or start.bat {folder})")


if __name__ == "__main__":
    main()
