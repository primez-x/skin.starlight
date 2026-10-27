"""Configurable hubs, Home widgets and submenu access: native skin contract.

Failure cases, written before the implementation:
- capacity: asset missing, slot counts differ from the asset, duplicate control IDs.
- navigation: targets missing, hidden slots blocking a Kodi move, zero hubs or widgets,
  four navigation layouts, focus router landing on a hidden hub.
- first use: data shown while Applied is empty, repair called when Applied is set.
- providers: native rows built in Python, skin actions replacing the provider click,
  adapter Board losing partition paths, generic Board offsets and snapshot key.
- adapters: registry items without the five custom properties.
- boundaries: user text in skin actions, free-form builtins, obsolete layout keys.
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
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'resources/lib'))

FOCUSABLE = {'button', 'radiobutton', 'list', 'fixedlist', 'panel', 'togglebutton', 'edit'}
GROUPS = {'group', 'grouplist'}
DIRECTIONS = ('up', 'down', 'left', 'right')
CONFIG_COMMANDS = {'config.repair', 'config.hubs', 'config.widgets', 'config.open',
                   'config.submenu', 'config.pin'}
NAVIGATION_LAYOUTS = ('rail', 'icons', 'top_left', 'top_centre')


def capacity():
    return json.loads((ROOT / 'resources/configuration.json').read_text())


def slot_ids(slot):
    base = 6000 + slot * 10
    return {name: str(base + offset) for offset, name in enumerate(('group', 'feature', 'tiles', 'row', 'empty'))}


def preview(settings=None, properties=None):
    from render_home import HomePreview
    return HomePreview(ROOT, settings=settings, properties=properties)


def scenario(navigation='rail', hubs=None, widgets=None, applied=True, hub='home'):
    from render_home import configured_settings
    settings = configured_settings(hubs=hubs, widgets=widgets, navigation=navigation, applied=applied)
    return preview(settings, {'Starlight.Hub': hub})


def widget(identity, layout='row', shape='landscape', mode='native', path=None, target='videos'):
    path = path or f'videodb://{identity}/'
    record = {'id': identity, 'title': identity.title(), 'layout': layout, 'shape': shape,
              'mode': mode, 'path': path, 'target': target, 'feature_path': '', 'tiles_path': ''}
    if mode == 'adapter':
        record['path'] = f'plugin://skin.starlight/?source={identity}&part=row'
        record['feature_path'] = f'plugin://skin.starlight/?source={identity}&part=feature'
        record['tiles_path'] = f'plugin://skin.starlight/?source={identity}&part=tiles'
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

    def focusable(self, node):
        if not self.visible(node):
            return False
        if node.get('type') in GROUPS:
            return any(self.focusable(child) for child in node.iter('control') if child is not node)
        return node.get('type') in FOCUSABLE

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
            return node if node.get('type') in FOCUSABLE else None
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
            return node if node.get('type') in FOCUSABLE else None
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
    def test_asset_declares_the_test_capacities(self):
        self.assertEqual(capacity(), {'v': 1, 'hub_slots': 10, 'widget_slots': 18})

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
                self.assertIn(kodi.move(rows[-1], 'down'), {str(n) for n in rail_ids()})
                self.assertIn(kodi.move(rows[0], 'up'), {str(n) for n in rail_ids()})

    def test_board_and_hero_moves_use_native_containers(self):
        widgets = [widget('a', 'board', mode='adapter'), widget('b', 'hero'), widget('c', 'row', 'poster')]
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
                self.assertEqual(kodi.move('6901', 'left'), kodi.leaf('9000'))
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
            for current in ('search', 'home', 'settings') + tuple(f'hub{n}' for n in range(1, 6)):
                with self.subTest(navigation=navigation, hub=current):
                    kodi = Kodi(scenario(navigation, hub=current))
                    want = ids[current] if current in ids else base + int(current[3:])
                    self.assertEqual(kodi.leaf('9000'), str(want))
            for gone in ('hub8', 'hub10', 'movies', ''):
                with self.subTest(navigation=navigation, missing=gone):
                    kodi = Kodi(scenario(navigation, hub=gone))
                    self.assertEqual(kodi.leaf('9000'), str(ids['home']))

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

    def test_submenu_replaces_the_page_route_only_for_hubs_with_submenus(self):
        for navigation in NAVIGATION_LAYOUTS:
            rail = navigation in ('rail', 'icons')
            direction = 'right' if rail else 'down'
            for subs in (True, False):
                with self.subTest(navigation=navigation, subs=subs):
                    kodi = Kodi(scenario(navigation, hubs=[hub('a', subs)]))
                    identity = '921' if rail else '941'
                    result = kodi.move(identity, direction)
                    if subs:
                        self.assertIsNone(result)
                        self.assertEqual(kodi.executed, ['RunScript(script.starlight,config.submenu,id=$INFO[Skin.String(Hub.1.Id)])'])
                    else:
                        self.assertEqual(kodi.executed, [])
                        self.assertIsNotNone(result)

    def test_hub_click_sets_identity_then_opens_by_stable_id(self):
        tree = scenario().home
        for slot in range(1, capacity()['hub_slots'] + 1):
            for base in (920, 940):
                node = tree.find(f".//control[@id='{base + slot}']")
                with self.subTest(slot=slot, base=base):
                    clicks = [n.text for n in node.findall('onclick')]
                    self.assertEqual(clicks, [f'SetProperty(Starlight.Hub,hub{slot},home)',
                                              f'RunScript(script.starlight,config.open,id=$INFO[Skin.String(Hub.{slot}.Id)])'])


class FirstUseTests(unittest.TestCase):
    def test_repair_runs_only_while_applied_is_empty(self):
        gate = 'String.IsEmpty(Skin.String(Starlight.Config.Applied))'
        for name in ('Home', 'Startup'):
            window = ET.parse(ROOT / f'1080i/{name}.xml').getroot()
            calls = [n for n in window.findall('onload') if 'config.repair' in (n.text or '')]
            with self.subTest(window=name):
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0].get('condition'), gate)
                self.assertEqual(calls[0].text, 'RunScript(script.starlight,config.repair)')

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
        self.assertIn('RunScript(special://skin/resources/home.py,play,$INFO[ListItem.Property(Starlight.Media)],$INFO[ListItem.DBID])', clicks)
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

    def test_native_board_uses_offset_limit_and_one_snapshot(self):
        tree = scenario(widgets=[widget('n', 'board', mode='native', path='videodb://movies/titles/')]).home
        ids = slot_ids(1)
        feature, tiles = (self.contents(tree, ids[name]) for name in ('feature', 'tiles'))
        self.assertEqual(feature.text, '$INFO[Skin.String(Home.Widget.1.Path)]')
        self.assertEqual(tiles.text, '$INFO[Skin.String(Home.Widget.1.Path)]')
        self.assertEqual((feature.get('offset'), feature.get('limit')), ('0', '1'))
        self.assertEqual((tiles.get('offset'), tiles.get('limit')), ('1', '4'))
        self.assertEqual(feature.get('snapshot'), 'starlight.widget.1')
        self.assertEqual(tiles.get('snapshot'), 'starlight.widget.1')
        for name in ('feature', 'tiles'):
            self.assertEqual(tree.find(f".//control[@id='{ids[name]}']").findall('onclick'), [])

    def test_adapter_board_keeps_partition_paths_and_snapshots(self):
        tree = scenario().home
        ids = slot_ids(1)
        feature, tiles = (self.contents(tree, ids[name]) for name in ('feature', 'tiles'))
        self.assertEqual(feature.text, '$INFO[Skin.String(Home.Widget.1.FeaturePath)]')
        self.assertEqual(tiles.text, '$INFO[Skin.String(Home.Widget.1.TilesPath)]')
        for content in (feature, tiles):
            self.assertIn(content.get('offset', ''), ('',))
            self.assertIn(content.get('limit', ''), ('',))
            self.assertIn(content.get('snapshot', ''), ('',))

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
        content = row.find('content')
        self.assertEqual((content.get('sortby'), content.get('sortorder'), content.get('limit')),
                         ('lastplayed', 'descending', '10'))
        self.assertEqual(content.text, '$INFO[Skin.String(Home.Widget.5.Path)]')
        other = scenario(widgets=[widget('tv', 'row', 'poster', target='tvchannels')]).home
        generic = other.find(f".//control[@id='{slot_ids(1)['row']}']")
        self.assertEqual(generic.get('type'), 'fixedlist')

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

    def test_obsolete_layout_choices_are_gone(self):
        for name in ('Custom_1106.xml', 'Includes_Settings.xml', 'SkinSettings.xml'):
            text = (ROOT / '1080i' / name).read_text()
            for key in ('Home.Continue.Layout', 'Home.Movies.Layout', 'Home.Next.Layout', 'Home.Episodes.Layout'):
                with self.subTest(file=name, key=key):
                    self.assertNotIn(key, text)

    def test_skin_actions_use_only_the_six_config_commands_and_stable_ids(self):
        commands = set()
        for path in (ROOT / '1080i').glob('*.xml'):
            for match in re.finditer(r'RunScript\(script\.starlight,(config\.[a-z]+)((?:[^()]|\([^()]*\))*)\)', path.read_text()):
                commands.add(match[1])
                self.assertIn(match[1], CONFIG_COMMANDS)
                self.assertRegex(match[2], r'^(,id=\$INFO\[Skin\.String\(Hub\.\d{1,2}\.Id\)\])?$')
        self.assertTrue({'config.repair', 'config.hubs', 'config.widgets', 'config.open', 'config.submenu'} <= commands)

    def test_no_configuration_label_reaches_a_skin_action(self):
        for path in (ROOT / '1080i').glob('*.xml'):
            text = path.read_text()
            for action in re.findall(r'<(?:onclick|onfocus|onleft|onright|onup|ondown|onload)[^>]*>([^<]*)<', text):
                with self.subTest(file=path.name, action=action):
                    self.assertNotRegex(action, r'Skin\.String\(Hub\.\d+\.(Label|Icon)\)')
                    if 'Skin.String(Hub.' in action:
                        # Only the stable id (a-z0-9, 1-16 characters) reaches a command, as an id argument.
                        self.assertRegex(action, r'^RunScript\(script\.starlight,config\.(?:open|submenu),id=\$INFO\[Skin\.String\(Hub\.\d+\.Id\)\]\)$')
                    self.assertNotRegex(action, r'Skin\.String\(Home\.Widget\.\d+\.(Title|Path|FeaturePath|TilesPath)\)')

    def test_new_labels_exist_without_ambiguous_pronouns(self):
        source = (ROOT / 'language/resource.language.en_gb/strings.po').read_text()
        for number in (31463, 31464, 31465, 31466, 31467):
            self.assertIn(f'msgctxt "#{number}"', source)
        for text in re.findall(r'msgctxt "#314(?:6[3-9]|7\d)"\s+msgid "([^"]*)"', source):
            self.assertNotRegex(text, r'\b(?:it|its|It|Its)\b')


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'resources/lib' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AdapterRegistryTests(unittest.TestCase):
    PROPERTIES = ('Starlight.Adapter', 'Starlight.Path', 'Starlight.Target',
                  'Starlight.FeaturePath', 'Starlight.TilesPath')

    def listing(self, plex):
        added = []

        class Item:
            def __init__(self, label='', label2='', path=''):
                self.label, self.properties, self.path = label, {}, path

            def setProperty(self, key, value):
                self.properties[key] = value

            def setArt(self, art):
                pass

            def getVideoInfoTag(self):
                return SimpleNamespace(**{name: (lambda *a, **k: None) for name in
                                          ('setTitle', 'setMediaType', 'setPlot')})

        xbmc = SimpleNamespace(
            LOGERROR=4, log=lambda *a, **k: None,
            getLocalizedString=lambda number: f'string-{number}',
            getCondVisibility=lambda expression: plex and 'plugin.video.plexkodiconnect' in expression,
            executeJSONRPC=lambda request: '{"result": {}}', VideoStreamDetail=lambda **k: None)
        modules = {
            'xbmc': xbmc,
            'xbmcgui': SimpleNamespace(ListItem=Item, Window=lambda identity: SimpleNamespace(
                getProperty=lambda key: '', setProperty=lambda *a: None, clearProperty=lambda *a: None)),
            'xbmcplugin': SimpleNamespace(
                addDirectoryItem=lambda handle, url, item, isFolder=False: added.append((url, item, isFolder)),
                setContent=lambda *a: None,
                endOfDirectory=lambda handle, succeeded=True, cacheToDisc=True: added.append(('end', succeeded))),
            'xbmcvfs': SimpleNamespace(File=lambda path: SimpleNamespace(close=lambda: None)),
        }
        spec = importlib.util.spec_from_file_location('starlight_home_under_test', ROOT / 'resources/home.py')
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, modules):
            spec.loader.exec_module(module)
            with patch.object(sys, 'argv', ['plugin://skin.starlight/', '7', '?source=adapters']):
                module.listing()
        return added

    def test_registry_items_carry_every_adapter_property(self):
        added = self.listing(plex=False)
        items = [entry for entry in added if entry[0] != 'end']
        self.assertEqual(added[-1], ('end', True))
        self.assertEqual({item.properties['Starlight.Adapter'] for _, item, _ in items},
                         {'continue', 'movies', 'next', 'episodes'})
        for url, item, folder in items:
            with self.subTest(adapter=item.properties.get('Starlight.Adapter')):
                self.assertEqual(set(self.PROPERTIES) <= set(item.properties), True)
                self.assertEqual(item.properties['Starlight.Target'], 'videos')
                source = item.properties['Starlight.Adapter']
                self.assertEqual(item.properties['Starlight.Path'], f'plugin://skin.starlight/?source={source}&part=row')
                self.assertEqual(item.properties['Starlight.FeaturePath'], f'plugin://skin.starlight/?source={source}&part=feature')
                self.assertEqual(item.properties['Starlight.TilesPath'], f'plugin://skin.starlight/?source={source}&part=tiles')
                self.assertFalse(folder)

    def test_discover_sources_appear_only_with_the_provider(self):
        without = {i.properties['Starlight.Adapter'] for e, i, _ in self.listing(False)[:-1]}
        with_plex = [i for e, i, _ in self.listing(True)[:-1]]
        names = {i.properties['Starlight.Adapter'] for i in with_plex}
        self.assertEqual(names - without, {'discover' + hub.replace('_', '') for hub in
                                           ('trending', 'movies', 'tvshows', 'upcoming', 'top_rated')})
        for item in with_plex:
            for key in self.PROPERTIES:
                self.assertTrue(item.properties[key], (item.properties['Starlight.Adapter'], key))
        row = next(i for i in with_plex if i.properties['Starlight.Adapter'] == 'discovertrending')
        self.assertEqual(row.properties['Starlight.Path'],
                         'plugin://skin.starlight/?source=discover&hub=trending&part=row')

    def test_registry_entries_are_the_only_adapter_source(self):
        module = load('home_content')
        entries = module.adapter_registry(True, ('trending', 'movies', 'tvshows', 'upcoming', 'top_rated'))
        self.assertEqual(len({entry['id'] for entry in entries}), len(entries))
        for entry in entries:
            self.assertRegex(entry['id'], r'^[a-z0-9]{1,16}$')
            self.assertRegex(entry['path'], r'^plugin://skin\.starlight/\?source=[a-z]+(&hub=[a-z_]+)?&part=row$')


if __name__ == '__main__':
    unittest.main()
