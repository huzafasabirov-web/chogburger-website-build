"""Run: python -m unittest test_logic.py  (needs a folder with restaurant.json + menu.json, see SHOP_DIR)."""
import json, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from logic import Shop

SHOP_DIR = os.environ.get("SHOP_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "website"))


class OldBot(Shop):
    """The v8 parser, to prove old bots still read new links."""
    def parse_payload(self, p):
        from logic import B36, MAX_QTY
        cart = {}
        body = p[1:].lower()
        for i in range(0, len(body) - 2, 3):
            ch = body[i:i + 3]
            if not all(c in B36 for c in ch) or not ch[2].isdigit():
                continue
            iid = f"{B36.index(ch[0])}-{B36.index(ch[1])}"
            if self.valid(iid.split(".")[0]):
                cart[iid] = min(MAX_QTY, cart.get(iid, 0) + int(ch[2]))
        return cart


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Shop(SHOP_DIR)
        cls.old = OldBot(SHOP_DIR)

    def test_plain(self):
        self.assertEqual(self.s.parse_payload("c102611"), {"1-0": 2, "6-1": 1})

    def test_split_qty(self):
        self.assertEqual(self.s.parse_payload("c109103"), {"1-0": 12})

    def test_mods(self):
        # Cho‘g‘ burger: bun, patty, cheese, pickle, lettuce, sauce -> remove cheese (c) and pickle (d)
        c = self.s.parse_payload("c101102_bcd")
        self.assertEqual(c, {"1-0": 1, "1-0.cd": 2})
        self.assertEqual(self.s.iname("1-0.cd", "en"), "Cho‘g‘ burger (−Cheese, −Pickles)")
        self.assertEqual(self.s.price("1-0.cd"), 33000)

    def test_old_bot_ignores_tail(self):
        self.assertEqual(self.old.parse_payload("c101102_bcd"), {"1-0": 3})
        self.assertEqual(self.old.parse_payload("c101_acd_ab"), {"1-0": 1})

    def test_bread_cannot_be_removed(self):
        self.assertEqual(self.s.parse_payload("c101_aa"), {"1-0": 1})       # 'a' = bun, fixed
        self.assertFalse(self.s.valid("1-0.a"))
        self.assertFalse(self.s.valid("1-0.abcdef"))
        self.assertFalse(self.s.valid("1-0.dc"))                              # must be sorted
        self.assertTrue(self.s.valid("1-0.bcdef"))

    def test_bad_input(self):
        for p in ["", "x", "c", "czz9", "c1", "c10", "c-0-", "c101_", "c101__", "c101_z", "c101_zzz", "L" + "a" * 32]:
            self.s.parse_payload(p)                                          # never raises
        self.assertEqual(self.s.parse_payload("czz9"), {})
        self.assertEqual(self.s.parse_payload("c101_zb"), {"1-0": 1})

    def test_loyalty(self):
        day = 86400
        t0 = 1765000000
        done = lambda total, t, disc=0, st="done": (st, json.dumps({"total": total, "discount": disc}), t)
        rows = [done(60000, t0), done(70000, t0 + 3600), done(40000, t0 + day), done(50000, t0 + 2 * day)]
        st = self.s.loyalty_state(rows)
        self.assertEqual((st["stamps"], st["ready"]), (2, False))            # 1 per day, 40 000 is too small
        rows += [done(55000, t0 + k * day) for k in range(3, 6)]
        st = self.s.loyalty_state(rows)
        self.assertEqual((st["stamps"], st["ready"]), (5, True))
        self.assertEqual(self.s.discount_for(rows, 49000), 0)                # redeem_min 50 000
        self.assertEqual(self.s.discount_for(rows, 66000), 30000)
        rows.append(done(36000, t0 + 7 * day, disc=30000, st="new"))         # discount in use
        self.assertEqual(self.s.loyalty_state(rows)["stamps"], 0)
        self.assertEqual(self.s.discount_for(rows, 66000), 0)
        rows[-1] = done(36000, t0 + 7 * day, disc=30000, st="rejected")      # rejected: stamps come back
        self.assertTrue(self.s.loyalty_state(rows)["ready"])

    def test_staff_text(self):
        o = {"id": 7, "branch": "piyozpaya", "type": "p", "name": "A", "phone": "+998900000000",
             "lines": [[self.s.iname("1-0.cd", "uz"), 2, 33000]], "total": 36000, "discount": 30000}
        txt = self.s.staff_text(o)
        self.assertIn("−Pishloq", txt)
        self.assertIn("−30 000", txt)


    def test_admin_panel_flags(self):
        """Menu from the website's admin panel: hidden dishes and sections drop out, sold-out ones stay listed."""
        cfg = json.load(open(os.path.join(SHOP_DIR, "restaurant.json"), encoding="utf-8"))
        menu = json.load(open(os.path.join(SHOP_DIR, "menu.json"), encoding="utf-8"))
        menu["categories"][0]["items"][1]["hidden"] = True
        menu["categories"][0]["items"][2]["off"] = True
        menu["categories"][4]["hidden"] = True
        s = Shop(SHOP_DIR, cfg, menu)
        self.assertFalse(s.valid("0-1"))
        self.assertFalse(s.valid("4-0"))
        self.assertTrue(s.valid("0-2"))
        self.assertEqual(s.off_items(), {"0-2"})
        self.assertNotIn(4, s.menu_cats())
        self.assertEqual(s.menu_items(0)[:2], [0, 2])
        self.assertEqual(s.parse_payload("c012002"), {"0-0": 2})
        self.assertNotIn("0-1", [i for i, _ in s.all_items()])


if __name__ == "__main__":
    unittest.main()
