"""Precomputed card rectangles for Context Menu placement without runtime XML parsing."""
import math

_HOME_GROUP_X = 196
_HOME_TOP_SLIDE_X = -116
_HOME_LIST_X = -48
_HOME_LIST_Y = 210

_INFO_GROUP_X = 196
_INFO_TOP_SLIDE_Y = 120
_INFO_TOP_SCALE = 0.86

# (kind, orient, x, y, width, lay_w, lay_h, card_x, card_y, card_w, card_h, zoom)
# zoom is (scale, cx, cy) or None.
_HOME_BOARD = {
    1: ('list', 'horizontal', -44, 12, 968, 968, 600, 44, 40, 880, 495, (1.1, 440.0, 495.0)),
    2: ('panel', 'vertical', 920, 12, 730, 365, 268, 24, 40, 335, 189, (1.1, 167.0, 189.0)),
}
_HOME_HERO = ('fixedlist', 'horizontal', -24, 330, 1692, 456, 352, 24, 40, 416, 232, (1.1, 208.0, 232.0))
_HOME_ROWS = {
    'poster': (420, ('fixedlist', 'horizontal', -24, 40, 1692, 192, 360, 24, 40, 160, 240, (1.1, 80.0, 240.0))),
    'landscape': (412, ('fixedlist', 'horizontal', -24, 40, 1692, 456, 352, 24, 40, 416, 232, (1.1, 208.0, 232.0))),
    'square': (380, ('fixedlist', 'horizontal', -24, 40, 1692, 266, 350, 24, 40, 230, 230, (1.1, 115.0, 230.0))),
    'livetv': (380, ('list', 'horizontal', -48, 48, 1692, 334, 322, 48, 48, 300, 169, (1.1, 150.0, 169.0))),
}

_PERSON_SPEC = ('fixedlist', 'horizontal', -24, 608, 1644, 229, 410, 24, 40, 189, 283, (1.1, 94.5, 283.0))

_LIVE_SPECS = {
    610: ('list', 'horizontal', 148, 338, 1692, 334, 322, 48, 48, 300, 169, (1.1, 150.0, 169.0)),
    620: ('list', 'horizontal', 148, 708, 1692, 334, 322, 48, 48, 300, 169, (1.1, 150.0, 169.0)),
}

# Discover sits inside group(196, 0, InfoContentMotion) -> grouplist 5000(-48, 210) -> board/row groups(left=48).
_DISCOVER_SPECS = {
    510: (0, ('list', 'horizontal', -44, 12, 968, 968, 600, 44, 52, 880, 495, (1.1, 440.0, 495.0))),
    511: (0, ('panel', 'vertical', 920, 12, 730, 365, 268, 24, 40, 335, 189, (1.1, 167.0, 189.0))),
    512: (602, ('fixedlist', 'horizontal', -24, 40, 1692, 229, 392, 24, 40, 189, 283, (1.1, 94.5, 283.0))),
}

_LIBRARY_SPECS = {
    4200: ('panel', 'vertical', -24, 110, 1680, 266, 352, 24, 40, 230, 230, (1.1, 115.0, 230.0)),
    4201: ('panel', 'vertical', -24, 110, 1680, 420, 336, 24, 40, 380, 214, (1.1, 190.0, 214.0)),
    4202: ('panel', 'vertical', -24, 110, 1680, 229, 405, 24, 40, 189, 283, (1.1, 94.5, 283.0)),
    4203: ('panel', 'vertical', -24, 110, 1680, 274, 332, 24, 40, 210, 210, (1.1, 105.0, 210.0)),
    4204: ('panel', 'vertical', -24, 110, 1680, 560, 415, 24, 40, 520, 293, (1.1, 260.0, 293.0)),
    4205: ('panel', 'vertical', 480, 110, 1176, 232, 422, 24, 40, 200, 300, (1.1, 100.0, 300.0)),
    4206: ('fixedlist', 'horizontal', -56, 540, 1720, 266, 390, 56, 60, 230, 230, (1.1, 115.0, 230.0)),
    4207: ('fixedlist', 'horizontal', -56, 540, 1720, 456, 390, 56, 60, 416, 232, (1.1, 208.0, 232.0)),
    4208: ('fixedlist', 'horizontal', -56, 540, 1720, 229, 440, 56, 60, 189, 283, (1.1, 94.5, 283.0)),
    4209: ('fixedlist', 'horizontal', -24, 560, 1680, 274, 332, 24, 40, 210, 210, (1.1, 105.0, 210.0)),
    4210: ('fixedlist', 'horizontal', -24, 560, 1680, 528, 397, 24, 40, 488, 275, (1.1, 244.0, 275.0)),
    4211: ('fixedlist', 'horizontal', -24, 560, 1680, 840, 434, 24, 40, 736, 312, (1.1, 368.0, 312.0)),
    4212: ('list', 'vertical', -64, 150, 766, 766, 74, 48, 4, 670, 70, None),
    4213: ('list', 'vertical', -64, 150, 1256, 1256, 80, 48, 4, 1160, 76, None),
    4214: ('list', 'vertical', -64, 150, 1756, 1756, 80, 48, 4, 1660, 76, None),
    4215: ('list', 'vertical', -64, 150, 1256, 1256, 200, 48, 4, 1160, 196, None),
    4216: ('list', 'vertical', -64, 150, 1756, 1756, 224, 48, 4, 1660, 220, None),
    4217: ('fixedlist', 'horizontal', -24, 550, 1680, 266, 352, 24, 40, 230, 230, (1.1, 115.0, 230.0)),
    4218: ('fixedlist', 'horizontal', -24, 550, 1680, 456, 354, 24, 40, 416, 232, (1.1, 208.0, 232.0)),
    4219: ('fixedlist', 'horizontal', -24, 550, 1680, 229, 405, 24, 40, 189, 283, (1.1, 94.5, 283.0)),
    4220: ('fixedlist', 'horizontal', -24, 550, 1680, 274, 332, 24, 40, 210, 210, (1.1, 105.0, 210.0)),
    4221: ('fixedlist', 'horizontal', -24, 550, 1680, 528, 397, 24, 40, 488, 275, (1.1, 244.0, 275.0)),
    4222: ('list', 'vertical', 440, 200, 1230, 1230, 200, 48, 4, 1134, 196, None),
    4223: ('panel', 'vertical', 480, 160, 1176, 232, 422, 24, 40, 200, 300, (1.1, 100.0, 300.0)),
    4224: ('list', 'vertical', -64, 220, 1256, 1256, 200, 48, 4, 1160, 196, None),
    4225: ('list', 'vertical', -64, 220, 1756, 1756, 224, 48, 4, 1660, 220, None),
}

_SEARCH_ROWS = (
    (610, 'top', 444, 392),
    (611, 'movies', 444, 392),
    (612, 'tvshows', 444, 392),
    (613, 'episodes', 264, 220),
    (614, 'music', 348, 304),
    (615, 'spotify', 348, 304),
    (616, 'people', 348, 304),
    (617, 'collections', 444, 392),
    (618, 'genres', 348, 304),
    (619, 'plex', 444, 392),
)

_SEARCH_CARDS = {
    'poster': (24, 36, 189, 283, (1.1, 94.5, 283.0)),
    'landscape': (24, 213, 189, 106, (1.1, 94.5, 106.0)),
    'square': (24, 130, 189, 189, (1.1, 94.5, 189.0)),
    'circle': (24, 130, 189, 189, (1.1, 94.5, 189.0)),
}

_SEARCH_COMPACT_CARDS = {
    'poster': (24, 40, 133, 200, (1.1, 66.5, 200.0)),
    'landscape': (24, 165, 133, 75, (1.1, 66.5, 75.0)),
    'square': (24, 107, 133, 133, (1.1, 66.5, 133.0)),
    'circle': (24, 107, 133, 133, (1.1, 66.5, 133.0)),
}


def _apply_spec(origin_x, origin_y, spec, position):
    kind, orient, cx, cy, width, lay_w, lay_h, card_x, card_y, card_w, card_h, zoom = spec
    x = float(origin_x + cx)
    y = float(origin_y + cy)
    if kind == 'panel':
        columns = max(1, int(width // lay_w))
        x += (position % columns) * lay_w
        y += (position // columns) * lay_h
    elif kind != 'fixedlist':
        if orient == 'vertical':
            y += position * lay_h
        else:
            x += position * lay_w
    x += card_x
    y += card_y
    w = float(card_w)
    h = float(card_h)
    if zoom is not None:
        scale, zcx, zcy = zoom
        x -= zcx * (scale - 1.0)
        y -= zcy * (scale - 1.0)
        w *= scale
        h *= scale
    return x, y, w, h


def _apply_info_motion(rect, group_x, top_nav):
    if not top_nav:
        return rect
    x, y, w, h = rect
    gx = float(group_x)
    gy = float(_INFO_TOP_SLIDE_Y)
    return (gx + (x - gx) * _INFO_TOP_SCALE,
            gy + (y - gy) * _INFO_TOP_SCALE,
            w * _INFO_TOP_SCALE,
            h * _INFO_TOP_SCALE)


def _finish(rect):
    x, y, w, h = rect
    return (math.floor(round(x, 4)), math.floor(round(y, 4)),
            math.ceil(round(w, 4)), math.ceil(round(h, 4)))


def _slot_geometry(slot_info):
    """Return (group_height, container_specs_by_offset) for one Home widget slot."""
    if not slot_info.get('id'):
        return None
    if slot_info.get('state') != 'ready':
        return 260, {}
    layout = slot_info.get('layout') or 'row'
    shape = slot_info.get('shape') or 'landscape'
    target = slot_info.get('target') or ''
    mode = slot_info.get('mode') or ''
    if layout == 'board':
        return 602, _HOME_BOARD
    if layout == 'hero':
        return 760, {3: _HOME_HERO}
    if target == 'tvchannels' and mode == 'native' and shape == 'landscape':
        height, spec = _HOME_ROWS['livetv']
        return height, {3: spec}
    height, spec = _HOME_ROWS.get(shape, _HOME_ROWS['landscape'])
    return height, {3: spec}


def home_card_rect(control_id, position, scroll, top_nav, slots):
    """Compute the focused Home card rectangle from skin widget metadata."""
    slot_num, offset = divmod(control_id - 6000, 10)
    if slot_num < 1 or slot_num > len(slots) or offset not in (1, 2, 3):
        return None
    y_offset = 0
    for idx in range(1, slot_num):
        geom = _slot_geometry(slots[idx - 1])
        if geom is not None:
            y_offset += geom[0]
    target_geom = _slot_geometry(slots[slot_num - 1])
    if target_geom is None or offset not in target_geom[1]:
        return None
    group_x = _HOME_GROUP_X + (_HOME_TOP_SLIDE_X if top_nav else 0)
    origin_y = _HOME_LIST_Y - scroll + y_offset
    return _finish(_apply_spec(group_x, origin_y, target_geom[1][offset], position))


def person_card_rect(control_id, position, top_nav):
    if control_id not in (700, 710, 720):
        return None
    origin_y = _INFO_TOP_SLIDE_Y if top_nav else 0
    rect = _apply_spec(_INFO_GROUP_X, origin_y, _PERSON_SPEC, position)
    return _finish(_apply_info_motion(rect, _INFO_GROUP_X, top_nav))


def live_card_rect(control_id, position, top_nav):
    spec = _LIVE_SPECS.get(control_id)
    if spec is None:
        return None
    origin_y = _INFO_TOP_SLIDE_Y if top_nav else 0
    rect = _apply_spec(0, origin_y, spec, position)
    return _finish(_apply_info_motion(rect, 0, top_nav))


def discover_card_rect(control_id, position, scroll, top_nav):
    entry = _DISCOVER_SPECS.get(control_id)
    if entry is None:
        return None
    row_offset, spec = entry
    origin_y = (_INFO_TOP_SLIDE_Y if top_nav else 0) + _HOME_LIST_Y - scroll + row_offset
    rect = _apply_spec(_INFO_GROUP_X, origin_y, spec, position)
    return _finish(_apply_info_motion(rect, _INFO_GROUP_X, top_nav))


def library_card_rect(control_id, position, top_nav):
    spec = _LIBRARY_SPECS.get(control_id)
    if spec is None:
        return None
    origin_y = _INFO_TOP_SLIDE_Y if top_nav else 0
    rect = _apply_spec(_INFO_GROUP_X, origin_y, spec, position)
    return _finish(_apply_info_motion(rect, _INFO_GROUP_X, top_nav))


def search_card_rect(control_id, position, scroll, top_nav, shape, counts, keyboard_active=False):
    card_table = _SEARCH_COMPACT_CARDS if (control_id == 610 and keyboard_active) else _SEARCH_CARDS
    card = card_table.get(shape) or card_table['poster']
    card_x, card_y, card_w, card_h, zoom = card
    origin_y_base = _INFO_TOP_SLIDE_Y if top_nav else 0
    if control_id == 620:
        spec = ('panel', 'vertical', -24, 326, 1692, 229, 392, card_x, card_y, card_w, card_h, zoom)
        rect = _apply_spec(_INFO_GROUP_X, origin_y_base, spec, position)
        return _finish(_apply_info_motion(rect, _INFO_GROUP_X, top_nav))
    y_offset = 0
    found_lay_h = None
    for cid, key, group_h, lay_h in _SEARCH_ROWS:
        if cid == control_id:
            found_lay_h = 310 if (cid == 610 and keyboard_active) else lay_h
            break
        if counts.get(key, 0) > 0 and not keyboard_active:
            y_offset += group_h
    if found_lay_h is None:
        return None
    lay_w = 173 if (control_id == 610 and keyboard_active) else 229
    slide_y = -96 if keyboard_active else 0
    spec = ('fixedlist', 'horizontal', 0, 40, 1692, lay_w, found_lay_h, card_x, card_y, card_w, card_h, zoom)
    origin_x = _INFO_GROUP_X - 24
    origin_y = origin_y_base + 296 + slide_y - scroll + y_offset
    rect = _apply_spec(origin_x, origin_y, spec, position)
    return _finish(_apply_info_motion(rect, _INFO_GROUP_X, top_nav))
