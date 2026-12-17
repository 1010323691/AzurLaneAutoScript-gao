from module.campaign.campaign_base import CampaignBase as Base


class CampaignBase(Base):
    # The game's quick-retire fallback may also select elite ships.
    def _retire_handler(self, mode=None):
        if self._unable_to_enhance and mode == 'one_click_retire':
            return super()._retire_handler(mode='old_retire')
        return super()._retire_handler(mode=mode)

    @property
    def _retire_rarity(self):
        return super()._retire_rarity.intersection({'N', 'R'})

    @property
    def _retire_amount(self):
        return min(super()._retire_amount, 10)


class Config:
    MAP_SIREN_TEMPLATE = []
    MOVABLE_ENEMY_TURN = (2,)
    MAP_HAS_SIREN = True
    MAP_HAS_MOVABLE_ENEMY = True
    MAP_HAS_MAP_STORY = False
    MAP_HAS_FLEET_STEP = True
    MAP_HAS_AMBUSH = False
    MAP_HAS_MYSTERY = False

    MAP_CHAPTER_SWITCH_20241219 = True
    STAGE_ENTRANCE = ['half', '20240725']
    MAP_HAS_MODE_SWITCH = True
    STAGE_INCREASE_AB = True
    MAP_SIREN_HAS_BOSS_ICON_SMALL = True
    INTERNAL_LINES_FIND_PEAKS_PARAMETERS = {
        'height': (80, 255 - 17),
        'width': (0.9, 10),
        'prominence': 10,
        'distance': 35,
    }
    EDGE_LINES_FIND_PEAKS_PARAMETERS = {
        'height': (255 - 17, 255),
        'prominence': 10,
        'distance': 50,
        'wlen': 1000
    }
    HOMO_EDGE_COLOR_RANGE = (0, 17)
    HOMO_EDGE_HOUGHLINES_THRESHOLD = 300
    MAP_ENSURE_EDGE_INSIGHT_CORNER = 'bottom'
    MAP_SWIPE_MULTIPLY = (1.266, 1.289)
    MAP_SWIPE_MULTIPLY_MINITOUCH = (1.224, 1.247)
    MAP_SWIPE_MULTIPLY_MAATOUCH = (1.188, 1.210)
