# -*- coding: utf-8 -*-
import os
import unittest

import module.config.server as server

server.set_server('jp')

from module.base.utils import load_image
from module.ui.assets import CAPSULE_RERUN_CHECK

HERE = os.path.dirname(__file__)


def image(name):
    return load_image(os.path.join(HERE, name))


class TestCapsuleRerun(unittest.TestCase):
    def test_capsule_rerun_page(self):
        # Real case: JP, login jumped to capsule rerun page after closing announcement, stuck 3 minutes
        self.assertTrue(CAPSULE_RERUN_CHECK.match(image('capsule_rerun_jp.png'), offset=(30, 30)))
        self.assertTrue(CAPSULE_RERUN_CHECK.appear_on(image('capsule_rerun_jp.png')))

    def test_other_page(self):
        self.assertFalse(CAPSULE_RERUN_CHECK.match(image('os_shop_exchange_jp.png'), offset=(30, 30)))

    def test_click_home(self):
        # Click the white HOME button on the upper-right
        x1, y1, x2, y2 = CAPSULE_RERUN_CHECK.button
        self.assertTrue(1200 < x1 < x2 < 1260)
        self.assertTrue(10 < y1 < y2 < 70)


if __name__ == '__main__':
    unittest.main()
