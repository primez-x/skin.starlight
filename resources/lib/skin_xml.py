"""Shared include expansion and card geometry. No graphics dependency."""
import math
import re
import xml.etree.ElementTree as ET

_PARAM_RE = re.compile(r'\$PARAM\[([^]]+)\]')
_LAYOUT_TAGS = frozenset({'controls', 'control', 'include', 'focusedlayout', 'left', 'top',
                          'width', 'height', 'orientation', 'itemgap', 'visible', 'animation'})
_LAYOUT_CONTROLS = frozenset({'group', 'grouplist', 'list', 'fixedlist', 'panel', 'wraplist'})


def _substitute(value, params):
    if not params or not value or '$PARAM[' not in value:
        return value
    return _PARAM_RE.sub(lambda match: params.get(match[1], match[0]), value)


def expand(raw, includes, condition, parameters=None, prune_hidden=False):
    params = parameters or {}
    if prune_hidden:
        if raw.tag == 'control':
            ctrl_type = _substitute(raw.get('type', ''), params)
            if ctrl_type and ctrl_type not in _LAYOUT_CONTROLS:
                return None
            vis_node = raw.find('visible')
            if vis_node is not None and vis_node.text:
                if not condition(_substitute(vis_node.text, params)):
                    return None
    attrib = {key: _substitute(value, params) for key, value in raw.attrib.items()}
    node = ET.Element(raw.tag, attrib)
    node.text = _substitute(raw.text, params)
    node.tail = raw.tail
    for child in raw:
        if prune_hidden and child.tag not in _LAYOUT_TAGS:
            continue
        if child.tag != 'include':
            expanded_child = expand(child, includes, condition, params, prune_hidden)
            if expanded_child is not None:
                node.append(expanded_child)
            continue
        cond_text = _substitute(child.get('condition', 'true'), params)
        if not condition(cond_text):
            continue
        name = _substitute(child.get('content') or child.text or '', params)
        definition = includes[name]
        local = {param.get('name'): param.get('default') for param in definition.findall('param')}
        local.update({param.get('name'): _substitute(param.get('value'), params)
                      for param in child.findall('param')})
        body = definition.find('definition')
        expanded = expand(body if body is not None else definition, includes, condition, local, prune_hidden)
        if expanded is not None:
            node.extend(expanded)
    return node


def card_rect(tree, control_id, position, scroll, constants, condition):
    """Find the focused card through the actual window groups and layouts."""
    def number(value):
        resolved = constants.get(value, value)
        try:
            return float(resolved)
        except (TypeError, ValueError):
            return 0.0

    def walk(node, origin=(0, 0)):
        x = origin[0] + number(node.findtext('left', '0'))
        y = origin[1] + number(node.findtext('top', '0'))
        for animation in node.findall('animation'):
            if animation.text == 'Conditional' and animation.get('effect') == 'slide' and condition(animation.get('condition', 'true')):
                dx, dy = map(float, animation.get('end').split(','))
                x += dx
                y += dy
        if node.get('id') == str(control_id):
            layout = node.find('focusedlayout')
            if layout is None:
                return None
            width, height = number(layout.get('width')), number(layout.get('height'))
            if node.get('type') == 'panel':
                columns = max(1, int(number(node.findtext('width')) // width))
                x += position % columns * width
                y += position // columns * height
            elif node.get('type') != 'fixedlist':
                if node.findtext('orientation') == 'vertical':
                    y += position * height
                else:
                    x += position * width
            card = layout.find("control[@type='group']")
            if card is None:
                return None
            x += number(card.findtext('left', '0'))
            y += number(card.findtext('top', '0'))
            width, height = number(card.findtext('width')), number(card.findtext('height'))
            inner = card.find("control[@type='group']")
            if inner is not None and any(a.get('effect') == 'zoom' for a in inner.findall('animation')):
                x += number(inner.findtext('left', '0'))
                y += number(inner.findtext('top', '0'))
                width, height = number(inner.findtext('width')), number(inner.findtext('height'))
                card = inner
            for animation in card.findall('animation'):
                if animation.get('effect') == 'zoom' and condition(animation.get('condition', 'true')):
                    scale = float(animation.get('end')) / 100
                    cx, cy = map(float, animation.get('center').split(','))
                    x -= cx * (scale - 1)
                    y -= cy * (scale - 1)
                    width *= scale
                    height *= scale
            return x, y, width, height
        if node.get('id') == '5000':
            y -= scroll
        offset = 0
        horizontal = node.findtext('orientation') == 'horizontal'
        for child in node.findall('control'):
            if not condition(child.findtext('visible', 'true')):
                continue
            found = walk(child, (x + offset if horizontal else x, y if horizontal else y + offset))
            if found:
                for animation in node.findall('animation'):
                    if animation.get('effect') == 'zoom' and condition(animation.get('condition', 'true')):
                        scale = float(animation.get('end')) / 100
                        cx, cy = map(float, animation.get('center', '0,0').split(','))
                        fx, fy, fw, fh = found
                        found = (x + cx + (fx - x - cx) * scale,
                                 y + cy + (fy - y - cy) * scale, fw * scale, fh * scale)
                return found
            if node.get('type') == 'grouplist':
                offset += number(child.findtext('width' if horizontal else 'height', '0'))
                offset += number(node.findtext('itemgap', '5'))
        return None

    found = next((rect for node in tree.findall('controls/control')
                  if (rect := walk(node)) is not None), None)
    if found is None:
        return None
    return (math.floor(round(found[0], 4)), math.floor(round(found[1], 4)),
            math.ceil(round(found[2], 4)), math.ceil(round(found[3], 4)))
