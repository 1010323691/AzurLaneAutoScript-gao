"""Opt-in JP dorm placement from the live fleet dialog, before confirming sortie."""
from functools import lru_cache
from pathlib import Path

import cv2

from module.base.button import Button
from module.campaign.sortie_status import FLEET_ORDER_ROLE, SHIP_MOOD, ship_mode, status_update
from module.combat.emotion_sync import EmotionSync, DORM_TAB_REST, DORM_TAB_TRAINING, page_dorm, ocr_ships
from module.dorm.assets import DORM_TRAINING_CLOSE
from module.dorm.placement import Ship, floor_targets, next_move
from module.dorm.portraits import match_floor, match_picker, sortie_portraits
from module.logger import logger


@lru_cache(None)
def template(name):
    path = Path(__file__).with_name('jp') / (name + '.png')
    return cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)


def score(image, name, box):
    x, y, r, b = box
    region = image[y:b, x:r]
    return cv2.minMaxLoc(cv2.matchTemplate(region, template(name), cv2.TM_CCOEFF_NORMED))[1]


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def surface_roster(image, order, numbers, dedicated):
    """Only the two surface rows, after ALAS selected the numbered formations."""
    check(image.shape[:2] == (720, 1280) and order in FLEET_ORDER_ROLE
          and score(image, 'surface', (135, 201, 185, 343)) > .92
          and score(image, 'sub', (133, 423, 186, 521)) > .92, 'Unknown fleet sections')
    refs, rows = {}, [[], []]
    for i, role in enumerate(FLEET_ORDER_ROLE[order]):
        if role == 'standby' or (role == 'boss' and not numbers[i]):
            continue
        for j, face in enumerate(sortie_portraits(image, i + 1)):
            # Dedicated fleet vacancies have a central plus, sometimes a hull tag too.
            if score(face, 'vacant', (9, 7, 71, 67)) > .86 or face.std() < 17:
                continue
            check(face.std() > 27, 'Unclear ship thumbnail')
            key = f'{i + 1}-{j + 1}'
            refs[key] = face.copy()
            rows[i].append(key)
        check(rows[i], 'Missing surface ships')
    if dedicated:
        targets = floor_targets(order, sortie_rows=rows)
    else:
        formations = {('surface', n): row for n, row in zip(numbers, rows) if row}
        targets = floor_targets(order, formations=formations, fleet_numbers=numbers)
    # Reject a shared portrait across sections, even if the picker only shows one copy.
    check(targets and set(targets) == set(refs), 'Ambiguous surface roster')
    for idx, ref in enumerate(refs.values()):
        for previous in list(refs.values())[:idx]:
            check(cv2.matchTemplate(previous, ref[18:65, 12:68], cv2.TM_CCOEFF_NORMED).max() < .8,
                  'Repeated surface portrait')
        for x in (496, 605, 714):
            other = image[428:508, x - 40:x + 40]
            check(cv2.matchTemplate(other, ref[18:65, 12:68], cv2.TM_CCOEFF_NORMED).max() < .78,
                  'Surface and submarine portraits overlap')
    return targets, refs


TABS = {'rest': DORM_TAB_REST, 'training': DORM_TAB_TRAINING}


class DormPlacement(EmotionSync):
    def tap(self, x, y, name):
        box = (x - 3, y - 3, x + 3, y + 3)
        self.device.click(Button(box, (), box, name=name))
        self.device.sleep(1.3)
        return self.device.screenshot()

    def on_floor(self, floor):
        return self.appear(DORM_TRAINING_CLOSE, offset=(20, 20)) and self.appear(TABS[floor], offset=(10, 10))

    def read_floor(self, floor):
        self.device.screenshot()
        check(self.appear(DORM_TRAINING_CLOSE, offset=(20, 20)), 'Dorm dialog missing')
        if not self.on_floor(floor):
            self.device.click(TABS[floor])
            self.device.sleep(1.4)
        image = self.device.screenshot()
        check(self.on_floor(floor), 'Incorrect floor')
        values = ocr_ships(image)
        for slot in range(len(values), 6):
            x = 170 * slot
            check(score(image, 'empty', (174 + x, 390, 271 + x, 466)) > .93, 'Unverified free slot')
        check(len(values) <= 6 and all(0 <= v <= 150 and s in (40, 50, 60) for v, s in values),
              'Invalid dorm OCR')
        hits = match_floor(image, list(self.refs.values()), strict=True)
        keys = list(self.refs)
        check(all(slot < len(values) for slot in hits), 'Inconsistent dorm slots')
        return {keys[hits[i][0]] if i in hits else f'{floor}:{i}': (i, v)
                for i, v in enumerate(values)}

    @staticmethod
    def picker(image):
        return score(image, 'picker', (720, 641, 1100, 696)) > .94

    def choose(self, key):
        # Shorter swipes need more pages to cover the same part of the dock.
        max_swipes = 12
        for page in range(max_swipes + 1):
            image = self.device.screenshot()
            check(self.picker(image), 'Unknown picker')
            hit = match_picker(image, self.refs[key], strict=True)
            if hit and 105 < hit.y < 580:
                box = hit.x - 65, hit.y - 43, hit.x + 65, hit.y + 64
                check(score(image, 'selected', box) < .65, 'Already selected')
                fresh = self.device.screenshot()
                check(self.picker(fresh), 'Picker closed')
                second = match_picker(fresh, self.refs[key], strict=True)
                if not second or abs(hit.y - second.y) > 4 or abs(hit.x - second.x) > 4:
                    self.device.sleep(.6)
                    continue
                after = self.tap(hit.x, hit.y, 'DORM_CHOOSE')
                check(self.picker(after) and score(after, 'selected', box) > .76, 'Selection not confirmed')
                self.tap(1024, 665, 'DORM_CONFIRM')
                return
            if page < max_swipes:
                # The picker bounds retries itself. Preserve unrelated click history.
                self.device.click_record_remove('DORM_SCROLL')
                # Overlap rows so a face cannot jump from below 580 to above 105.
                self.device.swipe((744, 560), (744, 365), duration=(.7, .8), name='DORM_SCROLL')
                self.device.sleep(1.6)
        raise ValueError(f'Ship {key} not found')

    def change(self, floor, key, outgoing, remove=False):
        before = self.read_floor(floor)
        check(not outgoing or outgoing in before, 'Dorm changed before replacement')
        slot = before[outgoing][0] if outgoing else len(before)
        check(slot < 6 and (not outgoing or self.targets.get(outgoing) != floor), 'Protected slot')
        image = self.tap(220 + slot * 170, 363, 'DORM_SLOT')
        check(self.picker(image), 'Not in dorm picker')
        if remove:
            check(score(image, 'remove', (90, 139, 225, 215)) > .92, 'Remove unavailable')
            self.tap(157, 165, 'DORM_REMOVE')
        else:
            self.choose(key)
        after = self.read_floor(floor)
        expected = set(before).intersection(self.targets) - {outgoing}
        if not remove:
            expected.add(key)
        check(set(after).intersection(self.targets) == expected
              and len(after) == len(before) + int(not outgoing) - int(remove), 'Dorm change mismatch')
        return after

    def arrange(self, targets, refs):
        self.targets, self.refs = targets, refs
        self.ui_ensure(page_dorm)
        check(self._training_enter(), 'Dorm unavailable')
        self.device.sleep(1.3)
        try:
            floors = {f: self.read_floor(f) for f in TABS}
            for _ in range(13):
                ships = [Ship(k, v[0], f) for f, residents in floors.items()
                         for k, (_, v) in residents.items()]
                ships += [Ship(k, 0) for k in targets if not any(k in r for r in floors.values())]
                move = next_move(ships, targets, 6, 6)
                if not move:
                    self.readings = {k: floors[f][k][1] for k, f in targets.items()}
                    return {f: min(r[k][1] for k, dest in targets.items() if dest == f)
                            for f, r in floors.items() if f in targets.values()}
                logger.info(f'Dorm placement {move}')
                key, dest = move.incoming, move.destination
                for f in floors:
                    if key in floors[f]:
                        floors[f] = self.change(f, key, key, remove=True)
                floors[dest] = self.change(dest, key, move.outgoing)
            raise ValueError('Dorm move budget exhausted')
        finally:
            if self.picker(self.device.screenshot()):
                self.tap(808, 667, 'DORM_CANCEL')
            if self.appear(DORM_TRAINING_CLOSE, offset=(20, 20)):
                self._training_close()


def enabled(config):
    """Explicit opt-in per account. Never apply one profile's policy to another."""
    import module.config.server as server
    commands = ('Main', 'Main2', 'Main3', 'Hard', 'Event', 'Event2', 'EventSp', 'EventA', 'EventD')
    return (server.server == 'jp' and bool(getattr(config, 'config_name', None))
            and config.task.command in commands
            and not getattr(config, 'FLEET_ORDER_ROTATE', False)
            and not getattr(config, 'FLEET_ORDER_AUTO_SWAP', False)
            and ship_mode(config.config_name))


def before_sortie(campaign):
    """Probe exactly once per stage task. Never count the cancelled dialog as a sortie."""
    config = campaign.config
    campaign.device.screenshot()
    if campaign.is_in_map():
        return False
    campaign.ensure_auto_search_exit()
    if isinstance(getattr(config, 'config_name', None), str):
        status_update(config, key=SHIP_MOOD, task_name=config.task.command, synced=None, measured=None)
    campaign.dorm_probe = True
    try:
        campaign.ENTRANCE.area = campaign.ENTRANCE.button
        check(campaign.enter_map(campaign.ENTRANCE, mode=config.Campaign_Mode) == 'dorm_checked',
              'Fleet dialog not captured')
    except ValueError as exc:
        logger.warning(f'Dorm placement stopped: {exc}')
        config.task_delay(minute=10)
        config.task_stop()
    finally:
        campaign.dorm_probe = False
    return True


def capture_and_place(campaign):
    from module.combat.emotion_sync import emotion_apply
    from module.map.assets import FLEET_PREPARATION
    config = campaign.config
    campaign.device.sleep(.9)
    image = campaign.device.screenshot()
    check(campaign.appear(FLEET_PREPARATION, offset=(20, 50)), 'Missing fleet dialog')
    try:
        targets, refs = surface_roster(image, config.Fleet_FleetOrder,
                                       (config.Fleet_Fleet1, config.Fleet_Fleet2),
                                       campaign.map_is_hard_mode or config.task.command == 'Hard')
    finally:
        campaign.enter_map_cancel()
    from module.combat.ship_mood import ShipMood
    placement = DormPlacement(config, campaign.device)
    result = placement.arrange(targets, refs)
    mood = ShipMood(config, refs, placement.readings, targets,
                    dedicated=campaign.map_is_hard_mode or config.task.command == 'Hard')
    campaign.emotion.ship_mood = mood
    logger.info(f'Dorm placement verified: {len(targets)} ships, {result}')
    if campaign.emotion.is_calculate:
        check(emotion_apply(campaign.emotion, result, placed=True), 'Unable to sync verified mood')
    else:
        with config.multi_set():
            mood.publish()
