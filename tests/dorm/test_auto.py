from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from module.config.config import TaskEnd
from module.dorm.auto import before_sortie, enabled, surface_roster, template


def dialog():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[206:338, 140:180] = template('surface')
    frame[428:516, 138:181] = template('sub')
    rng = np.random.default_rng(42)
    for x, y in [(432, 179), (535, 179), (432, 293), (605, 428)]:
        frame[y:y+80, x-40:x+40] = rng.integers(0, 256, (80, 80, 3), dtype=np.uint8)
    return frame


@pytest.mark.parametrize('dedicated', [True, False])
def test_surface_sections_only(dedicated):
    image = dialog()
    order = 'fleet1_boss_fleet2_mob'
    targets, refs = surface_roster(image, order, (3, 1), dedicated)
    assert targets == {'1-1': 'training', '1-2': 'training', '2-1': 'rest'}
    assert np.array_equal(refs['2-1'], image[293:373, 392:472])
    image[428:508, 565:645] = refs['1-1']
    with pytest.raises(ValueError, match='overlap'):
        surface_roster(image, order, (3, 1), dedicated)
    image[206:338, 140:180] = 0
    with pytest.raises(ValueError, match='sections'):
        surface_roster(image, order, (3, 1), dedicated)


def test_account_opt_in(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr('module.config.server.server', 'jp')
    cfg = SimpleNamespace(task=SimpleNamespace(command='Main'), config_name='test')
    assert not enabled(cfg)
    (tmp_path / 'config').mkdir()
    (tmp_path / 'config/test.dorm.ini').touch()
    assert enabled(cfg)
    cfg.config_name = 'other'
    assert not enabled(cfg)


def test_failed_probe_cannot_start_sortie():
    c = Mock()
    c.is_in_map.return_value = False
    c.config.task_stop.side_effect = TaskEnd
    c.enter_map.side_effect = ValueError('Bad screenshot')
    with pytest.raises(TaskEnd):
        before_sortie(c)
    c.config.task_delay.assert_called_once_with(minute=10)
    assert c.dorm_probe is False
    c.run.assert_not_called()


def test_tagged_vacancy_on_dedicated_row():
    frame = dialog()
    frame[195:237, 515:556] = template('vacant')
    targets, refs = surface_roster(frame, 'fleet1_mob_fleet2_boss', (1, 2), True)
    assert set(targets) == set(refs) == {'1-1', '2-1'}


def test_picker_budget_preserves_other_clicks(monkeypatch):
    from collections import deque

    from module.device.device import Device
    from module.dorm.auto import DormPlacement

    device = object.__new__(Device)
    device.click_record = deque(['DORM_SLOT'] + ['DORM_SCROLL'] * 8, maxlen=15)
    device.config = SimpleNamespace(Emulator_ControlMethod='MaaTouch')
    device.swipe_maatouch = Mock()
    device.stuck_record_clear = Mock()
    device.sleep = Mock()
    device.screenshot = Mock()
    picker = SimpleNamespace(device=device, refs={'2-4': None}, picker=lambda image: True)
    monkeypatch.setattr('module.dorm.auto.match_picker', lambda *args, **kwargs: None)
    with pytest.raises(ValueError, match='Ship 2-4 not found'):
        DormPlacement.choose(picker, '2-4')
    assert device.swipe_maatouch.call_count == 12
    assert 'DORM_SLOT' in device.click_record
