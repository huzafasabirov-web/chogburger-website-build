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

## Current state (2026-12-16)
- **Website: the redesign and the admin panel are live on chogburger.com** (uploaded 2026-12-16 around 19:52 UTC,
  00:52 in Andijan). Uploaded: `index.html`, `admin/index.html`, `api/_lib.php`, `api/bot.php`, `api/.htaccess`, and new
  `api/_site.php`, `api/content.php`, `api/site/` (`.htaccess`, `template.html`, `menu.json`, `restaurant.json`).
  `api/config.php` was not touched. Byte-exact copies of the replaced live files are in `backups/live-2026-12-16/`
  (PHP and `.htaccess` saved as `.txt`); the live menu and prices were identical to `menu.json` before the upload.
  Each file was uploaded beside the site in `api/site/` and renamed into place, so no visitor saw a half-written file
  (only `api/.htaccess` was written in place: the file server refuses renames onto `.htaccess`).
- **Bot: still v9** (not updated yet). Until the new bot from "Admin panel" below is installed, menu, price and hours
  changes made in the admin panel reach the website only, and the panel says so.
- Earlier launch (2026-12-15): bot v9 and the first new website, `"bot_v9": true`; replaced files in `backups/live-2026-12-15/`.

## Owner decisions still open
- `loyalty.redeem_min` (now 50 000): minimum order for using the 30 000 discount. Set 0 for no minimum.
  If you change any loyalty number, also add `'loyalty' => [...]` with the same numbers to `api/config.php`.
- Ingredient lists were guessed: please check them in `menu.json`.
- Prices changed with `/setprice` in the bot still don't update the website: fixed by the admin panel below,
  once the bot update from that section is installed.

## Redesign (live since 2026-12-16)
`website/template.html`, plus `slogan` and `pitch` in `restaurant.json` that `build.py` passes to the page. Menu, bot link format and API are unchanged.
- Logo: the owner's outline burger (white lines, yellow cheese, no background) next to the red "Cho‘g‘ Burger" wordmark
  with a white outline, redrawn as vector so it stays sharp. Wordmark font: Lilita One. Everything else is one
  family, Rubik (both cover Latin and Cyrillic).
- Top of the page: logo, the slogan "Xaqiqiy cho‘g‘ taftini xis qil", the owner's line "4 yildan beri Andijonni to‘ydirib
  kelyapmiz…" (`pitch`, one list of sentences per language; the first sentence on its own line, the rest on the next, both in the same type), open/closed status,
  two buttons (all left-aligned at every width; full-width buttons on phones), and the loyalty card beside them (below them on phones) with a "Qanday ishlaydi" panel that opens. Then hours/branches/cash, and a full-width strip of the menu
  category names that runs slowly. It is decoration only: it does not pause, has no links and cannot be selected
  (it stands still for "reduce motion").
- Menu: one row per category, like a menu board: on desktop the category name, dish count, starting price and arrows
  sit in a column on the left and the dishes scroll sideways on the right (swipe on phones). No dish pictures. The
  yellow chip in the category bar marks the section in view (a clicked chip lights at once and stays lit; hovering never
  changes it). When the chips don't fit (phones, narrow windows) they scroll sideways by swipe, mouse drag or the round
  arrows at the bar's edges, with a fade at the hidden side. On wide cards the + opens into "Qo‘shish" on hover.
- Wordmark outline: every "Cho‘g‘ Burger" wordmark (header, top section, footer, loyalty card) has a real white
  stroke instead of stacked offset shadows, so the edges stay smooth at any size and screen.
- Trademark: "Patentlangan brend" in the facts row, and in the footer "CHO‘G‘ savdo belgisi ... Guvohnoma № MGU 55979"
  (from `"trademark"` in `restaurant.json`; leave it empty to hide both). The certificate is a trademark registration
  (class 43), so the site says "patented brand", not "franchise".
- Wall: the top section is a dark brick wall like the shopfront banner, with three metal wall lamps (two on phones)
  washing it with warm light; they switch on in turn once the page loads. Drawn in code (vector bricks), no photos.
- Fire: slow drifting heat glow along the bottom of the top section and fine embers drawn on a canvas that rise, flicker
  and fade; the mouse pushes embers aside and carries a faint warm light. The animation pauses when the top of the page
  is off screen or the tab is hidden. All motion stops for visitors who turn on "reduce motion".
- Interaction: buttons lift on hover and press on click, menu-bar links draw a yellow underline, dish cards lift and their
  + turns, added dishes fly to the cart as a small burger token, the count on a card pops, menu rows fade at the edge
  where more dishes are and can be dragged sideways with a mouse, "/" jumps to search, the loyalty card has a light that
  follows the pointer. Nothing fades in on scroll.
- Quantity in the dish window goes down to 0: for a new dish the add button is then off; for a dish being edited from the
  cart it becomes "Savatdan olib tashlash" and removes it.
- After a Telegram login the page waits for the account data before showing the stamps (no brief "0 stamps").
- Below the top section (the shop at night): the menu, the ordering steps and the branches are dark now, so the page
  reads as one place: outside wall, counter, street. Section titles are set in Rubik 800 (the slogan's weight) with no
  small red label above and no yellow bar under. Menu: dark dish cards whose edges catch a warm light that follows the
  mouse along a row; prices in yellow; the category bar is clear at the top of the menu and turns into a frosted strip
  once it sticks under the header. Ordering steps: three coals joined by a fuse that burns from 1 to 3 once when the
  steps come into view (vertical on phones). Branches: the brick wall and lamps again, one lamp over each branch,
  switching on when the section comes into view; "open now" is a small green light; the route button is yellow.
  With reduced motion the fuse and lamps are simply on.
- Day and night mode: a sun/moon button in the header (next to the languages). Night is the dark look above. Day: the
  top section and the branches show a red brick wall in daylight at full strength (lamps off, embers softer, the main
  button turns yellow), and the menu and steps sit on off-white cream with cream cards. The choice is remembered on
  the device; until someone picks, the page follows the phone or computer's light/dark setting. The header stays dark
  in both. On screens under 375 px the small header wordmark hides (the burger icon stays) to make room for the button.
- Day mode lettering: the light text in the top section (slogan, owner's line, status, facts, menu strip, the
  "Qanday ishlaydi" rules and the outline button) has a thin dark outline so it reads on the red brick.
- Tagline "Cho‘g‘da tayyorlangan mazzali fast food" (ru/en translated), set bold in yellow: beside the logo in the
  header with a yellow accent bar on screens 1360 px and wider; on narrower screens a centered line at the top, above
  the section buttons.
- Night mode loyalty card: lamplit brushed gold with dark lettering (day mode keeps the dark card).
- Section buttons: a centered row under the header at the top of the page (Menyu, Qanday buyurtma berish, Filiallar,
  each with a small yellow icon; the loyalty link was taken out of the row and the header links). It scrolls away with the page; on desktop the
  header's own links fade in once the row is out of view, so the links never show twice.
- Type (franchise polish): one family across the page. The slogan is Rubik 800 in two lines under the logo; the owner's
  line is Rubik 500, both sentences alike and wrapped evenly; section titles Rubik 800; branch names and step numbers
  Rubik 700; the menu strip is upright Rubik 800 in alternating light and warm grey (no hollow outline letters); the
  footer slogan is upright. Only Lilita One (logo) and Rubik 400–800 are loaded from Google Fonts.
- Quieter details: at the top of the page the header and the centered section buttons form one dark block (the header's
  hairline and see-through glass come back once it sticks over the page); the section buttons have no ring; the gold
  card has no halo, only its shadow; the ordering-step coals cast a short shadow instead of a halo; the "open now"
  dots pulse a thin ring; secondary text is a warm grey that matches the cream tones; selected text is yellow and
  keyboard focus is yellow on dark surfaces.
- To go live: see "Admin panel" below. The API files changed with the admin panel.

## Admin panel (website live since 2026-12-16; bot update still to install)
chogburger.com/admin/ now edits the site as well as showing orders and sales. Same Telegram login: the owner
(`ADMIN_CHAT_ID`) and the admins of the branch staff groups get in. Three new tabs:
- **Menyu tahriri**: sections (rename in 3 languages, hide), dishes (name, price, "Bor / Tugagan" for sold out,
  translations, ingredients from the list), add a dish or a section, delete a dish (it moves to "O‘chirilgan taomlar"
  and can be brought back), and the ingredient list (names, "locked" ones customers can't take out).
- **Sayt sozlamalari**: slogan, the owner's line under the logo (per language), Google title and description,
  Instagram, each branch's name, phone, opening hours and delivery hours (or 24 hours / no delivery), and the four
  loyalty numbers.
- **Versiyalar**: every save is a numbered version with who saved it (bot changes say "Botdan"); any older version
  can be restored in one click.
"Saqlash va saytga chiqarish" checks the data, stores a new version and rebuilds `index.html` on the server at once
(the PHP builder is a line-for-line copy of `build.py` and gives the same file). Two admins saving at the same time
can't overwrite each other: the second gets "Boshqa admin hozirgina o‘zgartirdi".

How it fits together:
- The newest version lives in the website database (`cg_site_log`). Version 1 is made the first time the panel
  opens, from `api/site/restaurant.json` and `api/site/menu.json`; `api/site/template.html` is the page design.
  `api/site/` is closed to visitors.
- Dishes never change places, because website cart links and the bot find a dish by its position. So deleting
  hides a dish (`"hidden": true`), sold out is `"off": true`, and new dishes and sections go at the end.
  `build.py` passes both flags to the page: hidden dishes and empty sections don't show; sold-out dishes show
  greyed with "Hozir yo‘q" and can't be added (an old cart drops them).
- The loyalty numbers in the panel also drive the stamps on the website (`_lib.php` reads them); no need to
  copy them into `config.php` any more.
- Bot: every minute it fetches the newest menu and settings from `api/bot.php` (`kind: sync`) and uses them:
  prices, sold-out dishes, hidden dishes, hours, loyalty. A copy is kept in `data/site.json` for when the
  website is down. Staff commands now change the website too: `/soldout`, `/setprice`, `/sethours`,
  `/setdelivery` and `/additem` save a new version (shown as "Botdan" in Versiyalar), so the site and the bot
  always agree. The first time the bot reaches the website it copies what staff had already changed in
  Telegram (added dishes, prices, sold out, hours) to the website, once. If the website doesn't answer, the
  command says so and nothing is saved.
- Until the new bot is installed, the panel shows a yellow note at the top: menu, price and hours changes then only
  reach the website, not Telegram orders.

Deploy (needs the owner's go-ahead; back up `public_html/index.html` and `public_html/admin/index.html` first):
1. **Website**, Hostinger `public_html` (do not touch `api/config.php`). Done on 2026-12-16, see "Current state":
   - upload `api/_lib.php`, `api/_site.php`, `api/content.php`, `api/bot.php`, `api/.htaccess`
   - create `api/site/` and upload `api/site/.htaccess`, plus `template.html`, `menu.json`, `restaurant.json`
     (copies of `website/template.html`, `website/menu.json`, `website/restaurant.json`)
   - upload `admin/index.html`
   - build and upload `index.html` (`python build.py template.html menu.json index.html`), or open the admin panel,
     go to Menyu tahriri and save once: the server then writes `index.html` itself.
   - the server must be able to write `public_html/index.html` (it can on Hostinger).
2. **Bot**, Hetzner, as `botuser`:
   - copy `bot/logic.py`, `bot/bot.py`, `bot/texts.py`, `bot/test_logic.py` to `/opt/restaurant-bot/`
   - `cd /opt/restaurant-bot && SHOP_DIR=restaurants/chogburger python3 -m unittest test_logic.py`
   - `sudo systemctl restart restaurant-bot@chogburger`
   - the log should say "Connected to the website's admin panel; copied N staff changes to it." and the panel's
     yellow note turns into "Bot oxirgi marta … menyuni oldi".
   - `config.env` needs `SITE_URL` and `SITE_SECRET` (already set for logins).
3. From then on, change the menu in the admin panel. A new design (`template.html`) is uploaded to `api/site/`;
   the next save in the panel uses it.
