"""
Sortie status shared by Alas process and GUI process.

Alas process writes runtime status of campaign tasks into log/status/<config_name>.json,
such as fleet order after auto swap, fleet in battle and the reason of task delay,
which are not saved in user config.
GUI process reads it with user config to show which stage is running, which fleet is fighting,
and emotion of both fleets.

This module is imported by GUI process, don't import modules using PIL or cv2.
"""
import json
import os
import re
import time
from datetime import datetime, timedelta

from module.logger import logger

DIC_LIMIT = {
    'keep_exp_bonus': 120,
    'prevent_green_face': 40,
    'prevent_yellow_face': 30,
    'prevent_red_face': 2,
}
DIC_RECOVER = {
    'not_in_dormitory': 20,
    'dormitory_floor_1': 40,
    'dormitory_floor_2': 50,
}
DIC_RECOVER_MAX = {
    'not_in_dormitory': 119,
    'dormitory_floor_1': 150,
    'dormitory_floor_2': 150,
}
OATH_RECOVER = 10
# Fleet roles of each fleet order, (fleet_1, fleet_2)
FLEET_ORDER_ROLE = {
    'fleet1_mob_fleet2_boss': ('mob', 'boss'),
    'fleet1_boss_fleet2_mob': ('boss', 'mob'),
    'fleet1_all_fleet2_standby': ('all', 'standby'),
    'fleet1_standby_fleet2_all': ('standby', 'all'),
}
AUTO_SWAP_SUFFIX = '_auto_swap'
# Swap mob fleet and boss fleet, used when Fleet.FleetOrder is fleet1_mob_fleet2_boss_auto_swap
FLEET_ORDER_SWAP = {
    'fleet1_mob_fleet2_boss': 'fleet1_boss_fleet2_mob',
    'fleet1_boss_fleet2_mob': 'fleet1_mob_fleet2_boss',
}
# Fleet 1 and fleet 3 take turns as mob fleet, fleet 2 is boss fleet
FLEET_ORDER_ROTATE = 'fleet1_mob_fleet2_boss_fleet3_rotate'
# Expected Emotion.Fleet*Recover of each fleet role, boss fleet on floor 1 (training), mob fleet on floor 2 (rest)
ROLE_TO_RECOVER = {
    'mob': 'dormitory_floor_2',
    'boss': 'dormitory_floor_1',
}
# Expected Emotion.Fleet{key}Recover when rotating mob fleet, fleet 3 on floor 1, fleet 1 on floor 2, boss fleet not in dorm
ROTATE_KEY_TO_RECOVER = {
    1: 'dormitory_floor_2',
    2: 'not_in_dormitory',
    3: 'dormitory_floor_1',
}
STATUS_FOLDER = './log/status'
# Tasks that don't share emotion with other tasks using the same game fleet
EMOTION_NOT_SHARED = ['GemsFarming']
# Emotion record of a fleet not recorded by any task, same as the default in argument.yaml
EMOTION_RECORD_UNKNOWN = datetime(2020, 1, 1, 0, 0, 0)
# Status key of the last dorm emotion sync
EMOTION_SYNC_KEY = '_EmotionSync'


SHIP_MOOD = '_ShipMood'


def ship_mode(name):
    return bool(name) and os.path.isfile(os.path.join('config', f'{name}.dorm.ini'))


def roster_settings(data):
    """Invalidate a task snapshot after a stage, fleet or role change."""
    return [data.get(group, {}).get(key) for group, key in (
        ('Campaign', 'Event'), ('Campaign', 'Name'), ('Campaign', 'Mode'),
        ('Fleet', 'Fleet1'), ('Fleet', 'Fleet2'), ('Fleet', 'FleetOrder'),
        ('Hard', 'HardStage'), ('Hard', 'HardFleet'))]


def emotion_speed(recover, oath):
    """
    Args:
        recover (str): not_in_dormitory, dormitory_floor_1, dormitory_floor_2
        oath (bool): If all ships oath.

    Returns:
        int: Recover speed per 6 min.
    """
    speed = DIC_RECOVER[recover]
    if oath:
        speed += OATH_RECOVER
    return speed // 10


def emotion_current(value, record, speed, max_value, now=None):
    """
    Args:
        value (int): Emotion value saved in config.
        record (datetime): Time when value was saved.
        speed (int): Recover speed per 6 min.
        max_value (int): Maximum emotion value.
        now (datetime):

    Returns:
        int: Calculated current emotion value.
    """
    if now is None:
        now = datetime.now()
    recover_count = int(int(now.timestamp()) // 360 - int(record.timestamp()) // 360)
    recover_count = max(recover_count, 0)
    return min(max(value, 0) + speed * recover_count, max_value)


def status_file(config_name):
    return os.path.join(STATUS_FOLDER, f'{config_name}.json')


def _to_str(value):
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%d %H:%M:%S')
    return value


def _to_datetime(value):
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def emotion_synced_recently(status, numbers, minutes, now=None):
    """
    Args:
        status (dict): Result of status_read()
        numbers (list[int]): Game fleet numbers to check
        minutes (int):
        now (datetime):

    Returns:
        bool: If all the game fleets were synced from dorm within `minutes`.
    """
    sync = status.get(EMOTION_SYNC_KEY, {})
    if not isinstance(sync, dict):
        return False
    time = _to_datetime(sync.get('time'))
    fleets = sync.get('fleets', {})
    if time is None or not isinstance(fleets, dict) or not numbers:
        return False
    if now is None:
        now = datetime.now()
    if not timedelta(0) <= now - time <= timedelta(minutes=minutes):
        return False
    return all(str(number) in fleets for number in numbers)


def is_rotate(fleet):
    """
    Args:
        fleet (dict): Fleet group of a task in user config

    Returns:
        bool: If mob fleet is rotated between fleet 1 and fleet 3, same conditions as AzurLaneConfig.bind()
    """
    if fleet.get('FleetOrder') != FLEET_ORDER_ROTATE:
        return False
    numbers = [fleet.get('Fleet1'), fleet.get('Fleet2'), fleet.get('Fleet3')]
    return all(numbers) and len(set(numbers)) == 3


def dorm_layout(fleet):
    """
    Args:
        fleet (dict): Fleet group of a task in user config

    Returns:
        tuple[int, dict]: Dorm layout, 3 if rotating mob fleet, 2 if a mob fleet and a boss fleet, None if no layout,
            and expected Emotion.Fleet{key}Recover of each fleet key.
    """
    if is_rotate(fleet):
        return 3, dict(ROTATE_KEY_TO_RECOVER)
    order = fleet.get('FleetOrder')
    if not isinstance(order, str):
        return None, {}
    if order.endswith(AUTO_SWAP_SUFFIX):
        order = order[:-len(AUTO_SWAP_SUFFIX)]
    # Rotation disabled by invalid fleets, runs as two fleets
    if order == FLEET_ORDER_ROTATE:
        order = 'fleet1_mob_fleet2_boss'
    roles = FLEET_ORDER_ROLE.get(order)
    if roles is None or not fleet.get('Fleet2') or any(role not in ROLE_TO_RECOVER for role in roles):
        return None, {}
    return 2, {key: ROLE_TO_RECOVER[role] for key, role in zip([1, 2], roles)}


def dorm_mismatch(data):
    """
    Args:
        data (dict): Config of a task, with Fleet and Emotion groups

    Returns:
        list[dict]: `number`, `key`, `expected` and `actual` Emotion.Fleet{key}Recover of fleets
            not placed as the dorm layout.
    """
    fleet = data.get('Fleet', {})
    emotion = data.get('Emotion', {})
    _, expected = dorm_layout(fleet)
    # Dorm is not used at all
    if all(emotion.get(f'Fleet{key}Recover') == 'not_in_dormitory' for key in expected):
        return []
    out = []
    for key, recover in expected.items():
        number = fleet.get(f'Fleet{key}')
        actual = emotion.get(f'Fleet{key}Recover')
        if number and actual is not None and actual != recover:
            out.append({'number': number, 'key': key, 'expected': recover, 'actual': actual})
    return out


def dorm_expected(data):
    """
    Args:
        data (dict): Config of a task, with Fleet and Emotion groups

    Returns:
        dict: Key: game fleet number, value: expected Emotion.Fleet*Recover by the dorm layout.
            Empty if dorm is not used at all, same as dorm_mismatch().
    """
    fleet = data.get('Fleet', {})
    emotion = data.get('Emotion', {})
    _, expected = dorm_layout(fleet)
    if all(emotion.get(f'Fleet{key}Recover') == 'not_in_dormitory' for key in expected):
        return {}
    return {fleet.get(f'Fleet{key}'): recover for key, recover in expected.items() if fleet.get(f'Fleet{key}')}


def fleet_keys(fleet):
    """
    Args:
        fleet (dict): Fleet group of a task in user config

    Returns:
        list[int]: Fleet.Fleet{key} in use. Fleet 3 is only used when rotating mob fleet.
    """
    if is_rotate(fleet):
        return [1, 2, 3]
    return [1, 2]


def rotate_tasks(config_data, numbers, exclude_task=None):
    """
    Dorm holds the mob fleets of a task rotating mob fleet, instead of a mob fleet and a boss fleet.

    Args:
        config_data (dict): User config, AzurLaneConfig.data
        numbers (list[int]): Game fleet numbers
        exclude_task (str):

    Returns:
        list[str]: Enabled tasks rotating mob fleet, which use any of the game fleets.
    """
    tasks = []
    for task, data in config_data.items():
        if task == exclude_task or not isinstance(data, dict) or not isinstance(data.get('Fleet'), dict):
            continue
        if not data.get('Scheduler', {}).get('Enable', False) or not is_rotate(data['Fleet']):
            continue
        if any(data['Fleet'].get(f'Fleet{key}') in numbers for key in [1, 2, 3]):
            tasks.append(task)
    return tasks


def emotion_slots(config_data, number, exclude_task=None):
    """
    Emotion belongs to the game fleet, tasks using the same game fleet share it.

    Args:
        config_data (dict): User config, AzurLaneConfig.data
        number (int): Game fleet number, such as Fleet.Fleet1
        exclude_task (str):

    Returns:
        list[tuple[str, int]]: (task, fleet slot) using this game fleet.
    """
    slots = []
    if not number:
        return slots
    for task, data in config_data.items():
        if task == exclude_task or not isinstance(data, dict):
            continue
        # GemsFarming changes ships in its fleet and records emotion of the new ships
        if task in EMOTION_NOT_SHARED:
            continue
        if not isinstance(data.get('Emotion'), dict) or not isinstance(data.get('Fleet'), dict):
            continue
        for slot in fleet_keys(data['Fleet']):
            if data['Fleet'].get(f'Fleet{slot}') == number:
                slots.append((task, slot))
    return slots


def latest_emotion(config_data, number, exclude_task=None):
    """
    Returns:
        tuple[int, datetime]: Emotion value and record time of the game fleet, the latest record
            among tasks using it. None if no task records it.
    """
    latest = None
    votes = {}
    for task, slot in emotion_slots(config_data, number, exclude_task=exclude_task):
        emotion = config_data[task]['Emotion']
        record = _to_datetime(emotion.get(f'Fleet{slot}Record'))
        value = emotion.get(f'Fleet{slot}Value')
        if record is None or not isinstance(value, int):
            continue
        if latest is None or record > latest[1]:
            latest = (value, record)
            votes = {}
        if record == latest[1]:
            votes[value] = votes.get(value, 0) + 1
    # Emotion is written into all slots of a game fleet at once, slots with the same record time
    # but different values come from changing game fleets of slots, see emotion_follow_fleet().
    # Take the value most slots have, the changed slots are the few.
    if latest is not None and len(votes) > 1:
        latest = (max(votes, key=lambda value: votes[value]), latest[1])
    return latest


def emotion_follow_fleet(config_data, modified):
    """
    Emotion is saved in fleet slots (Emotion.Fleet{key}Value / Record) but belongs to the game fleet.
    When the game fleet of a slot changes, such as swapping Fleet.Fleet1 and Fleet.Fleet2,
    emotion of the new game fleet is copied into the slot. Otherwise the slot keeps the emotion of the
    previous game fleet with the same record time as the real one, and may be taken as the latest.

    Args:
        config_data (dict): User config before modification
        modified (dict): Key: path such as "Main.Fleet.Fleet1", value: value to set

    Returns:
        dict: Emotion values and records to set, same format as `modified`.
            Record is reset to EMOTION_RECORD_UNKNOWN if no task records the new game fleet,
            so it recovers to max as a new fleet does.
    """
    out = {}
    snapshot = {}
    for path, number in modified.items():
        parts = path.split('.')
        if len(parts) != 3 or parts[1] != 'Fleet':
            continue
        res = re.fullmatch(r'Fleet([123])', parts[2])
        if not res:
            continue
        task, key = parts[0], int(res.group(1))
        data = config_data.get(task)
        if task in EMOTION_NOT_SHARED or not isinstance(data, dict):
            continue
        if not isinstance(data.get('Emotion'), dict) or not isinstance(data.get('Fleet'), dict):
            continue
        if not number or number == data['Fleet'].get(f'Fleet{key}'):
            continue
        # Emotion set together by user
        if f'{task}.Emotion.Fleet{key}Value' in modified:
            continue
        if number not in snapshot:
            snapshot[number] = latest_emotion(config_data, number)
        latest = snapshot[number]
        if latest is None:
            out[f'{task}.Emotion.Fleet{key}Record'] = _to_str(EMOTION_RECORD_UNKNOWN)
        else:
            out[f'{task}.Emotion.Fleet{key}Value'] = latest[0]
            out[f'{task}.Emotion.Fleet{key}Record'] = _to_str(latest[1])
    return out


def status_read(config_name):
    """
    Returns:
        dict: Key: task name, value: status of the task. Empty dict if file not exists or broken.
    """
    try:
        with open(status_file(config_name), 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def status_update(config, reset=False, key=None, **kwargs):
    """
    Update runtime status of current task. Never raises, status is only for display.

    Args:
        config (AzurLaneConfig):
        reset (bool): True to drop previous status of current task, used when entering a new map.
        key (str): Status key, current task name by default.
        **kwargs: Status to set, datetime values are saved as string.
    """
    try:
        task = config.task.command if key is None else key
        name = config.config_name
    except AttributeError:
        return
    try:
        data = status_read(name)
        status = {} if reset else data.get(task, {})
        if not isinstance(status, dict):
            status = {}
        for key, value in kwargs.items():
            status[key] = _to_str(value)
        status['time'] = _to_str(datetime.now().replace(microsecond=0))
        data[task] = status

        file = status_file(name)
        os.makedirs(os.path.dirname(file), exist_ok=True)
        tmp = f'{file}.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        # On Windows, replace fails if GUI process is reading the file
        for retry in range(3):
            try:
                os.replace(tmp, file)
                break
            except PermissionError:
                if retry >= 2:
                    raise
                time.sleep(0.1)
    except Exception as e:
        logger.warning(f'Failed to update campaign status: {e}')


def status_battle(config, fleet_index):
    """
    Record a battle started by fleet_index, battle count increases.
    """
    try:
        status = status_read(config.config_name).get(config.task.command, {})
        battle = int(status.get('battle', 0)) + 1
    except (AttributeError, TypeError, ValueError):
        battle = 1
    status_update(config, state='battle', fleet=fleet_index, battle=battle, until=None)


def _fleet_order(order, status):
    """
    Returns:
        tuple[str, bool]: Fleet order of this sortie, and if it's auto swap.
    """
    auto_swap = isinstance(order, str) and order.endswith(AUTO_SWAP_SUFFIX)
    if auto_swap:
        order = order[:-len(AUTO_SWAP_SUFFIX)]
    if order == FLEET_ORDER_ROTATE:
        order = 'fleet1_mob_fleet2_boss'
    # Fleet order after auto swap is only an override in Alas process
    actual = status.get('order')
    if actual in FLEET_ORDER_ROLE:
        order = actual
    if order not in FLEET_ORDER_ROLE:
        order = 'fleet1_mob_fleet2_boss'
    return order, auto_swap


def _fleet_rows(config_data, data, order, now, mob=None, by_ship=False):
    """
    Args:
        mob (int): Game fleet in sortie slot 1 of the running task, when rotating mob fleet.

    Returns:
        list[dict]: Status of each fleet.
            `slot` is the sortie slot, None for the resting mob fleet or unknown.
    """
    fleet = data.get('Fleet', {})
    emotion = data.get('Emotion', {})
    roles = FLEET_ORDER_ROLE[order]
    # Without fleet 2, fleet 1 fights all battles, see AzurLaneConfig.FLEET_BOSS
    if not fleet.get('Fleet2') and 'mob' in roles:
        roles = ('all', 'standby')
    rotate = is_rotate(fleet)
    rows = []
    for index in fleet_keys(fleet):
        number = fleet.get(f'Fleet{index}', 0)
        if not number:
            continue
        # Fleet 3 takes slot 1 when rotating
        slot = 1 if index == 3 else index
        role = roles[slot - 1]
        if rotate and index != 2:
            if mob is None:
                # Not running, mob fleet of the next sortie is unknown
                slot = None
            elif number == mob:
                slot = 1
            else:
                role, slot = 'rest', None
        row = {
            'index': index,
            'slot': slot,
            'number': number,
            'role': role,
            'value': None,
            'max': None,
            'limit': None,
            'speed': None,
            'fighting': False,
        }
        try:
            recover = emotion[f'Fleet{index}Recover']
            speed = emotion_speed(recover, emotion[f'Fleet{index}Oath'])
            row['speed'] = speed * 10
            row['max'] = DIC_RECOVER_MAX[recover]
            row['limit'] = DIC_LIMIT[emotion[f'Fleet{index}Control']]
            # Shared by tasks using the same game fleet
            if by_ship:
                record = _to_datetime(emotion.get(f'Fleet{index}Record'))
                value = emotion.get(f'Fleet{index}Value')
                latest = (value, record) if record and isinstance(value, int) else None
            else:
                latest = latest_emotion(config_data, number)
            if latest is not None:
                row['value'] = emotion_current(latest[0], latest[1], speed, row['max'], now=now)
        except (KeyError, TypeError, ValueError):
            pass
        rows.append(row)
    # Not running, predict the mob fleet of the next sortie, the one with higher emotion,
    # same as Emotion.check_rotate() if both are enough for the stage
    if rotate and mob is None:
        mobs = [row for row in rows if row['index'] in [1, 3]]
        if len(mobs) == 2:
            chosen = max(mobs, key=lambda row: (row['value'] if row['value'] is not None else -1, -row['index']))
            for row in mobs:
                if row is chosen:
                    row['slot'], row['next'] = 1, True
                else:
                    row['role'] = 'rest'
    return rows


def _predict_swap(fleets, order, battle, reduce, now, next_run=None):
    """
    Predict the fleet order of the next sortie when auto swapping, same as Emotion.check_reduce()

    Args:
        fleets (list[dict]): Rows of _fleet_rows(), slot 1 and 2
        order (str): Fleet order in user config
        battle (int): Battles in the stage
        reduce (int): Emotion reduce per battle
        now (datetime): Time when values of fleets are calculated
        next_run (datetime): Time of the next sortie, emotion recovers until then

    Returns:
        str: Fleet order, None if unknown.
    """
    slots = {row['slot']: row for row in fleets}
    if set(slots) != {1, 2} or any(row['value'] is None or row['limit'] is None for row in slots.values()):
        return None
    swapped = FLEET_ORDER_SWAP[order]
    for relax in [False, True]:
        for method in [order, swapped]:
            enough = True
            for slot, role in enumerate(FLEET_ORDER_ROLE[method], start=1):
                row = slots[slot]
                keep_bonus = row['limit'] == DIC_LIMIT['keep_exp_bonus']
                if role == 'mob':
                    count = battle - 1
                else:
                    count = 0 if relax and not keep_bonus else 1
                expected = count * reduce
                if keep_bonus:
                    expected = min(expected, 29)
                value = row['value']
                if next_run is not None and next_run > now:
                    value = emotion_current(value, now, row['speed'] // 10, row['max'], now=next_run)
                if value < row['limit'] + expected:
                    enough = False
            if enough:
                return method
    # Neither is enough, task will be delayed with the fleet order in user config
    return order


def _task_state(status, is_running, next_run, now):
    """
    Returns:
        dict: state: running, battle, emotion_wait, emotion_delay, defeat, oil_limit, pending, waiting
            and arguments of the state.
    """
    state = status.get('state')
    until = _to_datetime(status.get('until'))
    if is_running:
        if state == 'emotion_wait' and until is not None and until > now:
            return {'state': 'emotion_wait', 'until': until, 'fleet': status.get('fleet')}
        # Emotion waited, going to battle
        if state in ['map', 'battle', 'emotion_wait']:
            return {
                'state': 'battle',
                'battle': status.get('battle', 0),
                'battle_total': status.get('battle_total', 0),
                'fleet': status.get('fleet') if state != 'map' else None,
            }
        return {'state': 'running'}
    # Task delay of this reason is the NextRun, unless NextRun was changed later, e.g. by user
    if state in ['emotion_delay', 'defeat', 'oil_limit'] and until is not None and next_run is not None \
            and abs((next_run - until).total_seconds()) < 60 and next_run > now:
        if state == 'oil_limit':
            return {'state': state, 'until': until, 'oil': status.get('oil'), 'oil_limit': status.get('oil_limit')}
        return {'state': state, 'until': until}
    if next_run is not None and next_run <= now:
        return {'state': 'pending'}
    return {'state': 'waiting', 'until': next_run}


def stage_name(stage):
    """
    Campaign_Name is the map file name in Alas process, convert it back to the stage name.

    Args:
        stage (str): Such as `campaign_7_4`, `7-4`, `t5`

    Returns:
        str: Such as `7-4`, `T5`
    """
    stage = str(stage)
    res = re.match(r'^campaign_(\d+)_(\d+)$', stage, re.IGNORECASE)
    if res:
        return f'{res.group(1)}-{res.group(2)}'
    return stage.upper()


def build_rows(config_data, status, running_task=None, now=None, by_ship=False):
    """
    Args:
        config_data (dict): User config, AzurLaneConfig.data
        status (dict): Result of status_read()
        running_task (str): Task name that Alas is running, None if not running.
        now (datetime):

    Returns:
        list[dict]: Status of each enabled campaign task.
    """
    if now is None:
        now = datetime.now()
    rows = []
    for task, data in config_data.items():
        if not isinstance(data, dict):
            continue
        if by_ship and task == running_task == 'Hard' and 'Hard' in data:
            hard = data['Hard']
            order = 'fleet1_all_fleet2_standby' if hard.get('HardFleet') == 1 else 'fleet1_standby_fleet2_all'
            data = dict(data, Campaign={'Name': hard.get('HardStage')}, Emotion={},
                        Fleet={'Fleet1': 1, 'Fleet2': 2, 'FleetOrder': order})
        if 'Campaign' not in data or 'Emotion' not in data or 'Fleet' not in data:
            continue
        if not data.get('Scheduler', {}).get('Enable', False):
            continue
        task_status = status.get(task, {})
        if not isinstance(task_status, dict):
            task_status = {}
        is_running = task == running_task
        order, auto_swap = _fleet_order(data['Fleet'].get('FleetOrder'), task_status if is_running else {})
        if by_ship and task_status.get('state') not in ('map', 'battle', 'emotion_wait'):
            order, auto_swap = _fleet_order(data['Fleet'].get('FleetOrder'), {})
        elif by_ship and is_running and status.get(SHIP_MOOD, {}).get('task_name') == task:
            saved = status[SHIP_MOOD].get('rosters', {}).get(task, {}).get('settings')
            if saved and saved[3]:
                data = dict(data, Fleet=dict(data['Fleet'], Fleet1=saved[3], Fleet2=saved[4], FleetOrder=saved[5]))
                order, auto_swap = _fleet_order(saved[5], task_status)
        mob = task_status.get('mob') if is_running else None
        fleets = _fleet_rows(config_data, data, order, now, mob=mob, by_ship=by_ship)
        # Not running, predict if mob fleet and boss fleet will be swapped in the next sortie,
        # using battles of the last sortie on the same stage
        if auto_swap and not is_running and data['Fleet'].get('Fleet2') and order in FLEET_ORDER_SWAP:
            try:
                same_stage = stage_name(task_status.get('stage')) == stage_name(data['Campaign'].get('Name', ''))
                battle = int(task_status.get('battle_total')) if same_stage else 0
            except (TypeError, ValueError):
                battle = 0
            reduce = 4 if data['Campaign'].get('Use2xBook') else 2
            next_run = _to_datetime(data['Scheduler'].get('NextRun'))
            predicted = _predict_swap(fleets, order, battle, reduce, now, next_run) if battle > 0 else None
            if predicted is not None:
                roles = FLEET_ORDER_ROLE[predicted]
                for row in fleets:
                    row['role'] = roles[row['slot'] - 1]
                    row['next'] = row['role'] == 'mob'
        state = _task_state(task_status, is_running, _to_datetime(data['Scheduler'].get('NextRun')), now)
        if state.get('fleet'):
            for fleet in fleets:
                fleet['fighting'] = fleet['slot'] == state['fleet']
        stage = task_status.get('stage') if is_running and task_status.get('stage') \
            else data['Campaign'].get('Name', '')
        rows.append({
            'task': task,
            'stage': stage_name(stage),
            'running': is_running,
            'auto_swap': auto_swap,
            'rotate': is_rotate(data['Fleet']),
            # Rotation selected but disabled by invalid fleets
            'rotate_invalid': data['Fleet'].get('FleetOrder') == FLEET_ORDER_ROTATE and not is_rotate(data['Fleet']),
            'dorm': dorm_layout(data['Fleet'])[0],
            'dorm_expected': dorm_expected(data),
            'dorm_mismatch': dorm_mismatch(data),
            'calculate': 'calculate' in str(data['Emotion'].get('Mode', '')),
            'fleets': fleets,
            **state,
        })
    return rows


def _ship_group(rows, config_data, status, now):
    """Only the foreground task owns the displayed fleet slots and dorm placement."""
    if not rows:
        return []
    snapshot = status.get(SHIP_MOOD, {})
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('rosters'), dict):
        snapshot = {}
    last = snapshot.get('task_name')
    focus = next((r for r in rows if r['running']), None)
    if focus is None:
        focus = next((r for r in rows if r['task'] == last), rows[0])
    task = focus['task']
    data = config_data[task]
    active = focus['running'] and focus['state'] in ('battle', 'emotion_wait')
    settings = snapshot.get('rosters', {}).get(task, {}).get('settings')
    verified = task == last and (active or settings == roster_settings(data))
    measured = _to_datetime(snapshot.get('measured')) if verified else None
    synced = _to_datetime(snapshot.get('synced')) if verified else None
    for fleet in focus['fleets']:
        if focus['rotate'] or focus['auto_swap']:
            continue
        fleet['value'] = None
        fleet['placement'] = 'Standby' if fleet['role'] == 'standby' else 'Pending'
        if measured and snapshot.get('dedicated'):
            fleet['number'] = fleet['slot']
        if not measured or fleet['role'] == 'standby':
            continue
        prefix = str(fleet['slot']) + '-'
        ships = [entry for key, entry in snapshot['ships'].items() if key.startswith(prefix)]
        if not ships:
            continue
        value, speed, tab = min((emotion_current(v, measured, s // 10, 150, now), s, tab)
                                for v, s, tab in ships)
        fleet.update(value=value, speed=speed, max=150, count=len(ships),
                     placement='Rest' if tab == 'rest' else 'Training')
    return [dict(tasks=[focus] + [r for r in rows if r is not focus], fleets=focus['fleets'],
                 by_ship=True, synced=synced, reversed=False, dorm=None, conflict=[],
                 rotate_invalid=focus['rotate_invalid'], dorm_mismatch=[])]


def build_groups(config_data, status, running_task=None, now=None, by_ship=None):
    """
    Tasks using the same game fleets are shown together, such as Main and Event,
    because emotion belongs to the game fleet.

    Args:
        config_data (dict): User config, AzurLaneConfig.data
        status (dict): Result of status_read()
        running_task (str): Task name that Alas is running, None if not running.
        now (datetime):

    Returns:
        list[dict]: Groups of `tasks` (rows of build_rows()), `fleets`, `synced` time of dorm emotion sync,
            `reversed` if dorm floors of mob fleet and boss fleet may be reversed,
            and `dorm`: 3 if fleet 1 and 3 should be in dorm (rotating mob fleet),
            2 if mob fleet and boss fleet should be, None if no hint.
    """
    if by_ship is None:
        by_ship = SHIP_MOOD in status
    rows = build_rows(config_data, status, running_task=running_task, now=now, by_ship=by_ship)
    if by_ship:
        return _ship_group(rows, config_data, status, now or datetime.now())
    sync = status.get(EMOTION_SYNC_KEY, {})
    if not isinstance(sync, dict):
        sync = {}
    synced_fleets = sync.get('fleets', {})
    if not isinstance(synced_fleets, dict):
        synced_fleets = {}

    groups = []
    for row in rows:
        numbers = sorted(f['number'] for f in row['fleets'])
        for group in groups:
            if group['numbers'] == numbers:
                break
            # A task rotating mob fleet uses fleet 3 besides the fleet 1 and 2 shared with other tasks
            if row['rotate'] or group['dorm'] == 3:
                if set(numbers) <= set(group['numbers']) or set(numbers) >= set(group['numbers']):
                    break
        else:
            group = {'numbers': numbers, 'tasks': [], 'fleets': row['fleets'], 'synced': None,
                     'reversed': False, 'dorm': None, 'dorm_mismatch': [], 'rotate_invalid': False,
                     'conflict': [], '_widest': row['fleets']}
            groups.append(group)
        group['tasks'].append(row)
        if len(numbers) > len(group['numbers']):
            group['numbers'] = numbers
            group['_widest'] = row['fleets']
        # Fleet roles and the fighting fleet of the running task
        if row['running']:
            group['fleets'] = row['fleets']
        elif not any(task['running'] for task in group['tasks']):
            group['fleets'] = group['_widest']
        if row['dorm'] == 3:
            group['dorm'] = 3
        elif group['dorm'] is None and row['dorm'] == 2:
            group['dorm'] = 2
        group['rotate_invalid'] = group['rotate_invalid'] or row['rotate_invalid']
    for group in groups:
        # Game fleets placed differently in dorm by tasks, dorm can't fit both, such as mob fleet in Main
        # and boss fleet in Event
        layouts = {}
        for row in group['tasks']:
            if row['dorm'] != group['dorm']:
                continue
            for number, recover in row['dorm_expected'].items():
                layouts.setdefault(number, {}).setdefault(recover, []).append(row['task'])
        conflict = [number for number, recovers in layouts.items() if len(recovers) > 1]
        group['conflict'] = [{'number': number, 'tasks': [task for tasks in layouts[number].values() for task in tasks]}
                             for number in sorted(conflict)]
        # Fleets not placed as the dorm layout of this group, each fleet once.
        # Not shown for conflicting fleets, setting can't match all tasks.
        seen = set(conflict)
        for row in group['tasks']:
            if row['dorm'] != group['dorm']:
                continue
            for item in row['dorm_mismatch']:
                if item['number'] not in seen:
                    seen.add(item['number'])
                    group['dorm_mismatch'].append(item)
        # Each fleet is shown once, fleets not used by the running task are shown as well
        shown = [fleet['number'] for fleet in group['fleets']]
        group['fleets'] = group['fleets'] + [f for f in group.pop('_widest') if f['number'] not in shown]
        if any(str(number) in synced_fleets for number in group['numbers']):
            group['synced'] = _to_datetime(sync.get('time'))
            # Both dorm tabs are fleets of this group
            tabs = [synced_fleets.get(str(number), {}).get('tab') for number in group['numbers']]
            # Not shown if any task switches fleet roles, by auto swap or rotating mob fleet
            switching = any(row['auto_swap'] or row['rotate'] for row in group['tasks'])
            group['reversed'] = (group['synced'] is not None and sync.get('reversed') is True
                                 and 'training' in tabs and 'rest' in tabs and not switching)
    return groups


def format_time(time, now=None):
    """
    Returns:
        str: HH:MM if today, otherwise MM-DD HH:MM
    """
    if time is None:
        return ''
    if now is None:
        now = datetime.now()
    if time.date() == now.date():
        return time.strftime('%H:%M')
    return time.strftime('%m-%d %H:%M')
