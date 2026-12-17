"""Local ship observations. Fleet slot numbers only locate members within a sortie."""
from datetime import datetime

import cv2
import numpy as np

from module.campaign.sortie_status import (SHIP_MOOD, emotion_current, roster_settings,
                                           status_read, status_update)
from module.config.utils import filepath_config, read_file
from module.logger import logger


def descriptor(portrait):
    # Exclude level, rarity frame and fleet badges. Store only a small colour descriptor.
    return cv2.resize(portrait[19:68, 10:70], (12, 10), interpolation=cv2.INTER_AREA).tobytes().hex()


def normalized(token):
    pixels = np.frombuffer(bytes.fromhex(token), dtype=np.uint8).astype(float)
    if pixels.size != 360 or pixels.std() < 5:
        raise ValueError('Invalid ship descriptor')
    pixels -= pixels.mean()
    return pixels / np.linalg.norm(pixels)


def match_members(previous, current):
    """Return prior -> current keys. Never guess on ambiguous or many-to-one matches."""
    vectors = {key: normalized(token) for key, token in current.items()}
    matches = {}
    for key, token in previous.items():
        face = normalized(token)
        scores = sorted(((float(face @ other), k) for k, other in vectors.items()), reverse=True)
        if scores and scores[0][0] >= .92 and (len(scores) == 1 or scores[0][0] - scores[1][0] >= .08):
            matches[key] = scores[0][1]
    if len(set(matches.values())) != len(matches):
        return {}
    return matches


class ShipMood:
    """Rebind at every placement. Only current, verified ship measurements are authoritative."""
    def __init__(self, config, portraits, readings, targets, dedicated=False):
        self.dedicated = bool(dedicated)
        self.config = config
        self.task = config.task.command
        self.at = datetime.now().replace(microsecond=0)
        self.members = {key: descriptor(face) for key, face in portraits.items()}
        self.ships = {k: (value, speed, targets[k]) for k, (value, speed) in readings.items()}
        self.slots = {int(k.split('-')[0]) for k in self.members}
        old = status_read(config.config_name).get(SHIP_MOOD, {})
        if not isinstance(old, dict) or not isinstance(old.get('rosters'), dict):
            old = {}
        self.rosters = {}
        self.links = {}
        self.shared = {}
        for task, row in old.get('rosters', {}).items():
            if task == self.task or task not in config.data or not isinstance(row, dict):
                continue
            if row.get('settings') != roster_settings(config.data[task]):
                continue
            members = row.get('members')
            if not isinstance(members, dict) or not 1 <= len(members) <= 12:
                continue
            try:
                matches = match_members(members, self.members)
            except (TypeError, ValueError):
                continue
            self.rosters[task] = row
            self.links[task] = matches
            # A fleet minimum can only be projected when every member was measured.
            for slot in (1, 2):
                keys = [k for k in members if k.startswith(f'{slot}-')]
                if keys and all(k in matches for k in keys) and 'Emotion' in config.data[task]:
                    self.shared[task, slot] = [matches[k] for k in keys]
        self.rosters[self.task] = dict(settings=roster_settings(config.data[self.task]), members=self.members)
        self.links[self.task] = {k: k for k in self.members}
        self.synced = str(self.at)
        logger.info(f'Verified ship mood: {len(self.ships)} ships, sharing with {list(self.shared)}')

    def keys(self, slot):
        return [key for key in self.ships if key.startswith(f'{slot}-')]

    def advance(self, now):
        self.ships = {k: (emotion_current(value, self.at, speed // 10, 150, now), speed, floor)
                      for k, (value, speed, floor) in self.ships.items()}
        self.at = now

    def minimum(self, keys):
        return min(self.ships[k] for k in keys)

    def reduce(self, slot, cost):
        for k in self.keys(slot):
            value, speed, floor = self.ships[k]
            self.ships[k] = (max(0, value - cost), speed, floor)

    def publish(self):
        # Record each matched member even for partially overlapping fleets. Never
        # extrapolate an unobserved ship from the minimum of its former teammates.
        if len(self.rosters) > 1:
            latest = read_file(filepath_config(self.config.config_name))
            for task, row in list(self.rosters.items()):
                if task != self.task and roster_settings(latest.get(task, {})) != row['settings']:
                    del self.rosters[task]
                    self.links.pop(task, None)
                    for slot in (1, 2):
                        self.shared.pop((task, slot), None)
        for task in self.rosters:
            matches = self.links.get(task, {})
            self.rosters[task]['observed'] = {key: self.ships[src] for key, src in matches.items()}
        status_update(self.config, key=SHIP_MOOD, reset=True, task_name=self.task, synced=self.synced,
                      order=self.config.Fleet_FleetOrder, dedicated=self.dedicated, rosters=self.rosters,
                      ships=self.ships, measured=str(self.at))
        for (task, slot), keys in self.shared.items():
            value, _, _ = self.minimum(keys)
            prefix = f'{task}.Emotion.Fleet{slot}'
            self.config.cross_set(keys=prefix + 'Value', value=value)
            self.config.cross_set(keys=prefix + 'Record', value=self.at)
