import pytest
import sys
from human_browser.lab import command, validate


def key(kind, key='a', code='KeyA', mods=0):
    return dict(type=kind,key=key,code=code,keyCode=65,modifiers=mods,t=1)


def test_keys_preserve_separate_down_up_and_shortcuts():
    method, down = command(key('keydown', 'ф'))
    assert method == 'Input.dispatchKeyEvent' and down['text'] == 'ф'
    assert command(key('keyup'))[1]['type'] == 'keyUp'
    shortcut = command(key('keydown', mods=4 if sys.platform == 'darwin' else 2))[1]
    assert shortcut['commands'] == ['selectAll'] and 'text' not in shortcut
    assert command(key('keydown', 'Enter', 'Enter'))[1]['text'] == '\r'


def test_mouse_wheel_and_double_click():
    event = dict(type='mouseup',x=12,y=30,buttons=0,button=0,detail=2)
    assert command(event)[1]['clickCount'] == 2
    event.update(type='wheel',dx=2,dy=-90)
    assert command(event)[1]['deltaY'] == -90


def test_reject_unsupported_input_and_invalid_timing():
    for event in [dict(type='input',t=1,inputType='insertFromPaste'),
                  dict(type='input',t=1,composing=True),dict(type='wheel',t=1,deltaMode=1),
                  dict(type='mousemove',t=float('nan'))]:
        with pytest.raises(ValueError):
            validate({'version':1,'events':[event]})
    with pytest.raises(ValueError):
        validate({'version':1,'events':[dict(type='input',t=2),dict(type='input',t=1)]})


def test_observations_are_not_dispatched_twice():
    events = [key('keydown'),dict(type='input',t=2),dict(type='scroll',t=3)]
    assert validate({'version':1,'events':events}) == events[:1]
