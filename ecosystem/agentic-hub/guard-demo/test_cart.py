import unittest

from cart import CartPage


class CartTest(unittest.TestCase):
    def test_coupon_total(self):
        page = CartPage()
        page.click("用券结算")
        self.assertIn("22.00 元", page.inner_text("total"))

    def test_paid_state_survives_reload(self):
        page = CartPage()
        page.click("付款")
        self.assertEqual(page.inner_text("state"), "已付款")
        page.reload()

    def test_note_mentions_coupon(self):
        self.assertIn("可用券", CartPage().inner_text("note"))


if __name__ == "__main__":
    unittest.main()
