"""Theme failures: palette drift, non-neutral masks, unthemed static controls,
missing reload hooks, malformed XML, non-deterministic generated catalog and media.
Runtime navigation and reload timing require the Kodi integration round.
"""
import json
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))


class ThemeTests(unittest.TestCase):
    def test_all_palettes_and_native_colour_files_match(self):
        from themes import THEMES, colors
        self.assertEqual(len(THEMES), 34)
        self.assertEqual(THEMES[0]['name'], 'Event Horizon')
        for theme in THEMES:
            self.assertEqual(len(theme['stops']), 4, theme['name'])
            name = 'defaults' if theme['id'] == 'event-horizon' else theme['name']
            actual = {node.get('name'): node.text for node in
                      ET.parse(ROOT / 'colors' / (name + '.xml')).iter('color')}
            self.assertEqual(actual, colors(theme))
        self.assertTrue((ROOT / 'colors/Custom.xml').is_file())
        self.assertFalse((ROOT / 'colors/Event Horizon.xml').exists())

    def test_generated_runtime_catalog_and_picker_share_the_table(self):
        from themes import THEMES
        data = json.loads((ROOT / 'resources/themes.json').read_text())
        self.assertEqual(data['themes'], list(THEMES))
        tree = ET.parse(ROOT / '1080i/Includes_Themes.xml')
        lists = tree.findall(".//control[@type='list']")
        self.assertEqual([len(node.findall('content/item')) for node in lists], [8, 6, 20])
        actions = [node.text for node in tree.iter('onclick')]
        for theme in THEMES:
            self.assertIn('RunScript(script.starlight,theme,' + theme['name'] + ')', actions)
            preview = ROOT / 'media/themes/previews' / (theme['id'] + '.jpg')
            with Image.open(preview) as image:
                self.assertEqual(image.size, (800, 450))
            swatch = ROOT / 'media/themes/swatches' / (theme['id'] + '.png')
            with Image.open(swatch) as image:
                self.assertEqual(image.size, (120, 32))
            wash = ROOT / 'media/themes/washes' / (theme['id'] + '.png')
            with Image.open(wash) as image:
                self.assertEqual(image.size, (192, 108))
            backdrop = ROOT / 'media/themes/backdrops' / (theme['id'] + '.jpg')
            with Image.open(backdrop) as image:
                self.assertEqual(image.size, (480, 270))
        for slot in (1, 2, 3, 4):
            self.assertIn(f'RunScript(script.starlight,theme.edit,slot={slot})', actions)
        self.assertIn('RunScript(script.starlight,theme.copy)', actions)
        self.assertIn('RunScript(script.starlight,theme,Custom)', actions)
        labels = [node.text for node in tree.iter('label')]
        self.assertIn('$LOCALIZE[31903]', labels)

    def test_every_audited_mask_is_neutral_and_no_legacy_variant_dirs_remain(self):
        from themes import MASKS
        self.assertGreaterEqual(len(MASKS), 120)
        for name in MASKS:
            with Image.open(ROOT / 'media' / name) as image:
                r, g, b, _ = image.convert('RGBA').split()
                self.assertEqual(r.tobytes(), g.tobytes(), name)
                self.assertEqual(g.tobytes(), b.tobytes(), name)
        theme_dirs = {p.name for p in (ROOT / 'media/themes').iterdir() if p.is_dir()}
        self.assertEqual(theme_dirs, {'previews', 'swatches', 'washes', 'backdrops'})

    def test_every_static_control_texture_uses_dynamic_colordiffuse(self):
        from themes import INVARIANT_COLORS
        color_values = {name: set() for name in INVARIANT_COLORS}
        for color_file in sorted((ROOT / 'colors').glob('*.xml')):
            entries = {node.get('name'): node.text for node in ET.parse(color_file).iter('color')}
            for name in INVARIANT_COLORS:
                color_values[name].add(entries.get(name))
        for name, values in color_values.items():
            self.assertEqual(len(values), 1, f'Invariant color {name} varies across themes: {values}')
        static_tags = {
            'texturefocus', 'texturenofocus', 'alttexturefocus', 'alttexturenofocus',
            'textureradioon', 'textureradiooff',
            'textureradioonfocus', 'textureradioonnofocus', 'textureradioofffocus', 'textureradiooffnofocus',
            'textureslidernib', 'textureslidernibfocus', 'textureslidernibdisabled',
            'righttexture', 'progresstexture',
        }
        for path in sorted((ROOT / '1080i').glob('*.xml')):
            text = path.read_text()
            self.assertNotIn('ThemeTexturePrefix', text, path.name)
            for node in ET.parse(path).iter():
                if node.tag in static_tags and node.text and node.text.strip():
                    diffuse = node.get('colordiffuse') or ''
                    self.assertTrue(
                        diffuse.startswith('$VAR[Color') or diffuse in INVARIANT_COLORS,
                        f'{path.name} <{node.tag}>{node.text}</{node.tag}> missing dynamic or invariant colordiffuse',
                    )

    def test_every_window_signals_the_service_after_load(self):
        transient = {
            'Custom_1105.xml', 'Custom_1106.xml', 'DialogAddonInfo.xml', 'DialogAddonSettings.xml',
            'DialogBusy.xml', 'DialogButtonMenu.xml', 'DialogConfirm.xml', 'DialogContextMenu.xml',
            'DialogExtendedProgressBar.xml', 'DialogFullScreenInfo.xml', 'DialogKeyboard.xml',
            'DialogMediaSource.xml', 'DialogNotification.xml', 'DialogNumeric.xml',
            'DialogPVRChannelGuide.xml', 'DialogPVRChannelsOSD.xml', 'DialogPVRInfo.xml',
            'DialogPlayerProcessInfo.xml', 'DialogSeekBar.xml', 'DialogSelect.xml',
            'DialogSettings.xml', 'DialogSlider.xml', 'DialogSubtitles.xml', 'DialogTextViewer.xml',
            'DialogVideoInfo.xml', 'DialogVolumeBar.xml', 'FileBrowser.xml',
            'MusicOSD.xml', 'MyPlaylist.xml', 'Pointer.xml', 'VideoOSD.xml', 'VideoOSDBookmarks.xml',
        }
        for path in (ROOT / '1080i').glob('*.xml'):
            tree = ET.parse(path).getroot()
            if tree.tag == 'window':
                onloads = [node.text for node in tree.findall('onload')]
                if path.name in transient:
                    self.assertNotIn('SetProperty(Starlight.Theme.Refresh,true,home)', onloads, path.name)
                else:
                    self.assertIn('SetProperty(Starlight.Theme.Refresh,true,home)', onloads, path.name)
        tree = ET.parse(ROOT / '1080i/Custom_1108.xml')
        self.assertIn('NotifyAll(script.starlight,theme.restore)',
                      [node.text for node in tree.findall('onload')])

    def test_backdrop_and_settings_entries_are_bound(self):
        tree = ET.parse(ROOT / '1080i/SkinSettings.xml')
        includes = {node.get('content') for node in tree.iter('include')}
        self.assertIn('ThemeSetting', includes)
        self.assertIn('VisualiserColourSetting', includes)
        for filename in ('Home.xml', 'Includes_Info.xml', 'Includes_Player.xml'):
            self.assertIn('ThemeBackdropTint', (ROOT / '1080i' / filename).read_text())


if __name__ == '__main__':
    unittest.main()
