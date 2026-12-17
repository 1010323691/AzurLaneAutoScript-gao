import pytest

from module.dorm.placement import Move, Ship, floor_targets, next_move
from module.dorm.portraits import PortraitMatch, unique_match


def test_normal_uses_numbered_formations():
    formations = {('surface', 3): ['a'], ('surface', 1): ['b'],
                  ('submarine', 1): ['sub1'], ('submarine', 3): ['sub3']}
    targets = floor_targets('fleet1_mob_fleet2_boss', formations=formations, fleet_numbers=(3, 1))
    assert targets == {'a': 'rest', 'b': 'training'}


def test_sailing_frigates_follow_their_fleet_section():
    formations = {('surface', 1): ['frigate_a'], ('submarine', 1): ['frigate_b']}
    assert floor_targets('fleet1_all_fleet2_standby', formations=formations,
                         fleet_numbers=(1, 0)) == {'frigate_a': 'rest'}
    del formations[('surface', 1)]
    with pytest.raises(ValueError, match='Missing verified surface formation'):
        floor_targets('fleet1_all_fleet2_standby', formations=formations, fleet_numbers=(1, 0))


@pytest.mark.parametrize('key', [1, ('submarine', 1), ('unknown', 1)])
@pytest.mark.parametrize('numbers', [(1, 2), (2, 1)])
def test_unverified_fleet_type_stops_placement(key, numbers):
    with pytest.raises(ValueError, match='Missing verified surface formation'):
        floor_targets('fleet1_mob_fleet2_boss', formations={key: ['x'], ('surface', 2): ['b']},
                      fleet_numbers=numbers)


def test_standby_needs_no_surface_roster():
    assert floor_targets('fleet1_standby_fleet2_all', fleet_numbers=(1, 2),
                         formations={('submarine', 1): ['sub'], ('surface', 2): ['a']}) == {'a': 'rest'}


def test_stage_rows_follow_roles_not_index():
    assert floor_targets('fleet1_boss_fleet2_mob', sortie_rows=(['a'], ['b'])) == {
        'a': 'training', 'b': 'rest'}


def test_all_battles_on_second_fleet():
    targets = floor_targets('fleet1_standby_fleet2_all', sortie_rows=(['idle'], ['active']))
    assert targets == {'active': 'rest'}
    ships = [Ship('idle', 0, 'rest'), Ship('active', 150, 'training')]
    assert next_move(ships, targets, 1, 6) == Move('active', 'rest', 'idle')


def test_full_floors_swap_then_no_churn():
    targets = {'mob': 'rest', 'boss': 'training'}
    assert next_move([Ship('mob', 140, 'training'), Ship('boss', 0, 'rest')], targets, 1, 1) == (
        Move('mob', 'rest', 'boss'))
    assert next_move([Ship('mob', 140, 'rest'), Ship('boss', 0)], targets, 1, 1) == (
        Move('boss', 'training'))
    assert next_move([Ship('mob', 140, 'rest'), Ship('boss', 0, 'training')], targets, 1, 1) is None


@pytest.mark.parametrize('ships', [
    [], [Ship('a', 0), Ship('a', 150)], [Ship('a', 151)], [Ship('a', 0, 'unknown')],
    [Ship('a', 0, 'rest'), Ship('b', 0, 'rest')],
    [Ship('a', 100), Ship('manual', 150, 'rest', False)],
])
def test_reject_unsafe_snapshot(ships):
    with pytest.raises(ValueError):
        next_move(ships, {'a': 'rest'}, 1, 1)


def test_no_fallback_to_wrong_floor():
    with pytest.raises(ValueError):
        next_move([Ship('a', 100)], {'a': 'rest'}, 0, 6)


def test_identity_ambiguity():
    with pytest.raises(ValueError):
        floor_targets('fleet1_mob_fleet2_boss', sortie_rows=(['a'], ['a']))
    assert unique_match([PortraitMatch(.95, 1, 2), PortraitMatch(.91, 3, 4)]) is None
    assert unique_match([PortraitMatch(.71, 1, 2)]) is None
