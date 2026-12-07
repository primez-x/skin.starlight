"""Configurable hubs, Home widgets and submenu access: native skin contract.

Failure cases, written before the implementation:
- capacity: asset missing, slot counts differ from the asset, duplicate control IDs.
- navigation: targets missing, hidden slots blocking a Kodi move, zero hubs or widgets,
  four navigation layouts, focus router landing on a hidden hub.
- first use: data shown while Applied is empty, repair gated on any custom core feature.
- providers: native rows built in Python, skin actions replacing the provider click,
  adapter Board losing partition paths, native Board missing FeaturePath/TilesPath or using
  custom offset/snapshot attributes.
- adapters: a second Python copy of the adapter metadata, a plugin route that lists adapters, a manifest that
  differs from the locked v2 document.
- boundaries: user text in skin actions, free-form builtins, obsolete layout keys.
- states: damaged document, unavailable and unsupported slots, zero Update Kodi branches.
- native board snapshot: invalid media or unsafe path accepted, concurrent feature/tiles issuing two
  fetches, token change or TTL expiry serving stale rows, fetch failure caching bad data, folder
  marked playable, video resume point missing.
- identity: configured hub selection by stable ID after reorder, directional return with submenu entries.
- empty data: every layout keeps a focusable empty button; native Live TV keeps native order and every item.
- empty text: source-neutral text, Edit widget with the captured slot ID, spinner only while the container updates,
  Discover keeps a separate message and action.
- obsolete fields: Info.Hub and Person.Hub producers, fixtures and contract text.
- cards: native icon, progress and Hero art fallbacks; one geometry definition per row shape.
The preview applies Kodi's move rule from guilib/GUIWindow.cpp OnMove and the
grouplist wiring from guilib/GUIControlGroupList.cpp AddControl.
"""
import importlib.util
import json
from pathlib import Path
import re
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, quote as url_quote, urlsplit
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'resources/lib'))

FOCUSABLE = {'button', 'radiobutton', 'list', 'fixedlist', 'panel', 'togglebutton', 'edit'}
GROUPS = {'group', 'grouplist'}
DIRECTIONS = ('up', 'down', 'left', 'right')
CONFIG_COMMANDS = {'config.repair', 'config.reset', 'config.hubs', 'config.widgets', 'config.open',
                   'config.focus'}
NAVIGATION_LAYOUTS = ('rail', 'icons', 'top_left', 'top_centre')


def capacity():
    return json.loads((ROOT / 'resources/configuration.json').read_text())


def adapter_entry(identity, label, query, prefix=0, requires=''):
    base = 'plugin://skin.starlight/?source=' + query
    return {'id': identity, 'label': label, 'label_prefix': prefix, 'requires': requires, 'target': 'videos',
            'path': base + '&part=row', 'feature': base + '&part=feature', 'tiles': base + '&part=tiles'}


MANIFEST = {'v': 2, 'hub_slots': 10, 'widget_slots': 18, 'adapters': [
    adapter_entry('continue', 31011, 'continue'), adapter_entry('movies', 31012, 'movies'),
    adapter_entry('next', 31013, 'next'), adapter_entry('episodes', 31014, 'episodes'),
    *(adapter_entry('discover' + name.replace('_', ''), label, 'discover&hub=' + name, 31006,
                    'plugin.video.plexkodiconnect')
      for name, label in (('trending', 31450), ('movies', 31436), ('tvshows', 31437), ('upcoming', 31451),
                          ('top_rated', 31452)))]}


def slot_ids(slot):
    base = 6000 + slot * 10
    return {name: str(base + offset) for offset, name in enumerate(('group', 'feature', 'tiles', 'row', 'empty'))}


def preview(settings=None, properties=None, **options):
    from render_home import HomePreview
    return HomePreview(ROOT, settings=settings, properties=properties, **options)


def scenario(navigation='rail', hubs=None, widgets=None, applied=True, hub='home', hub_id='',
             status='ready', **options):
    from render_home import configured_settings
    settings = configured_settings(hubs=hubs, widgets=widgets, navigation=navigation, applied=applied, status=status)
    return preview(settings, {'Starlight.Hub': hub, 'Starlight.Hub.Id': hub_id}, **options)


def custom(identity, **options):
    """Configured hub selected by the helper: role custom plus stable identity."""
    return {'hub': 'custom', 'hub_id': identity, **options}


def widget(identity, layout='row', shape='landscape', mode='native', path=None, target='videos', state='ready'):
    path = path or f'videodb://{identity}/'
    media = {'videos': 'video', 'music': 'music', 'tvchannels': 'tv'}.get(target, 'video')
    record = {'id': identity, 'title': identity.title(), 'layout': layout, 'shape': shape,
              'mode': mode, 'path': path, 'target': target, 'feature_path': '', 'tiles_path': '', 'state': state}
    if state != 'ready':
        record.update(path='', feature_path='', tiles_path='')
    elif mode == 'adapter':
        record['path'] = f'plugin://skin.starlight/?source={identity}&part=row'
        record['feature_path'] = f'plugin://skin.starlight/?source={identity}&part=feature'
        record['tiles_path'] = f'plugin://skin.starlight/?source={identity}&part=tiles'
    elif layout == 'board':
        encoded = url_quote(path, safe='')
        record['feature_path'] = f'plugin://skin.starlight/?source=native&part=feature&media={media}&path={encoded}'
        record['tiles_path'] = f'plugin://skin.starlight/?source=native&part=tiles&media={media}&path={encoded}'
    return record


def hub(identity, subs=False):
    return {'id': identity, 'label': identity.title(), 'icon': 'movies', 'subs': subs}


class Kodi:
    """Move and focus rules copied from Kodi's guilib, applied to one expanded window."""

    def __init__(self, preview_):
        self.preview, self.tree = preview_, preview_.home
        self.parent = {child: node for node in self.tree.iter() for child in node}
        self.controls = {}
        for node in self.tree.iter('control'):
            if node.get('id'):
                self.controls.setdefault(node.get('id'), node)
        self.executed = []

    def condition(self, expression):
        return self.preview.condition(expression)

    def visible(self, node):
        while node is not None and node is not self.tree:
            if node.tag == 'control' and not self.condition(node.findtext('visible', 'true')):
                return False
            node = self.parent.get(node)
        return True

    def can_focus(self, node):
        """A list or panel without items cannot take focus; the skin must offer an empty button."""
        if node.get('type') not in FOCUSABLE:
            return False
        if node.get('type') in ('list', 'fixedlist', 'panel') and node.get('id'):
            return bool(self.preview.containers.get(int(node.get('id'))))
        return True

    def focusable(self, node):
        if not self.visible(node):
            return False
        if node.get('type') in GROUPS:
            return any(self.focusable(child) for child in node.iter('control') if child is not node)
        return self.can_focus(node)

    def first_focusable(self, identity):
        node = self.controls.get(identity)
        return self.descend(node) if node is not None else None

    def descend(self, node):
        """SETFOCUS delivered to a control. A group (CGUIControlGroup::OnMessage) tries the default
        control by ID, then the first focusable control in document order. Nested groups without an
        ID never apply their own defaultcontrol."""
        if not self.visible(node):
            return None
        if node.get('type') not in GROUPS:
            return node if self.can_focus(node) else None
        default = self.controls.get(node.findtext('defaultcontrol', ''))
        if default is not None and default in list(node.iter('control')):
            found = self.descend(default)
            if found is not None:
                return found
        return self.first_leaf(node)

    def first_leaf(self, node):
        """CGUIControlGroup::GetFirstFocusableControl(0): document order, no nested defaults."""
        if not self.visible(node):
            return None
        if node.get('type') not in GROUPS:
            return node if self.can_focus(node) else None
        for child in node.findall('control'):
            found = self.first_leaf(child)
            if found is not None:
                return found
        return None

    def explicit(self, node, direction):
        return [(item.get('condition'), item.text or '') for item in node.findall('on' + direction) if item.text]

    def actions(self, node, direction):
        parent = self.parent.get(node)
        if parent is not None and parent.get('type') == 'grouplist':
            vertical = parent.findtext('orientation', 'vertical') == 'vertical'
            wired = ('up', 'down') if vertical else ('left', 'right')
            siblings = parent.findall('control')
            if direction in wired:
                index = siblings.index(node) + (-1 if direction in ('up', 'left') else 1)
                if 0 <= index < len(siblings):
                    identity = siblings[index].get('id')
                    return [(None, identity)] if identity else []
                return self.explicit(parent, direction)
            return self.explicit(node, direction) or self.explicit(parent, direction)
        return self.explicit(node, direction)

    def leaf(self, identity, depth=0):
        """Focus a control. A group focuses the first focusable child, then onfocus actions run."""
        node = self.first_focusable(identity)
        if node is None:
            return None
        focused = node.get('id')
        for condition, text in self.explicit(node, 'focus'):
            if condition and not self.condition(condition):
                continue
            match = re.fullmatch(r'SetFocus\((\d+)\)', text)
            if match and depth < 6:
                focused = self.leaf(match[1], depth + 1) or focused
        return focused

    def move(self, start, direction):
        """Return the focused control after one move, 'MISSING' for a dangling target, or None."""
        node = self.first_focusable(start)
        if node is None:
            node = self.controls.get(start)
        history, current = [], start
        while node is not None:
            history.append(current)
            current = None
            for condition, text in self.actions(node, direction):
                if condition and not self.condition(condition):
                    continue
                if text.isdigit():
                    current = current or text
                else:
                    self.executed.append(text)
            if not current or current in history:
                return None
            found = self.first_focusable(current)
            if found is not None:
                return self.leaf(current)
            node = self.controls.get(current)
            if node is None:
                return 'MISSING'
        return None


def rail_ids():
    count = capacity()['hub_slots']
    return [901, 902] + [920 + n for n in range(1, count + 1)] + [907]


def top_ids():
    count = capacity()['hub_slots']
    return [911, 912] + [940 + n for n in range(1, count + 1)] + [917]


class CapacityTests(unittest.TestCase):
    def test_asset_declares_the_locked_v2_manifest(self):
        self.assertEqual(capacity(), MANIFEST)
        self.assertEqual(list(capacity()), ['v', 'hub_slots', 'widget_slots', 'adapters'])
        for adapter in capacity()['adapters']:
            self.assertEqual(list(adapter), ['id', 'label', 'label_prefix', 'requires', 'target', 'path',
                                             'feature', 'tiles'])

    def test_home_declares_every_widget_and_hub_slot_once(self):
        slots = range(1, capacity()['widget_slots'] + 1)
        kodi = Kodi(scenario())
        for slot in slots:
            with self.subTest(slot=slot):
                self.assertIn(slot_ids(slot)['group'], kodi.controls)
        needs = {'board': ('feature', 'tiles', 'empty'), 'hero': ('row',), 'row': ('row', 'empty')}
        for layout, names in needs.items():
            kodi = Kodi(scenario(widgets=[widget(f'w{n}', layout) for n in slots]))
            for slot in slots:
                for name in names:
                    with self.subTest(layout=layout, slot=slot, control=name):
                        self.assertIn(slot_ids(slot)[name], kodi.controls)
        ids = set(kodi.controls)
        for identity in rail_ids() + top_ids():
            self.assertIn(str(identity), ids)
        for identity in (920, 931, 951):
            self.assertNotIn(str(identity), ids)

    def test_expanded_ids_are_unique_in_every_layout_mix(self):
        mixes = {
            'default': None,
            'native boards': [widget(f'w{n}', 'board') for n in range(18)],
            'heroes': [widget(f'w{n}', 'hero') for n in range(18)],
            'poster rows': [widget(f'w{n}', 'row', 'poster') for n in range(18)],
            'square adapter': [widget(f'w{n}', 'row', 'square', 'adapter') for n in range(18)],
            'adapter boards': [widget(f'w{n}', 'board', mode='adapter') for n in range(18)],
            'live rows': [widget(f'w{n}', 'row', target='tvchannels') for n in range(18)],
        }
        for name, widgets in mixes.items():
            for navigation in NAVIGATION_LAYOUTS:
                with self.subTest(mix=name, navigation=navigation):
                    tree = scenario(navigation, widgets=widgets).home
                    ids = [n.get('id') for n in tree.iter('control') if n.get('id')]
                    self.assertEqual(len(ids), len(set(ids)), sorted({i for i in ids if ids.count(i) > 1}))
                    self.assertNotIn('$PARAM[', ET.tostring(tree, encoding='unicode'))

    def test_every_hub_window_keeps_unique_ids_and_resolved_params(self):
        windows = [path for path in (ROOT / '1080i').glob('*.xml')
                   if not path.name.startswith('Includes') and 'HubRail' in path.read_text() + (
                       (ROOT / '1080i/Includes_Library.xml').read_text() if 'LibraryWindowControls' in path.read_text() else '')]
        self.assertGreaterEqual(len(windows), 20)
        for path in windows:
            for navigation in NAVIGATION_LAYOUTS:
                with self.subTest(window=path.name, navigation=navigation):
                    base = scenario(navigation)
                    tree = base.expand(ET.parse(path).getroot())
                    ids = [n.get('id') for n in tree.iter('control') if n.get('id')]
                    self.assertEqual(len(ids), len(set(ids)), sorted({i for i in ids if ids.count(i) > 1}))
                    self.assertNotIn('$PARAM[', ET.tostring(tree, encoding='unicode'))

    def test_call_sites_no_longer_pass_fixed_focus_ids(self):
        for path in (ROOT / '1080i').glob('*.xml'):
            text = path.read_text()
            with self.subTest(window=path.name):
                self.assertNotIn('name="sidefocus"', text)
                self.assertNotIn('name="topfocus"', text)
                self.assertNotIn('$PARAM[sidefocus]', text)
                self.assertNotIn('$PARAM[topfocus]', text)


class NavigationTests(unittest.TestCase):
    def assert_targets_exist(self, kodi):
        for node in kodi.tree.iter('control'):
            for direction in DIRECTIONS + ('focus',):
                for _, text in kodi.explicit(node, direction):
                    match = re.fullmatch(r'(?:SetFocus\()?(\d+)\)?', text)
                    if match:
                        self.assertIn(match[1], kodi.controls, (node.get('id'), direction, text))

    def test_navigation_targets_exist_in_all_layouts_and_mixes(self):
        for navigation in NAVIGATION_LAYOUTS:
            for widgets in (None, [], [widget('a', 'hero'), widget('b', 'board', mode='adapter')],
                            [widget(f'w{n}') for n in range(18)]):
                with self.subTest(navigation=navigation, widgets=None if widgets is None else len(widgets)):
                    self.assert_targets_exist(Kodi(scenario(navigation, widgets=widgets)))

    def test_hidden_tail_slots_never_block_vertical_moves(self):
        for count in (1, 2, 5, 17, 18):
            widgets = [widget(f'w{n}') for n in range(count)]
            kodi = Kodi(scenario(widgets=widgets))
            rows = [slot_ids(n)['row'] for n in range(1, count + 1)]
            with self.subTest(widgets=count):
                for here, there in zip(rows, rows[1:]):
                    self.assertEqual(kodi.move(here, 'down'), there)
                    self.assertEqual(kodi.move(there, 'up'), here)
                self.assertIsNone(kodi.move(rows[-1], 'down'))
                self.assertIsNone(kodi.move(rows[0], 'up'))
                top = Kodi(scenario('top_left', widgets=widgets))
                self.assertIsNone(top.move(rows[-1], 'down'))
                self.assertIn(top.move(rows[0], 'up'), {str(n) for n in top_ids()})

    def test_board_and_hero_moves_use_native_containers(self):
        widgets = [widget('continue', 'board', mode='adapter'), widget('b', 'hero'), widget('c', 'row', 'poster')]
        kodi = Kodi(scenario(widgets=widgets))
        one, two, three = (slot_ids(n) for n in (1, 2, 3))
        self.assertEqual(kodi.move(one['feature'], 'right'), one['tiles'])
        self.assertEqual(kodi.move(one['tiles'], 'left'), one['feature'])
        self.assertEqual(kodi.move(one['feature'], 'down'), two['row'])
        self.assertEqual(kodi.move(two['row'], 'down'), three['row'])
        self.assertEqual(kodi.move(three['row'], 'up'), two['row'])

    def test_zero_hubs_and_zero_widgets_keep_fixed_destinations(self):
        for navigation in NAVIGATION_LAYOUTS:
            kodi = Kodi(scenario(navigation, hubs=[], widgets=[]))
            fixed = (901, 902, 907) if navigation in ('rail', 'icons') else (911, 912, 917)
            with self.subTest(navigation=navigation):
                for identity in fixed:
                    self.assertTrue(kodi.focusable(kodi.controls[str(identity)]), identity)
                    self.assertIsNotNone(kodi.first_focusable(str(identity)))
                for identity in rail_ids()[2:-1] + top_ids()[2:-1]:
                    self.assertFalse(kodi.focusable(kodi.controls[str(identity)]), identity)
                # Walk the whole ring of fixed destinations.
                start = str(fixed[0])
                direction = 'down' if navigation in ('rail', 'icons') else 'right'
                seen, current = [start], start
                for _ in range(4):
                    current = kodi.move(current, direction)
                    self.assertIsNotNone(current)
                    seen.append(current)
                self.assertEqual({int(i) for i in seen}, set(fixed))

    def test_zero_widgets_lands_on_the_customise_button(self):
        for navigation in NAVIGATION_LAYOUTS:
            kodi = Kodi(scenario(navigation, widgets=[]))
            with self.subTest(navigation=navigation):
                self.assertEqual(kodi.leaf('6900'), '6901')
                direction = 'left' if navigation in ('rail', 'icons') else 'up'
                self.assertEqual(kodi.move('6901', direction), kodi.leaf('9000'))
                self.assertIsNone(kodi.move('6901', 'down'))
                self.assertIn('config.widgets', ET.tostring(kodi.controls['6901'], encoding='unicode'))

    def test_zero_widgets_stay_reachable_from_the_hub_navigation(self):
        for navigation, start, direction in (('rail', '902', 'right'), ('icons', '907', 'right'),
                                             ('top_left', '912', 'down'), ('top_centre', '917', 'down')):
            with self.subTest(navigation=navigation):
                self.assertEqual(Kodi(scenario(navigation, widgets=[])).move(start, direction), '6901')
        self.assertNotEqual(Kodi(scenario('rail')).move('902', 'right'), '6901')

    def test_default_focus_is_the_router_and_reaches_widget_one(self):
        base = scenario()
        home = base.home
        self.assertEqual(home.findtext('defaultcontrol'), '6900')
        self.assertEqual(Kodi(base).leaf('6900'), slot_ids(1)['feature'])
        row = scenario(widgets=[widget('a', 'row', 'poster')])
        self.assertEqual(Kodi(row).leaf('6900'), slot_ids(1)['row'])
        busy = scenario(applied=False)
        self.assertIn(Kodi(busy).leaf('6900'), {'902', '912'})

    def test_focus_router_lands_on_the_current_hub_in_every_layout(self):
        expected_rail = {'search': 901, 'home': 902, 'settings': 907}
        expected_top = {'search': 911, 'home': 912, 'settings': 917}
        for navigation in NAVIGATION_LAYOUTS:
            ids = expected_rail if navigation in ('rail', 'icons') else expected_top
            base = 920 if navigation in ('rail', 'icons') else 940
            for current in ('search', 'home', 'settings'):
                with self.subTest(navigation=navigation, hub=current):
                    self.assertEqual(Kodi(scenario(navigation, hub=current)).leaf('9000'), str(ids[current]))
            for slot, identity in enumerate(('movies', 'tv', 'music', 'discover', 'livetv'), 1):
                with self.subTest(navigation=navigation, configured=identity):
                    self.assertEqual(Kodi(scenario(navigation, **custom(identity))).leaf('9000'), str(base + slot))
            for gone in ('hub8', 'hub10', 'movies', ''):
                with self.subTest(navigation=navigation, missing=gone):
                    kodi = Kodi(scenario(navigation, hub=gone))
                    self.assertEqual(kodi.leaf('9000'), str(ids['home']))
            with self.subTest(navigation=navigation, missing='custom id'):
                self.assertEqual(Kodi(scenario(navigation, **custom('gone'))).leaf('9000'), str(ids['home']))

    def test_top_layouts_scroll_and_do_not_clip_extra_hubs(self):
        for navigation in ('top_left', 'top_centre'):
            tree = scenario(navigation, hubs=[hub(f'h{n}') for n in range(10)]).home
            bar = next(n for n in tree.iter('control') if n.get('type') == 'grouplist'
                       and n.findtext('orientation') == 'horizontal'
                       and any(c.get('id') == '941' for c in n.iter('control')))
            ids = {c.get('id') for c in bar.iter('control') if c.get('id')}
            self.assertTrue({str(i) for i in top_ids()} <= ids)
            self.assertEqual(bar.findtext('onleft'), '917')
            self.assertEqual(bar.findtext('onright'), '911')

    def test_top_items_keep_the_old_stride_inside_the_scrolling_list(self):
        # CGUIControlGroupList::Size adds the child left to the child width, so item left stays 0.
        tree = scenario('top_left').home
        bar = next(n for n in tree.iter('control') if n.get('type') == 'grouplist'
                   and any(c.get('id') == '941' for c in n.iter('control')))
        items = [c for c in bar.findall('control') if c.findtext('width') == '196']
        self.assertEqual(len(items), capacity()['hub_slots'] + 3)
        for item in items:
            self.assertEqual((item.findtext('left'), item.findtext('top')), ('0', '48'))
        self.assertEqual(bar.findtext('itemgap'), '8')
        self.assertEqual(bar.findtext('left'), '-48')

    def test_icons_and_rail_use_ten_configured_slots_between_fixed_destinations(self):
        kodi = Kodi(scenario(hubs=[hub(f'h{n}') for n in range(10)]))
        chain, current = ['902'], '902'
        for _ in range(11):
            current = kodi.move(current, 'down')
            chain.append(current)
        self.assertEqual(chain, ['902'] + [str(920 + n) for n in range(1, 11)] + ['907'])
        self.assertEqual(kodi.move('907', 'down'), '901')

    def test_hidden_hub_slots_are_skipped(self):
        kodi = Kodi(scenario(hubs=[hub('a'), hub('b')]))
        self.assertEqual(kodi.move('922', 'down'), '907')
        self.assertEqual(kodi.move('907', 'up'), '922')

    def test_direction_keys_return_to_content_even_when_a_hub_has_submenu_entries(self):
        for navigation in NAVIGATION_LAYOUTS:
            rail = navigation in ('rail', 'icons')
            direction = 'right' if rail else 'down'
            for subs in (True, False):
                with self.subTest(navigation=navigation, subs=subs):
                    kodi = Kodi(scenario(navigation, hubs=[hub('a', subs)]))
                    result = kodi.move('921' if rail else '941', direction)
                    self.assertEqual(kodi.executed, [])
                    self.assertEqual(result, kodi.leaf('5000'))
                    self.assertIsNotNone(result)

    def test_hub_click_leaves_configured_identity_to_the_helper(self):
        tree = scenario().home
        for slot in range(1, capacity()['hub_slots'] + 1):
            for base in (920, 940):
                node = tree.find(f".//control[@id='{base + slot}']")
                with self.subTest(slot=slot, base=base):
                    clicks = [n.text for n in node.findall('onclick')]
                    self.assertEqual(clicks, [f'RunScript(script.starlight,config.open,id=$INFO[Skin.String(Hub.{slot}.Id)])'])
        for identity, role, action in ((901, 'search', 'ActivateWindow(11100)'), (902, 'home', 'ActivateWindow(Home)'),
                                       (907, 'settings', 'ActivateWindow(11102)'), (911, 'search', 'ActivateWindow(11100)'),
                                       (912, 'home', 'ActivateWindow(Home)'), (917, 'settings', 'ActivateWindow(11102)')):
            with self.subTest(fixed=identity):
                clicks = [n.text for n in tree.find(f".//control[@id='{identity}']").findall('onclick')]
                self.assertEqual(clicks, [f'SetProperty(Starlight.Hub,{role},home)', action])

    def test_active_marker_and_focus_follow_the_stable_identity_after_reorder(self):
        def marked(kodi, identity):
            group = next(n for n in kodi.tree.iter('control') if n.get('type') == 'group'
                         and any(c.get('id') == str(identity) for c in n.findall('control')))
            return any(kodi.visible(image) for image in group.iter('control')
                       if image.get('type') == 'image' and (image.findtext('texture') or '').endswith('frost_fill.png'))
        for navigation in NAVIGATION_LAYOUTS:
            first = 920 if navigation in ('rail', 'icons') else 940
            for order in (['a', 'b', 'c'], ['c', 'a', 'b'], ['b', 'c']):
                for selected in ('a', 'b', 'c'):
                    with self.subTest(navigation=navigation, order=order, selected=selected):
                        kodi = Kodi(scenario(navigation, hubs=[hub(h) for h in order], **custom(selected)))
                        landing = kodi.leaf('9000')
                        if selected not in order:
                            self.assertIn(landing, {'902', '912'})
                            continue
                        slot = order.index(selected) + 1
                        self.assertEqual(landing, str(first + slot))
                        self.assertTrue(marked(kodi, first + slot))
                        for other in range(1, len(order) + 1):
                            if other != slot:
                                self.assertFalse(marked(kodi, first + other))

    def test_legacy_slot_roles_no_longer_select_a_configured_hub(self):
        for navigation in NAVIGATION_LAYOUTS:
            kodi = Kodi(scenario(navigation, hubs=[hub('a'), hub('b')], hub='hub2'))
            self.assertIn(kodi.leaf('9000'), {'902', '912'})

    def test_selection_needs_both_role_and_matching_identity(self):
        self.assertEqual(Kodi(scenario(hubs=[hub('a')], hub='home', hub_id='a')).leaf('9000'), '902')
        self.assertEqual(Kodi(scenario(hubs=[hub('a')], hub='custom', hub_id='')).leaf('9000'), '902')

    def test_obsolete_submenu_and_pin_routes_are_gone(self):
        for path in (ROOT / '1080i').glob('*.xml'):
            text = path.read_text()
            with self.subTest(file=path.name):
                for word in ('config.submenu', 'config.pin', 'name="submenu"', 'PARAM[submenu]', 'HasSubs',
                             'name="subs"', 'PARAM[subs]'):
                    self.assertNotIn(word, text)

    def test_page_entry_points_resolve_the_active_hub_without_arguments(self):
        pages = ('MyVideoNav', 'MyMusicNav', 'Custom_1101', 'Custom_1107',
                 'MyPVRChannels', 'MyPVRGuide', 'MyPVRRecordings', 'MyPVRTimers')
        for name in pages:
            window = ET.parse(ROOT / f'1080i/{name}.xml').getroot()
            calls = [n for n in window.findall('onload') if 'config.focus' in (n.text or '')]
            with self.subTest(window=name):
                self.assertEqual(sorted(n.text for n in calls), ['NotifyAll(script.starlight,config.focus)',
                                                                 'RunScript(script.starlight,config.focus)'])
        for name in ('Home', 'Custom_1100', 'Settings', 'SkinSettings', 'Startup'):
            window = ET.parse(ROOT / f'1080i/{name}.xml').getroot()
            with self.subTest(window=name):
                self.assertFalse([n for n in window.findall('onload') if 'config.focus' in (n.text or '')])


class FirstUseTests(unittest.TestCase):
    def test_home_entry_gates_repair_and_preserves_board_snapshot_token(self):
        window = ET.parse(ROOT / '1080i/Home.xml').getroot()
        calls = {n.text: n.get('condition') or '' for n in window.findall('onload')
                 if 'config.repair' in (n.text or '')}
        # First use and a damaged file repair before Home draws. Every later Home load asks
        # the warm service, whose signature check also covers add-ons enabled mid-session.
        self.assertEqual(calls, {
            'RunScript(script.starlight,config.repair)':
                'String.IsEmpty(Skin.String(Starlight.Config.Applied)) | Skin.String(Starlight.Config.Status,damaged)'
                ' | String.IsEmpty(Window(home).Property(Starlight.Service))',
            'NotifyAll(script.starlight,config.repair)':
                '!String.IsEmpty(Skin.String(Starlight.Config.Applied)) + !Skin.String(Starlight.Config.Status,damaged)'
                ' + !String.IsEmpty(Window(home).Property(Starlight.Service))',
        })
        clears = [n.text for n in window.findall('onload') if n.text]
        self.assertNotIn('ClearProperty(Starlight.Board.Token,home)', clears)

    def test_every_notifyall_has_a_runscript_route_while_the_service_is_down(self):
        # NotifyAll reaches only a listening service. Boot, an update restart or a crash would drop
        # the command, so each window action pairs NotifyAll with RunScript on Starlight.Service.
        live = '!String.IsEmpty(Window(home).Property(Starlight.Service))'
        down = re.compile(r'(?<!!)String\.IsEmpty\(Window\(home\)\.Property\(Starlight\.Service\)\)')
        from render_home import HomePreview
        trees = [ET.parse(path).getroot() for path in (ROOT / '1080i').glob('*.xml')]
        trees.append(HomePreview(ROOT).expand(ET.parse(ROOT / '1080i/MusicOSD.xml').getroot()))
        found = set()
        for tree in trees:
            for parent in tree.iter():
                for node in parent:
                    if not (node.text or '').startswith('NotifyAll(script.starlight,'):
                        continue
                    command = node.text[len('NotifyAll(script.starlight,'):-1]
                    found.add(command)
                    with self.subTest(command=command, tag=node.tag):
                        self.assertIn(live, node.get('condition', ''))
                        twins = [twin for twin in parent if twin.tag == node.tag
                                 and twin.text == 'RunScript(script.starlight,' + command + ')']
                        self.assertEqual(len(twins), 1)
                        condition = twins[0].get('condition', '')
                        if condition != '![' + live + ']':
                            self.assertRegex(condition, down)
        self.assertEqual(found, {'config.repair', 'config.focus', 'theme.restore', 'music.like'})

    def test_startup_never_repairs(self):
        text = (ROOT / '1080i/Startup.xml').read_text()
        self.assertNotIn('config.', text)
        self.assertNotIn('RunScript(', text)

    def test_startup_stays_non_blocking(self):
        text = (ROOT / '1080i/Startup.xml').read_text()
        self.assertNotIn('Sleep(', text)
        self.assertIn('AlarmClock(StarlightStartup,ReplaceWindow(Home),00:00:02,silent)', text)

    def test_widget_data_is_gated_on_applied(self):
        for applied in (False, True):
            base = scenario(applied=applied)
            kodi = Kodi(base)
            for slot in range(1, 6):
                with self.subTest(applied=applied, slot=slot):
                    group = kodi.controls[slot_ids(slot)['group']]
                    self.assertEqual(kodi.visible(group), applied)

    def test_preparing_state_replaces_a_blank_home(self):
        busy = Kodi(scenario(applied=False))
        ready = Kodi(scenario())
        label = ET.tostring(busy.tree, encoding='unicode')
        self.assertIn('31466', label)
        self.assertTrue(busy.visible(busy.controls['6902']))
        self.assertFalse(ready.visible(ready.controls['6902']))
        self.assertFalse(ready.visible(ready.controls['6901']))

    def test_disabled_slots_fire_no_directory_job(self):
        kodi = Kodi(scenario())
        for slot in range(6, capacity()['widget_slots'] + 1):
            group = kodi.controls[slot_ids(slot)['group']]
            with self.subTest(slot=slot):
                self.assertFalse(kodi.visible(group))
                self.assertIsNone(group.find('.//content'))

    def test_xml_never_supplies_a_fallback_path(self):
        text = (ROOT / '1080i/Includes_Home.xml').read_text() + (ROOT / '1080i/Includes_Settings.xml').read_text()
        for key in re.findall(r'<content[^>]*>([^<]*)</content>', text):
            if 'Home.Widget' in key:
                self.assertRegex(key, r'^\$INFO\[Skin\.String\(Home\.Widget\.\$PARAM\[n\]\.\w+\)\]$')


class WidgetContractTests(unittest.TestCase):
    def contents(self, tree, identity):
        return tree.find(f".//control[@id='{identity}']/content")

    def test_default_board_geometry_is_unchanged(self):
        from skin_xml import card_rect
        base = scenario()
        def rect(identity, position, scroll=0):
            base.focus = int(identity)
            return card_rect(base.home, int(identity), position, scroll, base.constants, base.condition)
        first, second, fifth = slot_ids(1), slot_ids(2), slot_ids(5)
        self.assertEqual(rect(first['feature'], 0), (152, 212, 968, 545))
        self.assertEqual(rect(first['tiles'], 3), (1488, 511, 369, 208))
        self.assertEqual(rect(second['row'], 0, 300), (188, 568, 176, 264))
        base.focus = int(first['feature'])
        self.assertEqual(card_rect(base.home, int(fifth['row']), 0, 0, base.constants, base.condition),
                         (196, 2152, 300, 169))
        hero = scenario(widgets=[widget('a', 'hero', mode='adapter')])
        hero.focus = int(first['row'])
        self.assertEqual(card_rect(hero.home, int(first['row']), 0, 0, hero.constants, hero.condition),
                         (175, 556, 458, 256))
        centre = scenario('top_centre')
        centre.focus = int(first['feature'])
        self.assertEqual(card_rect(centre.home, int(first['feature']), 0, 0, centre.constants, centre.condition),
                         (36, 212, 968, 545))

    def test_discover_board_geometry_is_unchanged(self):
        from skin_xml import card_rect
        for navigation, expected in {
                'rail': {(510, 0): (152, 224, 968, 545), (511, 3): (1505, 530, 335, 189),
                         (512, 0): (196, 892, 189, 283)},
                'top_centre': {(510, 0): (158, 313, 833, 469), (511, 3): (1321, 575, 289, 163),
                               (512, 0): (196, 887, 163, 244)}}.items():
            base = scenario(navigation)
            base.focus = 510
            tree = base.expand(ET.parse(ROOT / '1080i/Custom_1101.xml').getroot())
            for (identity, position), rect in expected.items():
                with self.subTest(navigation=navigation, control=identity):
                    self.assertEqual(card_rect(tree, identity, position, 0, base.constants, base.condition), rect)
        text = (ROOT / '1080i/Custom_1101.xml').read_text()
        self.assertIn('<param name="source" value="discover&amp;hub=$INFO[Window.Property(Starlight.Discover.Hub)]" />', text)
        self.assertIn('name="onclick" value="RunScript(special://skin/resources/library.py,discover-open)"', text)

    def test_native_row_and_hero_bind_the_provider_url(self):
        for layout, container in (('row', 'row'), ('hero', 'row')):
            widgets = [widget('lib', layout, 'poster', path='videodb://movies/titles/')]
            tree = scenario(widgets=widgets).home
            node = tree.find(f".//control[@id='{slot_ids(1)[container]}']")
            with self.subTest(layout=layout):
                content = node.find('content')
                self.assertEqual(content.text, '$INFO[Skin.String(Home.Widget.1.Path)]')
                self.assertEqual(content.get('target'), '$INFO[Skin.String(Home.Widget.1.Target)]')
                self.assertEqual(content.get('browse'), 'never')
                self.assertEqual(node.findall('onclick'), [])

    def test_no_unconditional_empty_action_can_shadow_the_provider_click(self):
        # Kodi keeps an empty action after parameter expansion. The empty action then replaces
        # CDirectoryProvider::OnClick (GUIBaseContainer.cpp OnClick checks HasActionsMeetingCondition).
        mixes = (None, [], [widget(f'w{n}', layout, shape) for n, (layout, shape) in enumerate(
            (l, sh) for l in ('row', 'board', 'hero') for sh in ('poster', 'landscape', 'square'))],
            [widget(f'a{n}', layout, shape, 'adapter') for n, (layout, shape) in enumerate(
                (l, sh) for l in ('row', 'board', 'hero') for sh in ('poster', 'landscape', 'square'))])
        for widgets in mixes:
            tree = scenario(widgets=widgets).home
            for node in tree.iter():
                if node.tag.startswith('on') and not node.get('condition'):
                    with self.subTest(tag=node.tag):
                        self.assertTrue((node.text or '').strip(), ET.tostring(node, encoding='unicode')[:120])

    def test_adapter_row_keeps_validated_library_playback(self):
        tree = scenario(widgets=[widget('continue', 'row', 'landscape', 'adapter')]).home
        node = tree.find(f".//control[@id='{slot_ids(1)['row']}']")
        clicks = [n.text for n in node.findall('onclick')]
        self.assertIn('RunScript(special://skin/resources/home.py,select,$INFO[ListItem.Property(Starlight.Media)],$INFO[ListItem.DBID])', clicks)
        self.assertIn('RunScript(special://skin/resources/home.py,provider,$INFO[ListItem.Property(Starlight.InfoPath)])', clicks)
        self.assertNotIn('', [n.text for n in node.findall('onclick')])
        self.assertNotIn(None, [n.text for n in node.findall('onclick')])
        self.assertEqual(node.find('content').text, '$INFO[Skin.String(Home.Widget.1.Path)]')

    def test_row_shapes_have_their_card_geometry(self):
        shapes = {'poster': ('160', '240'), 'landscape': ('416', '232'), 'square': ('230', '230')}
        for shape, (width, height) in shapes.items():
            tree = scenario(widgets=[widget('s', 'row', shape, 'adapter')]).home
            node = tree.find(f".//control[@id='{slot_ids(1)['row']}']")
            sizes = {(n.findtext('width'), n.findtext('height')) for n in node.iter('control') if n.get('type') == 'image'}
            with self.subTest(shape=shape):
                self.assertIn((width, height), sizes)
                self.assertEqual(node.get('type'), 'fixedlist')

    def test_hero_follows_the_focused_record(self):
        tree = scenario(widgets=[widget('h', 'hero', mode='adapter')]).home
        row = slot_ids(1)['row']
        text = ET.tostring(tree.find(f".//control[@id='{slot_ids(1)['group']}']"), encoding='unicode')
        self.assertIn(f'Container({row}).ListItem.Art(fanart)', text)
        self.assertIn(f'Container({row}).ListItem.Label', text)
        self.assertIsNone(tree.find(f".//control[@id='{slot_ids(1)['feature']}']"))

    def test_native_board_uses_split_plugin_paths_without_custom_attributes(self):
        tree = scenario(widgets=[widget('n', 'board', mode='native', path='videodb://movies/titles/')]).home
        ids = slot_ids(1)
        feature, tiles = (self.contents(tree, ids[name]) for name in ('feature', 'tiles'))
        self.assertEqual(feature.text, '$INFO[Skin.String(Home.Widget.1.FeaturePath)]')
        self.assertEqual(tiles.text, '$INFO[Skin.String(Home.Widget.1.TilesPath)]')
        for content in (feature, tiles):
            for attribute in ('offset', 'limit', 'snapshot'):
                self.assertNotIn(attribute, content.attrib)
        for name in ('feature', 'tiles'):
            self.assertEqual(tree.find(f".//control[@id='{ids[name]}']").findall('onclick'), [])

    def test_adapter_board_keeps_partition_paths_and_no_custom_attributes(self):
        tree = scenario().home
        ids = slot_ids(1)
        feature, tiles = (self.contents(tree, ids[name]) for name in ('feature', 'tiles'))
        self.assertEqual(feature.text, '$INFO[Skin.String(Home.Widget.1.FeaturePath)]')
        self.assertEqual(tiles.text, '$INFO[Skin.String(Home.Widget.1.TilesPath)]')
        for content in (feature, tiles):
            for attribute in ('offset', 'limit', 'snapshot'):
                self.assertNotIn(attribute, content.attrib)

    def test_board_has_one_feature_and_four_tiles(self):
        tree = scenario(widgets=[widget('b', 'board', mode='adapter')]).home
        ids = slot_ids(1)
        self.assertEqual(tree.find(f".//control[@id='{ids['feature']}']").get('type'), 'list')
        panel = tree.find(f".//control[@id='{ids['tiles']}']")
        self.assertEqual(panel.get('type'), 'panel')
        self.assertEqual(panel.find('itemlayout').get('width'), '365')
        self.assertEqual(panel.findtext('width'), '730')

    def test_live_tv_row_keeps_its_presentation(self):
        tree = scenario().home
        row = tree.find(f".//control[@id='{slot_ids(5)['row']}']")
        self.assertEqual(row.get('type'), 'list')
        self.assertEqual(row.find('itemlayout').get('width'), '334')
        other = scenario(widgets=[widget('tv', 'row', 'poster', target='tvchannels')]).home
        generic = other.find(f".//control[@id='{slot_ids(1)['row']}']")
        self.assertEqual(generic.get('type'), 'fixedlist')

    def test_stored_native_tv_source_keeps_native_order_and_every_item(self):
        url = 'pvr://channels/tv/Movies/'
        channels = [{'Label': f'Channel {n}', 'ChannelName': f'Channel {n}'} for n in range(30)]
        base = scenario(widgets=[widget('tv', 'row', target='tvchannels', path=url)], natives={url: channels})
        row = base.home.find(f".//control[@id='{slot_ids(1)['row']}']")
        content = row.find('content')
        self.assertEqual(content.text, '$INFO[Skin.String(Home.Widget.1.Path)]')
        for attribute in ('sortby', 'sortorder', 'limit', 'offset'):
            self.assertNotIn(attribute, content.attrib)
        self.assertEqual(content.get('target'), '$INFO[Skin.String(Home.Widget.1.Target)]')
        self.assertEqual(len(base.containers[int(slot_ids(1)['row'])]), 30)
        self.assertEqual(len(row.findall('content')), 1)

    def test_live_tv_page_keeps_the_recent_channel_view(self):
        tree = ET.parse(ROOT / '1080i/Custom_1107.xml').getroot()
        base = scenario()
        tree = base.expand(tree)
        content = tree.find(".//control[@id='610']/content")
        self.assertEqual((content.get('sortby'), content.get('sortorder'), content.get('limit')),
                         ('lastplayed', 'descending', '10'))
        self.assertEqual(content.text, 'pvr://channels/tv/All channels/?view=lastplayed')

    def test_group_folders_have_label_and_icon_fallbacks(self):
        base = scenario()
        group = {'Label': 'Radio', 'IsFolder': 'true', 'ChannelName': '', 'Icon': 'DefaultFolder.png'}
        channel = {'Label': 'News', 'ChannelName': 'News HD', 'Icon': 'news.png'}
        base.item = group
        self.assertEqual(base.resolve('$VAR[LiveTVTileSource]'), base.strings['31711'])
        self.assertEqual(base.resolve('$VAR[PVRChannelTitle]'), 'Radio')
        base.item = channel
        self.assertEqual(base.resolve('$VAR[LiveTVTileSource]'), 'News HD')
        base.item = {'Label': 'Clip', 'ChannelName': '', 'properties': {'Starlight.Source': 'SmartTube'}}
        self.assertEqual(base.resolve('$VAR[LiveTVTileSource]'), 'SmartTube')
        text = (ROOT / '1080i/Includes_Settings.xml').read_text()
        self.assertEqual(text.count('<label>$VAR[LiveTVTileSource]</label>'), 2)

    def test_group_folders_never_show_programme_progress(self):
        base = scenario(widgets=[widget('groups', target='tvchannels', path='pvr://channels/tv/')])
        row = base.home.find(f".//control[@id='{slot_ids(1)['row']}']")
        bars = row.findall(".//control[@type='progress']")
        self.assertEqual(len(bars), 2)
        for item, visible in (({'Label': 'News', 'IsFolder': 'true'}, False),
                              ({'Label': 'News', 'IsFolder': 'false', 'Progress': '25'}, True)):
            base.item = item
            for bar in bars:
                self.assertEqual(base.condition(bar.findtext('visible')), visible)

    def test_unknown_layouts_never_leave_a_blank_widget(self):
        for layout, shape in (('row', ''), ('row', 'wide'), ('board', 'poster')):
            tree = scenario(widgets=[widget('x', layout, shape or 'landscape')]).home
            kodi = Kodi(preview({**scenario(widgets=[widget('x', layout, shape or 'landscape')]).settings,
                                  'Home.Widget.1.Shape': shape}, {'Starlight.Hub': 'home'}))
            group = kodi.controls[slot_ids(1)['group']]
            with self.subTest(layout=layout, shape=shape):
                self.assertTrue(kodi.focusable(group))


class VariableTests(unittest.TestCase):
    def test_context_and_art_variables_cover_every_container(self):
        text = (ROOT / '1080i/Includes_Home.xml').read_text()
        for variable in ('HomeFanart', 'HomeBlurred', 'HomeContextPosition'):
            body = re.search(rf'<variable name="{variable}">(.*?)</variable>', text, re.S)[1]
            for slot in range(1, capacity()['widget_slots'] + 1):
                for name in ('feature', 'tiles', 'row'):
                    with self.subTest(variable=variable, slot=slot, container=name):
                        self.assertIn(f'Property(Starlight.Container),{slot_ids(slot)[name]})', body)

    def test_home_content_exposes_the_container_ids_for_context_geometry(self):
        module = load('home_content')
        ids = module.home_context_ids()
        expected = {int(v) for n in range(1, 19) for k, v in slot_ids(n).items() if k in ('feature', 'tiles', 'row')}
        self.assertEqual(set(ids), expected)
        self.assertEqual(module.widget_controls(5)['row'], 6053)
        for bad in (0, 19, -1, '1'):
            with self.assertRaises(ValueError):
                module.widget_controls(bad)


class SettingsTests(unittest.TestCase):
    def test_settings_open_native_configuration_dialogs(self):
        text = ET.tostring(ET.parse(ROOT / '1080i/SkinSettings.xml').getroot(), encoding='unicode')
        self.assertIn('RunScript(script.starlight,config.hubs)', text)
        self.assertIn('RunScript(script.starlight,config.widgets)', text)
        self.assertNotIn('Home.Continue.Layout', text)
        self.assertNotIn('Home.Movies.Layout', text)
        self.assertIn('Hub.Navigation', text)
        self.assertIn('Home.Art.Mode', text)

    def test_configuration_rows_are_unconditional_on_stock_kodi(self):
        tree = ET.parse(ROOT / '1080i/SkinSettings.xml').getroot()
        for identity, command, help_id in (('719', 'config.hubs', '31467'), ('711', 'config.widgets', '31468')):
            row = next(n for n in tree.iter('control') if n.get('id') == identity)
            with self.subTest(row=identity):
                self.assertEqual([(n.get('condition'), n.text) for n in row.findall('onclick')],
                                 [(None, f'RunScript(script.starlight,{command})')])
                self.assertEqual([(n.get('condition'), n.text) for n in row.findall('onfocus')],
                                 [(None, f'SetProperty(Starlight.Settings.Help,$LOCALIZE[{help_id}])')])

    def test_obsolete_layout_choices_are_gone(self):
        for name in ('Custom_1106.xml', 'Includes_Settings.xml', 'SkinSettings.xml'):
            text = (ROOT / '1080i' / name).read_text()
            for key in ('Home.Continue.Layout', 'Home.Movies.Layout', 'Home.Next.Layout', 'Home.Episodes.Layout'):
                with self.subTest(file=name, key=key):
                    self.assertNotIn(key, text)

    def test_skin_actions_use_only_the_public_config_commands_and_stable_ids(self):
        commands = set()
        for path in (ROOT / '1080i').glob('*.xml'):
            for match in re.finditer(r'(?:RunScript|NotifyAll)\(script\.starlight,(config\.[a-z]+)((?:[^()]|\([^()]*\))*)\)', path.read_text()):
                commands.add(match[1])
                self.assertIn(match[1], CONFIG_COMMANDS)
                self.assertRegex(match[2], r'^(,id=\$INFO\[Skin\.String\((Hub\.\d{1,2}|Home\.Widget\.(?:\d{1,2}|\$PARAM\[n\]))\.Id\)\])?$')
        self.assertEqual(commands, CONFIG_COMMANDS)

    def test_no_configuration_label_reaches_a_skin_action(self):
        for path in (ROOT / '1080i').glob('*.xml'):
            text = path.read_text()
            for action in re.findall(r'<(?:onclick|onfocus|onleft|onright|onup|ondown|onload)[^>]*>([^<]*)<', text):
                with self.subTest(file=path.name, action=action):
                    self.assertNotRegex(action, r'Skin\.String\(Hub\.\d+\.(Label|Icon)\)')
                    if 'Skin.String(Hub.' in action:
                        # Only the stable id (a-z0-9, 1-16 characters) reaches a command, as an id argument.
                        self.assertRegex(action, r'^RunScript\(script\.starlight,config\.open,id=\$INFO\[Skin\.String\(Hub\.\d+\.Id\)\]\)$')
                    if 'Skin.String(Home.Widget.' in action and 'config.' in action:
                        self.assertRegex(action, r'^RunScript\(script\.starlight,config\.widgets,id=\$INFO\[Skin\.String\(Home\.Widget\.(?:\d+|\$PARAM\[n\])\.Id\)\]\)$')
                    self.assertNotRegex(action, r'Skin\.String\(Home\.Widget\.(?:\d+|\$PARAM\[n\])\.(Title|Path|FeaturePath|TilesPath)\)(?!.*home\.py)')

    def test_new_labels_exist_without_ambiguous_pronouns(self):
        source = (ROOT / 'language/resource.language.en_gb/strings.po').read_text()
        for number in (31463, 31464, 31465, 31466, 31467, 31471, 31472, 31473, 31474, 31475, 31477, 31711):
            self.assertIn(f'msgctxt "#{number}"', source)
        for retired in (31470, 31476):
            self.assertNotIn(f'msgctxt "#{retired}"', source)
        for text in re.findall(r'msgctxt "#(?:314(?:6[3-9]|7\d)|31711)"\s+msgid "([^"]*)"', source):
            self.assertNotRegex(text, r'\b(?:it|its|It|Its)\b')

    def test_no_xml_uses_custom_core_features(self):
        for path in (ROOT / '1080i').glob('*.xml'):
            text = path.read_text()
            for token in ('HasCoreFeature', 'skinsettingsbatch', 'contentoffset', 'snapshot=', 'offset='):
                self.assertNotIn(token, text, f'{path.name} still contains {token}')


def visible_labels(kodi, root=None):
    return [n.findtext('label') for n in (root if root is not None else kodi.tree).iter('control')
            if n.findtext('label') and kodi.visible(n)]


class HomeStateTests(unittest.TestCase):
    """Damaged documents and first use. Fixed navigation stays usable in every state."""

    def assert_fixed_navigation(self, kodi):
        for identity in (901, 902, 907):
            self.assertTrue(kodi.focusable(kodi.controls[str(identity)]), identity)

    def test_damaged_document_says_data_is_kept_and_offers_reset(self):
        for applied in (False, True):
            kodi = Kodi(scenario(applied=applied, status='damaged'))
            with self.subTest(applied=applied):
                labels = visible_labels(kodi)
                self.assertIn('$LOCALIZE[31471]', labels)
                self.assertNotIn('$LOCALIZE[31466]', labels)
                self.assertNotIn('$LOCALIZE[31469]', labels)
                self.assertFalse(any(n.findtext('texture') == 'busy_horizon.png' and kodi.visible(n)
                                     for n in kodi.tree.iter('control')))
                reset = kodi.controls['6903']
                self.assertTrue(kodi.visible(reset))
                self.assertEqual(reset.findtext('label'), '$LOCALIZE[31472]')
                self.assertEqual([n.text for n in reset.findall('onclick')], ['RunScript(script.starlight,config.reset)'])
                self.assertEqual(kodi.leaf('6900'), '6903')
                self.assertEqual(kodi.move('6903', 'left'), kodi.leaf('9000'))
                self.assertIsNone(kodi.move('6903', 'up'))
                self.assertIsNone(kodi.move('6903', 'down'))
                self.assertFalse(kodi.visible(kodi.controls[slot_ids(1)['group']]))
                self.assert_fixed_navigation(kodi)

    def test_cancelled_reset_leaves_the_damaged_state_in_place(self):
        # The native confirmation closes without a skin change. Status and Applied stay as they were.
        before = Kodi(scenario(applied=False, status='damaged'))
        again = Kodi(scenario(applied=False, status='damaged'))
        self.assertEqual(visible_labels(before), visible_labels(again))
        self.assertEqual(again.leaf('6900'), '6903')

    def test_ready_home_never_shows_a_state_message(self):
        kodi = Kodi(scenario())
        labels = visible_labels(kodi)
        for number in (31466, 31471):
            self.assertNotIn(f'$LOCALIZE[{number}]', labels)
        self.assertFalse(kodi.visible(kodi.controls['6903']))

    def test_preparing_shows_when_applied_is_empty_and_not_damaged(self):
        self.assertIn('$LOCALIZE[31466]', visible_labels(Kodi(scenario(applied=False))))
        self.assertIn('$LOCALIZE[31466]', visible_labels(Kodi(scenario(applied=False, status=''))))
        self.assertNotIn('$LOCALIZE[31466]', visible_labels(Kodi(scenario(applied=False, status='damaged'))))


class WidgetStateTests(unittest.TestCase):
    REASONS = {'unavailable': '31474', 'unsupported': '31475'}
    EDIT = 'RunScript(script.starlight,config.widgets,id=$INFO[Skin.String(Home.Widget.%d.Id)])'

    def test_unavailable_and_unsupported_slots_explain_themselves_and_offer_edit(self):
        for state, reason in self.REASONS.items():
            for layout in ('board', 'hero', 'row'):
                for mode in ('native', 'adapter'):
                    with self.subTest(state=state, layout=layout, mode=mode):
                        kodi = Kodi(scenario(widgets=[widget('gone', layout, mode=mode, state=state), widget('ok')]))
                        ids = slot_ids(1)
                        group = kodi.controls[ids['group']]
                        self.assertTrue(kodi.visible(group))
                        self.assertIsNone(group.find('.//content'))
                        labels = visible_labels(kodi, group)
                        self.assertIn('$INFO[Skin.String(Home.Widget.1.Title)]', labels)
                        self.assertEqual([l for l in labels if l in ('$LOCALIZE[31474]', '$LOCALIZE[31475]')],
                                         [f'$LOCALIZE[{reason}]'])
                        button = kodi.controls[ids['empty']]
                        self.assertTrue(kodi.visible(button))
                        self.assertEqual(button.findtext('label'), '$LOCALIZE[31473]')
                        self.assertEqual([n.text for n in button.findall('onclick')], [self.EDIT % 1])
                        self.assertEqual(kodi.leaf(ids['group']), ids['empty'])
                        self.assertEqual(kodi.leaf('6900'), ids['empty'])
                        self.assertEqual(kodi.move(ids['empty'], 'down'), slot_ids(2)['row'])
                        self.assertEqual(kodi.move(slot_ids(2)['row'], 'up'), ids['empty'])
                        self.assertEqual(kodi.move(ids['empty'], 'left'), kodi.leaf('9000'))

    def test_the_edit_button_captures_the_slot_identity_not_a_path_or_title(self):
        kodi = Kodi(scenario(widgets=[widget('a'), widget('b', state='unsupported'), widget('c', state='unavailable')]))
        for slot in (2, 3):
            button = kodi.controls[slot_ids(slot)['empty']]
            self.assertEqual([n.text for n in button.findall('onclick')], [self.EDIT % slot])
            self.assertNotIn('Path', ET.tostring(button, encoding='unicode'))

    def test_no_provider_job_runs_for_a_slot_that_is_not_ready(self):
        widgets = [widget(f'w{n}', ('board', 'hero', 'row')[n % 3], state=('unavailable', 'unsupported')[n % 2])
                   for n in range(18)]
        base = scenario(widgets=widgets)
        self.assertEqual(base.home.findall('.//content'), [])
        self.assertEqual(base.containers, {})

    def test_only_ready_slots_expand_a_normal_widget(self):
        base = scenario(widgets=[widget('a', 'row'), widget('b', 'row', state='unsupported'), widget('c', 'row')])
        self.assertIsNotNone(base.home.find(f".//control[@id='{slot_ids(1)['row']}']/content"))
        self.assertIsNone(base.home.find(f".//control[@id='{slot_ids(2)['row']}']"))
        self.assertIsNotNone(base.home.find(f".//control[@id='{slot_ids(3)['row']}']/content"))

    def test_unknown_or_missing_state_is_visible_and_never_blank(self):
        for state in ('', 'weird'):
            settings = {**scenario(widgets=[widget('a')]).settings, 'Home.Widget.1.State': state}
            kodi = Kodi(preview(settings, {'Starlight.Hub': 'home'}))
            with self.subTest(state=state):
                self.assertEqual(kodi.leaf('6900'), slot_ids(1)['empty'])
                self.assertIn('$LOCALIZE[31475]', visible_labels(kodi))
                self.assertIsNone(kodi.controls[slot_ids(1)['group']].find('.//content'))

    def test_native_board_expands_ready_on_stock_kodi(self):
        widgets = [widget('n', 'board', path='videodb://movies/titles/'), widget('r', 'row'), widget('h', 'hero'),
                   widget('continue', 'board', mode='adapter')]
        current = Kodi(scenario(widgets=widgets))
        first = slot_ids(1)
        self.assertIsNotNone(current.controls[first['group']].find('.//content'))
        self.assertEqual(current.leaf('6900'), first['feature'])

    def test_every_state_and_layout_keeps_unique_ids_and_resolved_params(self):
        for state in ('ready', 'unavailable', 'unsupported'):
            for layout in ('board', 'hero', 'row'):
                with self.subTest(state=state, layout=layout):
                    tree = scenario(widgets=[widget(f'w{n}', layout, state=state) for n in range(18)]).home
                    ids = [n.get('id') for n in tree.iter('control') if n.get('id')]
                    self.assertEqual(len(ids), len(set(ids)))
                    self.assertNotIn('$PARAM[', ET.tostring(tree, encoding='unicode'))
                    for slot in range(1, 19):
                        self.assertIn(slot_ids(slot)['group'], ids)


class EmptyFallbackTests(unittest.TestCase):
    TV = 'pvr://channels/tv/'

    def empty_cases(self):
        return {
            'board adapter': widget('nothing', 'board', mode='adapter'),
            'board native': widget('b', 'board', path='plugin://nothing/'),
            'hero adapter': widget('nothing', 'hero', mode='adapter'),
            'hero native': widget('h', 'hero', path='plugin://nothing/'),
            'row adapter': widget('nothing', 'row', mode='adapter'),
            'row native': widget('r', 'row', path='plugin://nothing/'),
            'poster native': widget('r', 'row', 'poster', path='plugin://nothing/'),
            'square adapter': widget('nothing', 'row', 'square', 'adapter'),
            'live tv': widget('tv', 'row', target='tvchannels', path=self.TV),
            'live tv group': widget('tv', 'row', target='tvchannels', path=self.TV + 'Movies/'),
        }

    def test_every_empty_first_widget_gives_the_router_a_visible_control(self):
        for name, first in self.empty_cases().items():
            with self.subTest(widget=name):
                kodi = Kodi(scenario(widgets=[first, widget('second')]))
                ids = slot_ids(1)
                button = kodi.controls[ids['empty']]
                self.assertTrue(kodi.visible(button))
                self.assertEqual(kodi.leaf('6900'), ids['empty'])
                self.assertEqual(kodi.move(ids['empty'], 'down'), slot_ids(2)['row'])
                self.assertEqual(kodi.move(slot_ids(2)['row'], 'up'), ids['empty'])
                self.assertEqual(kodi.move(ids['empty'], 'left'), kodi.leaf('9000'))

    def test_empty_buttons_hide_when_the_container_has_items(self):
        url = self.TV + 'All channels/'
        channels = [{'Label': f'Channel {n}'} for n in range(30)]
        full = {'hero': widget('h', 'hero'), 'board': widget('b', 'board'), 'row': widget('r', 'row'),
                'live tv': widget('tv', 'row', target='tvchannels', path=url)}
        for name, first in full.items():
            with self.subTest(widget=name):
                kodi = Kodi(scenario(widgets=[first], natives={url: channels}))
                self.assertFalse(kodi.visible(kodi.controls[slot_ids(1)['empty']]))
                self.assertIn(kodi.leaf('6900'), {slot_ids(1)['feature'], slot_ids(1)['row']})


class EmptyStateTests(unittest.TestCase):
    """A ready Home widget with zero records: neutral text, Edit widget, spinner only while loading."""
    TV = 'pvr://channels/tv/'
    EDIT = 'RunScript(script.starlight,config.widgets,id=$INFO[Skin.String(Home.Widget.%d.Id)])'
    SOURCE_TEXT = ('$LOCALIZE[31021]', '$LOCALIZE[31705]', '$LOCALIZE[31022]')

    def cases(self):
        return {
            'board adapter': (widget('nothing', 'board', mode='adapter'), 'feature'),
            'board native': (widget('b', 'board', path='plugin://nothing/'), 'feature'),
            'hero adapter': (widget('nothing', 'hero', mode='adapter'), 'row'),
            'hero native': (widget('h', 'hero', path='plugin://nothing/'), 'row'),
            'row adapter': (widget('nothing', 'row', mode='adapter'), 'row'),
            'row native': (widget('r', 'row', path='plugin://nothing/'), 'row'),
            'poster adapter': (widget('nothing', 'row', 'poster', 'adapter'), 'row'),
            'poster native': (widget('r', 'row', 'poster', path='plugin://nothing/'), 'row'),
            'square adapter': (widget('nothing', 'row', 'square', 'adapter'), 'row'),
            'square native': (widget('r', 'row', 'square', path='plugin://nothing/'), 'row'),
            'music row': (widget('m', 'row', path='plugin://music.nothing/', target='albums'), 'row'),
            'music hero': (widget('m', 'hero', path='plugin://music.nothing/', target='albums'), 'row'),
            'live tv': (widget('tv', 'row', target='tvchannels', path=self.TV + 'All channels/'), 'row'),
            'channel group': (widget('tv', 'row', target='tvchannels', path=self.TV + 'Movies/'), 'row'),
        }

    @staticmethod
    def spinners(kodi, group):
        return [n for n in group.iter('control') if n.get('type') == 'image' and kodi.visible(n)
                and 'busy' in (n.findtext('texture') or '')]

    def test_settled_empty_widgets_say_so_neutrally_and_offer_edit(self):
        for name, (first, container) in self.cases().items():
            for slot in (1, 3):
                with self.subTest(widget=name, slot=slot):
                    others = [widget('other')] * (slot - 1)
                    kodi = Kodi(scenario(widgets=others + [first, widget('last')]))
                    ids = slot_ids(slot)
                    group = kodi.controls[ids['group']]
                    labels = visible_labels(kodi, group)
                    self.assertEqual(labels.count('$LOCALIZE[31477]'), 1)
                    for source_text in self.SOURCE_TEXT:
                        self.assertNotIn(source_text, labels)
                    self.assertEqual(self.spinners(kodi, group), [])
                    button = kodi.controls[ids['empty']]
                    self.assertTrue(kodi.visible(button))
                    self.assertEqual(button.findtext('label'), '$LOCALIZE[31473]')
                    self.assertEqual([n.text for n in button.findall('onclick')], [self.EDIT % slot])
                    self.assertEqual(kodi.leaf(ids['group']), ids['empty'])

    def test_native_providers_keep_the_provider_click_bindings(self):
        for name, (first, container) in self.cases().items():
            with self.subTest(widget=name):
                kodi = Kodi(scenario(widgets=[first]))
                ids = slot_ids(1)
                for node in kodi.controls[ids['group']].iter('control'):
                    if node.get('id') in (ids['empty'],):
                        continue
                    for action in node.findall('onclick'):
                        self.assertNotIn('config.widgets', action.text or '')
                self.assertEqual(len(kodi.controls[ids['empty']].findall('onclick')), 1)

    def test_a_loading_container_shows_the_spinner_and_a_settled_one_does_not(self):
        for name, (first, container) in self.cases().items():
            with self.subTest(widget=name):
                ids = slot_ids(1)
                loading = Kodi(scenario(widgets=[first, widget('last')], updating=[ids[container]]))
                group = loading.controls[ids['group']]
                self.assertEqual(len(self.spinners(loading, group)), 1)
                self.assertNotIn('$LOCALIZE[31477]', visible_labels(loading, group))
                self.assertTrue(loading.visible(loading.controls[ids['empty']]))
                self.assertEqual(loading.leaf('6900'), ids['empty'])
                settled = Kodi(scenario(widgets=[first, widget('last')]))
                self.assertEqual(self.spinners(settled, settled.controls[ids['group']]), [])
                self.assertIn('$LOCALIZE[31477]', visible_labels(settled, settled.controls[ids['group']]))

    def test_records_hide_every_empty_control(self):
        url = self.TV + 'All channels/'
        natives = {url: [{'Label': 'Channel'}], 'plugin://nothing/': [{'Label': 'Record'}],
                   'plugin://music.nothing/': [{'Label': 'Album'}]}
        for name, (first, container) in self.cases().items():
            if first['mode'] == 'adapter' and first['id'] == 'nothing':
                first = widget('continue', first['layout'], first['shape'], 'adapter')
            elif first['path'] == self.TV + 'Movies/':
                first = widget('tv', 'row', target='tvchannels', path=url)
            with self.subTest(widget=name):
                kodi = Kodi(scenario(widgets=[first], natives=natives, updating=[slot_ids(1)[container]]))
                group = kodi.controls[slot_ids(1)['group']]
                labels = visible_labels(kodi, group)
                self.assertNotIn('$LOCALIZE[31477]', labels)
                self.assertEqual(self.spinners(kodi, group), [])
                self.assertFalse(kodi.visible(kodi.controls[slot_ids(1)['empty']]))

    def test_music_and_channel_group_text_never_names_videos_or_recent_channels(self):
        base = scenario(widgets=[self.cases()['music row'][0]])
        strings = base.strings
        self.assertNotRegex(strings['31477'], r'(?i)video|recent|channel|movie')
        self.assertNotRegex(strings['31477'], r'\b(?:it|its|he|she|his|her|him|they|their)\b')

    def test_discover_keeps_a_separate_message_and_action(self):
        base = scenario()
        tree = base.expand(ET.parse(ROOT / '1080i/Custom_1101.xml').getroot())
        self.assertNotIn('config.widgets', ET.tostring(tree, encoding='unicode'))
        self.assertNotIn('31477', ET.tostring(tree, encoding='unicode'))
        for updating in ((), (510,)):
            base = scenario(updating=updating)
            base.home = tree
            kodi = Kodi(base)
            group = kodi.controls['1510']
            button = kodi.controls['513']
            labels = visible_labels(kodi, group)
            with self.subTest(updating=bool(updating)):
                self.assertEqual(button.findtext('label'), '$LOCALIZE[31022]')
                self.assertEqual([n.text for n in button.findall('onclick')], ['SetFocus(9000)'])
                self.assertTrue(kodi.visible(button))
                self.assertEqual('$LOCALIZE[31021]' in labels, not updating)
                self.assertEqual(len(self.spinners(kodi, group)), 1 if updating else 0)

    def test_the_shared_board_hardcodes_no_home_behaviour(self):
        source = (ROOT / '1080i/Includes_Home.xml').read_text()
        board = source[source.index('<include name="HomeBoardWidget">'):source.index('<include name="HomeHeroWidget">')]
        self.assertNotIn('config.widgets', board)
        self.assertNotIn('31477', board)

    def test_live_tv_page_shows_load_feedback_only_while_the_provider_updates(self):
        for count in (0, 1):
            for updating in (False, True):
                with self.subTest(count=count, updating=updating):
                    base = scenario(updating=(610,) if updating else ())
                    base.home = base.expand(ET.parse(ROOT / '1080i/Custom_1107.xml').getroot())
                    base.containers[610] = [{'Label': 'Example channel'}] * count
                    kodi = Kodi(base)
                    self.assertEqual(len(self.spinners(kodi, kodi.tree)), int(count == 0 and updating))
                    self.assertEqual('$LOCALIZE[31705]' in visible_labels(kodi), count == 0 and not updating)


class NativeCardTests(unittest.TestCase):
    def test_card_art_falls_back_to_the_native_icon_before_the_skin_image(self):
        base = scenario()
        cases = [({'Icon': 'a.png'}, 'a.png'),
                 ({'Icon': 'a.png', 'art': {'thumb': 't.jpg'}}, 't.jpg'),
                 ({'Icon': 'a.png', 'art': {'landscape': 'l.jpg', 'thumb': 't.jpg', 'poster': 'p.jpg'}}, 'l.jpg'),
                 ({'art': {'tvshow.fanart': 'tf.jpg'}, 'Icon': 'a.png'}, 'tf.jpg'),
                 ({}, 'special://skin/fanart.jpg')]
        for item, expected in cases:
            base.item = item
            for variable in ('HomeCardArt', 'HomeFeatureArt'):
                with self.subTest(item=item, variable=variable):
                    self.assertEqual(base.resolve(f'$VAR[{variable}]'), expected)
        base.item = {'Icon': 'a.png'}
        self.assertEqual(base.resolve('$VAR[HomePosterArt]'), 'a.png')
        base.item = {'Icon': 'a.png', 'art': {'poster': 'p.jpg'}}
        self.assertEqual(base.resolve('$VAR[HomePosterArt]'), 'p.jpg')

    def progress_infos(self, tree, identity):
        node = tree.find(f".//control[@id='{identity}']")
        return [n for n in node.iter('control') if n.get('type') == 'progress']

    def test_native_cards_read_the_native_percent_played(self):
        for layout, name in (('row', 'row'), ('hero', 'row'), ('board', 'feature'), ('board', 'tiles')):
            with self.subTest(layout=layout, container=name):
                tree = scenario(widgets=[widget('n', layout)]).home
                bars = self.progress_infos(tree, slot_ids(1)[name])
                self.assertTrue(bars)
                self.assertEqual({n.findtext('info') for n in bars}, {'ListItem.PercentPlayed'})
                self.assertTrue(all('Starlight.Progress' not in (n.findtext('visible') or '') for n in bars))
                self.assertTrue(all('ListItem.PercentPlayed' in (n.findtext('visible') or '') for n in bars))

    def test_adapter_cards_keep_their_own_progress(self):
        for layout, name in (('row', 'row'), ('hero', 'row'), ('board', 'feature'), ('board', 'tiles')):
            with self.subTest(layout=layout, container=name):
                tree = scenario(widgets=[widget('continue', layout, mode='adapter')]).home
                bars = self.progress_infos(tree, slot_ids(1)[name])
                self.assertEqual({n.findtext('info') for n in bars}, {'ListItem.Property(Starlight.Progress)'})

    def test_hero_art_falls_back_beyond_fanart(self):
        cases = [({'fanart': 'f.jpg', 'thumb': 't.jpg'}, 'f.jpg'),
                 ({'tvshow.fanart': 'tf.jpg', 'thumb': 't.jpg'}, 'tf.jpg'),
                 ({'landscape': 'l.jpg', 'thumb': 't.jpg'}, 'l.jpg'),
                 ({'thumb': 't.jpg'}, 't.jpg'),
                 ({}, 'i.png'),
                 ]
        for mode, identity in (('native', 'h'), ('adapter', 'continue')):
            for art, expected in cases:
                with self.subTest(mode=mode, art=art):
                    base = scenario(widgets=[widget(identity, 'hero', mode=mode)])
                    row = int(slot_ids(1)['row'])
                    base.containers[row] = [{'art': art, 'Icon': 'i.png', 'Label': 'Title'}]
                    kodi = Kodi(base)
                    group = kodi.controls[slot_ids(1)['group']]
                    shown = [base.resolve(n.findtext('texture')) for n in group.iter('control')
                             if n.get('type') == 'image' and n.find('texture') is not None
                             and n.find('texture').get('diffuse') == 'art_falloff.png' and kodi.visible(n)]
                    self.assertEqual(shown, [expected])

    def test_hero_without_any_art_shows_the_skin_image(self):
        base = scenario(widgets=[widget('h', 'hero')])
        base.containers[int(slot_ids(1)['row'])] = [{'Label': 'Title'}]
        kodi = Kodi(base)
        group = kodi.controls[slot_ids(1)['group']]
        shown = [base.resolve(n.findtext('texture')) for n in group.iter('control')
                 if n.get('type') == 'image' and n.find('texture') is not None
                 and n.find('texture').get('diffuse') == 'art_falloff.png' and kodi.visible(n)]
        self.assertEqual(shown, ['special://skin/fanart.jpg'])
        base.containers[int(slot_ids(1)['row'])] = []
        self.assertEqual([n for n in group.iter('control') if n.get('type') == 'image' and n.find('texture') is not None
                          and n.find('texture').get('diffuse') == 'art_falloff.png' and kodi.visible(n)], [])

    def test_native_bindings_keep_provider_actions(self):
        for layout in ('row', 'hero', 'board'):
            tree = scenario(widgets=[widget('n', layout)]).home
            for name in ('feature', 'tiles', 'row'):
                node = tree.find(f".//control[@id='{slot_ids(1)[name]}']")
                if node is not None:
                    with self.subTest(layout=layout, container=name):
                        self.assertEqual(node.findall('onclick'), [])


class GeometryTests(unittest.TestCase):
    GEOMETRY = {'width', 'height', 'stride', 'row_height', 'container_height', 'mask', 'art', 'capsule',
                'capsule_y', 'label_y', 'detail_y', 'center', 'glow_width', 'glow_height', 'compact', 'progress_y'}

    def test_each_row_shape_owns_one_geometry_definition(self):
        tree = ET.parse(ROOT / '1080i/Includes_Home.xml').getroot()
        invocations = [i for i in tree.iter('include') if i.get('content') == 'HomeRowWidget']
        self.assertEqual(len(invocations), 3)
        self.assertEqual({next(p.get('value') for p in i.findall('param') if p.get('name') == 'width')
                          for i in invocations}, {'160', '416', '230'})
        widget_include = next(i for i in tree.iter('include') if i.get('name') == 'HomeWidget')
        used = {p.get('name') for p in widget_include.iter('param')}
        self.assertFalse(used & self.GEOMETRY, used & self.GEOMETRY)

    def test_shape_geometry_is_unchanged(self):
        expected = {'poster': {'width': '160', 'height': '240', 'stride': '192', 'row_height': '420',
                               'container_height': '360', 'mask': 'home_poster_mask.png', 'capsule': '132',
                               'capsule_y': '134', 'label_y': '294', 'detail_y': '322', 'center': '80.0,240',
                               'glow_width': '256', 'glow_height': '336', 'compact': 'true', 'progress_y': '222'},
                    'landscape': {'width': '416', 'height': '232', 'stride': '456', 'row_height': '412',
                                  'container_height': '352', 'mask': 'home_wide_mask.png', 'capsule': '386',
                                  'capsule_y': '168', 'label_y': '286', 'detail_y': '314', 'center': '208,232',
                                  'glow_width': '512', 'glow_height': '328', 'compact': 'false', 'progress_y': '214'},
                    'square': {'width': '230', 'height': '230', 'stride': '266', 'row_height': '380',
                               'container_height': '350', 'mask': 'home_square_mask.png', 'capsule': '202',
                               'capsule_y': '166', 'label_y': '284', 'detail_y': '312', 'center': '115.0,230',
                               'glow_width': '326', 'glow_height': '326', 'compact': 'false', 'progress_y': '212'}}
        tree = ET.parse(ROOT / '1080i/Includes_Home.xml').getroot()
        found = {}
        for include in tree.iter('include'):
            if include.get('content') == 'HomeRowWidget':
                values = {p.get('name'): p.get('value') for p in include.findall('param')}
                found[next(k for k, v in expected.items() if v['width'] == values['width'])] = {
                    k: values[k] for k in expected['poster']}
        self.assertEqual(found, {k: {n: v[n] for n in expected['poster']} for k, v in expected.items()})


class ContractDocumentTests(unittest.TestCase):
    def test_agents_describe_the_stock_kodi_and_structure_contract(self):
        text = (ROOT / 'AGENTS.md').read_text()
        self.assertNotIn('Widget structure changes require `ReloadSkin()`', text)
        self.assertNotIn('Startup and Home request', text)
        self.assertNotIn('config.submenu', text)
        for forbidden in ('skinsettingsbatch', 'contentoffset', 'HasCoreFeature', 'Skin.SetStrings'):
            self.assertNotIn(forbidden, text)
        for needle in ('NeedLoad', 'home.json', 'Starlight.Config.Status', 'Home.Widget.N.State',
                       'Starlight.Hub.Id', 'config.focus', 'config.reset'):
            self.assertIn(needle, text)

    def test_agents_describe_the_manifest_repair_and_empty_state_rules(self):
        text = (ROOT / 'AGENTS.md').read_text()
        self.assertNotIn('and an empty Applied value', text)
        self.assertNotIn('Hub, and Request', text)
        for needle in ('Home runs `config.repair`', 'Container(id).IsUpdating', '"v":2',
                       'source=native', 'Discover Board'):
            self.assertIn(needle, text)

    def test_candidate_versions_are_preserved_without_ambiguous_pronouns(self):
        addon = ET.parse(ROOT / 'addon.xml').getroot()
        self.assertEqual(addon.get('version'), '2.11.0')
        self.assertEqual(addon.find(".//import[@addon='script.starlight']").get('version'), '2.2.0')
        news = addon.findtext('.//news')
        self.assertEqual(news.splitlines()[0], 'v2.11.0')
        self.assertNotRegex(news, r'\b(?:it|its)\b')


class NativeBoardSnapshotTests(unittest.TestCase):
    """Failure tests for the stock-Kodi native Board route and locked cross-process snapshot."""

    def test_duration_label_falls_back_when_localized_templates_are_empty(self):
        module = load('home_content')
        self.assertEqual(module.duration_label(95, '', ''), '1 h 35 m')
        self.assertEqual(module.duration_label(42, '', ''), '42 m')
        self.assertEqual(module.duration_label(95, 'bad', 'bad'), '1 h 35 m')
        self.assertEqual(module.duration_label(42, 'bad', 'bad'), '42 m')

    def test_native_items_rejects_invalid_media_and_unsafe_paths(self):
        module = load('home_content')
        called = []
        rpc = lambda method, params: called.append((method, params)) or {}
        for bad_media, bad_path in (
            ('programs', 'videodb://movies/titles/'),
            ('video', ''),
            ('video', 'script://skin.starlight/'),
            ('video', 'plugin://skin.starlight/?source=continue'),
            ('video', 'plugin://SKIN.STARLIGHT/?source=continue'),
            ('video', 'videodb://movies/\ud800'),
            ('video', 'videodb://movies/../secret/'),
            ('video', 'https://example.com/list'),
            ('music', 'favourites://bad'),
        ):
            with self.subTest(media=bad_media, path=bad_path):
                with self.assertRaises(ValueError):
                    module.native_items(bad_media, bad_path, rpc)
        self.assertEqual(called, [])

    def test_native_items_queries_files_get_directory_with_expected_media_and_fields(self):
        module = load('home_content')
        calls = []

        def rpc(method, params):
            calls.append((method, params))
            return {'files': [{'label': 'Dune', 'file': 'videodb://movies/titles/1', 'filetype': 'file', 'type': 'movie', 'id': 1}]}
        rows = module.native_items('video', 'videodb://movies/titles/', rpc)
        self.assertEqual(len(rows), 1)
        self.assertEqual(calls[-1][0], 'Files.GetDirectory')
        self.assertEqual(calls[-1][1]['media'], 'video')
        self.assertEqual(calls[-1][1]['directory'], 'videodb://movies/titles/')
        module.native_items('tv', 'pvr://channels/tv/All channels/', rpc)
        self.assertEqual(calls[-1][1]['media'], 'video')
        module.native_items('music', 'musicdb://albums/', rpc)
        self.assertEqual(calls[-1][1]['media'], 'music')
        self.assertIn('artist', calls[-1][1]['properties'])

    def test_shared_snapshot_serializes_concurrent_board_halves_to_one_fetch(self):
        import tempfile, threading, time
        module = load('home_content')
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / 'board-cache.db'
            fetch_count = [0]
            gate = threading.Event()

            def fetcher():
                fetch_count[0] += 1
                time.sleep(0.05)
                return [{'label': f'Item {n}', 'file': f'videodb://movies/{n}'} for n in range(6)]

            results = [None, None]
            errors = []

            def worker(idx, part):
                try:
                    gate.wait()
                    rows = module.shared_snapshot('native:abc', 'tok1', 15, fetcher, db_path)
                    results[idx] = module.partition(rows, part)
                except Exception as exc:
                    errors.append(exc)

            t1 = threading.Thread(target=worker, args=(0, 'feature'))
            t2 = threading.Thread(target=worker, args=(1, 'tiles'))
            t1.start(); t2.start(); gate.set()
            t1.join(); t2.join()
            self.assertEqual(errors, [])
            self.assertEqual(fetch_count[0], 1)
            self.assertEqual([r['label'] for r in results[0]], ['Item 0'])
            self.assertEqual([r['label'] for r in results[1]], ['Item 1', 'Item 2', 'Item 3', 'Item 4'])

            # Token change invalidates immediately even within TTL.
            module.shared_snapshot('native:abc', 'tok2', 15, fetcher, db_path)
            self.assertEqual(fetch_count[0], 2)

            # Expiry invalidates.
            clock = [1000.0]
            module.shared_snapshot('native:abc', 'tok2', 15, fetcher, db_path, now=lambda: clock[0])
            self.assertEqual(fetch_count[0], 3)
            clock[0] = 1010.0
            module.shared_snapshot('native:abc', 'tok2', 15, fetcher, db_path, now=lambda: clock[0])
            self.assertEqual(fetch_count[0], 3)
            clock[0] = 1020.0
            module.shared_snapshot('native:abc', 'tok2', 15, fetcher, db_path, now=lambda: clock[0])
            self.assertEqual(fetch_count[0], 4)

    def test_shared_snapshot_never_caches_errors_and_retries_cleanly(self):
        import tempfile
        module = load('home_content')
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / 'board-cache.db'
            attempts = [0]

            def flaky():
                attempts[0] += 1
                if attempts[0] == 1:
                    raise RuntimeError('provider down')
                return [{'label': 'Recovered'}]

            with self.assertRaises(RuntimeError):
                module.shared_snapshot('native:err', 'tok1', 15, flaky, db_path)
            rows = module.shared_snapshot('native:err', 'tok1', 15, flaky, db_path)
            self.assertEqual(rows, [{'label': 'Recovered'}])
            self.assertEqual(attempts[0], 2)

    def test_home_native_listing_preserves_folder_flag_resume_point_and_art(self):
        import tempfile
        added = []
        content_set = []
        ended = []

        class FakeTag:
            def __init__(self):
                self.calls = {}

            def __getattr__(self, name):
                def record(*args):
                    self.calls[name] = args
                return record

        class FakeListItem:
            def __init__(self, label='', label2='', path=''):
                self.label, self.label2, self.path = label, label2, path
                self.props, self.art = {}, {}
                self.video_tag, self.music_tag = FakeTag(), FakeTag()

            def setProperty(self, k, v): self.props[k] = v
            def setArt(self, art): self.art.update(art)
            def getVideoInfoTag(self): return self.video_tag
            def getMusicInfoTag(self): return self.music_tag

        props = {}

        class FakeWindow:
            def getProperty(self, k): return props.get(k, '')
            def setProperty(self, k, v): props[k] = v
            def clearProperty(self, k): props.pop(k, None)

        with tempfile.TemporaryDirectory() as folder:
            fake_xbmc = ModuleType('xbmc')
            fake_xbmc.LOGERROR = 4
            fake_xbmc.log = lambda *a: None
            fake_xbmc.VideoStreamDetail = lambda **kw: kw
            fake_xbmc.getLocalizedString = lambda n: {31016: 'Resume', 31017: 'Play', 31018: '%s left', 31019: '%d m', 31038: 'S%d E%d · %s', 31039: '%d h %d m'}.get(n, '')
            rpc_calls = []

            def fake_rpc(payload):
                req = json.loads(payload)
                if isinstance(req, list):
                    rpc_calls.append([entry['method'] for entry in req])
                    return json.dumps([{'id': entry['id'], 'result': {'textures': [{'cachedurl': 'a/a.jpg'}]}}
                                       for entry in req])
                rpc_calls.append(req['method'])
                return json.dumps({'result': {'files': [
                    {'label': 'The Expanse', 'file': 'videodb://tvshows/titles/5/', 'filetype': 'directory',
                     'type': 'tvshow', 'id': 5, 'year': 2015, 'art': {'fanart': 'f1.jpg'}},
                    {'label': 'Dune', 'file': '/media/dune.mkv', 'filetype': 'file', 'type': 'movie',
                     'id': 9, 'year': 2021, 'runtime': 9300, 'resume': {'position': 1800, 'total': 9300},
                     'playcount': 0, 'art': {}},
                ]}})

            fake_xbmc.executeJSONRPC = fake_rpc
            fake_gui = ModuleType('xbmcgui')
            fake_gui.ListItem = FakeListItem
            fake_gui.Window = lambda wid: FakeWindow()
            fake_plugin = ModuleType('xbmcplugin')
            fake_plugin.addDirectoryItem = lambda h, path, item, isFolder=False: added.append((path, item, isFolder))
            fake_plugin.setContent = lambda h, kind: content_set.append(kind)
            fake_plugin.endOfDirectory = lambda h, succeeded=True, cacheToDisc=True: ended.append(succeeded)
            fake_vfs = ModuleType('xbmcvfs')
            fake_vfs.translatePath = lambda p: folder + '/'
            fake_vfs.exists = lambda p: True

            url = '?source=native&part=feature&media=video&path=' + url_quote('videodb://movies/titles/', safe='')
            with patch.dict(sys.modules, {'xbmc': fake_xbmc, 'xbmcgui': fake_gui, 'xbmcplugin': fake_plugin, 'xbmcvfs': fake_vfs}), \
                 patch.object(sys, 'argv', ['home.py', '1', url]):
                spec = importlib.util.spec_from_file_location('home_test_mod', ROOT / 'resources/home.py')
                home_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(home_mod)
                home_mod.listing()
                # Now fetch tiles with the same token: must reuse the single Files.GetDirectory fetch!
                sys.argv = ['home.py', '2', url.replace('part=feature', 'part=tiles')]
                home_mod.listing()
                # A second view of the feature reads the stored blur path and sends no RPC.
                sys.argv = ['home.py', '3', url]
                home_mod.listing()

            self.assertEqual(ended, [True, True, True])
            self.assertEqual(rpc_calls.count('Files.GetDirectory'), 1)
            # Each listing with a new backdrop sends one batched lookup. The repeat sends none.
            self.assertEqual(rpc_calls.count(['Textures.GetTextures']), 2)
            self.assertEqual(added[0][1].props['Starlight.Blurred'], 'special://masterprofile/Thumbnails/a/a.jpg')
            self.assertEqual(added[2][1].props['Starlight.Blurred'], 'special://masterprofile/Thumbnails/a/a.jpg')
            self.assertEqual(len(added), 3)
            # Item 0 (feature) is a folder: isFolder=True, NOT IsPlayable=true.
            self.assertTrue(added[0][2])
            self.assertNotEqual(added[0][1].props.get('IsPlayable'), 'true')
            # Item 1 (tiles[0]) is a playable movie with resume point set.
            self.assertFalse(added[1][2])
            self.assertEqual(added[1][1].props.get('IsPlayable'), 'true')
            self.assertEqual(added[1][1].video_tag.calls.get('setResumePoint'), (1800, 9300))
            self.assertEqual(added[1][1].video_tag.calls.get('setDbId'), (9,))

    def test_home_native_music_listing_uses_two_arg_music_setdbid(self):
        import tempfile
        added = []
        content_set = []
        ended = []

        class FakeMusicTag:
            def __init__(self):
                self.calls = {}

            def setDbId(self, dbid, kind):
                self.calls['setDbId'] = (dbid, kind)

            def __getattr__(self, name):
                def record(*args):
                    self.calls[name] = args
                return record

        class FakeListItem:
            def __init__(self, label='', label2='', path=''):
                self.label, self.label2, self.path = label, label2, path
                self.props, self.art = {}, {}
                self.music_tag = FakeMusicTag()

            def setProperty(self, k, v): self.props[k] = v
            def setArt(self, art): self.art.update(art)
            def getMusicInfoTag(self): return self.music_tag

        props = {}

        class FakeWindow:
            def getProperty(self, k): return props.get(k, '')
            def setProperty(self, k, v): props[k] = v
            def clearProperty(self, k): props.pop(k, None)

        with tempfile.TemporaryDirectory() as folder:
            fake_xbmc = ModuleType('xbmc')
            fake_xbmc.LOGERROR = 4
            fake_xbmc.log = lambda *a: None
            fake_xbmc.VideoStreamDetail = lambda **kw: kw
            fake_xbmc.getLocalizedString = lambda n: ''

            def fake_rpc(payload):
                req = json.loads(payload)
                if isinstance(req, list):
                    return json.dumps([{'id': entry['id'], 'result': {'textures': [{'cachedurl': 'a/a.jpg'}]}}
                                       for entry in req])
                return json.dumps({'result': {'files': [
                    {'label': 'Time', 'title': 'Time', 'file': 'musicdb://songs/42.flac',
                     'filetype': 'file', 'type': 'song', 'id': 42, 'artist': ['Pink Floyd'],
                     'album': 'DSOTM', 'duration': 413, 'track': 4, 'art': {}},
                    {'label': 'Unknown', 'file': 'musicdb://songs/99.flac',
                     'filetype': 'file', 'type': 'unknown', 'id': 99, 'art': {}},
                ]}})

            fake_xbmc.executeJSONRPC = fake_rpc
            fake_gui = ModuleType('xbmcgui')
            fake_gui.ListItem = FakeListItem
            fake_gui.Window = lambda wid: FakeWindow()
            fake_plugin = ModuleType('xbmcplugin')
            fake_plugin.addDirectoryItem = lambda h, path, item, isFolder=False: added.append((path, item, isFolder))
            fake_plugin.setContent = lambda h, kind: content_set.append(kind)
            fake_plugin.endOfDirectory = lambda h, succeeded=True, cacheToDisc=True: ended.append(succeeded)
            fake_vfs = ModuleType('xbmcvfs')
            fake_vfs.translatePath = lambda p: folder + '/'
            fake_vfs.exists = lambda p: True

            url = '?source=native&part=row&media=music&path=' + url_quote('musicdb://songs/', safe='')
            with patch.dict(sys.modules, {'xbmc': fake_xbmc, 'xbmcgui': fake_gui, 'xbmcplugin': fake_plugin, 'xbmcvfs': fake_vfs}), \
                 patch.object(sys, 'argv', ['home.py', '1', url]):
                spec = importlib.util.spec_from_file_location('home_music_test_mod', ROOT / 'resources/home.py')
                home_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(home_mod)
                home_mod.listing()

            self.assertEqual(ended, [True])
            self.assertEqual(content_set, ['songs'])
            self.assertEqual(added[0][1].music_tag.calls.get('setDbId'), (42, 'song'))
            self.assertNotIn('setDbId', added[1][1].music_tag.calls)

    def test_shared_snapshot_recovers_from_corrupt_db_invalid_json_and_lock(self):
        import sqlite3, tempfile
        module = load('home_content')
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / 'board-cache.db'
            # 1. Garbage file at DB path: unlinks corrupt file, falls back to fetcher, next call caches cleanly.
            db_path.write_bytes(b'not a valid sqlite database file at all')
            calls = [0]

            def fetcher():
                calls[0] += 1
                return [{'label': f'Run {calls[0]}'}]

            rows = module.shared_snapshot('native:bad', 'tok1', 15, fetcher, db_path)
            self.assertEqual(rows, [{'label': 'Run 1'}])
            rows2 = module.shared_snapshot('native:bad', 'tok1', 15, fetcher, db_path)
            self.assertEqual(rows2, [{'label': 'Run 2'}])
            rows3 = module.shared_snapshot('native:bad', 'tok1', 15, fetcher, db_path)
            self.assertEqual(rows3, [{'label': 'Run 2'}])
            self.assertEqual(calls[0], 2)

            # 2. Invalid JSON payload row: falls back and repairs row.
            conn = sqlite3.connect(str(db_path))
            conn.execute("UPDATE snapshots_v2 SET payload = '{bad-json' WHERE key = ?", ('native:bad',))
            conn.commit()
            conn.close()
            rows4 = module.shared_snapshot('native:bad', 'tok1', 15, fetcher, db_path)
            self.assertEqual(rows4, [{'label': 'Run 3'}])
            rows5 = module.shared_snapshot('native:bad', 'tok1', 15, fetcher, db_path)
            self.assertEqual(rows5, [{'label': 'Run 3'}])
            self.assertEqual(calls[0], 3)

            # 3. External lock timeout: falls back to fetcher and keeps DB file intact.
            blocker = sqlite3.connect(str(db_path), isolation_level=None)
            blocker.execute('BEGIN EXCLUSIVE')
            try:
                with patch.object(module, 'SNAPSHOT_DB_TIMEOUT', 0.05):
                    rows6 = module.shared_snapshot('native:locked', 'tok1', 15, fetcher, db_path)
                self.assertEqual(rows6, [{'label': 'Run 4'}])
                self.assertTrue(db_path.exists())
            finally:
                blocker.execute('ROLLBACK')
                blocker.close()

    def test_shared_snapshot_does_not_block_unrelated_keys_during_fetch(self):
        import tempfile, threading
        module = load('home_content')
        with tempfile.TemporaryDirectory() as folder:
            db_path = Path(folder) / 'board-cache.db'
            entered_slow = threading.Event()
            release_slow = threading.Event()
            fast_done = threading.Event()
            results = {}

            def slow_fetcher():
                entered_slow.set()
                release_slow.wait(timeout=5)
                return [{'label': 'Slow'}]

            def fast_fetcher():
                return [{'label': 'Fast'}]

            def run_slow():
                results['slow'] = module.shared_snapshot('native:slow', 'tok1', 15, slow_fetcher, db_path)

            t = threading.Thread(target=run_slow)
            t.start()
            self.assertTrue(entered_slow.wait(timeout=2))
            results['fast'] = module.shared_snapshot('native:fast', 'tok1', 15, fast_fetcher, db_path)
            fast_done.set()
            release_slow.set()
            t.join(timeout=5)
            self.assertTrue(fast_done.is_set())
            self.assertEqual(results['fast'], [{'label': 'Fast'}])
            self.assertEqual(results['slow'], [{'label': 'Slow'}])

    def test_play_runs_player_open_before_clearing_snapshot_db(self):
        events = []

        class FakeWindow:
            def getProperty(self, k): return ''
            def setProperty(self, k, v): pass
            def clearProperty(self, k): events.append(('clear_prop', k))

        fake_xbmc = ModuleType('xbmc')
        fake_xbmc.LOGERROR = 4
        fake_xbmc.log = lambda *a: None
        fake_xbmc.executeJSONRPC = lambda payload: (events.append(('rpc', json.loads(payload)['method'])) or '{"result": "OK"}')
        fake_gui = ModuleType('xbmcgui')
        fake_gui.ListItem = object
        fake_gui.Window = lambda wid: FakeWindow()
        fake_plugin = ModuleType('xbmcplugin')
        fake_vfs = ModuleType('xbmcvfs')
        fake_vfs.translatePath = lambda p: '/tmp/'

        with patch.dict(sys.modules, {'xbmc': fake_xbmc, 'xbmcgui': fake_gui, 'xbmcplugin': fake_plugin, 'xbmcvfs': fake_vfs}):
            spec = importlib.util.spec_from_file_location('home_play_test_mod', ROOT / 'resources/home.py')
            home_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(home_mod)
            with patch.object(home_mod, 'clear_snapshots', side_effect=lambda p: events.append(('clear_snapshots', str(p)))):
                home_mod.play('movie', '7')

        rpc_index = next(i for i, e in enumerate(events) if e == ('rpc', 'Player.Open'))
        clear_db_index = next(i for i, e in enumerate(events) if e[0] == 'clear_snapshots')
        token_index = next(i for i, e in enumerate(events) if e == ('clear_prop', home_mod.BOARD_TOKEN))
        self.assertLess(token_index, rpc_index)
        self.assertLess(rpc_index, clear_db_index)


class HomeSelectActionTests(unittest.TestCase):
    """A Home card follows Kodi's Videos > Default select action.

    Failure cases: Show information starts playback; Play skips the resume choice
    or resumes without asking; Resume restarts from the beginning; Queue item
    plays; Choose ignores the user's pick; a cancelled menu plays anyway; an
    unsafe or empty id reaches JSON-RPC; an unreadable setting blocks playback.
    """

    def run_select(self, setting, media='movie', dbid='7', resume=1800, menu=None):
        calls, infos, menus = [], [], []
        details = {'title': 'Arrival', 'file': 'smb://server/Arrival.mkv', 'art': {'poster': 'p.jpg'},
                   'resume': {'position': resume, 'total': 6000}}

        def execute(payload):
            request = json.loads(payload)
            calls.append((request['method'], request['params']))
            if request['method'] == 'Settings.GetSettingValue':
                if setting is None:
                    return json.dumps({'error': {'code': -32602}})
                return json.dumps({'result': {'value': setting}})
            if request['method'].startswith('VideoLibrary.Get'):
                key = 'moviedetails' if media == 'movie' else 'episodedetails'
                return json.dumps({'result': {key: details}})
            return json.dumps({'result': 'OK'})

        class FakeWindow:
            def getProperty(self, key): return ''
            def setProperty(self, key, value): pass
            def clearProperty(self, key): pass

        class Tag:
            def __init__(self): self.values = {}
            def setMediaType(self, value): self.values['media'] = value
            def setDbId(self, value): self.values['dbid'] = value

        class Item:
            def __init__(self, label='', path=''):
                self.label, self.path, self.tag, self.art = label, path, Tag(), {}
            def setArt(self, art): self.art = art
            def getVideoInfoTag(self): return self.tag

        class Dialog:
            def info(self, item): infos.append(item)
            def contextmenu(self, labels):
                menus.append(list(labels))
                return -1 if menu is None else menu(labels)

        fake_xbmc = ModuleType('xbmc')
        fake_xbmc.LOGERROR = 4
        fake_xbmc.log = lambda *a: None
        fake_xbmc.executeJSONRPC = execute
        fake_xbmc.getLocalizedString = lambda n: {12022: 'Resume from {0:s}', 12021: 'Play from beginning',
                                                  208: 'Play', 22081: 'Show information',
                                                  13347: 'Queue item'}.get(n, str(n))
        fake_gui = ModuleType('xbmcgui')
        fake_gui.ListItem = Item
        fake_gui.Dialog = Dialog
        fake_gui.Window = lambda wid: FakeWindow()
        fake_vfs = ModuleType('xbmcvfs')
        fake_vfs.translatePath = lambda p: '/tmp/'
        with patch.dict(sys.modules, {'xbmc': fake_xbmc, 'xbmcgui': fake_gui,
                                      'xbmcplugin': ModuleType('xbmcplugin'), 'xbmcvfs': fake_vfs}):
            spec = importlib.util.spec_from_file_location('home_select_test_mod', ROOT / 'resources/home.py')
            home_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(home_mod)
            with patch.object(home_mod, 'clear_snapshots', lambda p: None):
                home_mod.select(media, dbid)
        opens = [params for method, params in calls if method == 'Player.Open']
        queued = [params for method, params in calls if method == 'Playlist.Add']
        return opens, queued, infos, menus

    def test_show_information_opens_the_info_dialog_and_never_plays(self):
        opens, queued, infos, _ = self.run_select(3)
        self.assertEqual((opens, queued), ([], []))
        self.assertEqual(len(infos), 1)
        self.assertEqual(infos[0].tag.values, {'media': 'movie', 'dbid': 7})
        self.assertEqual(infos[0].path, 'smb://server/Arrival.mkv')
        _, _, episode_infos, _ = self.run_select(3, media='episode', dbid='42')
        self.assertEqual(episode_infos[0].tag.values, {'media': 'episode', 'dbid': 42})

    def test_play_asks_before_resuming_and_starts_over_when_chosen(self):
        opens, _, _, menus = self.run_select(1, menu=lambda labels: 1)
        self.assertEqual(menus, [['Resume from 00:30:00', 'Play from beginning']])
        self.assertEqual(opens, [{'item': {'movieid': 7}, 'options': {'resume': False}}])
        opens, _, _, _ = self.run_select(1, menu=lambda labels: 0)
        self.assertEqual(opens, [{'item': {'movieid': 7}, 'options': {'resume': True}}])

    def test_play_without_a_resume_point_starts_without_a_menu(self):
        opens, _, _, menus = self.run_select(1, resume=0)
        self.assertEqual(menus, [])
        self.assertEqual(opens, [{'item': {'movieid': 7}, 'options': {'resume': False}}])

    def test_resume_resumes_without_a_menu(self):
        opens, _, _, menus = self.run_select(2)
        self.assertEqual(menus, [])
        self.assertEqual(opens, [{'item': {'movieid': 7}, 'options': {'resume': True}}])

    def test_queue_item_queues_and_never_plays(self):
        opens, queued, _, _ = self.run_select(7, media='episode', dbid='42')
        self.assertEqual(opens, [])
        self.assertEqual(queued, [{'playlistid': 1, 'item': {'episodeid': 42}}])

    def test_choose_follows_the_pick_and_a_cancel_does_nothing(self):
        opens, queued, infos, menus = self.run_select(0, menu=lambda labels: labels.index('Show information'))
        self.assertEqual(menus[0], ['Resume from 00:30:00', 'Play from beginning', 'Show information', 'Queue item'])
        self.assertEqual((opens, queued, len(infos)), ([], [], 1))
        self.assertEqual(self.run_select(0)[:3], ([], [], []))
        self.assertEqual(self.run_select(1)[:3], ([], [], []))

    def test_unsafe_ids_never_reach_json_rpc(self):
        for media, dbid in (('movie', '0'), ('movie', '-1'), ('movie', '7)'), ('song', '7'), ('movie', '')):
            with self.subTest(media=media, dbid=dbid):
                self.assertEqual(self.run_select(3, media=media, dbid=dbid), ([], [], [], []))

    def test_an_unreadable_setting_uses_kodi_default_play(self):
        opens, _, infos, menus = self.run_select(None, resume=0)
        self.assertEqual(infos, [])
        self.assertEqual(opens, [{'item': {'movieid': 7}, 'options': {'resume': False}}])


class BlurCacheTests(unittest.TestCase):
    """Blurred backdrops bind Kodi's resized 16x9 cache file, never the full-size source."""

    THUMBS = 'special://masterprofile/Thumbnails/'

    def setUp(self):
        import tempfile
        self.module = load('home_content')
        self.folder = tempfile.TemporaryDirectory()
        self.db_path = Path(self.folder.name) / 'board-cache.db'
        # Kodi's texture database: url -> cachedurl. Warming adds the row.
        self.textures = {}
        self.cold = {}
        self.batches = []
        self.warmed = []
        self.files = set()

    def tearDown(self):
        self.folder.cleanup()

    def rpc_batch(self, calls):
        self.batches.append(calls)
        results = []
        for method, params in calls:
            self.assertEqual(method, 'Textures.GetTextures')
            self.assertEqual(params['properties'], ['cachedurl'])
            self.assertEqual(params['filter']['field'], 'url')
            self.assertEqual(params['filter']['operator'], 'is')
            url = params['filter']['value']
            rows = [{'cachedurl': self.textures[url]}] if url in self.textures else []
            results.append({'textures': rows})
        return results

    def warm(self, url):
        self.warmed.append(url)
        if url in self.cold:
            self.textures[url] = self.cold.pop(url)
            self.files.add(self.THUMBS + self.textures[url])

    def resolve(self, arts, warm=True):
        return self.module.resolve_blurred(arts, self.db_path, self.rpc_batch,
                                           warm=self.warm if warm else None, exists=self.files.__contains__)

    def known(self, art, cached):
        self.textures[self.module.blurred_art(art)] = cached
        self.files.add(self.THUMBS + cached)

    def test_one_batch_resolves_every_cached_texture_then_warm_loads_use_no_rpc(self):
        for n in range(60):
            self.known(f'/art/{n}.jpg', f'{n % 16:x}/{n}.jpg')
        arts = [f'/art/{n}.jpg' for n in range(60)] + ['/art/0.jpg']
        first = self.resolve(arts)
        self.assertEqual(len(self.batches), 1)
        self.assertEqual(len(self.batches[0]), 60)
        self.assertEqual(first['/art/7.jpg'], self.THUMBS + '7/7.jpg')
        self.assertEqual(self.warmed, [])
        second = self.resolve(arts)
        self.assertEqual(second, first)
        self.assertEqual(len(self.batches), 1)

    def test_cold_backdrops_are_warmed_once_then_resolved_in_one_batch(self):
        self.known('/art/hot.jpg', 'a/hot.jpg')
        for name in ('one', 'two'):
            self.cold[self.module.blurred_art(f'/art/{name}.jpg')] = f'b/{name}.jpg'
        result = self.resolve(['/art/hot.jpg', '/art/one.jpg', '/art/two.jpg', '/art/one.jpg'])
        self.assertEqual(result['/art/one.jpg'], self.THUMBS + 'b/one.jpg')
        self.assertEqual(result['/art/two.jpg'], self.THUMBS + 'b/two.jpg')
        self.assertEqual(sorted(self.warmed), sorted(self.module.blurred_art(f'/art/{n}.jpg') for n in ('one', 'two')))
        self.assertEqual([len(batch) for batch in self.batches], [3, 2])
        self.resolve(['/art/one.jpg', '/art/two.jpg'])
        self.assertEqual(len(self.batches), 2)

    def test_without_warming_a_cold_backdrop_stays_unresolved(self):
        self.cold[self.module.blurred_art('/art/cold.jpg')] = 'c/cold.jpg'
        self.assertEqual(self.resolve(['/art/cold.jpg'], warm=False), {'/art/cold.jpg': None})
        self.assertEqual(self.warmed, [])

    def test_a_purged_cache_file_is_looked_up_again(self):
        self.known('/art/a.jpg', 'a/a.jpg')
        self.resolve(['/art/a.jpg'])
        self.files.clear()
        self.textures.clear()
        self.cold[self.module.blurred_art('/art/a.jpg')] = 'a/a2.jpg'
        self.assertEqual(self.resolve(['/art/a.jpg']), {'/art/a.jpg': self.THUMBS + 'a/a2.jpg'})
        self.assertEqual(len(self.warmed), 1)

    def test_a_texture_kodi_never_caches_is_not_stored(self):
        self.assertEqual(self.resolve(['/art/missing.jpg']), {'/art/missing.jpg': None})
        self.assertEqual(self.resolve(['/art/missing.jpg']), {'/art/missing.jpg': None})
        self.assertEqual(len(self.warmed), 2)

    def test_rpc_errors_and_a_corrupt_database_never_raise(self):
        def broken(calls):
            raise RuntimeError('Kodi library query failed')
        result = self.module.resolve_blurred(['/art/a.jpg'], self.db_path, broken, warm=self.warm,
                                             exists=self.files.__contains__)
        self.assertEqual(result, {'/art/a.jpg': None})
        self.db_path.write_bytes(b'not a valid sqlite database file at all')
        self.known('/art/b.jpg', 'b/b.jpg')
        self.assertEqual(self.resolve(['/art/b.jpg']), {'/art/b.jpg': self.THUMBS + 'b/b.jpg'})
        self.assertEqual(self.resolve(['/art/b.jpg']), {'/art/b.jpg': self.THUMBS + 'b/b.jpg'})
        self.assertEqual(len(self.batches), 1)

    def test_the_blur_cache_keeps_only_the_newest_paths(self):
        import sqlite3
        self.addCleanup(setattr, self.module, 'BLUR_LIMIT', self.module.BLUR_LIMIT)
        self.module.BLUR_LIMIT = 5
        for n in range(8):
            self.cold[self.module.blurred_art(f'/art/{n}.jpg')] = f'c/{n}.jpg'
            self.resolve([f'/art/{n}.jpg'])
        database = sqlite3.connect(str(self.db_path))
        kept = sorted(path for (path,) in database.execute('SELECT cached FROM blur_v1'))
        database.close()
        self.assertEqual(kept, [self.THUMBS + f'c/{n}.jpg' for n in range(3, 8)])
        # A pruned path is found again with one lookup; nothing else changes.
        self.files.add(self.THUMBS + 'c/0.jpg')
        self.textures[self.module.blurred_art('/art/0.jpg')] = 'c/0.jpg'
        self.assertEqual(self.resolve(['/art/0.jpg']), {'/art/0.jpg': self.THUMBS + 'c/0.jpg'})

    def test_an_existing_rollback_journal_database_switches_to_wal(self):
        import sqlite3
        database = sqlite3.connect(str(self.db_path))
        database.execute(self.module.SNAPSHOT_SCHEMA_SQL)
        database.commit()
        self.assertEqual(database.execute('PRAGMA journal_mode').fetchone()[0], 'delete')
        database.close()
        self.module.shared_snapshot('native:a', 'tok', 15, lambda: [{'label': 'A'}], self.db_path)
        database = sqlite3.connect(str(self.db_path))
        self.assertEqual(database.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
        database.close()
        self.assertIn(str(self.db_path), self.module._WAL_VERIFIED)


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'resources/lib' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ManifestTests(unittest.TestCase):
    """The static manifest is the only adapter metadata. The helper reads the file in-process."""

    def route(self, query):
        calls = []
        modules = {
            'xbmc': SimpleNamespace(LOGERROR=4, log=lambda *a, **k: None, getLocalizedString=lambda n: str(n),
                                    getCondVisibility=lambda e: False, executeJSONRPC=lambda r: '{"result": {}}',
                                    VideoStreamDetail=lambda **k: None),
            'xbmcgui': SimpleNamespace(ListItem=object, Window=lambda identity: SimpleNamespace(
                getProperty=lambda key: '', setProperty=lambda *a: None, clearProperty=lambda *a: None)),
            'xbmcplugin': SimpleNamespace(
                addDirectoryItem=lambda *a, **k: calls.append(('item',)), setContent=lambda *a: None,
                endOfDirectory=lambda handle, succeeded=True, cacheToDisc=True: calls.append(('end', succeeded))),
            'xbmcvfs': SimpleNamespace(File=lambda path: SimpleNamespace(close=lambda: None)),
        }
        spec = importlib.util.spec_from_file_location('starlight_home_under_test', ROOT / 'resources/home.py')
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, modules):
            spec.loader.exec_module(module)
            with patch.object(sys, 'argv', ['plugin://skin.starlight/', '7', query]):
                module.listing()
        return calls

    def test_capacity_reads_v2_and_rejects_every_other_version(self):
        import tempfile
        module = load('home_content')
        self.assertEqual(module.capacity(), (10, 18))
        for version in (1, 3, None):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'configuration.json'
                path.write_text(json.dumps({**MANIFEST, 'v': version}))
                with patch.object(module, 'CONFIGURATION', path):
                    with self.subTest(version=version), self.assertRaises(ValueError):
                        module.capacity()

    def test_python_keeps_no_second_copy_of_the_adapter_metadata(self):
        source = (ROOT / 'resources/lib/home_content.py').read_text()
        for needle in ('ADAPTERS', 'DISCOVER', 'adapter_registry'):
            self.assertNotIn(needle, source)
        home = (ROOT / 'resources/home.py').read_text()
        for needle in ('adapter_listing', 'adapter_registry', "'adapters'"):
            self.assertNotIn(needle, home)
        self.assertNotIn('source=adapters', ''.join(path.read_text() for path in (ROOT / '1080i').glob('*.xml')))

    def test_the_adapters_plugin_route_is_gone(self):
        self.assertEqual(self.route('?source=adapters'), [('end', False)])

    def test_every_manifest_path_is_served_by_a_real_route(self):
        from library_content import HUBS
        served = {'continue', 'next', 'movies', 'episodes'}
        discover = []
        for adapter in capacity()['adapters']:
            query = parse_qs(urlsplit(adapter['path']).query)
            with self.subTest(adapter=adapter['id']):
                if query['source'][0] == 'discover':
                    discover.append(query['hub'][0])
                    self.assertEqual(adapter['id'], 'discover' + query['hub'][0].replace('_', ''))
                else:
                    self.assertIn(query['source'][0], served)
                    self.assertEqual(adapter['id'], query['source'][0])
                for part, key in (('row', 'path'), ('feature', 'feature'), ('tiles', 'tiles')):
                    self.assertEqual(parse_qs(urlsplit(adapter[key]).query)['part'], [part])
        self.assertEqual(discover, list(HUBS))

    def test_manifest_labels_exist_in_the_string_table(self):
        strings = set(re.findall(r'msgctxt "#(\d+)"', (ROOT / 'language/resource.language.en_gb/strings.po').read_text()))
        for adapter in capacity()['adapters']:
            for key in ('label', 'label_prefix'):
                if adapter[key]:
                    self.assertIn(str(adapter[key]), strings, (adapter['id'], key))


if __name__ == '__main__':
    unittest.main()
