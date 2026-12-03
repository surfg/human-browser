"""Physical key mapping: character -> (code, windowsVirtualKeyCode, shift).

Includes neighboring keys for plausible typos. Supports English QWERTY
and Russian JCUKEN layouts.
"""
from __future__ import annotations

CODES = [
    ["Backquote", "Digit1", "Digit2", "Digit3", "Digit4", "Digit5", "Digit6", "Digit7",
     "Digit8", "Digit9", "Digit0", "Minus", "Equal"],
    ["KeyQ", "KeyW", "KeyE", "KeyR", "KeyT", "KeyY", "KeyU", "KeyI", "KeyO", "KeyP",
     "BracketLeft", "BracketRight", "Backslash"],
    ["KeyA", "KeyS", "KeyD", "KeyF", "KeyG", "KeyH", "KeyJ", "KeyK", "KeyL", "Semicolon", "Quote"],
    ["KeyZ", "KeyX", "KeyC", "KeyV", "KeyB", "KeyN", "KeyM", "Comma", "Period", "Slash"],
]

LAYOUTS = {
    "en": (
        ["`1234567890-=", "qwertyuiop[]\\", "asdfghjkl;'", "zxcvbnm,./"],
        ["~!@#$%^&*()_+", "QWERTYUIOP{}|", 'ASDFGHJKL:"', "ZXCVBNM<>?"],
    ),
    "ru": (
        ["ё1234567890-=", "йцукенгшщзхъ\\", "фывапролджэ", "ячсмитьбю."],
        ['Ё!"№;%:?*()_+', "ЙЦУКЕНГШЩЗХЪ/", "ФЫВАПРОЛДЖЭ", "ЯЧСМИТЬБЮ,"],
    ),
}

_OEM_VK = {
    "Backquote": 192, "Minus": 189, "Equal": 187, "BracketLeft": 219, "BracketRight": 221,
    "Backslash": 220, "Semicolon": 186, "Quote": 222, "Comma": 188, "Period": 190, "Slash": 191,
}


def _vk(code: str) -> int:
    if code.startswith("Key"):
        return ord(code[3])
    if code.startswith("Digit"):
        return ord(code[5])
    return _OEM_VK[code]


# char -> (code, vk, shift, layout, row, col)
KEYMAP: dict[str, tuple[str, int, bool, str, int, int]] = {}
for _lay, (_plain, _shifted) in LAYOUTS.items():
    for _r, (_prow, _srow) in enumerate(zip(_plain, _shifted)):
        for _c, (_p, _s) in enumerate(zip(_prow, _srow)):
            _code = CODES[_r][_c]
            KEYMAP.setdefault(_p, (_code, _vk(_code), False, _lay, _r, _c))
            KEYMAP.setdefault(_s, (_code, _vk(_code), True, _lay, _r, _c))
KEYMAP[" "] = ("Space", 32, False, "any", -1, -1)

SPECIAL_KEYS = {
    "Enter": ("Enter", 13, "\r"), "Backspace": ("Backspace", 8, None), "Tab": ("Tab", 9, None),
    "Escape": ("Escape", 27, None), "Delete": ("Delete", 46, None),
    "ArrowLeft": ("ArrowLeft", 37, None), "ArrowUp": ("ArrowUp", 38, None),
    "ArrowRight": ("ArrowRight", 39, None), "ArrowDown": ("ArrowDown", 40, None),
    "Home": ("Home", 36, None), "End": ("End", 35, None),
    "PageUp": ("PageUp", 33, None), "PageDown": ("PageDown", 34, None),
}

MODIFIERS = {  # name -> (key, code, vk, bit)
    "Alt": ("Alt", "AltLeft", 18, 1), "Control": ("Control", "ControlLeft", 17, 2),
    "Meta": ("Meta", "MetaLeft", 91, 4), "Shift": ("Shift", "ShiftLeft", 16, 8),
}


def neighbors(ch: str) -> list[str]:
    """Letters on neighboring keys in the same layout, for plausible typos."""
    info = KEYMAP.get(ch)
    if not info or not ch.isalpha():
        return []
    _, _, shift, lay, r, c = info
    plain, shifted = LAYOUTS[lay]
    rows = shifted if shift else plain
    out = []
    # Staggered rows: neighbors above are c, c+1; neighbors below are c-1, c.
    for dr, dcs in ((0, (-1, 1)), (-1, (0, 1)), (1, (-1, 0))):
        rr = r + dr
        if not 0 <= rr < len(rows):
            continue
        for dc in dcs:
            cc = c + dc
            if 0 <= cc < len(rows[rr]) and rows[rr][cc].isalpha():
                out.append(rows[rr][cc])
    return out
