from module.config.config_updater import ConfigUpdater


def test_event_sp_season_change():
    updater = ConfigUpdater()
    config = updater.config_update({})
    event = config['Event2']['Campaign']['Event']
    sp = config['EventSp']
    assert sp['Campaign']['Event'] == event
    assert not sp['Scheduler']['Enable']
    sp['Scheduler']['Enable'] = True
    sp['StopCondition']['OilLimit'] = 1200
    assert updater.config_update(config)['EventSp'] == sp

    config['Event2']['Campaign']['Event'] = sp['Campaign']['Event'] = 'expired'
    updated = updater.config_update(config)
    assert updated['EventSp']['Campaign']['Event'] == event
    assert not updated['EventSp']['Scheduler']['Enable']
    assert updated['EventSp']['StopCondition']['OilLimit'] == 1200


def test_event_sp_gui_change():
    config = ConfigUpdater().config_update({})
    sp = config['EventSp']
    previous = sp['Campaign']['Event']
    config['Event2']['Campaign']['Event'] = 'new_event'
    sp['Scheduler']['Enable'] = True
    assert ConfigUpdater.sync_event_sp(config, previous)
    assert not sp['Scheduler']['Enable']
    assert sp['Campaign']['Event'] == 'new_event'

    # A user can select the event and enable SP in one GUI save.
    sp['Scheduler']['Enable'] = True
    assert not ConfigUpdater.sync_event_sp(config, previous, explicit_enable=True)
    assert sp['Scheduler']['Enable']


def test_initial_event_binding_preserves_explicit_switch():
    updater = ConfigUpdater()
    template = updater.config_update({}, is_template=True)
    template['EventSp']['Scheduler']['Enable'] = True
    assert updater.config_update(template)['EventSp']['Scheduler']['Enable']
