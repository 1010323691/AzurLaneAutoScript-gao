# -*- coding: utf-8 -*-
import unittest

import module.config.server as server

server.set_server('jp')

# Import campaign modules first: importing module.os.map alone fails on adbutils' pkg_resources in .venv
from module.campaign.campaign_base import CampaignBase  # noqa: F401
from module.config.config import TaskEnd
from module.os.tasks.abyssal import OpsiAbyssal


class FakeConfig:
    OpsiGeneral_UseLogger = True

    def __init__(self, calls):
        self.calls = calls

    def task_delay(self, **kwargs):
        self.calls.append(('task_delay', kwargs))

    def task_stop(self):
        self.calls.append(('task_stop',))
        raise TaskEnd

    def temporary(self, **kwargs):
        import contextlib
        return contextlib.suppress()

    def override(self, **kwargs):
        pass


class FakeAbyssal(OpsiAbyssal):
    def __init__(self, cleared):
        self.calls = []
        self.config = FakeConfig(self.calls)
        self.cleared = cleared

    def cl1_ap_preserve(self):
        pass

    def storage_get_next_item(self, *args, **kwargs):
        return True

    def zone_init(self, *args, **kwargs):
        self.calls.append(('zone_init',))

    def run_abyssal(self):
        self.calls.append(('run_abyssal',))
        return self.cleared

    def map_exit(self):
        self.calls.append(('map_exit',))

    def fleet_repair(self, revert=True):
        self.calls.append(('fleet_repair', revert))


class TestAbyssalExhausted(unittest.TestCase):
    def test_exhausted_delay_instead_of_takeover(self):
        task = FakeAbyssal(cleared=False)
        with self.assertRaises(TaskEnd):
            task.clear_abyssal()
        names = [c[0] for c in task.calls]
        self.assertEqual(names, ['zone_init', 'run_abyssal', 'map_exit', 'zone_init',
                                 'fleet_repair', 'task_delay', 'task_stop'])
        self.assertIn(('fleet_repair', False), task.calls)
        self.assertIn(('task_delay', {'server_update': True}), task.calls)

    def test_cleared_repair_and_continue(self):
        task = FakeAbyssal(cleared=True)
        task.clear_abyssal()
        names = [c[0] for c in task.calls]
        self.assertEqual(names, ['zone_init', 'run_abyssal', 'fleet_repair'])


if __name__ == '__main__':
    unittest.main()
