"""Resolve the actual sortie roster and plan one verified dorm move at a time."""
from dataclasses import dataclass
from typing import Optional

from module.campaign.sortie_status import FLEET_ORDER_ROLE


@dataclass(frozen=True)
class Ship:
    identity: str
    emotion: int
    floor: str = 'dock'
    movable: bool = True


@dataclass(frozen=True)
class Move:
    incoming: str
    destination: str
    outgoing: Optional[str] = None


def floor_targets(order, *, formations=None, fleet_numbers=None, sortie_rows=None):
    """Use either numbered formations or a stage's dedicated formation rows.

    Pass the final order after rotation/swapping. Unresolved orders are unsafe.
    Key formations by (confirmed fleet type, number) before merging rosters.
    Verify the fleet section, never infer it from a card number or hull
    icon. A submarine fleet can also contain sailing frigates.
    Each roster contains verified instance IDs, not ship types.
    """
    if order not in FLEET_ORDER_ROLE:
        raise ValueError('Resolve the fleet order before dorm placement')
    if sortie_rows is None:
        if formations is None or fleet_numbers is None or len(fleet_numbers) != 2:
            raise ValueError('Missing formation numbers')
        rows = []
        for role, number in zip(FLEET_ORDER_ROLE[order], fleet_numbers):
            if role == 'standby' or (role == 'boss' and number == 0):
                rows.append(())
                continue
            if type(number) is not int or number <= 0:
                raise ValueError('Invalid surface fleet number')
            row = formations.get(('surface', number))
            if not row:
                raise ValueError('Missing verified surface formation')
            rows.append(row)
    else:
        if formations is not None or fleet_numbers is not None or len(sortie_rows) != 2:
            raise ValueError('Ambiguous fleet source')
        rows = sortie_rows
    result = {}
    for role, row in zip(FLEET_ORDER_ROLE[order], rows):
        if role == 'standby':
            continue
        if row is None or len(row) > 6 or (not row and role != 'boss'):
            raise ValueError('Missing active roster')
        for identity in row:
            if not identity or identity in result:
                raise ValueError('Ambiguous ship identity')
            result[identity] = 'training' if role == 'boss' else 'rest'
    return result


def next_move(ships, targets, rest_slots, training_slots):
    """Never substitute a free slot on the wrong floor. Re-read after each move."""
    roster = {ship.identity: ship for ship in ships}
    capacity = {'rest': rest_slots, 'training': training_slots}
    if (len(roster) != len(ships) or not set(targets).issubset(roster)
            or any(floor not in capacity for floor in targets.values())
            or any(not s.identity or not 0 <= s.emotion <= 150
                   or s.floor not in ('rest', 'training', 'dock') for s in ships)):
        raise ValueError('Unverified dorm or fleet snapshot')

    outgoing = {}
    for floor, slots in capacity.items():
        residents = [s for s in ships if s.floor == floor]
        required = sum(dest == floor for dest in targets.values())
        if not 0 <= len(residents) <= slots <= 6 or required > slots:
            raise ValueError('Invalid or insufficient dorm capacity')
        if len(residents) < slots:
            outgoing[floor] = None
        else:
            candidates = [s for s in residents if s.movable and targets.get(s.identity) != floor]
            if candidates:
                outgoing[floor] = max(candidates, key=lambda s: s.emotion).identity

    missing = [roster[key] for key, floor in targets.items() if roster[key].floor != floor]
    if any(not s.movable or targets[s.identity] not in outgoing for s in missing):
        raise ValueError('Protected ship prevents dorm placement')
    if not missing:
        return None
    ship = min(missing, key=lambda s: (targets[s.identity] != 'rest', s.emotion))
    floor = targets[ship.identity]
    return Move(ship.identity, floor, outgoing[floor])
