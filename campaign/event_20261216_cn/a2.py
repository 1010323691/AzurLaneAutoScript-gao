from module.map.map_base import CampaignMap
from .campaign_base import CampaignBase, Config

MAP = CampaignMap('A2')
MAP.shape = 'I7'
MAP.camera_data = ['D2', 'D5', 'F2', 'F5']
MAP.camera_data_spawn_point = ['D5']
MAP.map_data = """
    ME -- -- -- ME -- ME -- ME
    -- Me -- Me ++ ++ -- ME --
    ++ -- -- -- MB ++ -- ++ --
    -- MS -- ++ -- Me -- ++ --
    -- -- MS -- __ -- -- ME --
    SP -- -- MS -- Me -- -- --
    ++ SP -- -- ++ ++ ++ ME ME
"""
MAP.spawn_data = [
    {'battle': 0, 'enemy': 2, 'siren': 1},
    {'battle': 1, 'enemy': 1},
    {'battle': 2, 'enemy': 1},
    {'battle': 3, 'enemy': 1},
    {'battle': 4, 'enemy': 1, 'boss': 1},
]


class Campaign(CampaignBase):
    MAP = MAP
    ENEMY_FILTER = '1L > 1M > 1E > 1C > 2L > 2M > 2E > 2C > 3L > 3M > 3E > 3C'

    def battle_0(self):
        if self.clear_siren():
            return True
        if self.clear_filter_enemy(self.ENEMY_FILTER, preserve=0):
            return True

        return self.battle_default()

    def battle_4(self):
        return self.clear_boss()
