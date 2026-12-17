import copy
import importlib
import os
import random
from datetime import datetime, timedelta

import module.config.server as server
from module.campaign.campaign_base import CampaignBase
from module.campaign.campaign_event import CampaignEvent
from module.campaign.sortie_status import emotion_synced_recently, status_read, status_update
from module.campaign.campaign_ui import MODE_SWITCH_1
from module.config.config import AzurLaneConfig
from module.exception import CampaignEnd, RequestHumanTakeover, ScriptEnd
from module.handler.fast_forward import map_files, to_map_file_name
from module.logger import logger
from module.notify import handle_notify
from module.retire.enhancement import OCR_DOCK_AMOUNT
from module.ui.page import page_campaign, page_dock

# Minutes, skip emotion sync before sortie if synced recently
EMOTION_SYNC_INTERVAL = 10


class CampaignRun(CampaignEvent):
    folder: str
    name: str
    stage: str
    module = None
    config: AzurLaneConfig
    campaign: CampaignBase
    run_count: int
    run_limit: int
    is_stage_loop = False
    # Real emotion is synced from dorm once per task
    emotion_synced = False

    def load_campaign(self, name, folder='campaign_main'):
        """
        Args:
            name (str): Name of .py file under module.campaign.
            folder (str): Name of the file folder under campaign.

        Returns:
            bool: If load.
        """
        if self.module is not None and (folder, name) == (self.folder, self.name):
            return False

        try:
            module = importlib.import_module('.' + name, f'campaign.{folder}')
        except ModuleNotFoundError:
            logger.warning(f'Map file not found: campaign.{folder}.{name}')
            if not os.path.exists(f'./campaign/{folder}'):
                logger.warning(f'Folder not exists: ./campaign/{folder}')
            else:
                files = map_files(folder)
                logger.warning(f'Existing files: {files}')

            logger.critical(f'Possible reason #1: This event ({folder}) does not have {name}')
            logger.critical(f'Possible reason #2: You are using an old Alas, '
                            'please check for update, or make map files yourself using dev_tools/map_extractor.py')
            raise RequestHumanTakeover

        config = copy.deepcopy(self.config).merge(module.Config())
        self.fleet_boss_follow_gui(config, folder=folder, map_config=module.Config)
        self.campaign = module.Campaign(config=config, device=self.device)
        self.module = module
        self.name = name
        self.folder = folder
        self.stage = '-'.join(name.split('_')[1:3]) if folder.startswith('campaign_') else name

        return True

    # Fleet.FleetOrder with a mob fleet and a boss fleet
    FLEET_ORDER_MOB_BOSS = ['fleet1_mob_fleet2_boss', 'fleet1_boss_fleet2_mob']

    def fleet_boss_follow_gui(self, config, folder, map_config):
        """
        Map files of main chapter 2 to 6 set FLEET_BOSS = 1 in Config, mob fleet fights boss as well,
        which overrides Fleet.FleetOrder. Follow Fleet.FleetOrder if it sets a mob fleet and a boss fleet.
        Event maps are unchanged, some of them allow fleet_1 only.

        Args:
            config (AzurLaneConfig): Config merged with map Config.
            folder (str): Name of the file folder under campaign.
            map_config (type): Config class in map file.
        """
        if folder != 'campaign_main':
            return
        if getattr(map_config, 'FLEET_BOSS', None) != 1:
            return
        if not config.Fleet_Fleet2 or config.Fleet_FleetOrder not in self.FLEET_ORDER_MOB_BOSS:
            return
        logger.info(f'Map file sets FLEET_BOSS = 1, follow Fleet.FleetOrder={config.Fleet_FleetOrder} instead')
        # 0 to use FLEET_BOSS from Fleet.FleetOrder, also follows fleet order swapped by emotion later
        config.FLEET_BOSS = 0

    def triggered_stop_condition(self, oil_check=True):
        """
        Returns:
            bool: If triggered a stop condition.
        """
        # Run count limit
        if self.run_limit and self.config.StopCondition_RunCount <= 0:
            logger.hr('Triggered stop condition: Run count')
            self.config.StopCondition_RunCount = 0
            self.config.Scheduler_Enable = False
            handle_notify(
                self.config.Error_OnePushConfig,
                title=f"Alas <{self.config.config_name}> campaign finished",
                content=f"<{self.config.config_name}> {self.name} reached run count limit"
            )
            return True
        # Lv120 limit
        if self.config.StopCondition_ReachLevel and self.campaign.config.LV_TRIGGERED:
            logger.hr(f'Triggered stop condition: Reach level {self.config.StopCondition_ReachLevel}')
            self.config.Scheduler_Enable = False
            handle_notify(
                self.config.Error_OnePushConfig,
                title=f"Alas <{self.config.config_name}> campaign finished",
                content=f"<{self.config.config_name}> {self.name} reached level limit"
            )
            return True
        # Oil limit
        if oil_check:
            oil = self.get_oil()
            if oil < max(500, self.config.StopCondition_OilLimit):
                logger.hr('Triggered stop condition: Oil limit')
                self.oil_limit_delay(oil)
                return True
        # Auto search oil limit
        if self.campaign.auto_search_oil_limit_triggered:
            logger.hr('Triggered stop condition: Auto search oil limit')
            self.oil_limit_delay(self.campaign.auto_search_oil)
            return True
        # If Get a New Ship
        if self.config.StopCondition_GetNewShip and self.campaign.config.GET_SHIP_TRIGGERED:
            logger.hr('Triggered stop condition: Get new ship')
            self.config.Scheduler_Enable = False
            handle_notify(
                self.config.Error_OnePushConfig,
                title=f"Alas <{self.config.config_name}> campaign finished",
                content=f"<{self.config.config_name}> {self.name} got new ship"
            )
            return True
        # Event limit
        if oil_check and self.campaign.event_pt_limit_triggered():
            logger.hr('Triggered stop condition: Event PT limit')
            return True
        # Auto search TaskBalancer
        if self.config.TaskBalancer_Enable and self.campaign.auto_search_coin_limit_triggered:
            logger.hr('Triggered stop condition: Auto search coin limit')
            self.handle_task_balancer()
            return True
        # TaskBalancer
        if oil_check and self.run_count >= 1:
            if self.config.TaskBalancer_Enable and self.triggered_task_balancer():
                logger.hr('Triggered stop condition: Coin limit')
                self.handle_task_balancer()
                return True

        return False

    def oil_limit_delay(self, oil):
        """
        Delay 2~4 hours for oil to recover, and show it in GUI like campaign defeat.
        Status is reset after entering map next time.

        Args:
            oil (int): Current oil amount
        """
        until = datetime.now().replace(microsecond=0) + timedelta(minutes=random.randint(120, 240))
        self.config.task_delay(target=until)
        status_update(self.config, state='oil_limit', until=until, oil=oil,
                      oil_limit=max(500, self.config.StopCondition_OilLimit))

    def _triggered_app_restart(self):
        """
        Returns:
            bool: If triggered a restart condition.
        """
        if not self.campaign.emotion.is_ignore:
            if self.campaign.emotion.triggered_bug():
                logger.info('Triggered restart avoid emotion bug')
                return True

        return False

    def handle_app_restart(self):
        if self._triggered_app_restart():
            self.config.task_call('Restart')
            return True

        return False

    def _get_run_folder(self, name, folder):
        if self.config.task.command == 'GemsFarming':
            if self.stage_is_main(to_map_file_name(name)):
                logger.info(f'Stage name {name} is from campaign_main')
                folder = 'campaign_main'
            else:
                folder = self.config.cross_get('GemsFarming.Campaign.Event')
                if folder is not None:
                    logger.info(f'Stage name {name} is from event {folder}')
                else:
                    logger.warning(f'Cannot get the latest event, fallback to campaign_main')
                    folder = 'campaign_main'
        capsule = self.get_capsule_event(folder)
        return capsule.event_folder if capsule else folder

    def handle_stage_name(self, name, folder, mode='normal'):
        """Convert a stage alias into the map filename for the given campaign."""
        name = to_map_file_name(name)
        # Handle special names SP maps
        if folder == 'event_20201126_cn' and name == 'vsp':
            name = 'sp'
        if folder == 'event_20210723_cn' and name == 'vsp':
            name = 'sp'
        if folder == 'event_20220324_cn' and name == 'esp':
            name = 'sp'
        if folder == 'event_20220818_cn' and name == 'esp':
            name = 'sp'
        if folder == 'event_20221124_cn' and name in ['asp', 'a.sp']:
            name = 'sp'
        if folder == 'event_20240425_cn':
            if name in ['μsp', 'usp', 'iisp']:
                name = 'sp'
            name = name.replace('lsp', 'isp').replace('1sp', 'isp')
            if name == 'isp':
                name = 'isp1'
        if folder == 'event_20240724_cn':
            if name in ['ysp', 'y.sp']:
                name = 'sp'
        # Convert to chapter T
        convert = {
            'a1': 't1',
            'a2': 't2',
            'a3': 't3',
            'a4': 't4',
            'a5': 't5',
            'a6': 't6',
            'sp1': 't1',
            'sp2': 't2',
            'sp3': 't3',
            'sp4': 't4',
            'sp5': 't5',
            'sp6': 't6',
        }
        if folder in [
            'event_20211125_cn',
            'event_20231026_cn',
            'event_20241024_cn',
            'event_20250424_cn',
            'event_20250724_cn',
            'event_20250814_cn',
            'event_20251023_cn',
            'event_20260326_cn',
            'event_20260625_cn',
            'event_20261022_cn',
            'war_archives_20230525_cn',
            'war_archives_20231026_cn',
            'war_archives_20240725_cn',
            'war_archives_20241024_cn',
            'war_archives_20251023_cn',
        ]:
            name = convert.get(name, name)
        # Convert between A/B/C/D and T/HT
        convert = {
            'a1': 't1',
            'a2': 't2',
            'a3': 't3',
            'b1': 't4',
            'b2': 't5',
            'b3': 't6',
            'c1': 'ht1',
            'c2': 'ht2',
            'c3': 'ht3',
            'd1': 'ht4',
            'd2': 'ht5',
            'd3': 'ht6',
        }
        if folder in [
            'event_20200917_cn',
            'event_20221124_cn',
            'event_20230525_cn',
            'war_archives_20200917_cn',
            # chapter T
            'event_20211125_cn',
            'event_20231026_cn',
            'event_20231123_cn',
            'event_20240725_cn',
            'event_20240829_cn',
            'event_20241024_cn',
            'event_20241121_cn',
            'event_20250424_cn',
            'event_20250724_cn',
            'event_20250814_cn',
            'event_20251023_cn',
            'event_20260326_cn',
            'event_20260625_cn',
            'event_20261022_cn',
            'war_archives_20230525_cn',
            'war_archives_20231026_cn',
            'war_archives_20240725_cn',
            'war_archives_20241024_cn',
            'war_archives_20251023_cn',
        ]:
            name = convert.get(name, name)
        else:
            reverse = {v: k for k, v in convert.items()}
            name = reverse.get(name, name)
        # The Alchemist and the Archipelago of Secrets
        # Handle typo
        if folder == 'event_20221124_cn':
            name = name.replace('ht', 'th')
        # Chapter TH has no map_percentage and no 3_stars
        if folder == 'event_20221124_cn' and name.startswith('th'):
            if self.config.StopCondition_MapAchievement != 'non_stop':
                logger.info(f'When running chapter TH of event_20221124_cn, '
                            f'StopCondition.MapAchievement is forced set to threat_safe')
                self.config.override(StopCondition_MapAchievement='threat_safe')
        if folder == 'event_20250724_cn' and name.startswith('ts'):
            if self.config.StopCondition_MapAchievement != 'non_stop':
                logger.info(f'When running chapter TS of event_20250724_cn, '
                            f'StopCondition.MapAchievement is forced set to threat_safe')
                self.config.override(StopCondition_MapAchievement='threat_safe')
        # event_20211125_cn, TSS maps are on time maps
        if folder == 'event_20211125_cn' and 'tss' in name:
            self.config.override(
                StopCondition_OilLimit=0,  # No oil cost
                StopCondition_MapAchievement='100_percent_clear',
                StopCondition_StageIncrease=True,
                Emotion_Mode='ignore',  # No emotion cost
                Fleet_Fleet2=0,  # Has only one fleet
                Submarine_Fleet=0,  # No submarine
            )
        # event_20230817_cn story states
        if folder == 'event_20230817_cn':
            if name.startswith('e0'):
                name = 'a1'
        # event_20240829_cn, TP -> SP
        if folder == 'event_20240829_cn':
            if name == 'tp':
                name = 'sp'
        # Stage loop
        for alias, stages in self.config.STAGE_LOOP_ALIAS.items():
            alias_folder, alias = alias
            if folder == alias_folder and name == alias.lower():
                stages = [i.strip(' \t\r\n') for i in stages.split('>')]
                cycle = len(stages)
                count = int(self.config.StopCondition_RunCount)
                if count == 0:
                    stage = random.choice(stages)
                    logger.info(f'Loop stages in {name.upper()}, run random stage: {stage}')
                else:
                    index = count % cycle
                    index = 0 if index == 0 else cycle - index
                    stage = stages[index]
                    logger.info(f'Loop stages in {name.upper()} with remain run_count={count}, '
                                f'run ordered stage: {stage}')
                name = stage.lower()
                self.is_stage_loop = True
                # disable continuous clear
                logger.info('disable continuous clear')
                self.config.override(StopCondition_MapAchievement='non_stop')
                self.config.override(StopCondition_StageIncrease=False)
        # Convert campaign_main to campaign hard if mode is hard and file exists
        if mode == 'hard' and folder == 'campaign_main' and name in map_files('campaign_hard'):
            folder = 'campaign_hard'
        # event_20240912_cn does not have "Threat: Safe" indicator, fallback MapAchievement
        if folder == 'event_20240912_cn':
            if self.config.StopCondition_MapAchievement == 'threat_safe':
                logger.info(
                    'In event_20240912_cn, MapAchievement=threat_safe fallback to map_3_stars')
                self.config.override(StopCondition_MapAchievement='map_3_stars')
            if self.config.StopCondition_MapAchievement == 'threat_safe_without_3_stars':
                logger.info(
                    'In event_20240912_cn, MapAchievement=threat_safe_without_3_stars fallback to 100_percent_clear')
                self.config.override(StopCondition_MapAchievement='100_percent_clear')
        if folder == 'event_20260417_cn':
            if name in ['vsp', ]:
                name = 'sp'
        return name, folder

    def can_use_auto_search_continue(self):
        # Cannot update map info in auto search menu
        # Close it if map achievement is set
        if self.config.StopCondition_MapAchievement != 'non_stop':
            return False
        # Auto search continue skips fleet preparation, fleet order swapped by emotion won't be applied
        if self.campaign.emotion.is_calculate and self.campaign.emotion.is_auto_swap:
            return False
        # Same as above, mob fleet rotated by emotion won't be applied
        if self.campaign.emotion.is_calculate and self.campaign.emotion.is_rotate:
            return False

        return self.run_count > 0 and self.campaign.map_is_auto_search

    def handle_commission_notice(self):
        """
        Check commission notice.
        If found, stop current task and call commission.

        Raises:
            TaskEnd: If found commission notice.

        Pages:
            in: page_campaign
        """
        if self.campaign.commission_notice_show_at_campaign():
            logger.info('Commission notice found')
            from module.commission.commission import commission_blocked_until
            until = commission_blocked_until(self.config.config_name)
            if until is not None:
                logger.info(f'Commission rewards blocked until {until}, ignore commission notice')
                return
            self.config.task_call('Commission', force_call=True)
            self.config.task_stop('Commission notice found')

    def emotion_sync_available(self):
        """
        Returns:
            bool: If real emotion can be synced from dorm in this task, and not synced yet.
        """
        if self.emotion_synced or not getattr(self.config, 'config_name', None):
            return False
        # Dorm assets are from JP only
        if server.server != 'jp':
            return False
        # Event2 also uses the dorm, including single-fleet orders mapped by recovery floor.
        # Not Main2, Main3, EventA, GemsFarming, etc., they may use other fleets.
        if self.config.task.command not in ['Main', 'Event', 'Event2']:
            return False
        if not self.campaign.emotion.is_calculate:
            return False
        return True

    def emotion_sync_start(self):
        """
        Calculated emotion may differ from the real one, e.g. fleets used in manual play.
        Read real emotion in dorm before the first sortie of this task.

        Returns:
            bool: If synced.

        Pages:
            in: Any
            out: page_dorm, if synced
        """
        if not self.emotion_sync_available():
            return False
        # Reuse a recent reading only when it covers the requested game fleets.
        if getattr(self.config, 'FLEET_ORDER_ROTATE', False):
            # Mob fleets in dorm, boss fleet is not
            numbers = [self.config.FLEET_ROTATE_BASE, self.config.Fleet_Fleet3]
        elif self.config.Fleet_FleetOrder == 'fleet1_all_fleet2_standby':
            # Only the fleet fighting all battles is synced, see emotion_apply()
            numbers = [self.config.Fleet_Fleet1]
        elif self.config.Fleet_FleetOrder == 'fleet1_standby_fleet2_all':
            numbers = [self.config.Fleet_Fleet2]
        else:
            numbers = [n for n in [self.config.Fleet_Fleet1, self.config.Fleet_Fleet2] if n]
        if emotion_synced_recently(status_read(self.config.config_name), numbers, EMOTION_SYNC_INTERVAL):
            logger.info(f'Emotion synced within {EMOTION_SYNC_INTERVAL} minutes, skip emotion sync before sortie')
            return False
        self.device.screenshot()
        self.campaign.device.image = self.device.image
        # Can't go to dorm without retreating, sync in emotion_sync_retry() if emotion is not enough
        if self.campaign.is_in_map() or self.campaign.is_in_auto_search_menu():
            logger.info('In map, skip emotion sync before sortie')
            return False

        self.emotion_synced = True
        from module.combat.emotion_sync import EmotionSync
        return EmotionSync(config=self.config, device=self.device).emotion_sync(self.campaign.emotion)

    def emotion_sync_retry(self, error):
        """
        Calculated emotion may differ from the real one. Before waiting for emotion,
        read real emotion in dorm and check again, if not synced at the start of this task.

        Args:
            error (ScriptEnd):

        Returns:
            bool: True to run campaign again, emotion will be checked with the real one,
                and the task is delayed again if still not enough.

        Pages:
            in: Any
            out: page_dorm, if synced
        """
        if str(error) != 'Emotion control' or not self.emotion_sync_available():
            return False

        self.emotion_synced = True
        from module.combat.emotion_sync import EmotionSync
        if not EmotionSync(config=self.config, device=self.device).emotion_sync(self.campaign.emotion):
            return False
        # Undo the task delay of calculated emotion, check_reduce() delays again if real emotion is not enough
        self.config.task_delay(minute=0)
        return True

    def enhance_between_sorties_triggered(self):
        """
        Returns:
            bool: If should enhance outside the map after this run.
        """
        if self.config.Retirement_RetireMode != 'enhance':
            return False
        interval = self.config.Enhance_SortieInterval
        if interval <= 0:
            return False
        return self.run_count > 0 and self.run_count % interval == 0

    def enhance_between_sorties(self):
        """
        When dock is full in map, ships to enhance are mostly in sortie and cannot be enhanced,
        then it falls back to one click retire.
        Enhance outside the map every `Enhance_SortieInterval` runs instead.

        Returns:
            bool: If enhanced.

        Pages:
            in: Any
            out: page_dock, if enhanced
        """
        if not self.enhance_between_sorties_triggered():
            return False

        if not self.device.has_cached_image:
            self.device.screenshot()
        self.campaign.device.image = self.device.image
        if self.campaign.is_in_map():
            logger.info('In map, skip enhance between sorties')
            return False
        if self.campaign.is_in_auto_search_menu():
            self.campaign.ensure_auto_search_exit()

        logger.hr(f'Enhance after {self.run_count} runs', level=1)
        self.campaign.ui_ensure(page_dock)
        self.campaign.handle_dock_cards_loading()
        total = self.campaign.enhance_ships()
        _, remain, _ = OCR_DOCK_AMOUNT.ocr(self.device.image)
        logger.info(f'Enhanced {total}, the remaining spare dock amount is {remain}')
        # Same as handle_retirement(), retire directly when dock is full in map
        self.campaign._unable_to_enhance = not total or remain < 3
        self.device.click_record_clear()
        return True

    def run(self, name, folder='campaign_main', mode='normal', total=0):
        """
        Args:
            name (str): Name of .py file.
            folder (str): Name of the file folder under campaign.
            mode (str): `normal` or `hard`
            total (int):
        """
        folder = self._get_run_folder(name, folder)
        return self.run_stage(name, folder, mode=mode, total=total)

    def run_stage(self, name, folder, mode='normal', total=0):
        """Run a stage in a known campaign folder."""
        name, folder = self.handle_stage_name(name, folder, mode=mode)
        self.config.override(Campaign_Name=name, Campaign_Event=folder)
        self.load_campaign(name, folder=folder)
        self.emotion_synced = False
        self.run_count = 0
        self.run_limit = self.config.StopCondition_RunCount
        from module.dorm.auto import before_sortie, enabled
        placement_pending = enabled(self.campaign.config)
        if placement_pending:
            self.emotion_synced = True
            self.device.screenshot()
            self.campaign.ensure_auto_search_exit()
        else:
            self.emotion_sync_start()
        while 1:
            # End
            if total and self.run_count >= total:
                break
            if self.campaign.event_time_limit_triggered():
                self.config.task_stop()

            # Log
            logger.hr(name, level=1)
            logger.info(f'Campaign run: event="{folder}", name={name}')
            if self.config.StopCondition_RunCount > 0:
                logger.info(f'Count remain: {self.config.StopCondition_RunCount}')
            else:
                logger.info(f'Count: {self.run_count}')

            # UI ensure
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            if not self.device.has_cached_image:
                self.device.screenshot()
            self.campaign.device.image = self.device.image
            if self.campaign.is_in_map():
                logger.info('Already in map, retreating.')
                try:
                    self.campaign.withdraw()
                except CampaignEnd:
                    pass
                self.campaign.ensure_campaign_ui(name=self.stage, mode=mode)
            elif self.campaign.is_in_auto_search_menu():
                if self.can_use_auto_search_continue():
                    logger.info('In auto search menu, skip ensure_campaign_ui.')
                else:
                    logger.info('In auto search menu, closing.')
                    # Because event_20240725 task balancer delete self.campaign.ensure_auto_search_exit()
                    self.campaign.ensure_campaign_ui(name=self.stage, mode=mode)
            else:
                self.campaign.ensure_campaign_ui(name=self.stage, mode=mode)            
            self.config.override(Campaign_Mode=self.campaign.config.Campaign_Mode)
            self.disable_raid_on_event()
            self.handle_commission_notice()

            # if in hard mode, check remain times
            if self.ui_page_appear(page_campaign) and MODE_SWITCH_1.get(main=self) == 'normal':
                from module.hard.hard import OCR_HARD_REMAIN
                remain = OCR_HARD_REMAIN.ocr(self.device.image)
                if not remain:
                    logger.info('Remaining number of times of hard mode campaign_main is 0, delay task to next day')
                    self.config.task_delay(server_update=True)
                    break

            # End
            if self.triggered_stop_condition(oil_check=not self.campaign.is_in_auto_search_menu()):
                break

            # Run
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            try:
                if placement_pending:
                    placement_pending = False
                    if before_sortie(self.campaign):
                        continue
                self.campaign.run()
            except ScriptEnd as e:
                logger.hr('Script end')
                logger.info(str(e))
                if self.emotion_sync_retry(e):
                    continue
                break

            # After run
            self.run_count += 1
            if self.config.StopCondition_RunCount:
                self.config.StopCondition_RunCount -= 1
            # End
            if self.triggered_stop_condition(oil_check=False):
                break
            # One-time stage limit
            if self.campaign.config.MAP_IS_ONE_TIME_STAGE:
                if self.run_count >= 1:
                    logger.hr('Triggered one-time stage limit')
                    self.campaign.handle_map_stop()
                    break
            # Loop stages
            if self.is_stage_loop:
                if self.run_count >= 1:
                    logger.hr('Triggered loop stage switch')
                    break
            # Scheduler
            if self.config.task_switched():
                self.campaign.ensure_auto_search_exit()
                self.config.task_stop()
            # Enhance outside the map, after stop checks to avoid a dock trip before the task stops
            if total and self.run_count >= total:
                break
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            self.enhance_between_sorties()

        self.campaign.ensure_auto_search_exit()
