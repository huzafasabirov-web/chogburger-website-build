"""Turn a spreadsheet (CSV) into a restaurant's menu.json.
Run:  python menu_from_csv.py <restaurant-folder> <menu.csv>

Columns (header row required, extra columns ignored):
  category, category_ru, category_en, emoji, name, name_ru, name_en, price, ingredients, ingredients_ru, ingredients_en
Only `category`, `name` and `price` are required. Empty _ru / _en cells reuse the main column.
Price is a number in so'm (spaces allowed). Leave price empty if the branch confirms it.
"""
import csv
import json
import os
import re
import shutil
import sqlite3
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
LANGS = ("uz", "ru", "en")


def pick(row, col, lg):
    value = (row.get(f"{col}_{lg}") or "").strip() if lg != "uz" else ""
    return value or (row.get(col) or "").strip()


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    folder = sys.argv[1]
    target = folder if os.path.isdir(folder) else os.path.join(BASE, "restaurants", folder)
    if not os.path.isdir(target):
        raise SystemExit(f"Restaurant folder not found: {folder}")
    cats, problems = {}, []
    with open(sys.argv[2], encoding="utf-8-sig", newline="") as f:
        head = f.readline()
        f.seek(0)
        delim = max([",", ";", "\t"], key=head.count)      # Excel in some regions saves with ; or tabs
        for n, row in enumerate(csv.DictReader(f, delimiter=delim), start=2):
            cname, iname = (row.get("category") or "").strip(), (row.get("name") or "").strip()
            if not cname and not iname:
                continue
            if not cname or not iname:
                problems.append(f"line {n}: category and name are both required")
                continue
            c = cats.setdefault(cname, {"key": f"c{len(cats)}", "emoji": (row.get("emoji") or "").strip() or "🍽",
                                        "names": {lg: pick(row, "category", lg) for lg in LANGS}, "items": []})
            digits = re.sub(r"\D", "", row.get("price") or "")
            item = {"name": {lg: pick(row, "name", lg) for lg in LANGS}, "price": int(digits) if digits else 0}
            ing = {lg: pick(row, "ingredients", lg) for lg in LANGS}
            if any(ing.values()):
                item["ing_text"] = ing
            if len(set(item["name"].values())) == 1:
                item["name"] = item["name"]["uz"]
            c["items"].append(item)
    if problems:
        raise SystemExit("Fix these rows first:\n  " + "\n  ".join(problems))
    if not cats:
        raise SystemExit("No dishes found. Check the header row and that the file is saved as CSV (UTF-8).")
    if len(cats) > 36 or any(len(c["items"]) > 36 for c in cats.values()):
        raise SystemExit("A menu can have at most 36 categories and 36 dishes per category.")
    path = os.path.join(target, "menu.json")
    if os.path.exists(path):
        shutil.copy(path, path + ".bak")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"categories": list(cats.values())}, f, ensure_ascii=False, indent=1)
    total = sum(len(c["items"]) for c in cats.values())
    db = os.path.join(target, "data", "orders.db")
    if os.path.exists(db):      # prices, sold-out flags and carts are stored by menu position, so reset them
        con = sqlite3.connect(db)
        for table in ("prices", "soldout", "carts"):
            con.execute(f"delete from {table}")
        con.commit()
        con.close()
        print("Note: price changes, sold-out flags and saved carts were reset because the menu changed.")
    print(f"✅ Wrote {path}: {len(cats)} categories, {total} dishes. Restart the bot to use it.")


if __name__ == "__main__":
    main()
