# -*- coding: utf-8 -*-
import unittest

import module.config.server as server

server.set_server('jp')

from module.os_shop.shop import OSShop


class FakeButton:
    def __init__(self, name):
        self.name = name


class FakeDevice:
    def __init__(self, shop):
        self.shop = shop
        self.clicked = []

    def screenshot(self):
        self.shop.screens += 1
        if self.shop.screens > 200:
            raise AssertionError('Endless loop')

    def click(self, button, control_check=True):
        self.clicked.append(button.name)
        self.shop.on_click(button.name)


class FakeShop(OSShop):
    """
    Pages: 'shop' (PORT_SUPPLY_CHECK), 'popup' (SHOP_BUY_CONFIRM), 'items' (GET_ITEMS).
    Clicking the item opens popup, clicking confirm goes to items if `buyable`, else back to shop.
    """

    def __init__(self, buyable):
        self.device = FakeDevice(self)
        self.interval_timer = {}
        self.buyable = buyable
        self.page = 'shop'
        self.screens = 0

    def on_click(self, name):
        if self.page == 'shop' and name == 'ITEM':
            self.page = 'popup'
        elif self.page == 'popup' and name == 'SHOP_BUY_CONFIRM':
            self.page = 'items' if self.buyable else 'shop'
        elif self.page == 'items' and name == 'GET_ITEMS':
            self.page = 'shop'

    def appear(self, button, offset=0, interval=0, similarity=0.85, threshold=10):
        return {
            'PORT_SUPPLY_CHECK': 'shop',
            'SHOP_BUY_CONFIRM': 'popup',
        }.get(button.name) == self.page

    def handle_map_get_items(self, interval=2, drop=None):
        if self.page == 'items':
            self.device.click(FakeButton('GET_ITEMS'))
            return True
        return False

    def handle_popup_confirm(self, name=''):
        return False


class TestOsShopGiveUp(unittest.TestCase):
    def test_not_received_give_up(self):
        # Real case: JP, OrdnanceTestingReportT3, exchange closes popup but nothing received
        shop = FakeShop(buyable=False)
        self.assertFalse(shop.os_shop_buy_execute(FakeButton('ITEM')))
        self.assertEqual(shop.page, 'shop')
        clicked = shop.device.clicked
        self.assertEqual(clicked.count('SHOP_BUY_CONFIRM'), OSShop.SHOP_BUY_CONFIRM_RETRY)
        # Below GameTooManyClickError: 12 clicks in 15
        self.assertLess(len(clicked), 12)

    def test_bought(self):
        shop = FakeShop(buyable=True)
        self.assertTrue(shop.os_shop_buy_execute(FakeButton('ITEM')))
        self.assertEqual(shop.device.clicked, ['ITEM', 'SHOP_BUY_CONFIRM', 'GET_ITEMS'])
        self.assertEqual(shop.page, 'shop')


if __name__ == '__main__':
    unittest.main()
