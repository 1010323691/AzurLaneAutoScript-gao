"""Exercise ship observations through the real config writer, without a device."""
import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest

from module.campaign import sortie_status as status
from module.combat.emotion import Emotion
from module.combat.emotion_sync import emotion_apply
from module.combat.ship_mood import ShipMood, descriptor, match_members
from module.config.config import AzurLaneConfig

NAME = 'zz_test_ship_mood'
ALL = 'fleet1_standby_fleet2_all'
SPLIT = 'fleet1_mob_fleet2_boss'


@pytest.fixture()
def account(tmp_path, monkeypatch):
    monkeypatch.setattr(status, 'STATUS_FOLDER', str(tmp_path))
    path = Path('config') / (NAME + '.json')
    flag = path.with_suffix('.dorm.ini')
    data = json.loads(Path('config/template.json').read_text())
    for task, order in [('Event2', ALL), ('EventSp', SPLIT), ('Main', SPLIT)]:
        data[task]['Fleet'].update(Fleet1=1, Fleet2=2, FleetOrder=order)
        data[task]['Scheduler']['Enable'] = True
        data[task]['Emotion']['Mode'] = 'calculate'
    path.write_text(json.dumps(data))
    flag.touch()
    try:
        yield lambda task: AzurLaneConfig(NAME, task=task)
    finally:
        flag.unlink()
        path.unlink()


def face(n):
    return np.random.default_rng(n).integers(0, 256, (80, 80, 3), dtype=np.uint8)


def observe(c, rows):
    e = Emotion(c)
    refs, readings, targets, result = {}, {}, {}, {}
    for slot, ships in rows.items():
        tab = 'training' if slot == 2 and c.task.command == 'EventSp' else 'rest'
        for i, (identity, value) in enumerate(ships):
            key = f'{slot}-{i+1}'
            refs[key] = face(identity)
            targets[key] = tab
            readings[key] = (value, 50 if tab == 'rest' else 40)
            result[tab] = min(result.get(tab, (151, 0)), readings[key])
    e.ship_mood = ShipMood(c, refs, readings, targets)
    assert emotion_apply(e, result, placed=True)
    return e


def test_swapped_reordered_and_unrelated(account):
    observe(account('EventSp'), {1: [(1, 84), (2, 80)], 2: [(3, 120)]})
    original = account('Main').data
    e = observe(account('Event2'), {2: [(2, 62), (1, 88)]})
    assert e.fleet_2.shared_slots() == []
    e.reduce(2)
    data = account('EventSp').data
    assert data['EventSp']['Emotion']['Fleet1Value'] == 60
    assert data['EventSp']['Emotion']['Fleet2Value'] == 120
    assert data['Event2']['Emotion']['Fleet2Value'] == 60
    assert data['Event2']['Emotion']['Fleet1Record'] == original['Event2']['Emotion']['Fleet1Record']
    assert data['Main']['Emotion'] == original['Main']['Emotion']
    snapshot = status.status_read(NAME)
    g, = status.build_groups(data, snapshot, 'Event2')
    assert g['dorm'] is None and not g['dorm_mismatch'] and not g['conflict']
    assert g['fleets'][0]['placement'] == 'Standby' and g['fleets'][0]['value'] is None
    assert g['fleets'][1]['role'] == 'all' and g['fleets'][1]['count'] == 2
    assert g['fleets'][1]['placement'] == 'Rest'
    assert g['fleets'][1]['value'] == 60 and g['fleets'][1]['fighting']
    g, = status.build_groups(data, snapshot, 'EventSp')
    assert [f['role'] for f in g['fleets']] == ['mob', 'boss']
    assert g['synced'] is None and all(f['value'] is None for f in g['fleets'])
    data['Event2']['Campaign']['Name'] = 'B2'
    assert status.build_groups(data, snapshot)[0]['synced'] is None


def test_partial_overlap_only_updates_matched_ship(account):
    observe(account('EventSp'), {1: [(1, 84), (2, 80)], 2: [(3, 120)]})
    e = observe(account('Event2'), {2: [(2, 99), (4, 50)]})
    e.reduce(2)
    old = status.status_read(NAME)[status.SHIP_MOOD]['rosters']['EventSp']
    assert old['observed'] == {'1-2': [97, 50, 'rest']}
    assert account('EventSp').Emotion_Fleet1Value == 80
    assert account('EventSp').Emotion_Fleet2Value == 120


def test_alias_or_missing_is_not_a_match():
    t = descriptor(face(5))
    assert match_members({'a': t}, {'b': t, 'c': t}) == {}
    assert match_members({'a': t, 'b': t}, {'c': t}) == {}
    assert not match_members({'a': t}, {'b': descriptor(face(8))})


def test_lowest_changes_while_recovering(account):
    e = observe(account('Event2'), {2: [(1, 60), (2, 61)]})
    mood = e.ship_mood
    mood.ships['2-1'] = (60, 60, 'rest')
    mood.advance(mood.at + timedelta(minutes=12))
    assert mood.minimum(mood.keys(2)) == (71, 50, 'rest')


def test_config_change_invalidates_sharing(account):
    observe(account('EventSp'), {1: [(1, 84)], 2: [(3, 120)]})
    account('EventSp').cross_set('EventSp.Fleet.Fleet1', 3)
    e = observe(account('Event2'), {2: [(1, 47)]})
    assert not e.ship_mood.shared
    assert account('EventSp').Emotion_Fleet1Value == 84


def test_waiting_after_switch_does_not_inherit_other_floor(account):
    observe(account('Event2'), {2: [(1, 85)]})
    observe(account('EventSp'), {1: [(1, 72)], 2: [(3, 41)]})
    data = account('EventSp').data
    snapshot = status.status_read(NAME)
    g, = status.build_groups(data, snapshot)
    assert g['tasks'][0]['task'] == 'EventSp'
    assert [f['placement'] for f in g['fleets']] == ['Rest', 'Training']
    assert status.build_groups(data, snapshot, 'Event2')[0]['synced'] is None
    assert data['Event2']['Emotion']['Fleet2Value'] == 72
    assert data['Event2']['Emotion']['Fleet2Recover'] == 'dormitory_floor_2'


def test_live_change_invalidates_shared_target_before_next_battle(account):
    observe(account('EventSp'), {1: [(1, 84)], 2: [(3, 120)]})
    e = observe(account('Event2'), {2: [(1, 65)]})
    assert account('EventSp').Emotion_Fleet1Value == 65
    account('EventSp').cross_set('EventSp.Fleet.Fleet1', 3)
    e.reduce(2)
    assert account('EventSp').Emotion_Fleet1Value == 65
    assert 'EventSp' not in status.status_read(NAME)[status.SHIP_MOOD]['rosters']


def test_role_change_only_applies_next_sortie(account):
    e = observe(account('Event2'), {2: [(1, 65)]})
    status.status_update(e.config, reset=True, state='map', order=ALL, battle=0)
    e.reduce(2)
    account('Event2').cross_set('Event2.Fleet.FleetOrder', 'fleet1_all_fleet2_standby')
    data = account('Event2').data
    snapshot = status.status_read(NAME)
    g, = status.build_groups(data, snapshot, 'Event2')
    assert g['fleets'][1]['role'] == 'all' and g['fleets'][1]['fighting']
    assert g['fleets'][1]['placement'] == 'Rest'
    snapshot['Event2']['state'] = 'end'
    g, = status.build_groups(data, snapshot, 'Event2')
    assert g['fleets'][1]['role'] == 'standby' and g['synced'] is None
