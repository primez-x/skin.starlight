"""Window failures: absent native IDs, wrong control types, duplicate IDs,
unsafe default choice, missing keyboard columns, and unresolved resources.
Data failures: invalid IDs, empty libraries, specials, completed shows,
encoded actor names, mixed credits, missing roles, and invalid provider paths.
"""
import ast
import importlib.util
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit, urlencode
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'resources/lib'))

# Kodi 21.3-Omega source, https://github.com/xbmc/xbmc/blob/21.3-Omega/xbmc/
# video/dialogs/GUIDialogVideoInfo.cpp:74-88,474-535; control 5 is optional.
# dialogs/GUIDialogContextMenu.cpp:42-45,114-174.
# dialogs/GUIDialogSelect.cpp:19-25,336-389.
# dialogs/GUIDialogBoxBase.cpp:18-20; GUIDialogBoxBase.h:16-23.
# dialogs/GUIDialogYesNo.cpp:18,72-76; GUIDialogOK.cpp:18,84-89;
# dialogs/GUIDialogProgress.cpp:23,148-153. All three load DialogConfirm.xml.
# dialogs/GUIDialogKaiToast.cpp:19-21,106-138 (402 must be a fadelabel).
# dialogs/GUIDialogExtendedProgressBar.cpp:18-20,147-153.
# dialogs/GUIDialogKeyboardGeneric.cpp:45-66,139-168,549-560.
# dialogs/GUIDialogTextViewer.cpp:23-24,74-91.
# dialogs/GUIDialogBusy.cpp:110-114; GUIDialogBusyNoCancel.cpp:15-20;
# dialogs/GUIDialogVolumeBar.cpp:22-25. No native control IDs for busy/volume.
WINDOW_IDS = {
    'DialogMediaSource.xml': {2: 'label', 10: 'list', 11: 'button', 12: 'edit',
                              13: 'button', 14: 'button', 18: 'button', 19: 'button'},
    'DialogVideoInfo.xml': {3: 'image', 4: 'textbox', 6: 'button', 7: 'button',
                            8: 'button', 9: 'button', 10: 'button', 11: 'button',
                            12: 'button', 13: 'button', 14: 'button', 15: 'button', 50: 'list'},
    'DialogContextMenu.xml': {999: 'image', 996: 'grouplist', 1000: 'button'},
    'DialogSelect.xml': {1: 'label', 2: 'label', 3: 'list', 6: 'list',
                         5: 'button', 7: 'button', 8: 'button'},
    'DialogConfirm.xml': {1: 'label', 9: 'textbox', 10: 'button', 11: 'button',
                          12: 'button', 20: 'progress'},
    'DialogNotification.xml': {400: 'image', 401: 'label', 402: 'fadelabel'},
    'DialogExtendedProgressBar.xml': {30: 'label', 31: 'label', 32: 'progress'},
    'DialogVolumeBar.xml': {},
    'DialogBusy.xml': {},
    'DialogKeyboard.xml': {**{n: 'button' for n in range(100, 180)},
                           8: 'button', 32: 'button', 300: 'button', 301: 'button',
                           302: 'button', 303: 'button', 304: 'button',
                           305: 'button', 306: 'button', 308: 'button',
                           309: 'button', 310: 'button', 311: 'label', 312: 'edit',
                           313: 'label', 314: 'label'},
    'DialogTextViewer.xml': {1: 'label', 5: 'textbox'},
    'Custom_1103.xml': {700: 'fixedlist', 710: 'fixedlist'},
}


class WindowTests(unittest.TestCase):
    def test_shared_labels_keep_selected_rows_visible(self):
        defaults = ET.parse(ROOT / '1080i/Includes_Defaults.xml')
        label = defaults.find("default[@type='label']")
        self.assertEqual(label.findtext('selectedcolor'), label.findtext('textcolor'))
        self.assertIsNotNone(label.find('selectedcolor'))

    def test_cast_requests_person_data_after_the_page_opens(self):
        source = ast.parse((ROOT / 'resources/info.py').read_text())
        function = next(node for node in source.body if isinstance(node, ast.FunctionDef)
                        and node.name == 'open_person')
        for installed in (False, True):
            with self.subTest(installed=installed):
                person, info, home = Mock(), Mock(), Mock()
                person.getProperty.side_effect = lambda key: 'current' if key.endswith('Request') else ''
                xbmc = Mock()
                xbmc.getInfoLabel.side_effect = lambda key: "O'Brien & Sons" if key.endswith('.Label') else ''
                xbmc.getCondVisibility.return_value = installed
                gui = Mock()
                gui.Window.side_effect = lambda number: {11103: person, 12003: info, 10000: home}[number]
                namespace = {'xbmc': xbmc, 'xbmcgui': gui, 'PERSON':11103, 'INFO':12003,
                             'time': Mock(monotonic_ns=lambda: 42), 'urlencode': urlencode}
                exec(compile(ast.Module(body=[function], type_ignores=[]), '<person>', 'exec'), namespace)
                namespace['open_person']()
                self.assertFalse([call for call in person.setProperty.call_args_list
                                  if call.args[0] == 'Starlight.Person.' + 'Hub'])
                calls = [call.args[0] for call in xbmc.executebuiltin.call_args_list]
                requests = [command for command in calls if command.startswith('RunPlugin(')]
                self.assertEqual(len(requests), int(installed))
                if installed:
                    self.assertLess(calls.index('ActivateWindow(11103)'), calls.index(requests[0]))
                    path = requests[0][len('RunPlugin('):-1]
                    self.assertEqual(urlsplit(path).path, '/starlight/person')
                    params = parse_qs(urlsplit(path).query)
                    self.assertEqual(params['name'], ["O'Brien & Sons"])
                    self.assertEqual(params['request'], ['current'])
        window = ET.parse(ROOT / '1080i/Custom_1103.xml')
        self.assertIn('ClearProperty(Starlight.Person.Request)',
                      [node.text for node in window.findall('onunload')])

    def test_unused_info_and_person_hub_fields_are_gone(self):
        # No XML reads these two fields. The global Starlight.Hub and Starlight.Hub.Id stay.
        needles = ('Starlight.Info.' + 'Hub', 'Starlight.Person.' + 'Hub')
        paths = [*(ROOT / 'resources').rglob('*.py'), *(ROOT / '1080i').glob('*.xml'),
                 *(ROOT / 'tools').glob('*.py'), ROOT / 'AGENTS.md']
        for path in paths:
            text = path.read_text()
            for needle in needles:
                with self.subTest(path=path.name, needle=needle):
                    self.assertNotRegex(text, re.escape(needle) + r'(?![.\w])')

    def test_person_cards_reserve_year_space_and_keep_roles_separate(self):
        source = ast.parse((ROOT / 'resources/home.py').read_text())
        function = next(node for node in source.body if isinstance(node, ast.FunctionDef)
                        and node.name == 'add_videos')
        gui, xbmc, plugin = Mock(), Mock(), Mock()
        namespace = {'xbmcgui':gui, 'xbmc':xbmc, 'xbmcplugin':plugin,
                     'playback':lambda row:{'progress':0, 'resume':0, 'minutes':0},
                     'duration_label':lambda *args:'0 m', 'BLUR_FALLBACK':'',
                     'blurred_paths':lambda arts:{art:art for art in arts},
                     'video_backdrop':lambda row:''}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<cards>', 'exec'), namespace)
        namespace['add_videos'](1, [{'media':'movie', 'movieid':1, 'title':'Orbit',
                                    'role':'Executive Producer', 'year':2026}], 'person')
        self.assertEqual(gui.ListItem.call_args.kwargs['label2'], 'Executive Producer')
        tree = ET.parse(ROOT / '1080i/Includes_Info.xml')
        layout = tree.find("include[@name='PersonCreditLayout']")
        labels = {node.findtext('label'):node for node in layout.iter('control')
                  if node.get('type')=='label'}
        self.assertIn('$VAR[PersonCreditYear]', labels)
        year = labels['$VAR[PersonCreditYear]']
        self.assertEqual((year.findtext('left'), year.findtext('width')), ('125','64'))

    def test_provider_info_skips_native_queries_and_lands_on_watchlist(self):
        source = ast.parse((ROOT / 'resources/info.py').read_text())
        function = next(node for node in source.body if isinstance(node, ast.FunctionDef)
                        and node.name == 'initialize')
        window = Mock()
        window.getProperty.return_value = 'request'
        xbmc = Mock()
        labels = {'ListItem.DBTYPE':'movie', 'ListItem.DBID':'-1',
                  'ListItem.Property(Starlight.InLibrary)':'false',
                  'ListItem.Property(Starlight.ProviderKey)':'abc123',
                  'ListItem.Property(Starlight.TrailersPath)':
                  'plugin://plugin.video.plexkodiconnect/starlight/trailers?rating_key=abc123'}
        xbmc.getInfoLabel.side_effect = lambda key: labels.get(key, '')
        gui = Mock()
        gui.Window.return_value = window
        native = Mock(side_effect=AssertionError('Provider titles have no native database identity'))
        land = Mock()
        namespace = {'xbmc':xbmc, 'xbmcgui':gui, 'INFO':12003,
                     'time':Mock(monotonic_ns=lambda:42), 're':re,
                     'cached_blurred_art':lambda path:path, 'BLUR_FALLBACK':'',
                     'blurred_paths':lambda arts, warm=True:{art:art for art in arts}, 'rpc':native,
                     'library_id':native, 'land':land}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<info>', 'exec'), namespace)
        namespace['initialize']()
        native.assert_not_called()
        land.assert_called_once_with(window, 418, request='42')
        window.setProperty.assert_any_call('Starlight.Info.Provider', 'true')
        tree = ET.parse(ROOT / '1080i/DialogVideoInfo.xml')
        self.assertIn('Starlight.Info.Provider',
                      tree.find(".//control[@id='550']").findtext('visible'))
        for control in (418, 419):
            self.assertIsNotNone(tree.find(f".//control[@id='{control}']"))
        trailer = tree.find(".//control[@id='419']")
        self.assertIn('Window(12003).Property(Starlight.Info.ProviderKey)',
                      trailer.findall('onclick')[-1].text)
        for element in tree.iter():
            if element.get('id') in ('8', '9'):
                parent = next(node for node in tree.iter() if element in list(node))
                self.assertIn('Starlight.Info.Provider', parent.findtext('visible', ''))

    def test_play_glow_escapes_the_action_list_clip(self):
        tree = ET.parse(ROOT / '1080i/DialogVideoInfo.xml')
        glow = [node for node in tree.iter('control')
                if node.findtext('texture') == 'focus_glow.png'
                and 'Control.HasFocus(8)' in node.findtext('visible', '')]
        self.assertEqual(len(glow), 1)
        group = tree.find(".//control[@id='400']")
        self.assertNotIn(glow[0], list(group.iter('control')))

    def test_native_lists_use_info_labels(self):
        # Python ControlList reads only records added through the Python wrapper.
        source = (ROOT / 'resources/info.py').read_text()
        self.assertNotRegex(source, r'\.(?:size|getListItem|getSelectedItem)\(')

    def test_native_window_names_resolve(self):
        # xbmc/input/WindowTranslator.cpp:79,82,121,126,162 (21.3-Omega).
        names = {'volumebar','notification','movieinformation','textviewer','extendedprogressdialog','videoosd','musicosd'}
        paths = [ROOT / 'resources/info.py', *(ROOT / '1080i').glob('Dialog*.xml')]
        for path in paths:
            for name in re.findall(r'(?:Window.IsVisible|Dialog.Close)\(([a-zA-Z0-9_]+)\)', path.read_text()):
                with self.subTest(path=path.name, name=name):
                    self.assertTrue(name.isdecimal() or name in names, name)

    def test_native_notification_icons_exist(self):
        # GUIDialogKaiToast.cpp:126-138 selects these names when no icon is supplied.
        for name in ('DefaultIconInfo.png', 'DefaultIconWarning.png', 'DefaultIconError.png'):
            self.assertTrue((ROOT / 'media' / name).is_file(), name)

    def test_native_window_contracts(self):
        from render_home import HomePreview
        preview = HomePreview(ROOT)
        for name, required in WINDOW_IDS.items():
            with self.subTest(window=name):
                path = ROOT / '1080i' / name
                self.assertTrue(path.is_file(), name + ' is missing')
                tree = preview.expand(ET.parse(path).getroot())
                controls = [node for node in tree.iter('control') if node.get('id')]
                ids = [int(node.get('id')) for node in controls]
                self.assertEqual(len(ids), len(set(ids)), name + ' has duplicate IDs')
                actual = {int(node.get('id')): node.get('type') for node in controls}
                for control, kind in required.items():
                    self.assertEqual(actual.get(control), kind, f'{name}: {control}')

    def test_native_cast_and_plot_can_coexist(self):
        path = ROOT / '1080i/DialogVideoInfo.xml'
        self.assertTrue(path.exists(), 'Video info is missing')
        tree = ET.parse(path)
        self.assertIsNone(tree.find(".//control[@id='5']"),
                          'Native toggle 5 hides cast while plot shows')

    def test_expanded_window_resources_resolve(self):
        from render_home import HomePreview
        preview = HomePreview(ROOT)
        fonts = {node.findtext('name') for node in ET.parse(ROOT / '1080i/Font.xml').iter('font')}
        for name in WINDOW_IDS:
            path = ROOT / '1080i' / name
            self.assertTrue(path.exists(), name + ' is missing')
            tree = preview.expand(ET.parse(path).getroot())
            controls = {node.get('id') for node in tree.iter('control') if node.get('id')}
            for node in tree.iter():
                value = (node.text or '').strip()
                with self.subTest(window=name, element=node.tag, value=value):
                    self.assertNotIn('$PARAM[', value)
                    self.assertFalse(any('$PARAM[' in value for value in node.attrib.values()))
                    if node.tag == 'font':
                        self.assertIn(value, fonts)
                    if node.tag == 'pagecontrol' and value.isdecimal():
                        self.assertIn(value, controls, 'A native page control is missing')
                    # GUIAction.cpp:95-105 accepts integer navigation targets.
                    # Dynamic targets must use a SetFocus action.
                    if node.tag in ('onup','ondown','onleft','onright'):
                        self.assertFalse(value.startswith('$'), 'Dynamic navigation needs SetFocus')
                    if 'texture' in node.tag and value and '$' not in value:
                        asset = ROOT / value[15:] if value.startswith('special://skin/') else ROOT / 'media' / value
                        self.assertTrue(asset.is_file(), str(asset))
                    diffuse = node.get('diffuse', '')
                    if diffuse and '$' not in diffuse:
                        self.assertTrue((ROOT / 'media' / diffuse).is_file(), diffuse)

    def test_confirmation_default_is_safe(self):
        path = ROOT / '1080i/DialogConfirm.xml'
        self.assertTrue(path.exists(), 'Confirmation sheet is missing')
        tree = ET.parse(path)
        self.assertEqual(tree.findtext('defaultcontrol'), '9000')
        group = tree.find(".//control[@id='9000']")
        self.assertIsNotNone(group)
        buttons = [node.find("param[@name='id']").get('value')
                   for node in group.findall("include[@content='DialogButton']")]
        self.assertEqual(buttons[0], '10')


class InfoWindow:
    """Window 12003 with real properties, focus history and per-control mocks."""

    def __init__(self, properties=None):
        self.properties = dict(properties or {})
        self.controls, self.focus, self.log = {}, [], []

    def getProperty(self, key):
        return self.properties.get(key, '')

    def setProperty(self, key, value):
        self.log.append(('set', key, value))
        self.properties[key] = value

    def clearProperty(self, key):
        self.log.append(('clear', key))
        self.properties.pop(key, None)

    def getControl(self, number):
        return self.controls.setdefault(number, Mock())

    def setFocusId(self, number):
        self.focus.append(number)


def info_function(name, namespace):
    source = ast.parse((ROOT / 'resources/info.py').read_text())
    nodes = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name in name]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<info>', 'exec'), namespace)
    return namespace


class StaleRowTests(unittest.TestCase):
    """Video Info is KEEP_IN_MEMORY: show A's episode and season rows stay in 550 and 560
    until show B's listing replaces them. Old rows must never select, focus or play."""

    def containers(self, episodes, seasons, request, updating=False):
        return {550: {'updating': updating, 'rows': [{'DBID': str(dbid), 'request': request} for dbid in episodes]},
                560: {'updating': updating, 'rows': [{'season': str(number), 'request': request} for number in seasons]}}

    def kodi(self, state, waits):
        def label(key):
            match = re.fullmatch(r'Container\((\d+)\)\.(.+)', key)
            rows = state['containers'][int(match[1])]['rows']
            field = match[2]
            if field == 'NumItems':
                return str(len(rows))
            row = re.fullmatch(r'ListItemAbsolute\((\d+)\)\.(.+)', field)
            item = rows[int(row[1])] if int(row[1]) < len(rows) else {}
            return {'DBID': item.get('DBID', ''), 'Property(Starlight.Request)': item.get('request', ''),
                    'Property(Starlight.Season)': item.get('season', '')}[row[2]]

        def condition(key):
            if key == 'Window.IsVisible(movieinformation)':
                return True
            match = re.fullmatch(r'Container\((\d+)\)\.IsUpdating', key)
            return state['containers'][int(match[1])]['updating']

        def wait(delay):
            waits.append(delay)
            for step, containers in state['script']:
                if len(waits) == step:
                    state['containers'] = containers
            return False
        return Mock(getInfoLabel=Mock(side_effect=label), getCondVisibility=Mock(side_effect=condition),
                    Monitor=lambda: Mock(waitForAbort=wait))

    def land(self, script, clock=None):
        window = InfoWindow({'Starlight.Info.Request': 'B', 'Starlight.Info.Season': '2'})
        waits = []
        state = {'containers': self.containers([11, 12], [1, 3], 'A'), 'script': script}
        ticks = iter(range(1000)) if clock is None else clock
        namespace = info_function({'land', 'rows_ready'},
                                  {'xbmc': self.kodi(state, waits), 'time': Mock(monotonic=lambda: next(ticks) * .01)})
        namespace['land'](window, 550, 22, 'B')
        return window, waits

    def test_landing_waits_for_rows_of_the_current_request(self):
        fresh = self.containers([21, 22, 23], [1, 2], 'B')
        loading = self.containers([21, 22, 23], [1, 2], 'B', updating=True)
        window, waits = self.land([(3, loading), (5, fresh)])
        self.assertEqual(len(waits), 5, 'Landing acted on rows of the previous show')
        window.controls[550].selectItem.assert_called_once_with(1)
        window.controls[560].selectItem.assert_called_once_with(1)
        # Focus starts on Play (420); the row already selects the episode Play starts.
        self.assertEqual(window.focus, [420])

    def test_old_rows_never_select_before_the_deadline(self):
        window, waits = self.land([])
        self.assertNotIn(550, window.controls)
        self.assertEqual(window.focus, [560])

    def test_episode_and_season_rows_carry_the_dialog_request(self):
        includes = ET.parse(ROOT / '1080i/Includes_Info.xml').getroot()
        for name, source in (('InfoEpisodesContent', 'infoepisodes'), ('InfoSeasonsContent', 'seasons')):
            url = next(node for node in includes.iter('variable') if node.get('name') == name).find('value').text
            with self.subTest(variable=name):
                self.assertIn('source=' + source, url)
                self.assertIn('request=$INFO[Window.Property(Starlight.Info.Request)]', url)
        stamped = []
        item = lambda *args, **kwargs: Mock(setProperty=lambda key, value: stamped.append((key, value)))
        info = InfoWindow({'Starlight.Info.seasons': json.dumps([{'label': 'Season 1', 'season': 1}])})
        namespace = {'xbmcgui': Mock(ListItem=item, Window=lambda number: info), 'xbmcplugin': Mock(),
                     'xbmc': Mock(), 'json': json, 'RuntimeError': RuntimeError,
                     'episode_items': lambda showid, season, rpc: [{'episodeid': 5}], 'rpc': None,
                     'add_videos': lambda handle, rows, source, blur=True, request='':
                         stamped.append(('rows', request))}
        source = ast.parse((ROOT / 'resources/home.py').read_text())
        nodes = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == 'info_listing']
        exec(compile(ast.Module(body=nodes, type_ignores=[]), '<listing>', 'exec'), namespace)
        namespace['info_listing'](1, 'seasons', {'request': ['B']})
        namespace['info_listing'](1, 'infoepisodes', {'showid': ['3'], 'season': ['1'], 'request': ['B']})
        self.assertIn(('Starlight.Request', 'B'), stamped)
        self.assertIn(('rows', 'B'), stamped)
        home = (ROOT / 'resources/home.py').read_text()
        self.assertIn("item.setProperty('Starlight.Request', request)", home)

    def test_old_rows_cannot_play_or_change_the_season(self):
        window = InfoWindow({'Starlight.Info.Request': 'B'})
        xbmc = Mock(getInfoLabel=lambda key: {'Container(550).ListItem.DBID': '12',
                                              'Container(550).ListItem.Property(Starlight.Request)': 'A'}.get(key, ''))
        play = Mock()
        namespace = info_function({'play_episode', 'selected_episode'}, {'xbmc': xbmc, 'xbmcgui': Mock(Window=lambda number: window),
                                                     'INFO': 12003, 'library_id': int, 'play': play})
        namespace['play_episode']()
        play.assert_not_called()
        xbmc.executebuiltin.assert_not_called()
        tabs = ET.parse(ROOT / '1080i/DialogVideoInfo.xml').getroot().find(".//control[@id='560']")
        for action in tabs.findall('onclick'):
            with self.subTest(action=action.text):
                self.assertIn('String.IsEqual(ListItem.Property(Starlight.Request),Window(12003).Property(Starlight.Info.Request))',
                              action.get('condition', ''))


class ColdBackdropTests(unittest.TestCase):
    FALLBACK = 'special://skin/media/background_void.png'

    def test_cold_backdrop_shows_the_dark_layer_and_focus_lands_before_the_warm_load(self):
        window = InfoWindow({'Starlight.Info.Blurred': 'previous-title.jpg'})
        order = []
        labels = {'ListItem.DBTYPE': 'movie', 'ListItem.DBID': '7', 'ListItem.Art(fanart)': 'fanart.jpg'}
        xbmc = Mock(getInfoLabel=lambda key: labels.get(key, ''), getLocalizedString=lambda number: '%d m')

        def blurred(arts, warm=True):
            order.append('warm' if warm else 'lookup')
            return {art: None for art in arts}
        namespace = info_function({'initialize'}, {
            'xbmc': xbmc, 'xbmcgui': Mock(Window=lambda number: window), 'INFO': 12003, 're': re, 'json': json,
            'time': Mock(monotonic_ns=lambda: 42), 'BLUR_FALLBACK': self.FALLBACK,
            'cached_blurred_art': lambda art: order.append('warm') or self.FALLBACK,
            'blurred_paths': blurred, 'library_id': int,
            'rpc': lambda method, params: {'moviedetails': {'cast': [], 'playcount': 0}},
            'playback': lambda detail: {'resume': 0, 'progress': 0, 'minutes': 0},
            'duration_label': lambda *args: '', 'land': lambda *args, **kwargs: order.append('land')})
        namespace['initialize']()
        self.assertNotIn(('set', 'Starlight.Info.Blurred', self.FALLBACK), window.log)
        self.assertEqual(window.getProperty('Starlight.Info.Blurred'), '')
        self.assertEqual(order, ['lookup', 'land', 'warm'])


class EpisodeSeriesViewTests(unittest.TestCase):
    """A library episode opens the combined series view: its own season, focus on itself.

    Failure cases: the dialog falls back to the single-episode layout; the row loads
    season 1 or the show's up-next season instead of the episode's season; focus lands
    on the up-next card instead of the opened episode; the UP NEXT marker moves to the
    opened episode; a malformed id or a failed query leaves an empty series row.
    """

    EPISODES = [{'episodeid': 10, 'season': 1, 'episode': 1, 'playcount': 1},
                {'episodeid': 11, 'season': 1, 'episode': 2, 'playcount': 0},
                {'episodeid': 20, 'season': 2, 'episode': 1, 'playcount': 0},
                {'episodeid': 21, 'season': 2, 'episode': 2, 'playcount': 0}]

    def open(self, rawid='21', fail=False):
        window = InfoWindow()
        landed = []
        labels = {'ListItem.DBTYPE': 'episode', 'ListItem.DBID': rawid, 'ListItem.Art(fanart)': ''}
        xbmc = Mock(getInfoLabel=lambda key: labels.get(key, ''), getLocalizedString=lambda number: 'Season %d',
                    log=lambda *args: None, LOGERROR=4)

        def rpc(method, params):
            if fail:
                raise RuntimeError('library unavailable')
            if method == 'VideoLibrary.GetEpisodeDetails':
                self.assertIn('tvshowid', params['properties'])
                self.assertIn('season', params['properties'])
                return {'episodedetails': {'cast': [], 'playcount': 0, 'tvshowid': 5, 'season': 2}}
            if method == 'VideoLibrary.GetEpisodes':
                self.assertEqual(params['tvshowid'], 5)
                return {'episodes': self.EPISODES}
            raise AssertionError(method)

        content = importlib.util.module_from_spec(
            importlib.util.spec_from_file_location('info_content_ep', ROOT / 'resources/lib/info_content.py'))
        content.__spec__.loader.exec_module(content)
        namespace = info_function({'initialize'}, {
            'xbmc': xbmc, 'xbmcgui': Mock(Window=lambda number: window), 'INFO': 12003, 're': re, 'json': json,
            'time': Mock(monotonic_ns=lambda: 42), 'blurred_paths': lambda arts, warm=True: {a: None for a in arts},
            'library_id': content.library_id, 'landing_episode': content.landing_episode, 'rpc': rpc,
            'playback': lambda detail: {'resume': 0, 'progress': 0, 'minutes': 0},
            'duration_label': lambda *args: '', 'land': lambda *args, **kwargs: landed.append(args)})
        namespace['initialize']()
        return window, landed

    def test_episode_loads_its_own_season_and_lands_on_itself(self):
        window, landed = self.open()
        self.assertEqual(window.getProperty('Starlight.Info.ShowID'), '5')
        self.assertEqual(window.getProperty('Starlight.Info.Season'), '2')
        self.assertEqual(landed, [(window, 550, 21, '42')])
        self.assertEqual(json.loads(window.getProperty('Starlight.Info.seasons')),
                         [{'label': 'Season 1', 'season': 1}, {'label': 'Season 2', 'season': 2}])

    def test_up_next_marker_stays_on_the_shows_next_episode(self):
        window, _ = self.open()
        self.assertEqual(window.getProperty('Starlight.Info.NextID'), '11')

    def test_bad_ids_and_failed_queries_show_the_error_state_without_series_rows(self):
        for rawid, fail in (('0', False), ('21x', False), ('21', True)):
            with self.subTest(rawid=rawid, fail=fail):
                window, landed = self.open(rawid, fail)
                self.assertEqual(window.getProperty('Starlight.Info.Error'), 'true')
                self.assertEqual(window.getProperty('Starlight.Info.ShowID'), '')
                self.assertEqual(landed[-1][1], 8)

    def test_episode_rows_carry_the_plot_for_the_selected_episode_header(self):
        source = (ROOT / 'resources/lib/info_content.py').read_text()
        self.assertIn("'plot'", source.split('def episode_items', 1)[1].split('def ', 1)[0])
        home = (ROOT / 'resources/home.py').read_text()
        self.assertIn("tag.setPlot(row.get('plot', ''))", home)

    def test_series_actions_have_no_shuffle_and_watched_leads_to_play(self):
        """A TV page never offers shuffle; Left from Watched reaches Start over or Play."""
        dialog = (ROOT / '1080i/DialogVideoInfo.xml').read_text()
        self.assertNotIn('shuffle', dialog)
        self.assertNotIn('Control.HasFocus(402)', dialog)
        self.assertNotIn("'shuffle'", (ROOT / 'resources/info.py').read_text())
        includes = (ROOT / '1080i/Includes_Info.xml').read_text()
        left = re.search(r'<variable name="InfoWatchedLeft">(.*?)</variable>', includes, re.S).group(1)
        self.assertIn('$EXP[InfoSeries] + Control.IsVisible(421)">421<', left)
        self.assertIn('$EXP[InfoSeries]">420<', left)

    def test_watched_marks_the_pages_subject(self):
        """Show marks the show, season the season, an episode page the selected episode.

        Failure cases: an episode page marks the opened episode after the selection moved;
        a stale row of the previous title is marked; a show page marks one episode only.
        """
        def run(media, row_request='R', playcount='0'):
            window = InfoWindow({'Starlight.Info.Media': media, 'Starlight.Info.DBID': '7',
                                 'Starlight.Info.ShowID': '5', 'Starlight.Info.Season': '2',
                                 'Starlight.Info.Request': 'R'})
            labels = {'Container(550).ListItem.Property(Starlight.Request)': row_request,
                      'Container(550).ListItem.DBID': '21', 'Container(550).ListItem.PlayCount': playcount}
            calls = []

            def rpc(method, params):
                calls.append((method, params))
                return {'episodes': self.EPISODES}
            namespace = info_function({'watched', 'selected_episode'}, {
                'xbmc': Mock(getInfoLabel=lambda key: labels.get(key, '')),
                'xbmcgui': Mock(Window=lambda number: window), 'INFO': 12003, 'library_id': int,
                'rpc': rpc, 'rpc_batch': lambda batch: calls.extend(batch), 'time': Mock(monotonic_ns=lambda: 1),
                'clear_home_cache': lambda: None})
            namespace['watched']()
            return [call for call in calls if call[0].startswith('VideoLibrary.Set')]

        self.assertEqual(run('episode'), [('VideoLibrary.SetEpisodeDetails', {'episodeid': 21, 'playcount': 1})])
        self.assertEqual(run('episode', playcount='1'),
                         [('VideoLibrary.SetEpisodeDetails', {'episodeid': 21, 'playcount': 0})])
        self.assertEqual(run('episode', row_request='old'), [])
        self.assertEqual([c[1]['episodeid'] for c in run('tvshow')], [10, 11, 20, 21])
        self.assertEqual([c[1]['episodeid'] for c in run('season')], [20, 21])

    def test_the_dialog_treats_library_episodes_as_series(self):
        includes = (ROOT / '1080i/Includes_Info.xml').read_text()
        expression = re.search(r'<expression name="InfoSeriesType">(.*?)</expression>', includes).group(1)
        self.assertIn('String.IsEqual(ListItem.DBTYPE,episode) + Integer.IsGreater(ListItem.DBID,0)', expression)
        for name in ('DialogVideoInfo.xml', 'Includes_Info.xml'):
            text = (ROOT / '1080i' / name).read_text()
            self.assertNotIn('String.IsEqual(ListItem.DBTYPE,tvshow) | String.IsEqual(ListItem.DBTYPE,season)]',
                             text.replace(expression, ''), name)


class InfoContentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / 'resources/lib/info_content.py'
        if not path.exists():
            raise AssertionError('Info library provider is missing')
        spec = importlib.util.spec_from_file_location('info_content', path)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_ids_reject_non_library_inputs(self):
        for value in ('', '0', '-1', '../7', '7&actor=x', '1.0'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.module.library_id(value)
        self.assertEqual(self.module.library_id('23'), 23)

    def test_show_lands_on_resume_then_next_regular_episode(self):
        rows = [{'episodeid': 1, 'season': 0, 'episode': 1, 'playcount': 0},
                {'episodeid': 2, 'season': 1, 'episode': 1, 'playcount': 1},
                {'episodeid': 3, 'season': 1, 'episode': 2, 'playcount': 0},
                {'episodeid': 4, 'season': 2, 'episode': 1, 'playcount': 0,
                 'runtime': 2400, 'resume': {'position': 1200}, 'lastplayed': '2026-10-16'}]
        self.assertEqual(self.module.landing_episode(rows)['episodeid'], 4)
        self.assertEqual(self.module.landing_episode(rows[:3])['episodeid'], 3)
        self.assertIsNone(self.module.landing_episode([]))
        self.assertEqual(self.module.landing_episode(rows[1:2])['episodeid'], 2)

    def test_episode_directory_uses_native_videodb_and_enriches_time(self):
        def rpc(method, params):
            self.assertEqual(method, 'Files.GetDirectory')
            self.assertEqual(params['directory'], 'videodb://tvshows/titles/7/4/')
            return {'files': [{'id': 33, 'type': 'episode', 'file': 'videodb://tvshows/titles/7/4/33',
                               'title': 'Retrograde', 'season': 4, 'episode': 4, 'runtime': 2580,
                               'playcount': 0, 'resume': {'position': 1320}, 'art': {}}]}
        rows = self.module.episode_items('7', '4', rpc)
        self.assertEqual([(r['episodeid'], r['media'], r['runtime']) for r in rows], [(33, 'episode', 2580)])
        with self.assertRaises(ValueError):
            self.module.episode_items('7', '-2', rpc)

    def test_person_filters_encode_actor_and_merge_newest_first(self):
        def rpc(method, params):
            self.assertEqual(method, 'Files.GetDirectory')
            directory = params['directory']
            self.assertIn('?actor=O%27Brien%20%26%20Sons', directory)
            if directory.startswith('videodb://movies/'):
                return {'files': [{'id': 12, 'type': 'movie', 'title': 'Older', 'year': 1982,
                                   'cast': [{'name': "O'Brien & Sons", 'role': 'Deckard'}]}]}
            return {'files': [{'id': 13, 'type': 'tvshow', 'title': 'Newer', 'year': 2025, 'cast': []}]}
        rows = self.module.person_items("O'Brien & Sons", rpc)
        self.assertEqual([(r['title'], r['role'], r['media']) for r in rows],
                         [('Newer', '', 'tvshow'), ('Older', 'Deckard', 'movie')])
        self.assertEqual(self.module.person_items('', rpc), [])

    def test_empty_directories_stay_empty(self):
        self.assertEqual(self.module.episode_items('7', '0', lambda *a: {}), [])
        self.assertEqual(self.module.person_items('Nobody', lambda *a: {}), [])


class CardAnchorTests(unittest.TestCase):
    def test_person_anchor_follows_top_navigation_scale(self):
        from render_window import WindowPreview
        from skin_xml import card_rect
        preview = WindowPreview(ROOT, 'person', {'Hub.Navigation':'top_centre'})
        self.assertEqual(card_rect(preview.home,700,0,0,preview.constants,preview.condition),
                         (187,652,179,268))

    def test_home_anchors_follow_layout_and_scroll(self):
        from render_home import HomePreview
        path = ROOT / 'resources/lib/skin_xml.py'
        self.assertTrue(path.exists(), 'Shared XML geometry is missing')
        spec = importlib.util.spec_from_file_location('skin_xml', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        from render_home import configured_settings
        hero = {'id': 'continue', 'title': 'Continue', 'layout': 'hero', 'shape': 'landscape', 'mode': 'adapter',
                'target': 'videos', 'path': 'p', 'feature_path': 'f', 'tiles_path': 't'}
        cases = [({}, 6011, 0, 0, (152,212,968,545)),
                 ({}, 6012, 3, 0, (1488,511,369,208)),
                 ({}, 6023, 0, 300, (188,568,176,264)),
                 ({'widgets': [hero]}, 6013, 0, 0, (175,556,458,256)),
                 ({'navigation': 'top_centre'}, 6011, 0, 0, (36,212,968,545))]
        for settings, control, position, scroll, expected in cases:
            preview = HomePreview(ROOT, settings=configured_settings(**settings))
            preview.focus = control
            with self.subTest(settings=settings, control=control):
                self.assertEqual(module.card_rect(preview.home, control, position, scroll,
                                                      preview.constants, preview.condition), expected)


if __name__ == '__main__':
    unittest.main()
