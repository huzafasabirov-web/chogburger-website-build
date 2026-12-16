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

## Redesign (2026-12-16, not live yet)
`website/template.html`, plus `slogan` and `pitch` in `restaurant.json` that `build.py` passes to the page. Menu, bot link format and API are unchanged.
- Logo: the owner's outline burger (white lines, yellow cheese, no background) next to the red "Cho‘g‘ Burger" wordmark
  with a white outline, redrawn as vector so it stays sharp. Fonts: Lilita One for the wordmark and the section titles,
  Vollkorn for the slogan and the owner's line, Rubik for everything else.
- Top of the page: logo, the slogan "Xaqiqiy cho‘g‘ taftini xis qil", the owner's line "4 yildan beri Andijonni to‘ydirib
  kelyapmiz…" (`pitch`, one list of sentences per language; the first sentence on its own line, the rest on a second line in the same white type), open/closed status,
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
- Fire: a bed of glowing coals under the bestsellers (see below) and a few sparks drawn on a canvas that rise from it,
  flicker and fade; the mouse pushes sparks aside and carries a faint warm light. The animation pauses when the top of
  the page is off screen or the tab is hidden. All motion stops for visitors who turn on "reduce motion".
- Interaction: buttons lift on hover and press on click, menu-bar links draw a yellow underline, dish cards lift and their
  + turns, added dishes fly to the cart as a small burger token, the count on a card pops, menu rows fade at the edge
  where more dishes are and can be dragged sideways with a mouse, "/" jumps to search, the loyalty card has a light that
  follows the pointer. Nothing fades in on scroll.
- Quantity in the dish window goes down to 0: for a new dish the add button is then off; for a dish being edited from the
  cart it becomes "Savatdan olib tashlash" and removes it.
- After a Telegram login the page waits for the account data before showing the stamps (no brief "0 stamps").
- Below the top section (the shop at night): the menu, the ordering steps and the branches are dark now, so the page
  reads as one place: outside wall, counter, street. Section titles are set large in Lilita One (the wordmark's face;
  it has no Cyrillic, so Russian titles fall back to heavy Rubik) with no small red label above and no yellow bar under. Menu: dark dish cards whose edges catch a warm light that follows the
  mouse along a row; prices in red, the + in yellow; the category bar is clear at the top of the menu and turns into a frosted strip
  once it sticks under the header. Ordering steps: three coals joined by a fuse that burns from 1 to 3 once when the
  steps come into view (vertical on phones). Branches: the brick wall and lamps again, one lamp over each branch,
  switching on when the section comes into view; "open now" is a small green light; the route button is yellow.
  With reduced motion the fuse and lamps are simply on.
- Day and night mode: a sun/moon button in the header (next to the languages). Night is the dark look above. Day: the
  top section and the branches show a red brick wall in daylight at full strength (lamps off, sparks softer), and the menu and steps sit on off-white cream with cream cards. The choice is remembered on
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
- Hero lines (the slogan "Xaqiqiy cho‘g‘ taftini xis qil" and the 4-year pitch) are set in Vollkorn 600, a sturdy
  warm serif with Cyrillic, so the ru version matches; lining figures. Loaded from Google Fonts with the others.
- Bestsellers in the top section: the dishes named in `"bestsellers"` in `restaurant.json` (exact menu names, up to 4,
  each with a drawing in the logo's style: `burger`, `big` or `non`; the build stops if a name is not in the menu).
  A card shows the drawing, name, ingredients, price and a yellow "Qo‘shish" button that turns into a − n + counter
  (down to 0); tapping the dish opens its window to take out ingredients. Desktop: a row across the bottom of the top
  section under the text and the loyalty card. Phones: they swipe sideways after the owner's line, followed by the big
  yellow "Buyurtma berish" button and the loyalty card. The cards sit on the coal bed (drawn in code: the crevices glow
  and drift, the hot cores pulse in turn; it stands still with "reduce motion"). Swap the drawings for real photos later.
- Colours: red for prices and the cart, yellow for the order and add buttons in both modes, coal orange only in the
  coal glow. Unbounded is no longer loaded.
- To go live: build `index.html` and upload only that file to `public_html`. The API files did not change.
