"""Foundation contracts: parse, resolve assets, enforce provenance, reproduce pixels."""
import ast
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def project_files():
    result = subprocess.run(
        ['git', '-C', str(ROOT), 'rev-parse', '--show-toplevel'],
        capture_output=True, text=True, check=False)
    if result.returncode == 0 and Path(result.stdout.strip()) == ROOT:
        paths = subprocess.check_output(
            ['git', '-C', str(ROOT), 'ls-files', '--cached', '--others',
             '--exclude-standard', '-z']).decode().split('\0')
        return [ROOT / path for path in paths if path and (ROOT / path).is_file()]
    return [path for path in ROOT.rglob('*') if path.is_file()
            and '__pycache__' not in path.parts and '.git' not in path.parts]


def digest_tree(path):
    return {str(p.relative_to(path)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob('*')) if p.is_file() and p.suffix in ('.png', '.jpg')}


sys.path.insert(0, str(ROOT / 'tools'))


class FoundationTests(unittest.TestCase):
    def test_preview_native_resolution_comparison(self):
        from render_home import HomePreview
        preview = HomePreview(ROOT)
        for resolution, expected in (('2160', True), ('1080', False), ('', False)):
            preview.item = {'VideoResolution': resolution}
            self.assertEqual(preview.condition(
                'Integer.IsGreaterOrEqual(ListItem.VideoResolution,2160)'), expected)

    def test_xml_parses(self):
        paths = list(ROOT.rglob('*.xml'))
        self.assertGreaterEqual(len(paths), 7)
        for path in paths:
            with self.subTest(path=path):
                ET.parse(path)

    def test_texture_references_resolve(self):
        count = 0
        for path in (ROOT / '1080i').glob('*.xml'):
            for node in ET.parse(path).iter():
                if 'texture' in node.tag and node.text and node.text.strip():
                    name = node.text.strip()
                    if '$' in name:
                        continue
                    with self.subTest(path=path.name, texture=name):
                        target = ROOT / name.removeprefix('special://skin/') if name.startswith('special://skin/') else ROOT / 'media' / name
                        self.assertTrue(target.is_file())
                    count += 1
                diffuse = node.get('diffuse', '')
                if diffuse and not diffuse.startswith('$'):
                    self.assertTrue((ROOT / 'media' / diffuse).is_file(), diffuse)
                if node.tag == 'imagepath' and node.text and '$' not in node.text:
                    frames = sorted((ROOT / 'media' / node.text).glob('*.png'))
                    self.assertEqual(len(frames), 24)
                    self.assertEqual(len({p.read_bytes() for p in frames}), 24)
        self.assertGreater(count, 10)

    def test_fonts_resolve(self):
        fonts = ET.parse(ROOT / '1080i/Font.xml')
        self.assertEqual(fonts.find('fontset').get('id'), 'Default')
        names = set()
        for font in fonts.findall('.//font'):
            name = font.findtext('name')
            self.assertNotIn(name, names)
            names.add(name)
            path = ROOT / 'fonts' / font.findtext('filename')
            self.assertTrue(path.is_file(), str(path))
            self.assertEqual(path.read_bytes()[:4], b'\x00\x01\x00\x00')
        self.assertTrue((ROOT / 'fonts/OFL.txt').is_file())
        # Add-on dialogs (PlexKodiConnect Skip intro, Up Next) name Kodi's standard fonts.
        # Kodi falls back to font13, so a missing name renders no text at all.
        self.assertLessEqual({'font10', 'font11', 'font12', 'font12_title', 'font13', 'font14', 'font16',
                              'font20', 'font20_title', 'font25_narrow', 'font25_title', 'font27',
                              'font30', 'font37', 'font_clock'}, names)
        for path in (ROOT / '1080i').glob('*.xml'):
            for node in ET.parse(path).iter('font'):
                if not list(node):
                    if (node.text or '').startswith('$PARAM['):
                        parameter = node.text[7:-1]
                        defaults = [n.get('default') for n in ET.parse(path).iter('param')
                                    if n.get('name') == parameter and n.get('default')]
                        self.assertTrue(defaults, parameter)
                        for value in defaults:
                            self.assertIn(value, names)
                    else:
                        self.assertIn(node.text, names)

    def test_source_names_guard(self):
        forbidden = re.compile(rb'arctic|(?<![a-z])fuse(?![a-z])|jurial|skinvariables|texturemaker|themoviedb', re.I)
        excluded = {Path(__file__).resolve()}
        for path in project_files():
            if path in excluded:
                continue
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertIsNone(forbidden.search(path.read_bytes()))

    def test_conditions_require_info_labels(self):
        # Kodi resolves the first argument as an info label, never plain text.
        pattern = re.compile(r'(?:String\.(?:IsEqual|IsEmpty)|Integer\.\w+)\(\s*([^,)<\n]+)')
        for path in (ROOT / '1080i').glob('*.xml'):
            for match in pattern.finditer(path.read_text()):
                with self.subTest(path=path.name, argument=match[1]):
                    # `$PARAM[progress]` always carries the info label of the card progress source.
                    # `$PARAM[info]` always carries the PlayerArt cover info label (checked in test_step4_player).
                    self.assertRegex(match[1], r'^(?:ListItem\.|Container(?:\(|\.)|Window(?:\(|\.)|Skin\.(?:String\(|CurrentColourTheme)|Control\.|System\.|Player\.|MusicPlayer\.|VideoPlayer\.|Weather\.|\$PARAM\[(?:progress|info)\]$)')

    def test_item_layouts_use_fixed_controls(self):
        import sys
        sys.path.insert(0, str(ROOT / 'resources/lib'))
        from skin_xml import expand
        includes = {node.get('name'): node
                    for path in (ROOT / '1080i').glob('Includes*.xml')
                    for node in ET.parse(path).iter('include') if node.get('name')}
        for path in (ROOT / '1080i').glob('*.xml'):
            if path.name.startswith('Includes'):
                continue
            # Expand every choice, including inactive layouts and optional dialogs.
            tree = expand(ET.parse(path).getroot(), includes, lambda _: True)
            for layout in tree.iter():
                if layout.tag not in ('itemlayout', 'focusedlayout'):
                    continue
                with self.subTest(path=path.name, layout=layout.tag):
                    self.assertFalse(any(node.get('type') == 'grouplist' for node in layout.iter('control')))
                    self.assertFalse(any(node.text == 'auto' for node in layout.iter('width')))

    def test_skin_strings_use_kodi_localization(self):
        for path in (ROOT / 'resources').rglob('*.py'):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'getLocalizedString':
                    with self.subTest(path=path.name, line=node.lineno):
                        self.assertIsInstance(node.func.value, ast.Name)
                        self.assertEqual(node.func.value.id, 'xbmc')

    def test_texture_build_is_deterministic_and_current(self):
        with tempfile.TemporaryDirectory(prefix='starlight-textures-') as scratch:
            outputs = [Path(scratch) / name for name in ('first', 'second')]
            for output in outputs:
                subprocess.run([sys.executable, str(ROOT / 'tools/build_textures.py'),
                                '--output', str(output)], check=True, capture_output=True)
            expected = digest_tree(outputs[0])
            self.assertGreater(len(expected), 35)
            self.assertEqual(expected, digest_tree(outputs[1]))
            self.assertEqual(expected, digest_tree(ROOT / 'media'))

    def test_include_and_constant_references_resolve(self):
        trees = [ET.parse(p) for p in (ROOT / '1080i').glob('*.xml')]
        names = {node.get('name') for tree in trees
                 for node in tree.iter('include') if node.get('name')}
        constants = {node.get('name'): node.text for tree in trees
                     for node in tree.iter('constant')}
        for tree in trees:
            for node in tree.iter('include'):
                if node.get('file'):
                    self.assertTrue((ROOT / '1080i' / node.get('file')).is_file())
                elif not node.get('name'):
                    self.assertIn(node.get('content') or node.text, names)
            for node in tree.iter():
                if 'border' in node.attrib:
                    self.assertIn(node.get('border'), constants)
                    self.assertTrue(all(int(v) >= 0 for v in constants[node.get('border')].split(',')))

    def test_variable_references_resolve(self):
        paths = list((ROOT / '1080i').glob('*.xml'))
        names = {node.get('name') for path in paths
                 for node in ET.parse(path).iter('variable')}
        for path in paths:
            for name in re.findall(r'\$VAR\[([^],]+)', path.read_text()):
                with self.subTest(path=path.name, variable=name):
                    self.assertIn(name, names)

    def test_home_replaces_foundation_board(self):
        home = ET.parse(ROOT / '1080i/Home.xml')
        self.assertTrue(any(n.get('content') == 'HubRail' for n in home.iter('include')))
        self.assertTrue((ROOT / '1080i/Includes_Home.xml').is_file())
        for name in ('search', 'home', 'movies', 'tv', 'music', 'discover', 'settings', 'play'):
            self.assertTrue((ROOT / 'media/icons' / (name + '.png')).is_file(), name)

    def test_home_default_focus_exists_in_every_layout(self):
        from render_home import HomePreview, configured_settings
        widget = {'id': 'w', 'title': 'W', 'shape': 'landscape', 'mode': 'adapter', 'target': 'videos',
                  'path': 'p', 'feature_path': 'f', 'tiles_path': 't'}
        for layout in ('board', 'hero', 'row'):
            with self.subTest(layout=layout):
                preview = HomePreview(ROOT, settings=configured_settings(widgets=[dict(widget, layout=layout)]))
                controls = {node.get('id'): node for node in preview.home.iter('control') if node.get('id')}
                target = preview.home.findtext('defaultcontrol')
                # The Home router sends focus to widget one or the empty state.
                self.assertEqual(target, '6900')
                self.assertEqual(controls[target].get('type'), 'button')

    def test_localized_labels_resolve(self):
        source = (ROOT / 'language/resource.language.en_gb/strings.po').read_text()
        ids = set(re.findall(r'msgctxt "#(\d+)"', source))
        used = set()
        for path in (ROOT / '1080i').glob('*.xml'):
            used.update(re.findall(r'\$LOCALIZE\[(31\d+)\]', path.read_text()))
        self.assertLessEqual(used, ids)

    def test_no_var_in_static_control_textures(self):
        tags = (
            'texturefocus', 'texturenofocus', 'alttexturefocus', 'alttexturenofocus',
            'textureradioon', 'textureradiooff',
            'textureradioonfocus', 'textureradioonnofocus', 'textureradioofffocus', 'textureradiooffnofocus',
            'textureradioondisabled', 'textureradiooffdisabled',
            'texturesliderbackground', 'texturesliderbar', 'texturesliderbarfocus', 'texturesliderbardisabled',
            'textureslidernib', 'textureslidernibfocus', 'textureslidernibdisabled',
            'midtexture', 'righttexture', 'lefttexture', 'texturebg', 'bordertexture',
            'textureup', 'texturedown', 'textureupfocus', 'texturedownfocus',
            'textureleft', 'textureright', 'textureleftfocus', 'texturerightfocus',
            'texturecheckmark', 'texturecheckmarknofocus',
        )
        pattern = re.compile(r'<(' + '|'.join(tags) + r')\b[^>]*>([^<]*\$VAR\[[^<]*)</\1>')
        for path in sorted((ROOT / '1080i').glob('*.xml')):
            matches = pattern.findall(path.read_text())
            self.assertEqual(matches, [], f'{path.name} uses $VAR in static control textures: {matches}')

    def test_card_overlays_match_rounded_corners(self):
        from PIL import Image
        corner = Image.open(ROOT / 'media/status_corner.png')
        self.assertEqual(corner.size, (200, 70))
        card_mask = Image.open(ROOT / 'media/home_landscape_mask.png')
        for y in range(16):
            for x in range(16):
                if card_mask.getpixel((x, y))[3] == 0:
                    self.assertEqual(corner.getpixel((x, y))[3], 0, (x, y))
        for path in sorted((ROOT / '1080i').glob('*.xml')):
            for node in ET.parse(path).iter('texture'):
                if (node.text or '').strip() == 'card_shade.png':
                    with self.subTest(path=path.name):
                        self.assertTrue(node.get('diffuse'), f'{path.name} uses card_shade.png without diffuse mask')
        home_includes = ET.parse(ROOT / '1080i/Includes_Home.xml').getroot()
        card = next(n for n in home_includes.iter('include') if n.get('name') == 'HomeLibraryCard')
        elements = list(card.iter())
        corner_idx = next(i for i, n in enumerate(elements) if n.tag == 'include' and n.get('content') == 'EpisodeStatusCorner')
        focus_idx = next(i for i, n in enumerate(elements) if n.tag == 'include' and n.get('content') == 'HomeCardFocusRim')
        self.assertLess(corner_idx, focus_idx)
        focus_rim = next(n for n in home_includes.iter('include') if n.get('name') == 'HomeCardFocusRim')
        self.assertTrue(any(n.tag == 'texture' and (n.text or '').strip() == 'focus_card.png' for n in focus_rim.iter()))
        addon_info = ET.parse(ROOT / '1080i/DialogAddonInfo.xml').getroot()
        thumbs = [n for n in addon_info.iter('texture') if (n.text or '').strip() == '$INFO[ListItem.Thumb]']
        self.assertEqual(len(thumbs), 2)
        for thumb in thumbs:
            self.assertEqual(thumb.get('diffuse'), 'home_landscape_mask.png')

    def test_keyboard_and_composite_radii_and_glows(self):
        constants = {n.get('name'): int(n.text) for n in ET.parse(ROOT / '1080i/Includes_Constants.xml').iter('constant')}
        self.assertEqual(constants['tab_border'], 22)
        dialogs = ET.parse(ROOT / '1080i/Includes_Dialogs.xml').getroot()
        key = next(n for n in dialogs.iter('include') if n.get('name') == 'KeyboardKey')
        key_xml = ET.tostring(key, encoding='unicode')
        self.assertNotIn('focus_card_mask.png', key_xml)
        self.assertNotIn('glass_panel_base.png', key_xml)
        self.assertIn('focus_button.png', key_xml)
        self.assertIn('glass_capsule_base.png', key_xml)
        keyboard = ET.parse(ROOT / '1080i/DialogKeyboard.xml').getroot()
        for gid in ('800', '801', '802', '803'):
            row = keyboard.find(f".//control[@type='grouplist'][@id='{gid}']")
            self.assertGreaterEqual(int(row.findtext('height')), 162, gid)
            self.assertEqual(row.findtext('usecontrolcoords'), 'true', gid)
        person = ET.parse(ROOT / '1080i/Custom_1103.xml').getroot()
        person_xml = ET.tostring(person, encoding='unicode')
        self.assertNotIn('glass_capsule_base.png', person_xml)
        self.assertIn('tab_capsule_base.png', person_xml)
        player = ET.parse(ROOT / '1080i/Includes_Player.xml').getroot()
        pbtn = next(n for n in player.iter('include') if n.get('name') == 'PlayerButton')
        self.assertIn('player/focus_circle_glow.png', ET.tostring(pbtn, encoding='unicode'))
        search = ET.parse(ROOT / '1080i/Custom_1100.xml').getroot()
        strip = search.find(".//control[@type='list'][@id='40']")
        self.assertGreaterEqual(int(strip.findtext('height')), 160)
        field = search.find(".//control[@type='button'][@id='30']")
        self.assertEqual(field.findtext('texturenofocus').strip(), 'frost_fill.png')
        video_info = ET.parse(ROOT / '1080i/DialogVideoInfo.xml').getroot()
        actions = video_info.find(".//control[@type='grouplist'][@id='400']")
        self.assertGreaterEqual(int(actions.findtext('height')), 160)
        queue = ET.parse(ROOT / '1080i/Custom_1104.xml').getroot()
        played = queue.find(".//control[@type='fixedlist'][@id='520']")
        self.assertGreaterEqual(int(played.findtext('height')), 306)
        settings = ET.parse(ROOT / '1080i/Includes_Settings.xml').getroot()
        home_panel = settings.find(".//control[@type='panel'][@id='510']")
        item_imgs = [n.findtext('visible') or '' for n in home_panel.findall('itemlayout/control[@type="image"]')
                     if 'glass_tile' in (n.findtext('texture') or '')]
        self.assertEqual(len(item_imgs), 2)
        for vis in item_imgs:
            self.assertIn('Control.HasFocus(510)', vis)
        themes = ET.parse(ROOT / '1080i/Includes_Themes.xml').getroot()
        for lid in ('619', '620', '621'):
            lst = themes.find(f".//control[@type='list'][@id='{lid}']")
            foc_xml = ET.tostring(lst.find('focusedlayout'), encoding='unicode')
            self.assertIn(f'Control.HasFocus({lid})', foc_xml)
            self.assertIn('frost_fill.png', foc_xml)
        dir_layout = next(n for n in settings.iter('include') if n.get('name') == 'SettingsDirectoryLayouts')
        self.assertEqual(dir_layout.find('.//focusedlayout/control[@type="group"]/left').text, '48')
        library = ET.parse(ROOT / '1080i/Includes_Library.xml').getroot()
        for lid in ('4212', '4213', '4214', '4215', '4216', '4222', '4224', '4225'):
            lst = library.find(f".//control[@type='list'][@id='{lid}']")
            self.assertEqual(lst.find('focusedlayout/control[@type="group"]/left').text, '48', lid)

    def test_addon_contract(self):
        addon = ET.parse(ROOT / 'addon.xml').getroot()
        self.assertEqual(addon.get('id'), 'skin.starlight')
        self.assertEqual({n.get('addon'): n.get('version') for n in addon.findall('requires/import')},
                         {'xbmc.gui': '5.17.0', 'xbmc.python': '3.0.0', 'script.starlight': '2.2.0'})
        resolution = addon.find("extension[@point='xbmc.gui.skin']/res")
        self.assertEqual((resolution.get('width'), resolution.get('height')), ('1920', '1080'))
        metadata = addon.find("extension[@point='xbmc.addon.metadata']")
        self.assertEqual(metadata.findtext('reuselanguageinvoker'), 'true')
        self.assertTrue(metadata.findtext('news').splitlines()[0].startswith('v' + addon.get('version')))
        for asset in metadata.findall('assets/*'):
            self.assertTrue((ROOT / asset.text).is_file())


if __name__ == '__main__':
    unittest.main()
