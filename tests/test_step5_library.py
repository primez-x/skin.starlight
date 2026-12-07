"""Step 5 failures: absent views, unsafe routes, duplicate Board records,
source mixing, stale keyboard input, missing focus targets, and empty libraries.
Music failures: unreachable Spotify and video genres in the music window.
Kodi owns native navigation. Static checks do not replace a Kodi session.
"""
import ast
import json
import sqlite3
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
import re
import sys
import time
from types import SimpleNamespace
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'resources/lib'))
sys.path.insert(0, str(ROOT / 'tools'))
VIEWS = set(range(4200, 4226))
COMBINED = 4226  # the seasons-only view, outside the picker registry


class LibraryTests(unittest.TestCase):
    def expanded(self, name):
        from render_home import HomePreview
        return HomePreview(ROOT).expand(ET.parse(ROOT / '1080i' / name).getroot())

    def test_clearing_the_query_empties_the_filtered_panel(self):
        # Kodi keeps a container's rows while the content URL is empty. A visible panel whose URL
        # needs a query would keep the old cards after the query is cleared.
        variables = ET.parse(ROOT / '1080i/Includes_Library.xml').getroot()
        content = next(node for node in variables.iter('variable')
                       if node.get('name') == 'SearchContentFiltered').find('value').get('condition')
        panel = ET.parse(ROOT / '1080i/Custom_1100.xml').getroot().find(".//control[@id='620']")
        self.assertEqual('Starlight.Search.Query' in content, 'Starlight.Search.Query' in panel.findtext('visible'))

    def test_search_requests_reach_the_helper_when_the_service_is_not_listening(self):
        nodes = [node for node in ast.parse((ROOT / 'resources/library.py').read_text()).body
                 if isinstance(node, ast.FunctionDef) and node.name == 'helper']
        for live in ('token', ''):
            with self.subTest(live=live):
                home = SimpleNamespace(getProperty=lambda key: live if key == 'Starlight.Service' else '')
                calls, builtins = [], []
                namespace = {'json': json,
                             'xbmc': SimpleNamespace(executeJSONRPC=calls.append, executebuiltin=builtins.append),
                             'xbmcgui': SimpleNamespace(Window=lambda number: home)}
                exec(compile(ast.Module(body=nodes, type_ignores=[]), '<helper>', 'exec'), namespace)
                namespace['helper']('search', 'plex=true', 'request=7.1')
                if live:
                    self.assertEqual(builtins, [])
                    self.assertEqual(json.loads(calls[0])['params'], {
                        'sender': 'script.starlight', 'message': 'search',
                        'data': {'plex': 'true', 'request': '7.1'}})
                else:
                    self.assertEqual(calls, [])
                    self.assertEqual(builtins, ['RunScript(script.starlight,search,plex=true,request=7.1)'])

    def test_native_views_and_navigation_targets(self):
        for name in ('MyVideoNav.xml', 'MyMusicNav.xml'):
            with self.subTest(window=name):
                tree = self.expanded(name)
                declared = {int(value) for value in tree.findtext('views').split(',')}
                self.assertEqual(declared, VIEWS | ({COMBINED} if name == 'MyVideoNav.xml' else set()))
                controls = {int(n.get('id')): n for n in tree.iter('control') if n.get('id')}
                self.assertLessEqual(VIEWS | {2, 3, 4, 9000}, controls.keys())
                for identity in VIEWS:
                    self.assertIsNotNone(controls[identity].find('viewtype'))
                    self.assertIsNone(controls[identity].find('content'))
                    expected_left = '701' if identity in (4222, 4223) else '9000'
                    self.assertEqual(controls[identity].findtext('onleft'), expected_left)
                self.assertIn('resources/library.py,views', ET.tostring(tree, encoding='unicode'))

    def test_hub_library_routes_open_the_requested_directory(self):
        tree = ET.parse(ROOT / '1080i/Includes_Home.xml')
        routes = [value for node in tree.iter()
                  for value in [node.text or '', node.get('value', '')]
                  if re.match(r'ActivateWindow\((Videos|Music),', value)]
        # Hub destinations come from the configuration document. Only fixed Search, Home and Settings remain.
        self.assertEqual(len(routes), 0)

    def test_genre_selection_uses_native_folder_paths_and_rejects_commands(self):
        from types import SimpleNamespace
        tree = ast.parse((ROOT / 'resources/library.py').read_text())
        function = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name == 'category')
        for window_id in (10025, 10502):
            for control in (700, 701):
                for path in ('videodb://movies/genres/2/', 'videodb://tvshows/genres/3/',
                             'musicdb://genres/4/', '', 'https://example.com/',
                             'videodb://movies/genres/2/),Quit()'):
                    with self.subTest(window=window_id, control=control, path=path):
                        actions, properties, focus = [], {}, []
                        window = SimpleNamespace(setProperty=properties.__setitem__,
                                                 getProperty=lambda key: '4212',
                                                 setFocusId=focus.append)
                        fields = {'FolderPath': path, 'FileNameAndPath': '', 'Label': 'Adventure'}
                        namespace = {'re': re, 'selected': lambda identity, field: fields[field],
                                     'xbmc': SimpleNamespace(executebuiltin=actions.append),
                                     'xbmcgui': SimpleNamespace(Window=lambda identity: window,
                                                               getCurrentWindowId=lambda: window_id)}
                        exec(compile(ast.Module(body=[function], type_ignores=[]), '<category>', 'exec'), namespace)
                        namespace['category'](control)
                        valid = path.startswith(('videodb://', 'musicdb://')) and ')' not in path
                        self.assertEqual(actions, ['Container.Update(' + path + ')'] if valid else [])
                        self.assertEqual(focus, [4212] if valid else [])
                        self.assertEqual(properties, {'Starlight.Library.Genre': 'Adventure'} if valid else {})

    def test_view_registry_matches_runtime_and_preview(self):
        from render_library import VIEW_IDS
        self.assertEqual(tuple(VIEW_IDS), tuple(sorted(VIEWS)))
        tree = ast.parse((ROOT / 'resources/library.py').read_text())
        registry = next(node for node in tree.body if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == 'VIEW_IDS'
                                for target in node.targets))
        self.assertEqual(eval(compile(ast.Expression(registry.value), '<registry>', 'eval')),
                         tuple(sorted(VIEWS)))
        labels_node = next(node for node in tree.body if isinstance(node, ast.Assign)
                           and any(isinstance(target, ast.Name) and target.id == 'VIEW_LABELS'
                                   for target in node.targets))
        static_labels = dict(eval(compile(ast.Expression(labels_node.value), '<labels>', 'eval')))
        views_xml = ET.parse(ROOT / '1080i/Includes_Library.xml').find("include[@name='LibraryViews']/definition")
        xml_labels = {}
        for node in views_xml.findall('control'):
            view = node.find('viewtype')
            if view is not None:
                xml_labels[int(node.get('id'))] = int(re.fullmatch(r'\$LOCALIZE\[(\d+)\]', view.get('label')).group(1))
        self.assertEqual(xml_labels.pop(COMBINED), 31481)
        self.assertEqual(static_labels, xml_labels)

    def test_grid_masks_match_card_geometry(self):
        from PIL import Image
        expected = {'library/expanded_mask.png': (736, 312),
                    'library/row-poster_mask.png': (216, 312),
                    'library/row-landscape_mask.png': (416, 232),
                    'home_wide_mask.png': (416, 232)}
        for name, size in expected.items():
            with Image.open(ROOT / 'media' / name) as image:
                self.assertEqual(image.size, size, name)
            self.assertTrue(all(value % 4 == 0 for value in size))
        for filename in ('MyVideoNav.xml', 'MyMusicNav.xml', 'Home.xml', 'Custom_1101.xml'):
            tree = self.expanded(filename)
            parents = {child: node for node in tree.iter() for child in node}
            for texture in tree.iter('texture'):
                name = texture.get('diffuse')
                if name not in expected:
                    continue
                card = parents[texture]
                self.assertEqual(tuple(int(card.findtext(axis)) for axis in ('width', 'height')),
                                 expected[name], (filename, name))

    def test_native_search_lists_and_explicit_window(self):
        tree = self.expanded('Custom_1100.xml')
        controls = {int(n.get('id')): n for n in tree.iter('control') if n.get('id')}
        variables = {
            node.get('name'): [(v.get('condition'), v.text or '') for v in node.findall('value')]
            for node in ET.parse(ROOT / '1080i/Includes_Library.xml').iter('variable')
        }
        for identity in range(610, 621):
            content = controls[identity].findtext('content') or ''
            if content.startswith('$VAR[') and content.endswith(']'):
                entries = variables[content[5:-1]]
                self.assertTrue(any('source=searchresults' in val and cond for cond, val in entries), identity)
                self.assertEqual(entries[-1], (None, ''), identity)
            else:
                self.assertIn('source=searchresults', content)
            self.assertIn('window=11100', controls[identity].findtext('onclick'))
        source = (ROOT / 'resources/library.py').read_text()
        self.assertIn('getText()', source)
        self.assertIn('search.select', ET.tostring(tree, encoding='unicode'))

    def test_search_shapes_share_width_and_heading_headroom(self):
        source = ET.parse(ROOT / '1080i/Includes_Library.xml')
        for name in ('SearchResultCard', 'SearchCompactCard'):
            include = source.find(f"include[@name='{name}']")
            widths = {node.get('value') for node in include.findall(".//include[@content='LibraryCard']/param[@name='width']")}
            self.assertEqual(len(widths), 1, name)
        poster_art_top = int(source.find("include[@name='SearchResultCard']").find(".//include[@content='LibraryCard']/param[@name='art_top']").get('value'))
        page = ET.parse(ROOT / '1080i/Custom_1100.xml')
        for identity in range(1510, 1520):
            group = page.find(f".//control[@id='{identity}']")
            heading = group.find("control[@type='label']")
            row = group.find("control[@type='fixedlist']")
            self.assertGreaterEqual(int(row.findtext('top')) + poster_art_top - int(heading.findtext('height')), 40)

    def test_provider_info_has_one_primary_and_one_cast_action(self):
        tree = self.expanded('DialogVideoInfo.xml')
        controls = {node.get('id'): node for node in tree.iter('control')}
        self.assertIn('418', controls)
        self.assertNotIn('409', controls)
        self.assertEqual([node.text for node in controls['250'].findall('onclick')],
                         ['RunScript(special://skin/resources/info.py,person)'])
        self.assertNotIn('def provider_initialize', (ROOT / 'resources/library.py').read_text())

    def test_discover_shares_home_board(self):
        raw = ET.parse(ROOT / '1080i/Custom_1101.xml')
        self.assertIsNotNone(raw.find(".//include[@content='HomeBoardWidget']"))
        source = (ROOT / '1080i/Includes_Home.xml').read_text()
        self.assertIn('name="onclick" default="RunScript(special://skin/resources/home.py,select,', source)
        self.assertIn('name="playable" default="true"', source)
        tree = self.expanded('Custom_1101.xml')
        self.assertIn('source=discover', ET.tostring(tree, encoding='unicode'))

    def test_provider_actions_reject_external_or_injected_urls(self):
        from library_content import provider_item
        good = 'plugin://plugin.video.plexkodiconnect/starlight/item?rating_key=abc123'
        self.assertEqual(provider_item(good), good)
        for value in ('https://example.com', good + '&other=x',
                      good + '%22%29', good.replace('item?', 'watchlist?'),
                      good.replace('abc123', '../escape'), ''):
            with self.subTest(value=value):
                self.assertIsNone(provider_item(value))

    def test_board_snapshot_partitions(self):
        from library_content import board_rows
        records = [{'file': str(n)} for n in range(8)]
        self.assertEqual(board_rows(records, 'feature'), records[:1])
        self.assertEqual(board_rows(records, 'tiles'), records[1:5])
        self.assertEqual(board_rows(records, 'row'), records[5:])
        self.assertEqual(board_rows([], 'tiles'), [])
        with self.assertRaises(ValueError):
            board_rows(records, 'invalid')

    def test_search_input_limits_and_characters(self):
        from library_content import edit_query
        self.assertEqual(edit_query('blade', 'space'), 'blade ')
        self.assertEqual(edit_query('blade', 'delete'), 'blad')
        self.assertEqual(edit_query('', 'delete'), '')
        self.assertEqual(edit_query('a' * 256, 'b'), 'a' * 256)
        with self.assertRaises(ValueError):
            edit_query('blade', 'RunPlugin(unsafe)')

    def test_music_window_uses_music_genres(self):
        variable = ET.parse(ROOT / '1080i/Includes_Library.xml').find(".//variable[@name='LibraryCategoryPath']")
        value = next(node.text for node in variable if not node.get('condition') or
                     node.get('condition') == 'Window.IsActive(music)')
        self.assertEqual(value, 'musicdb://genres/')

    def music_entry(self, spotify_installed):
        from types import SimpleNamespace
        nodes = ast.parse((ROOT / 'resources/library.py').read_text()).body
        function = next((node for node in nodes if isinstance(node, ast.FunctionDef)
                         and node.name == 'music_listing'), None)
        self.assertIsNotNone(function, 'The Music entry directory is missing')
        rows, finished = [], []
        plugin = SimpleNamespace(addDirectoryItem=lambda handle, path, item, isFolder: rows.append((path, isFolder)),
                                 setContent=lambda *args: None, setPluginCategory=lambda *args: None,
                                 endOfDirectory=lambda handle, **kwargs: finished.append(handle))
        item = lambda **kwargs: SimpleNamespace(**kwargs, setArt=lambda art: None,
                                                setProperty=lambda key, value: None)
        namespace = {'xbmcplugin': plugin, 'xbmcgui': SimpleNamespace(ListItem=item),
                     'xbmc': SimpleNamespace(getLocalizedString=lambda key: str(key),
                                             getCondVisibility=lambda value: spotify_installed)}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<music>', 'exec'), namespace)
        namespace['music_listing'](1)
        self.assertEqual(finished, [1])
        return rows

    def test_music_entry_exposes_spotify_without_hiding_local_music(self):
        rows = self.music_entry(True)
        self.assertEqual(rows, [
            ('plugin://plugin.audio.spotifykodiconnect/?action=browse_main_library', True),
            ('plugin://plugin.audio.spotifykodiconnect/?action=browse_saved_tracks', True),
            ('plugin://plugin.audio.spotifykodiconnect/?action=browse_saved_albums', True),
            ('plugin://plugin.audio.spotifykodiconnect/?action=browse_main_explore', True),
            ('plugin://plugin.audio.spotifykodiconnect/?action=search', True),
            ('musicdb://', True), ('addons://sources/audio/', True)])

    def test_music_entry_without_spotify_keeps_native_music_routes(self):
        self.assertEqual(self.music_entry(False), [('musicdb://', True), ('addons://sources/audio/', True)])

    def test_new_window_resources_and_ids(self):
        fonts = {n.findtext('name') for n in ET.parse(ROOT / '1080i/Font.xml').iter('font')}
        for name in ('MyVideoNav.xml', 'MyMusicNav.xml', 'Custom_1100.xml', 'Custom_1101.xml'):
            tree = self.expanded(name)
            ids = [n.get('id') for n in tree.iter('control') if n.get('id')]
            self.assertEqual(len(ids), len(set(ids)), name)
            for node in tree.iter():
                text = node.text or ''
                self.assertNotIn('$PARAM[', text, name)
                self.assertFalse(any('$PARAM[' in value for value in node.attrib.values()), name)
                if node.tag == 'font':
                    self.assertIn(text, fonts)
                if 'texture' in node.tag and text and '$' not in text:
                    self.assertTrue((ROOT / 'media' / text).exists(), text)

    def test_no_new_prose_uses_ambiguous_pronoun(self):
        for name in ('resources/library.py', 'resources/lib/library_content.py', 'tools/render_library.py'):
            tree = ast.parse((ROOT / name).read_text())
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)):
                    self.assertNotRegex(ast.get_docstring(node) or '', r'\b(?:it|its)\b')


class SearchInputTests(unittest.TestCase):
    """Failures: lost event order, stale generations, lost final text, and old owners."""

    def setUp(self):
        from library_content import edit_query
        self.properties, self.page_properties = {}, {}
        self.dispatches, self.actions, self.focus, self.native_focus = [], [], [], []
        self.current_window = 11100
        self.keyboard_visible = False
        self.keyboard_text = ''
        self.helper_present = True
        self.temp = tempfile.TemporaryDirectory(prefix='starlight-search-tests-')
        self.addCleanup(self.temp.cleanup)
        self.home = SimpleNamespace(getProperty=lambda key: self.properties.get(key, ''),
                                    setProperty=lambda key, value: self.properties.__setitem__(key, str(value)),
                                    clearProperty=lambda key: self.properties.pop(key, None))
        self.page = SimpleNamespace(getProperty=lambda key: self.page_properties.get(key, ''),
                                    setProperty=lambda key, value: self.page_properties.__setitem__(key, str(value)),
                                    clearProperty=lambda key: self.page_properties.pop(key, None),
                                    getControl=lambda key: SimpleNamespace(selectItem=lambda index: None),
                                    setFocusId=lambda key: self.focus.append((key, self.query)))
        self.keyboard_window = SimpleNamespace(
            getControl=lambda key: SimpleNamespace(getText=lambda: self.keyboard_text))
        def modal():
            token = self.home.getProperty('Starlight.Search.Keyboard')
            self.home.setProperty('Starlight.Search.Keyboard.Opened.' + token, 'true')
        self.keyboard = SimpleNamespace(doModal=modal, isConfirmed=lambda: False,
                                        getText=lambda: 'original text')
        windows = {10000: self.home, 11100: self.page, 10103: self.keyboard_window}
        self.sources = ('top', 'movies', 'tvshows', 'episodes', 'music', 'spotify',
                        'people', 'collections', 'genres', 'plex')
        def dispatch(*args):
            self.dispatches.append((args, dict(self.properties)))
        def builtin(action, wait=False):
            self.actions.append(action)
            if wait and action.startswith('SetFocus('):
                target = int(action[len('SetFocus('):-1])
                self.native_focus.append((target, self.query, self.home.getProperty('Starlight.Search.Keyboard')))
                self.focus.append((target, self.query))
        self.namespace = {'json': json, 'time': time, 're': re, 'SEARCH': 11100,
                          'sqlite3': sqlite3, 'contextmanager': contextmanager, 'Path': Path,
                          'xbmcvfs': SimpleNamespace(translatePath=lambda path: str(Path(self.temp.name) / 'search.db')),
                          'SOURCES': self.sources, 'SEARCH_PREFIX': 'Starlight.Search.',
                          'helper': dispatch, 'edit_query': edit_query,
                          'selected': lambda *args: '', 'cached_blurred_art': lambda art: '',
                          'xbmc': SimpleNamespace(Monitor=type('Monitor', (), {}),
                              Keyboard=lambda *args: self.keyboard, executebuiltin=builtin,
                              getCondVisibility=lambda condition: self.keyboard_visible if condition ==
                                  'Window.IsVisible(10103)' else self.helper_present,
                              getInfoLabel=lambda value: ''),
                          'xbmcgui': SimpleNamespace(Window=windows.__getitem__,
                                                    getCurrentWindowId=lambda: self.current_window)}
        names = {'SearchMonitor', 'search_keyboard', 'search_results', 'search_monitor', 'search_state', 'search_art', 'keyboard_ready'}
        nodes = [node for node in ast.parse((ROOT / 'resources/library.py').read_text()).body
                 if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names]
        exec(compile(ast.Module(body=nodes, type_ignores=[]), '<search-input>', 'exec'), self.namespace)

    @property
    def query(self):
        return self.home.getProperty('Starlight.Search.Query')

    def controller(self):
        self.assertIn('SearchMonitor', self.namespace, 'Search has no single input owner')
        return self.namespace['SearchMonitor']()

    def event(self, controller, name):
        controller.onNotification('skin.starlight', 'Other.search.' + name, '')

    def response(self, request, title, done):
        rows = {name: [] for name in self.sources}
        if title:
            rows['top'] = [{'id': title, 'title': title, 'source': 'library', 'type': 'movie'}]
        value = {'rows': rows, 'counts': {name: len(records) for name, records in rows.items()},
                 'errors': [], 'done': done}
        self.home.setProperty('Starlight.Search.Response.' + request, json.dumps(value))

    def test_rapid_keys_keep_order_and_capture_one_request_after_the_batch(self):
        controller = self.controller()
        for key in 'abab':
            self.event(controller, 'key.' + key)
        self.assertEqual(self.query, 'abab')
        controller.refresh()
        self.assertEqual(len(self.dispatches), 1)
        args, snapshot = self.dispatches[0]
        request = snapshot['Starlight.Search.Request']
        self.assertRegex(request, r'^[0-9]+\.[1-9][0-9]*$')
        self.assertIn('request=' + request, args)
        self.assertEqual(snapshot['Starlight.Search.Busy'], request)
        self.event(controller, 'key.a')
        controller.refresh()
        newer = self.home.getProperty('Starlight.Search.Request')
        self.assertEqual(int(newer.split('.')[1]), int(request.split('.')[1]) + 1)

    def test_space_delete_unknown_events_and_keyboard_keys(self):
        controller = self.controller()
        for key in ('s', 't', 'a', 'r', 'space', 'w', 'delete', 'unsafe', 'z'):
            self.event(controller, 'key.' + key)
        self.assertEqual(self.query, 'star z')
        controller.onNotification('foreign', 'Other.search.key.x', '')
        controller.onNotification('skin.starlight', 'Other.unrelated.key.x', '')
        self.assertEqual(self.query, 'star z')
        self.event(controller, 'keyboard')
        self.event(controller, 'key.x')
        self.assertEqual(self.query, 'star z')
        self.assertEqual(self.home.getProperty('Starlight.Search.Keyboard'), controller.token)
        self.assertEqual(len(self.actions), 1)

    def test_recent_uses_absolute_one_based_index_and_rejects_invalid_indexes(self):
        controller = self.controller()
        self.home.setProperty('Starlight.Search.Recent', json.dumps(['first', 'second', 'third']))
        self.event(controller, 'recent.2')
        self.assertEqual(self.query, 'second')
        for index in ('0', '4', '-1', 'text'):
            self.event(controller, 'recent.' + index)
            self.assertEqual(self.query, 'second')

    def test_down_observes_all_earlier_key_events(self):
        controller = self.controller()
        self.home.setProperty('Starlight.Search.Count.plex', '1')
        for key in 'ab':
            self.event(controller, 'key.' + key)
        self.event(controller, 'results')
        self.assertEqual(self.focus, [(619, 'ab')])

    def test_closed_keyboard_commits_retained_text_before_focus_and_reopen(self):
        for confirmed in (False, True):
            with self.subTest(confirmed=confirmed):
                self.setUp()
                controller = self.controller()
                self.event(controller, 'key.a')
                self.event(controller, 'keyboard')
                token = self.home.getProperty('Starlight.Search.Monitor')
                self.keyboard_text = 'alien '
                self.keyboard.isConfirmed = lambda: confirmed
                self.namespace['search_keyboard'](token)
                self.assertEqual(self.query, 'a', 'The keyboard owner wrote the query')
                self.assertFalse(self.focus)
                self.assertIn('search.keyboard.closed.' + token, self.actions[-1])
                self.event(controller, 'keyboard.closed.' + token)
                self.assertEqual(self.query, 'alien ')
                self.assertEqual(self.focus, [(30, 'alien ')])
                self.assertFalse(self.home.getProperty('Starlight.Search.Keyboard'))
                self.assertEqual(self.dispatches[-1][1]['Starlight.Search.Query'], 'alien ')
                self.event(controller, 'keyboard')
                self.assertEqual(self.query, 'alien ')
                self.assertEqual(self.home.getProperty('Starlight.Search.Keyboard'), controller.token)

    def test_keyboard_up_commits_before_result_focus(self):
        controller = self.controller()
        self.event(controller, 'keyboard')
        token = self.home.getProperty('Starlight.Search.Monitor')
        self.keyboard_text = 'alien'
        self.home.setProperty('Starlight.Search.Keyboard.Opened.' + controller.token, 'true')
        self.page.setProperty('Starlight.Search.ReturnResults', 'true')
        self.home.setProperty('Starlight.Search.Count.plex', '1')
        self.event(controller, 'keyboard.closed.' + token)
        self.assertEqual(self.focus, [(619, 'alien')])
        self.assertFalse(self.page.getProperty('Starlight.Search.ReturnResults'))

    def test_keyboard_completion_waits_for_focus_before_accepting_reopen(self):
        controller = self.controller()
        self.event(controller, 'keyboard')
        token = self.home.getProperty('Starlight.Search.Monitor')
        self.keyboard_text = 'alien'
        self.home.setProperty('Starlight.Search.Keyboard.Opened.' + token, 'true')
        self.event(controller, 'keyboard.closed.' + token)
        self.assertEqual(self.native_focus, [(30, 'alien', controller.token)])
        self.assertFalse(self.home.getProperty('Starlight.Search.Keyboard'))

    def test_keyboard_live_text_uses_the_same_query_owner(self):
        controller = self.controller()
        self.event(controller, 'keyboard')
        self.keyboard_visible = True
        self.home.setProperty('Starlight.Search.Keyboard.Opened.' + controller.token, 'true')
        self.keyboard_text = 'live '
        controller.refresh()
        self.assertEqual(self.query, 'live ')
        self.assertEqual(self.dispatches[-1][1]['Starlight.Search.Query'], 'live ')

    def test_late_response_cannot_change_current_results_or_busy(self):
        controller = self.controller()
        self.event(controller, 'key.a')
        controller.refresh()
        old = self.home.getProperty('Starlight.Search.Request')
        self.response(old, 'partial', False)
        controller.refresh()
        self.assertEqual(json.loads(self.home.getProperty('Starlight.Search.Results'))['top'][0]['title'], 'partial')
        self.assertEqual(self.home.getProperty('Starlight.Search.Busy'), self.home.getProperty('Starlight.Search.Request'))
        self.event(controller, 'key.b')
        controller.refresh()
        current = self.home.getProperty('Starlight.Search.Request')
        self.response(old, 'stale', True)
        controller.refresh()
        self.assertEqual(json.loads(self.home.getProperty('Starlight.Search.Results'))['top'][0]['title'], 'partial')
        self.assertEqual(self.home.getProperty('Starlight.Search.Busy'), self.home.getProperty('Starlight.Search.Request'))
        self.response(current, 'current', True)
        controller.refresh()
        self.assertEqual(json.loads(self.home.getProperty('Starlight.Search.Results'))['top'][0]['title'], 'current')
        self.assertFalse(self.home.getProperty('Starlight.Search.Busy'))
        self.assertFalse(self.home.getProperty('Starlight.Search.Response.' + current))

    def test_page_close_cancels_request_and_rejects_old_keyboard_callbacks(self):
        controller = self.controller()
        self.event(controller, 'key.a')
        controller.refresh()
        token = self.home.getProperty('Starlight.Search.Monitor')
        request = self.home.getProperty('Starlight.Search.Request')
        self.response(request, 'old', True)
        self.current_window = 10000
        self.event(controller, 'key.x')
        controller.close()
        self.assertEqual(self.query, 'a')
        for suffix in ('Monitor', 'Request', 'Busy', 'Keyboard', 'Response.' + request):
            self.assertFalse(self.home.getProperty('Starlight.Search.' + suffix), suffix)
        self.current_window = 11100
        newer = self.controller()
        self.event(newer, 'keyboard')
        self.keyboard_text = 'stale keyboard'
        self.event(newer, 'keyboard.closed.' + token)
        controller.close()
        self.assertEqual(self.query, 'a')
        self.assertEqual(self.home.getProperty('Starlight.Search.Keyboard'), newer.token)
        self.assertEqual(self.home.getProperty('Starlight.Search.Monitor'), newer.token)

    def unload(self):
        for name in ('Monitor', 'Request', 'Busy', 'Keyboard'):
            self.home.clearProperty('Starlight.Search.' + name)
        self.current_window = 10000

    def test_unload_between_keyboard_guard_and_write_cleans_owned_state(self):
        controller = self.controller()
        original = self.home.getProperty
        fired = []
        def read(key):
            if key == 'Starlight.Search.Keyboard' and not fired:
                fired.append(True)
                self.unload()
            return original(key)
        self.home.getProperty = read
        self.event(controller, 'keyboard')
        self.home.getProperty = original
        controller.close()
        self.assertFalse(self.home.getProperty('Starlight.Search.Keyboard'))
        self.current_window = 11100
        newer = self.controller()
        self.event(newer, 'key.z')
        self.assertEqual(self.query, 'z')

    def test_unload_during_request_cleans_owned_tags_and_response(self):
        controller = self.controller()
        self.event(controller, 'key.a')
        original = self.home.getProperty
        fired = []
        def read(key):
            if key == 'Starlight.Search.Query' and not fired:
                fired.append(True)
                self.unload()
            return original(key)
        self.home.getProperty = read
        controller.refresh()
        self.home.getProperty = original
        controller.close()
        for name in ('Request', 'Busy', 'Monitor', 'Keyboard'):
            self.assertFalse(self.home.getProperty('Starlight.Search.' + name), name)
        self.assertFalse(self.home.getProperty('Starlight.Search.Response.' + controller.request))

    def test_delayed_constructor_preserves_the_active_keyboard_owner(self):
        controller = self.controller()
        self.event(controller, 'keyboard')
        delayed = self.controller()
        self.assertFalse(delayed.active())
        delayed.close()
        self.assertTrue(controller.active())
        self.assertEqual(self.home.getProperty('Starlight.Search.Keyboard'), controller.token)
        self.keyboard_text = 'final'
        self.home.setProperty('Starlight.Search.Keyboard.Opened.' + controller.token, 'true')
        self.event(controller, 'keyboard.closed.' + controller.token)
        self.assertEqual(self.query, 'final')
        self.event(controller, 'key.z')
        self.assertEqual(self.query, 'finalz')

    def test_simultaneous_constructors_claim_exactly_one_owner(self):
        barrier = threading.Barrier(2)
        controllers, errors = [], []
        def start():
            try:
                barrier.wait(timeout=2)
                controllers.append(self.controller())
            except BaseException as error:
                errors.append(error)
        threads = [threading.Thread(target=start) for index in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
        self.assertFalse(errors)
        active = [controller for controller in controllers if controller.active()]
        self.assertEqual(len(active), 1)
        for controller in controllers:
            if controller is not active[0]:
                controller.close()
        self.assertTrue(active[0].active())
        active[0].close()

    def test_keyboard_guard_and_setup_failures_always_signal_closed(self):
        controller = self.controller()
        self.event(controller, 'keyboard')
        token = controller.token
        self.current_window = 10000
        self.namespace['search_keyboard'](token)
        self.assertIn('search.keyboard.closed.' + token, self.actions[-1])
        self.current_window = 11100
        def fail(identity):
            raise RuntimeError('Setup failed')
        self.page.getControl = fail
        with self.assertRaisesRegex(RuntimeError, 'Setup failed'):
            self.namespace['search_keyboard'](token)
        self.assertIn('search.keyboard.closed.' + token, self.actions[-1])
        self.keyboard_text = 'stale generic keyboard text'
        self.event(controller, 'keyboard.closed.' + token)
        self.assertEqual(self.query, '')
        self.assertFalse(self.home.getProperty('Starlight.Search.Keyboard'))

    def test_stale_keyboard_tag_cannot_change_a_generic_keyboard(self):
        self.current_window = 10000
        self.home.setProperty('Starlight.Search.Keyboard', 'old')
        self.home.setProperty('Starlight.Search.Monitor', 'old')
        changes = []
        field = SimpleNamespace(setPosition=lambda *args: changes.append(args),
                                setWidth=lambda value: changes.append(value))
        self.keyboard_window.getControl = lambda identity: field
        self.namespace['keyboard_ready']()
        self.assertEqual(changes, [(196, 154), 1644])

    def test_busy_ends_when_the_helper_never_answers(self):
        clock = [100.0]
        self.namespace['time'] = SimpleNamespace(monotonic=lambda: clock[0], monotonic_ns=time.monotonic_ns)
        controller = self.controller()
        timeout = controller.TIMEOUT
        clock[0] += timeout + 1
        controller.refresh()
        self.assertFalse(self.home.getProperty('Starlight.Search.Errors'), 'No request is pending yet')
        self.event(controller, 'key.a')
        controller.refresh()
        request = self.home.getProperty('Starlight.Search.Request')
        self.assertEqual(self.home.getProperty('Starlight.Search.Busy'), request)
        clock[0] += timeout - 1
        self.response(request, 'partial', False)
        controller.refresh()
        self.assertEqual(self.home.getProperty('Starlight.Search.Busy'), request)
        clock[0] += timeout - 1
        controller.refresh()
        self.assertEqual(self.home.getProperty('Starlight.Search.Busy'), request, 'A staged answer restarts the wait')
        clock[0] += 2
        controller.refresh()
        self.assertFalse(self.home.getProperty('Starlight.Search.Busy'))
        self.assertIn('helper', self.home.getProperty('Starlight.Search.Errors').split(','))

    def test_art_fetch_never_runs_on_the_input_owner(self):
        controller = self.controller()
        self.namespace['selected'] = lambda *args: 'http://example.com/uncached.jpg'
        def forbidden(art):
            self.fail('The input owner fetched artwork')
        self.namespace['cached_blurred_art'] = forbidden
        controller.refresh()
        self.assertEqual(self.home.getProperty('Starlight.Search.Art.' + controller.token),
                         'http://example.com/uncached.jpg')
        self.event(controller, 'key.a')
        self.assertEqual(self.query, 'a')
        key = 'Starlight.Search.ArtResponse.' + controller.token
        self.home.setProperty(key, json.dumps({'art': 'old', 'blur': 'old-blur'}))
        controller.refresh()
        self.assertNotEqual(self.page.getProperty('Starlight.Library.Blurred'), 'old-blur')
        self.home.setProperty(key, json.dumps({'art': 'http://example.com/uncached.jpg', 'blur': 'current-blur'}))
        controller.refresh()
        self.assertEqual(self.page.getProperty('Starlight.Library.Blurred'), 'current-blur')
        controller.close()
        self.assertFalse(self.home.getProperty(key))
        self.assertFalse(self.home.getProperty('Starlight.Search.Art.' + controller.token))

    def test_gui_actions_use_ordered_events_and_synchronous_keyboard_up(self):
        page = ET.parse(ROOT / '1080i/Custom_1100.xml')
        actions = {30: 'keyboard', 40: 'key.$INFO[Container(40).ListItem.Property(Key)]',
                   41: 'key.space', 42: 'key.delete', 50: 'recent.$INFO[Container(50).CurrentItem]'}
        for identity, event in actions.items():
            control = page.find(f".//control[@id='{identity}']")
            self.assertEqual(control.findtext('onclick'), 'NotifyAll(skin.starlight,search.' + event + ')')
        for identity in (40, 41, 42, 600):
            control = page.find(f".//control[@id='{identity}']")
            self.assertEqual(control.findtext('ondown'), 'NotifyAll(skin.starlight,search.results)')
        self.assertIn('ClearProperty(Starlight.Search.Busy,home)', [node.text for node in page.findall('onunload')])
        self.assertIsNone(page.find(".//control[@id='699']"))
        for identity in (30, 50, 600, *range(610, 621)):
            control = page.find(f".//control[@id='{identity}']")
            self.assertEqual(control.find('visible').get('allowhiddenfocus'), 'true', identity)
            self.assertIsNone(control.find('allowhiddenfocus'))
        dialogs = ET.parse(ROOT / '1080i/Includes_Dialogs.xml')
        up = dialogs.findall(".//include[@name='KeyboardKey']/definition//onup")
        self.assertEqual([node.text for node in up],
            ['SetProperty(Starlight.Search.ReturnResults,true,11100)', 'SendClick(10103,300)', '$PARAM[up]'])
        self.assertTrue(all(node.get('condition') for node in up))
        keyboard = ET.parse(ROOT / '1080i/DialogKeyboard.xml')
        top = [node for node in keyboard.findall(".//include[@content='KeyboardKey']")
               if 100 <= int(node.find("param[@name='id']").get('value')) <= 119]
        self.assertEqual(len(top), 20)
        for key in top:
            self.assertEqual(key.find("param[@name='searchreturn']").get('value'), 'true')
        self.assertNotIn('keyboard-results', ET.tostring(keyboard.getroot(), encoding='unicode'))
        opened = next(node for node in keyboard.findall('onload') if 'Keyboard.Opened.' in (node.text or ''))
        self.assertIn('Window.IsActive(11100)', opened.get('condition'))
        for name in ('Custom_1100.xml', 'Includes_Dialogs.xml', 'Includes_Library.xml'):
            source = (ROOT / '1080i' / name).read_text()
            self.assertNotIn('Property(Starlight.Search.Keyboard),true)', source)
            self.assertNotIn('Property(Starlight.Search.Busy),true)', source)
