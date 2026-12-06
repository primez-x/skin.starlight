"""Player failures: missing native windows, stale queue positions, video queues,
empty queues, repeat wrap, invalid selection, absent helper, paused spectrum,
unpadded countdowns, moved stage slots, and malformed player navigation.
Kodi input, spectrum rendering, auto-width labels and account actions need a box.
"""
import ast
import importlib.util
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'resources/lib'))
WINDOWS = ('VideoFullScreen.xml', 'VideoOSD.xml', 'DialogSeekBar.xml', 'MusicVisualisation.xml',
           'MusicOSD.xml', 'DialogFullScreenInfo.xml', 'Custom_1104.xml',
           'Custom_1105.xml', 'DialogPlayerProcessInfo.xml', 'VideoOSDBookmarks.xml',
           'MyPlaylist.xml', 'DialogSubtitles.xml')


class PlayerWindowTests(unittest.TestCase):
    def test_windows_expand_without_duplicate_ids_or_unresolved_params(self):
        from render_home import HomePreview
        preview = HomePreview(ROOT)
        for name in WINDOWS:
            with self.subTest(window=name):
                path = ROOT / '1080i' / name
                self.assertTrue(path.exists(), name + ' is missing')
                tree = preview.expand(ET.parse(path).getroot())
                ids = [n.get('id') for n in tree.iter('control') if n.get('id')]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertNotIn('$PARAM[', ET.tostring(tree).decode())

    def test_native_album_fallback_and_bookmark_list_exist(self):
        self.assertTrue((ROOT / 'media/DefaultAlbumCover.png').exists(), 'Native audio fallback is missing')
        path = ROOT / '1080i/VideoOSDBookmarks.xml'
        self.assertTrue(path.exists(), 'Native chapter and bookmark dialog is missing')
        tree = ET.parse(path)
        self.assertEqual(tree.find(".//control[@id='11']").get('type'), 'list')

    def test_native_visualisation_and_helper_degradation(self):
        path = ROOT / '1080i/MusicVisualisation.xml'
        self.assertTrue(path.exists(), 'Music now playing is missing')
        from render_home import HomePreview
        tree = HomePreview(ROOT).expand(ET.parse(path).getroot())
        self.assertEqual(tree.find(".//control[@id='2']").get('type'), 'visualisation')
        source = (ROOT / '1080i/Includes_Player.xml').read_text()
        self.assertIn('Skin.HasSetting(Player.Visualiser.Disabled)', ET.tostring(tree).decode())
        self.assertIn('Player.Paused', ET.tostring(tree).decode())
        self.assertIn('System.HasAddon(script.starlight)', source)
        self.assertIn('Spotify.CurrentTrackLiked', source)
        addon = ET.parse(ROOT / 'addon.xml')
        self.assertIn('script.starlight', [n.get('addon') for n in addon.iter('import')])

    def test_queue_has_two_native_cached_rows_and_safe_return(self):
        path = ROOT / '1080i/Custom_1104.xml'
        self.assertTrue(path.exists(), 'Queue view is missing')
        from render_home import HomePreview
        tree = HomePreview(ROOT).expand(ET.parse(path).getroot())
        self.assertEqual(tree.findtext('previouswindow'), 'visualisation')
        for identity in (510, 520):
            row = tree.find(f".//control[@id='{identity}']")
            self.assertIsNotNone(row)
            self.assertIn('source=queueresults', row.findtext('content'))
            if identity == 510:
                self.assertEqual(row.findtext('onup'), 'ActivateWindow(visualisation)')
                self.assertEqual(row.findtext('ondown'), '520')
            else:
                self.assertEqual([n.text for n in row.findall('onup')], ['510', '900'])
                self.assertEqual(row.findtext('ondown'), '520')
            self.assertIsNone(row.find('onback'))
            self.assertIn('queue-play', row.findtext('onclick'))
            focused_xml = ET.tostring(row.find('focusedlayout')).decode()
            self.assertIn('focus_card.png', focused_xml)
            self.assertIn('focus_card_glow.png', focused_xml)

    def test_missing_cover_placeholder_follows_the_theme(self):
        from PIL import Image
        include = next(node for node in ET.parse(ROOT / '1080i/Includes_Player.xml').getroot().iter('include')
                       if node.get('name') == 'PlayerArt')
        images = include.findall('definition/control')
        empty = 'String.IsEmpty($PARAM[info]) | String.IsEqual($PARAM[info],DefaultAlbumCover.png)'
        tinted = [node for node in images if node.findtext('texture') == 'player/album_icon.png']
        self.assertEqual(len(tinted), 1)
        self.assertEqual(tinted[0].find('texture').get('colordiffuse'), '$VAR[ColorMist]')
        self.assertEqual(tinted[0].findtext('visible'), empty)
        art = next(node for node in images if node.find('texture').get('fallback'))
        self.assertEqual(art.findtext('visible'), '![' + empty + ']')
        self.assertEqual(art.findtext('texture'), '$INFO[$PARAM[info]]')
        callers = [node for path in (ROOT / '1080i').glob('*.xml') for node in ET.parse(path).iter('include')
                   if node.get('content') == 'PlayerArt']
        self.assertEqual(len(callers), 6)
        for caller in callers:
            info = caller.find("param[@name='info']")
            self.assertIsNone(caller.find("param[@name='art']"))
            self.assertRegex(info.get('value') if info is not None else 'MusicPlayer.Cover',
                             r'^(?:ListItem\.|MusicPlayer\.|Window\(home\)\.Property\()')
        icon = Image.open(ROOT / 'media/player/album_icon.png').convert('RGBA')
        opaque = {pixel[:3] for pixel in icon.getdata() if pixel[3]}
        self.assertEqual(opaque, {(255, 255, 255)}, 'The tinted icon must be neutral white')
        self.assertEqual(icon.getpixel((0, 0))[3], 0)

    def test_player_and_sibling_artwork_preserve_aspect_ratio(self):
        from render_home import HomePreview
        preview = HomePreview(ROOT)
        for window, expected_textures in (
            ('MusicVisualisation.xml', ('$INFO[MusicPlayer.Cover]', '$INFO[Window(home).Property(Starlight.NextTrack.Art)]')),
            ('Custom_1104.xml', ('$INFO[MusicPlayer.Cover]', '$INFO[ListItem.Art(thumb)]')),
        ):
            tree = preview.expand(ET.parse(ROOT / '1080i' / window).getroot())
            for texture in expected_textures:
                matches = [
                    c for c in tree.iter('control')
                    if c.get('type') == 'image' and c.findtext('texture') == texture
                ]
                self.assertTrue(matches, f'{window} missing image control for {texture}')
                for control in matches:
                    aspect = control.find('aspectratio')
                    self.assertIsNotNone(aspect, f'{window} {texture} missing aspectratio')
                    self.assertEqual(aspect.text, 'scale')
                    self.assertEqual(aspect.get('align'), 'center')
                    self.assertEqual(aspect.get('aligny'), 'center')
                    self.assertEqual(aspect.get('scalediffuse'), 'false')
        osd = preview.expand(ET.parse(ROOT / '1080i/VideoOSD.xml').getroot())
        logo = next(
            c for c in osd.iter('control')
            if c.get('type') == 'image' and c.findtext('texture') == '$VAR[PlayerVideoLogo]'
        )
        logo_aspect = logo.find('aspectratio')
        self.assertIsNotNone(logo_aspect)
        self.assertEqual(logo_aspect.text, 'keep')
        self.assertEqual(logo_aspect.get('align'), 'left')
        self.assertEqual(logo_aspect.get('aligny'), 'center')
        addon_info = ET.parse(ROOT / '1080i/DialogAddonInfo.xml').getroot()
        icon = next(
            c for c in addon_info.iter('control')
            if c.get('type') == 'image' and c.findtext('texture') == '$INFO[ListItem.Icon]'
        )
        self.assertEqual(icon.findtext('aspectratio'), 'keep')
        thumbs = [
            c for c in addon_info.iter('control')
            if c.get('type') == 'image' and c.findtext('texture') == '$INFO[ListItem.Thumb]'
        ]
        self.assertEqual(len(thumbs), 2)
        for thumb in thumbs:
            self.assertEqual(thumb.findtext('aspectratio'), 'scale')
        guide = ET.parse(ROOT / '1080i/MyPVRGuide.xml').getroot()
        guide_icon = next(
            c for c in guide.iter('control')
            if c.get('type') == 'image' and c.findtext('texture') == '$INFO[Container(50).ListItem.Icon]'
        )
        self.assertEqual(guide_icon.findtext('aspectratio'), 'keep')

    def test_every_onback_control_includes_a_numeric_navigation_target(self):
        # Kodi CGUIWindow::OnMove returns false unless CGUIAction::GetNavigation finds an integer
        # control ID, so builtin-only <onback> falls through to CGUIWindow::OnBack / PreviousWindow.
        for path in sorted((ROOT / '1080i').glob('*.xml')):
            root = ET.parse(path).getroot()
            for control in root.iter('control'):
                onbacks = [node.text.strip() for node in control.findall('onback') if node.text]
                if not onbacks:
                    continue
                with self.subTest(file=path.name, control=control.get('id')):
                    self.assertTrue(
                        any(value.isdigit() for value in onbacks),
                        f'{path.name} control {control.get("id")} has builtin-only onback {onbacks}',
                    )
        vis = ET.parse(ROOT / '1080i/MusicVisualisation.xml').getroot()
        stage = vis.find(".//control[@id='900']")
        self.assertIsNotNone(stage)
        self.assertIsNone(stage.find('onback'))
        self.assertEqual(stage.findtext('ondown'), 'ActivateWindow(11104)')


class QueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / 'resources/lib/player_content.py'
        if not path.exists():
            raise AssertionError('Player queue adapter is missing')
        spec = importlib.util.spec_from_file_location('player_content', path)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def snapshot_rpc(self, method, params):
        if method == 'Player.GetActivePlayers': return [{'playerid': 0, 'type': 'audio'}]
        if method == 'Player.GetProperties': return {'playlistid': 0, 'position': 2, 'repeat': 'off', 'shuffled': True}
        if method == 'Playlist.GetItems':
            return {'items': [{'file': f'file-{n}', 'title': f'Track {n}', 'artist': ['Artist'],
                               'art': {'thumb': f'art-{n}'}} for n in range(5)], 'limits': {'total': 5}}
        raise AssertionError(method)

    def test_partition_preserves_actual_queue_order_and_positions(self):
        snapshot = self.module.queue_snapshot(self.snapshot_rpc)
        self.assertEqual([r['position'] for r in snapshot['next']], [3, 4])
        self.assertEqual([r['position'] for r in snapshot['played']], [1, 0])
        self.assertEqual(snapshot['total'], 5)

    def test_repeat_all_wraps_in_native_queue_order(self):
        def rpc(method, params):
            result = self.snapshot_rpc(method, params)
            if method == 'Player.GetProperties': result.update(position=4, repeat='all')
            return result
        snapshot = self.module.queue_snapshot(rpc)
        self.assertEqual([r['position'] for r in snapshot['next']], [0, 1, 2, 3])

    def test_large_queues_page_without_silent_truncation(self):
        def rpc(method, params):
            if method == 'Playlist.GetItems':
                start, end = params['limits']['start'], min(1330, params['limits']['end'])
                return {'items': [{'file': f'file-{n}'} for n in range(start,end)], 'limits': {'total':1330}}
            return self.snapshot_rpc(method, params)
        snapshot = self.module.queue_snapshot(rpc)
        self.assertEqual(len(snapshot['next']), 1327)
        self.assertEqual(snapshot['next'][-1]['position'], 1329)

    def test_no_audio_or_queue_has_no_fabricated_rows(self):
        self.assertIsNone(self.module.queue_snapshot(lambda *a: []))
        self.assertIsNone(self.module.queue_snapshot(lambda *a: [{'type': 'video', 'playerid': 1}]))
        def rpc(method, params):
            if method == 'Player.GetProperties': return {'playlistid': -1, 'position': -1}
            return self.snapshot_rpc(method, params)
        self.assertIsNone(self.module.queue_snapshot(rpc))

    def test_stale_or_invalid_selection_cannot_play_another_record(self):
        calls = []
        def rpc(method, params):
            calls.append((method, params))
            if method == 'Playlist.GetItems': return {'items': [{'file': 'replacement'}]}
            return self.snapshot_rpc(method, params)
        self.assertFalse(self.module.play_queue_item('3', 'file-3', rpc))
        self.assertNotIn('Player.Open', [m for m,p in calls])
        for position in ('-1', '../3', '3,4', '1.5', ''):
            with self.subTest(position=position):
                self.assertFalse(self.module.play_queue_item(position, 'file-3', rpc))

    def test_matching_selection_plays_native_position_without_queue_mutation(self):
        calls = []
        def rpc(method, params):
            calls.append((method, params))
            if method == 'Playlist.GetItems': return {'items': [{'file': 'file-3'}]}
            if method == 'Player.Open': return 'OK'
            return self.snapshot_rpc(method, params)
        self.assertTrue(self.module.play_queue_item('3', 'file-3', rpc))
        self.assertEqual(calls[-1], ('Player.Open', {'item': {'playlistid': 0, 'position': 3}}))
        self.assertFalse(any(m in ('Playlist.Clear', 'Playlist.Add', 'Playlist.Remove') for m,p in calls))

    def test_audio_playback_in_video_playlist_keeps_queue_and_playback_working(self):
        calls = []
        def rpc(method, params):
            calls.append((method, params))
            if method == 'Player.GetActivePlayers':
                return [{'playerid': 0, 'type': 'audio'}]
            if method == 'Player.GetProperties':
                return {'playlistid': 1, 'position': 1, 'repeat': 'off', 'shuffled': False}
            if method == 'Playlist.GetItems':
                if params['limits']['end'] - params['limits']['start'] == 1:
                    return {'items': [{'file': 'file-2'}]}
                return {'items': [{'file': f'file-{n}', 'title': f'Track {n}'} for n in range(3)],
                        'limits': {'total': 3}}
            if method == 'Player.Open':
                return 'OK'
            raise AssertionError(method)
        snapshot = self.module.queue_snapshot(rpc)
        self.assertEqual([r['position'] for r in snapshot['next']], [2])
        self.assertEqual([r['position'] for r in snapshot['played']], [0])
        self.assertTrue(self.module.play_queue_item('2', 'file-2', rpc))
        self.assertEqual(calls[-1], ('Player.Open', {'item': {'playlistid': 1, 'position': 2}}))

    def test_track_metadata_formatting_uses_m_ss_and_normalizes_milliseconds(self):
        self.assertEqual(self.module.track_duration(235), '3:55')
        self.assertEqual(self.module.track_duration(235000), '3:55')
        self.assertEqual(self.module.track_duration(3725), '1:02:05')
        self.assertEqual(self.module.track_duration(0), '')
        self.assertEqual(self.module.track_duration(None), '')
        self.assertEqual(self.module.track_artist({'displayartist': 'Vangelis', 'artist': ['Other']}), 'Vangelis')
        self.assertEqual(self.module.track_artist({'artist': ['A', 'B']}), 'A / B')
        self.assertEqual(self.module.track_artist({'album': 'Blade Runner'}), 'Blade Runner')
        self.assertEqual(self.module.track_thumb({'thumbnail': 'cover.jpg'}), 'cover.jpg')
        self.assertEqual(self.module.track_thumb({}), '')

    def test_closed_queue_request_cannot_replace_a_newer_queue(self):
        properties = {}
        window = SimpleNamespace(setProperty=lambda key,value:properties.__setitem__(key,value),
                                 getProperty=lambda key:properties.get(key,''),
                                 clearProperty=lambda key:properties.pop(key,None),
                                 setFocusId=lambda identity:None)
        def rpc(method, params):
            if method == 'Playlist.GetItems': properties['Starlight.Queue.Request'] = 'newer-request'
            return self.snapshot_rpc(method, params)
        class Monitor:
            def waitForAbort(self, seconds): return True
        xbmc = SimpleNamespace(Monitor=Monitor, getCondVisibility=lambda expression:True,
                               getLocalizedString=lambda identity:'Play')
        fake_home = SimpleNamespace(rpc=rpc, cached_blurred_art=lambda art:art)
        spec = importlib.util.spec_from_file_location('step4_adapter', ROOT / 'resources/player.py')
        adapter = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'xbmc':xbmc, 'xbmcgui':SimpleNamespace(Window=lambda identity:window), 'home':fake_home}):
            spec.loader.exec_module(adapter)
            adapter.monitor_queue()
        self.assertNotIn('Starlight.Queue.Ready', properties)

    def test_a_transient_queue_error_retries_without_stealing_focus(self):
        properties = {}
        focus = []
        window = SimpleNamespace(setProperty=lambda key, value: properties.__setitem__(key, value),
                                 getProperty=lambda key: properties.get(key, ''),
                                 clearProperty=lambda key: properties.pop(key, None),
                                 setFocusId=focus.append)
        clock = [100.0]
        reads = []
        def rpc(method, params):
            if method == 'Player.GetActivePlayers':
                reads.append(clock[0])
                if len(reads) <= 2:
                    raise RuntimeError('Kodi library query failed: busy')
            return self.snapshot_rpc(method, params)
        class Monitor:
            def waitForAbort(self, seconds):
                clock[0] += seconds
                return clock[0] > 106
        xbmc = SimpleNamespace(Monitor=Monitor, getCondVisibility=lambda expression: True,
                               getLocalizedString=lambda identity: 'Play')
        fake_home = SimpleNamespace(rpc=rpc, cached_blurred_art=lambda art: art)
        spec = importlib.util.spec_from_file_location('step4_retry', ROOT / 'resources/player.py')
        adapter = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcgui': SimpleNamespace(Window=lambda identity: window),
                                      'home': fake_home}), \
             patch('time.monotonic', lambda: clock[0]):
            spec.loader.exec_module(adapter)
            adapter.monitor_queue()
        # Two failures two seconds apart, then one success. No 0.5-second polling of a broken queue.
        self.assertEqual(sorted(set(reads)), [100.0, 102.0, 104.0])
        self.assertEqual(focus.count(900), 1)
        self.assertNotIn('Starlight.Queue.Error', properties)
        self.assertEqual(properties['Starlight.Queue.NextCount'], '2')

    def test_old_play_action_cannot_close_a_reopened_queue(self):
        properties = {'Starlight.Queue.Request': 'old'}
        calls = []
        window = SimpleNamespace(getProperty=lambda key: properties.get(key, ''))
        def play(*args):
            properties['Starlight.Queue.Request'] = 'new'
            return True
        xbmc = SimpleNamespace(getCondVisibility=lambda value: True,
                               getInfoLabel=lambda value: '1' if value.endswith('Position)') else 'file',
                               executebuiltin=calls.append)
        node = next(n for n in ast.parse((ROOT / 'resources/player.py').read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'queue_play')
        namespace = {'xbmc': xbmc, 'xbmcgui': SimpleNamespace(Window=lambda identity: window),
                     'QUEUE': 11104, 'rpc': None, 'play_queue_item': play}
        exec(compile(ast.Module(body=[node], type_ignores=[]), '<queue>', 'exec'), namespace)
        namespace['queue_play']('510')
        self.assertEqual(calls, [])

    def test_countdown_bar_follows_the_next_track_progress(self):
        # Kodi progress <info> cannot read a window property (GUIControlsGUIInfo::GetInt), so the
        # monitor pushes the countdown into control 603 and the XML leaves the bar unbound.
        pill = ET.parse(ROOT / '1080i/Includes_Player.xml').getroot().find("include[@name='PlayerNextPill']")
        self.assertIsNone(pill.find(".//control[@id='603']/info"))
        home = {'Starlight.NextTrack.Progress': '73'}
        controls = {}
        class Control:
            def __init__(self): self.calls = []
            def getWidth(self): return 200
            def setPosition(self, *a): self.calls.append(('pos', a))
            def setWidth(self, w): self.calls.append(('width', w))
            def setPercent(self, value): self.calls.append(('percent', value))
        window = SimpleNamespace(getControl=lambda i: controls.setdefault(i, Control()))
        home_window = SimpleNamespace(getProperty=lambda k: home.get(k, ''),
                                      setProperty=lambda k, v: home.__setitem__(k, v),
                                      clearProperty=lambda k: home.pop(k, None))
        ticks = []
        class Monitor:
            def abortRequested(self): return False
            def waitForAbort(self, seconds):
                ticks.append(seconds)
                if len(ticks) == 1:
                    home['Starlight.NextTrack.Progress'] = '40'
                return len(ticks) >= 2
        xbmc = SimpleNamespace(Monitor=Monitor, getCondVisibility=lambda expression: True,
                               getInfoLabel=lambda label: 'cover.png')
        xbmcgui = SimpleNamespace(Window=lambda identity: home_window if identity == 10000 else window)
        spec = importlib.util.spec_from_file_location('step4_pill', ROOT / 'resources/player.py')
        adapter = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcgui': xbmcgui,
                                      'home': SimpleNamespace(rpc=None, cached_blurred_art=lambda art: art)}):
            spec.loader.exec_module(adapter)
            adapter.monitor_stage()
        self.assertEqual([c for c in controls[603].calls if c[0] == 'percent'], [('percent', 73.0), ('percent', 40.0)])

    def test_pill_grows_and_remains_centred_with_a_width_cap(self):
        self.assertEqual(self.module.pill_geometry(300), (738, 444))
        self.assertEqual(self.module.pill_geometry(900), (438, 1044))
        self.assertEqual(self.module.pill_geometry(4000), (388, 1144))


if __name__ == '__main__':
    unittest.main()
