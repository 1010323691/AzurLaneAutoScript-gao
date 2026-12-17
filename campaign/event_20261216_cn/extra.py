from module.map.map_base import CampaignMap
from .campaign_base import CampaignBase, Config as EventConfig

# EXTRA 2080051 and 2080052 share one layout.
MAP = CampaignMap('EXTRA')
MAP.shape = 'I7'
MAP.camera_data = ['E6']
MAP.camera_data_spawn_point = ['E6']
MAP.map_data = """
    -- -- ++ -- -- -- ++ -- --
    -- -- -- ++ ++ ++ -- -- --
    -- ++ -- ++ ++ ++ -- ++ --
    -- -- -- ++ ++ ++ -- -- --
    -- -- ++ -- -- -- ++ -- --
    -- -- -- SP -- MB -- -- --
    -- -- -- -- -- -- -- -- --
"""
MAP.spawn_data = [{'battle': 0, 'boss': 1}]


class Config(EventConfig):
    MAP_IS_ONE_TIME_STAGE = True
    MAP_HAS_SIREN = False
    MAP_HAS_MOVABLE_ENEMY = False
    MAP_HAS_FLEET_STEP = False
    FLEET_2 = 0
    FLEET_BOSS = 1
    SUBMARINE = 0
    STAR_REQUIRE_1 = 0
    STAR_REQUIRE_2 = 0
    STAR_REQUIRE_3 = 0


class Campaign(CampaignBase):
    MAP = MAP

    def battle_0(self):
        return self.clear_boss()
