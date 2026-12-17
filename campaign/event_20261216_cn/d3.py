from module.map.map_base import CampaignMap
from .campaign_base import CampaignBase, Config

MAP = CampaignMap('D3')
MAP.shape = 'I10'
MAP.camera_data = ['D6', 'D8', 'F6', 'F8']
MAP.camera_data_spawn_point = ['D8', 'F8']
MAP.map_data = """
    -- -- ++ -- -- -- ++ -- --
    -- -- -- ++ ++ ++ -- -- --
    -- ++ -- ++ ++ ++ -- ++ --
    -- -- -- ++ ++ ++ -- -- --
    -- ME ++ -- MB -- ++ ME --
    ME -- -- Me -- Me -- -- ME
    -- Me -- MS -- MS -- Me --
    ME -- -- -- MS -- -- -- ME
    -- ME ++ -- __ -- ++ ME --
    ++ ++ ++ SP -- SP ++ ++ ++
"""
MAP.spawn_data = [
    {'battle': 0, 'enemy': 2, 'siren': 2},
    {'battle': 1, 'enemy': 1},
    {'battle': 2, 'enemy': 2, 'siren': 1},
    {'battle': 3, 'enemy': 1},
    {'battle': 4, 'enemy': 2},
    {'battle': 5, 'enemy': 1},
    {'battle': 6, 'boss': 1},
]


class Campaign(CampaignBase):
    MAP = MAP
    ENEMY_FILTER = '1L > 1M > 1E > 1C > 2L > 2M > 2E > 2C > 3L > 3M > 3E > 3C'

    def battle_0(self):
        if self.clear_siren():
            return True
        if self.clear_filter_enemy(self.ENEMY_FILTER, preserve=1):
            return True

        return self.battle_default()

    def battle_5(self):
        if self.clear_siren():
            return True
        if self.clear_filter_enemy(self.ENEMY_FILTER, preserve=0):
            return True

        return self.battle_default()

    def battle_6(self):
        return self.fleet_boss.clear_boss()
