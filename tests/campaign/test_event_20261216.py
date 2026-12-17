from copy import deepcopy
from importlib import import_module
from unittest.mock import Mock, patch

import pytest
from module.base.utils import node2location
from module.eventstory.eventstory import EventStory
from module.eventstory.eventstory_base import EventStoryBase
from module.ui.page import page_event


def test_jp_story_with_previous_coalition():
    config = Mock(Campaign_Event='campaign_main')
    config.cross_get.side_effect = {
        'Coalition.Campaign.Event': 'coalition_20261124',
        'Event.Campaign.Event': 'event_20261216_cn',
    }.get
    task = object.__new__(EventStory)
    task.config, task.device = config, Mock()
    with patch.object(EventStoryBase, 'run', autospec=True) as run:
        task.run()
    run.assert_called_once()
    story = run.call_args.args[0]
    assert story.story_page == page_event
    assert not story.allow_event_battle_kill_game


@pytest.mark.parametrize('stage,boss,turn', [
    ('a1', 'C2', 3), ('a2', 'E3', 4), ('a3', 'I5', 4),
    ('b1', 'C8', 4), ('b2', 'E7 F7', 5), ('b3', 'E5', 5),
    ('c1', 'C2', 4), ('c2', 'E3', 4), ('c3', 'I5', 5),
    ('d1', 'C8', 5), ('d2', 'E7 F7', 6), ('d3', 'E5', 6),
    ('sp', 'E5', 7), ('extra', 'F6', 0),
])
def test_first_clear(stage, boss, turn):
    module = import_module(f'campaign.event_20261216_cn.{stage}')
    chart = deepcopy(module.Campaign.MAP)
    assert chart.name == stage.upper()
    assert module.Config.MAP_CHAPTER_SWITCH_20241219
    bosses = {node2location(cell) for cell in boss.split()}
    assert {grid.location for grid in chart if grid.may_boss} == bosses
    assert [wave['battle'] for wave in chart.spawn_data if wave.get('boss')] == [turn]
    assert hasattr(module.Campaign, f'battle_{turn}')
    starts = [grid for grid in chart if grid.is_spawn_point]
    assert len(starts) == (1 if stage == 'extra' else 2)
    chart.grid_connection_initial()
    for start in starts:
        chart.find_path_initial(start, has_ambush=False)
        assert all(chart[cell].is_accessible for cell in bosses)


def test_sp_fixed_enemies():
    from campaign.event_20261216_cn import sp
    from module.config.config_manual import ManualConfig

    class Config(sp.Config, ManualConfig):
        FLEET_2 = False

    task = object.__new__(sp.Campaign)
    task.config = Config()
    task.map_data_init(deepcopy(sp.MAP))
    assert {g.location for g in task.map if g.is_siren} == {
        node2location(cell) for cell in ('C6', 'G6', 'D7', 'F7')
    }
    assert sum(g.is_enemy for g in task.map) == 10


def test_enhance_fallback_limits_retirement():
    from campaign.event_20261216_cn.campaign_base import CampaignBase
    from module.retire.retirement import Retirement

    task = object.__new__(CampaignBase)
    task.config = Mock(Retirement_RetireMode='enhance', OldRetire_N=True, OldRetire_R=True,
                       OldRetire_SR=True, OldRetire_SSR=True)
    task._unable_to_enhance = True
    with patch.object(Retirement, '_retire_handler') as retire:
        task._retire_handler(mode='one_click_retire')
        retire.assert_called_once_with(mode='old_retire')
    assert task._retire_rarity == {'N', 'R'}
    assert task._retire_amount == 10
