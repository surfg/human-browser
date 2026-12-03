import asyncio
import random

import pytest

from human_browser.browser import HumanBrowser
from human_browser.config import DEFAULTS, load_config
from human_browser.humanize import KeyStep, apply_plan, scroll_plan, typing_plan


def test_personal_cadence_and_final_text():
    cfg = dict(DEFAULTS['typing'], cadence_ms=[[60, 120], [180, 90]], typo_rate=.3)
    for seed in range(50):
        plan = typing_plan('Привет мир abc', cfg, random.Random(seed))
        assert apply_plan(plan) == 'Привет мир abc'
        assert all((s.delay_ms, s.hold_ms) in [(60,120),(180,90)] for s in plan if s.key != 'Backspace')


def test_scroll_gestures_preserve_distance_and_sign():
    cfg = dict(DEFAULTS['scroll'], gesture_samples=[[[1,8],[5,8],[15,9],[5,8],[1,8]]])
    for distance in [0,.01,15,90,-130.5]:
        plan = scroll_plan(distance, cfg, random.Random(4))
        assert sum(d for d,_ in plan) == pytest.approx(distance)
        assert all(gap > 0 and d*distance > 0 for d,gap in plan)


def test_rollover_and_modifier_boundary():
    async def check():
        b = HumanBrowser(load_config(overrides={'typing':{'rollover':True}}))
        events = []
        async def emit(kind, **params):
            events.append((kind, params['key']))
        b._key = emit
        await b._type_plan([KeyStep('a',0,100),KeyStep('b',10,100),KeyStep('A',10,1)])
        assert events[:2] == [('keyDown','a'),('keyDown','b')]
        assert events.index(('keyUp','a')) < events.index(('rawKeyDown','Shift'))
        assert events.index(('keyUp','b')) < events.index(('rawKeyDown','Shift'))
        assert events[-1] == ('keyUp','Shift')
    asyncio.run(check())


def test_same_physical_key_does_not_overlap_and_cancel_releases():
    async def check():
        b = HumanBrowser(load_config(overrides={'typing':{'rollover':True}}))
        events=[]
        async def emit(kind, **params):
            events.append((kind,params['key']))
        b._key=emit
        await b._type_plan([KeyStep('a',0,30),KeyStep('a',1,30)])
        assert events == [('keyDown','a'),('keyUp','a')]*2
        events.clear()
        task=asyncio.create_task(b._type_plan([KeyStep('b',0,1000),KeyStep('c',2000,100)]))
        await asyncio.sleep(.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert events == [('keyDown','b'),('keyUp','b')]
    asyncio.run(check())


def test_extracted_profile_has_only_motor_data():
    from human_browser.calibration import analyze
    events=[]
    for i in range(25):
        events.extend([dict(type='keydown',t=i*200,key='я',code='KeyZ'),
                       dict(type='keyup',t=i*200+100,key='я',code='KeyZ')])
    events.extend(dict(type='wheel',t=6000+i*8,dy=10,deltaMode=0) for i in range(10))
    summary,profile=analyze({'events':events,'duration':7000})
    assert summary['hold_ms']['p50']==100
    assert summary['rollover_count']==0
    assert profile['typing']['cadence_ms']==[[200.0,100.0]]*24
    assert set(profile)=={'typing','scroll'}
    assert all(isinstance(v,(int,float)) for g in profile['scroll']['gesture_samples'] for pair in g for v in pair)


def test_profile_path_and_explicit_overrides(tmp_path):
    import json
    (tmp_path/'profile.json').write_text(json.dumps({'typing':{'cadence_ms':[[100,80]],'rollover':True}}))
    cfg=tmp_path/'config.yaml'
    cfg.write_text('motor_profile: profile.json\n')
    loaded=load_config(cfg,overrides={'typing':{'rollover':False}})
    assert loaded['typing']['cadence_ms']==[[100,80]]
    assert loaded['typing']['rollover'] is False
    cfg.write_text('motor_profile: missing.json\n')
    with pytest.warns(UserWarning,match='using base settings'):
        assert not load_config(cfg)['typing'].get('cadence_ms')
