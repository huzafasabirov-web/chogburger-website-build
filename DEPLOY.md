# Cho‘g‘ Burger: new website and bot v9, deploy notes

## What changed
- **website/template.html**: new premium design. Loyalty card at the top, ingredient picking per dish,
  a spinning dish illustration that updates as ingredients are removed, a working cart (add, change quantity,
  remove, edit a line, kept after reload), menu search, live open/closed status per branch.
  Login, account, order history, three languages, hours checks, cash-only notes and the 64-character
  link limit all still work. Fits phones from 360 px, no sideways scrolling, dish sheet fits 100dvh.
- **website/build.py**: also reads `restaurant.json`, so the same template works for any restaurant.
  `python build.py template.html menu.json index.html`
- **website/restaurant.json**: added `bot_username`, `instagram`, `site_url`, `seo`, map pins, `loyalty`
  and `remove_ingredients`. **website/menu.json**: breads and drink bases have `"fixed": true` (can't be removed).
- **website/api**: `bot.php` stores the order's `discount`; `me.php` returns `loyalty` (stamps);
  `_lib.php` has the stamp rule. `config.php` is unchanged.
- **bot (v9)**: `logic.py`, `bot.py`, `texts.py`. Reads removed ingredients from the website link and prints
  them for the kitchen ("Cho‘g‘ burger (−Pishloq)"), applies the loyalty discount, tells the customer
  when they get a stamp. Tests: `test_logic.py`.

## Link format (backwards compatible)
`c` + 3 chars per line as before, then optional `_<group letter><removed ingredient letters>`.
Example `c102021601_acd`: 2 × Cho‘g‘ burger without cheese and pickles, 1 × Hot Dog Kanada, 1 × Shokoladli kofe.
Old bots skip the tail, so nothing breaks, but they ignore the removed ingredients.

## Order of deployment
1. **Bot first** (on the Hetzner server, as `botuser`):
   - copy `bot/logic.py`, `bot/bot.py`, `bot/texts.py`, `bot/test_logic.py` to `/opt/restaurant-bot/`
   - copy `website/restaurant.json` and `website/menu.json` to `/opt/restaurant-bot/restaurants/chogburger/`
   - `cd /opt/restaurant-bot && SHOP_DIR=restaurants/chogburger python3 -m unittest test_logic.py`
   - `sudo systemctl restart restaurant-bot@chogburger`
   - check: open `https://t.me/chogburgerbot?start=c101_bcd`. The cart must show
     "Cho‘g‘ burger (−Pishloq, −Tuzlangan bodring)". If you only get the welcome screen, the old bot is still running.
   - `config.env` still needs `SITE_URL`, `SITE_SECRET` and `ADMIN_CHAT_ID` (see the brief, section 8).
2. **Website** (Hostinger, `public_html`): upload `index.html`, `api/_lib.php`, `api/me.php`, `api/bot.php`.
   Do not overwrite `api/config.php`.

## Current state (2026-12-15)
Bot v9 is installed and the website is **live on chogburger.com with `"bot_v9": true`**: ingredient picking and
the loyalty card are on. The files replaced at launch are in `backups/live-2026-12-15/`.

## Owner decisions still open
- `loyalty.redeem_min` (now 50 000): minimum order for using the 30 000 discount. Set 0 for no minimum.
  If you change any loyalty number, also add `'loyalty' => [...]` with the same numbers to `api/config.php`.
- Ingredient lists were guessed: please check them in `menu.json`.
- Prices changed with `/setprice` in the bot still don't update the website: edit `menu.json` and rebuild.

## Premium redesign (2026-12-16, not live yet)
`website/template.html` only; menu, bot link format, API and tests are unchanged.
- Look: dark charcoal stage, warm bone-paper menu, one ember accent, gold hairlines, film grain.
  Fonts: Playfair Display, Inter and JetBrains Mono (all three have Cyrillic).
- Hero: the dish drawing turns on a stage and cycles through four signature dishes; the card under it opens the dish.
- Every menu card has its own drawn dish image, rendered once in the browser (no photos needed).
- The loyalty card has its own section ("Sodiqlik" in the menu bar) as a black-and-gold card.
- Emoji are gone from the interface (section tabs, cart and account messages).
- To go live: build `index.html` and upload only that file to `public_html`. The API files did not change.
