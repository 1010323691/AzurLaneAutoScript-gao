"""Optional replay of local, private JP captures. Never sends device input."""
from pathlib import Path

import cv2
import pytest

from module.dorm.portraits import match_floor, match_picker, sortie_portraits

CAPTURES = Path('log/dorm1217')


def read(frame):
    image = cv2.imread(str(CAPTURES / f'{frame}.png'))
    assert image is not None, frame
    return image


@pytest.fixture(scope='module')
def refs():
    if not (CAPTURES / 'd3.png').exists():
        pytest.skip('Private JP replay unavailable')
    return sortie_portraits(read('d3'), 2)


@pytest.mark.parametrize('frame,count', [
    ('beforeRest', 1), ('r1', 2), ('r2', 3), ('r3', 3), ('r3final', 4),
    ('r4', 5), ('r5final', 6), ('repeat1', 6), ('repeat2', 6),
])
def test_floor_progress(refs, frame, count):
    hits = match_floor(read(frame), refs)
    assert [hits[k][0] for k in sorted(hits)] == [0, 3, 5, 2, 1, 4][:count]


@pytest.mark.parametrize('frame,index,x,y', [
    ('r1c', 3, 987, 573), ('r2c', 5, 977, 277), ('r3fix', 2, 817, 382),
    ('r4c', 1, 663, 388), ('r5finalc', 4, 489, 442),
])
def test_picker_position(refs, frame, index, x, y):
    hit = match_picker(read(frame), refs[index])
    assert hit and abs(hit.x - x) < 15 and abs(hit.y - y) < 15


def test_missing_on_first_page(refs):
    assert match_picker(read('r5c'), refs[4]) is None


@pytest.mark.parametrize('round_no,index', [(1, 5), (2, 3), (3, 4)])
def test_same_number_frigate(round_no, index):
    from module.dorm.auto import score, surface_roster
    if not (CAPTURES / 'f3.png').exists():
        pytest.skip('Private 12-4 replay unavailable')
    formation = read(f'f{round_no}')[:, :, ::-1].copy()
    targets, portraits = surface_roster(formation, 'fleet1_all_fleet2_standby', (1, 2), False)
    assert len(targets) == len(portraits) == 6
    picker = read(f'p{round_no}s')[:, :, ::-1].copy()
    hit = match_picker(picker, portraits[f'1-{index + 1}'], strict=True)
    assert hit and not (250 < hit.x < 400 and hit.y > 350)
    chosen = read(f't{round_no}')[:, :, ::-1].copy()
    assert score(chosen, 'selected', (hit.x - 70, hit.y - 55, hit.x + 70, hit.y + 80)) > .76
    assert score(chosen, 'selected', (250, 390, 400, 544)) < .7


def test_sp_partial_fleet():
    from module.dorm.auto import surface_roster
    root = CAPTURES.parent / 'event_20261216'
    if not (root / 'spteam.png').exists():
        pytest.skip('Private SP replay unavailable')
    image = cv2.imread(str(root / 'spteams.png'))[:, :, ::-1].copy()
    empty = cv2.imread(str(root / 'spteam.png'))[:, :, ::-1]
    for y in (179, 293):
        for x in (432, 535, 637, 748, 851, 953):
            partial = image.copy()
            partial[y:y+80, x-40:x+40] = empty[y:y+80, x-40:x+40]
            targets, _ = surface_roster(partial, 'fleet1_mob_fleet2_boss', (1, 2), True)
            assert len(targets) == 11


def test_cross_stage_membership():
    from module.combat.ship_mood import descriptor, match_members
    from module.dorm.auto import surface_roster
    sp = CAPTURES.parent / 'event_20261216/spteams.png'
    if not sp.exists() or not (CAPTURES / 'd3.png').exists() or not (CAPTURES / 'f1.png').exists():
        pytest.skip('Private formation replay unavailable')

    def members(img, order, dedicated=True):
        _, faces = surface_roster(img[:, :, ::-1].copy(), order, (1, 2), dedicated)
        return {k: descriptor(im) for k, im in faces.items()}

    order = 'fleet1_mob_fleet2_boss'
    event = members(read('d3'), 'fleet1_standby_fleet2_all')
    daily = members(cv2.imread(str(sp)), order)
    main = members(read('f1'), order, False)
    assert match_members(daily, event) == {f'1-{k}': f'2-{v}' for k, v in enumerate([2, 3, 1, 4, 5, 6], 1)}
    assert match_members(main, event) == {'1-1': '2-1', '2-1': '2-2', '2-2': '2-3'}


def test_sp_training_resident_already_present():
    root = CAPTURES.parent / 'sp1218'
    if not (root / '02_match_floor.png').exists():
        pytest.skip('Private SP dorm replay unavailable')
    team = cv2.imread(str(root / '00_surface_roster.png'))
    floor = cv2.imread(str(root / '02_match_floor.png'))
    hits = match_floor(floor, sortie_portraits(team, 2), strict=True)
    assert {slot: index for slot, (index, _) in hits.items()} == {0: 0, 2: 1, 3: 2, 4: 3}


def test_sp_large_picker_portrait():
    root = CAPTURES.parent / 'sp1218'
    if not (root / '04_match_picker.png').exists():
        pytest.skip('Private SP picker replay unavailable')
    team = cv2.imread(str(root / '00_surface_roster.png'))
    picker = cv2.imread(str(root / '04_match_picker.png'))
    hit = match_picker(picker, sortie_portraits(team, 2)[4], strict=True)
    assert hit and abs(hit.x - 820) < 10 and abs(hit.y - 378) < 10


def test_sp_scroll_and_final_training_roster():
    root = CAPTURES.parent / 'sp1218/scroll'
    if not (root / '07_match_floor.png').exists():
        pytest.skip('Private SP scroll replay unavailable')
    team = cv2.imread(str(root / '00_surface_roster.png'))
    portraits = sortie_portraits(team, 2)
    for frame in ('05', '06'):
        picker = cv2.imread(str(root / f'{frame}_match_picker.png'))
        hit = match_picker(picker, portraits[5], strict=True)
        assert hit and abs(hit.x - 661) < 10 and abs(hit.y - 250) < 10
    floor = cv2.imread(str(root / '07_match_floor.png'))
    hits = match_floor(floor, portraits, strict=True)
    assert {slot: index for slot, (index, _) in hits.items()} == {i: i for i in range(6)}
