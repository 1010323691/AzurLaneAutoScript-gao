from module.map.map_base import CampaignMap
from .campaign_base import CampaignBase, Config as EventConfig

MAP = CampaignMap('SP')
MAP.shape = 'I10'
MAP.camera_data = ['D6', 'D8', 'F6', 'F8']
MAP.camera_data_spawn_point = ['D8', 'F8']
MAP.map_data = """
    -- -- ++ -- -- -- ++ -- --
    -- -- -- ++ ++ ++ -- -- --
    -- ++ -- ++ ++ ++ -- ++ --
    -- -- -- ++ ++ ++ -- -- --
    -- ME ++ -- MB -- ++ ME --
    ME -- MS -- -- -- MS -- ME
    -- ME -- MS -- MS -- ME --
    ME -- -- -- -- -- -- -- ME
    -- ME ++ -- __ -- ++ ME --
    ++ ++ ++ SP -- SP ++ ++ ++
"""
MAP.spawn_data = [
    {'battle': 0, 'enemy': 10, 'siren': 4},
    {'battle': 1},
    {'battle': 2},
    {'battle': 3},
    {'battle': 4},
    {'battle': 5},
    {'battle': 6},
    {'battle': 7, 'boss': 1},
]


class Config(EventConfig):
    MAP_IS_ONE_TIME_STAGE = True
    MAP_HAS_MODE_SWITCH = False
    MAP_HAS_MOVABLE_ENEMY = False
    MAP_HAS_FLEET_STEP = False
    STAR_REQUIRE_1 = 0
    STAR_REQUIRE_2 = 0
    STAR_REQUIRE_3 = 0


class Campaign(CampaignBase):
    MAP = MAP
    ENEMY_FILTER = '1L > 1M > 1E > 1C > 2L > 2M > 2E > 2C > 3L > 3M > 3E > 3C'

    def map_data_init(self, map_):
        super().map_data_init(map_)
        # All fourteen spawns are fixed. The four central elites lack normal icons.
        for grid in map_:
            if grid.may_siren:
                grid.is_siren = True
            elif grid.may_enemy:
                grid.is_enemy = True

    def battle_0(self):
        if self.clear_siren():
            return True
        if self.clear_filter_enemy(self.ENEMY_FILTER, preserve=2):
            return True

        return self.battle_default()

    def battle_5(self):
        if self.clear_siren():
            return True
        if self.clear_filter_enemy(self.ENEMY_FILTER, preserve=0):
            return True

        return self.battle_default()

    def battle_7(self):
        return self.fleet_boss.clear_boss()
