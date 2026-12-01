"""Theme failures: palette drift, missing masks, gold fallbacks, stale picker focus,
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
        self.assertEqual(len(THEMES), 14)
        self.assertEqual(THEMES[0]['name'], 'Event Horizon')
        for theme in THEMES:
            name = 'defaults' if theme['id'] == 'event-horizon' else theme['name']
            actual = {node.get('name'): node.text for node in
                      ET.parse(ROOT / 'colors' / (name + '.xml')).iter('color')}
            self.assertEqual(actual, colors(theme))
        self.assertFalse((ROOT / 'colors/Event Horizon.xml').exists())

    def test_generated_runtime_catalog_and_picker_share_the_table(self):
        from themes import THEMES
        data = json.loads((ROOT / 'resources/themes.json').read_text())
        self.assertEqual(data['themes'], list(THEMES))
        tree = ET.parse(ROOT / '1080i/Includes_Themes.xml')
        lists = tree.findall(".//control[@type='list']")
        self.assertEqual([len(node.findall('content/item')) for node in lists], [8, 6])
        for theme in THEMES:
            actions = [node.text for node in tree.iter('onclick')]
            self.assertIn('RunScript(script.starlight,theme,' + theme['name'] + ')', actions)
            preview = ROOT / 'media/themes/previews' / (theme['id'] + '.png')
            with Image.open(preview) as image:
                self.assertEqual(image.size, (800, 450))
        labels = [node.text for node in tree.iter('label')]
        self.assertIn('$LOCALIZE[31903]', labels)

    def test_every_audited_mask_is_neutral_and_every_variant_exists(self):
        from themes import MASKS, VARIANTS, THEMES
        self.assertEqual(len(MASKS), 93)
        self.assertEqual(len(VARIANTS), 58)
        for name in MASKS:
            with Image.open(ROOT / 'media' / name) as image:
                r, g, b, _ = image.convert('RGBA').split()
                self.assertEqual(r.tobytes(), g.tobytes(), name)
                self.assertEqual(g.tobytes(), b.tobytes(), name)
        for theme in THEMES[1:]:
            for name in VARIANTS:
                with Image.open(ROOT / 'media/themes' / theme['id'] / name) as image:
                    with Image.open(ROOT / 'media' / name) as original:
                        self.assertEqual(image.size, original.size)
                        self.assertEqual(image.getchannel('A').tobytes(), original.getchannel('A').tobytes())

    def test_every_window_signals_the_service_after_load(self):
        for path in (ROOT / '1080i').glob('*.xml'):
            tree = ET.parse(path).getroot()
            if tree.tag == 'window':
                self.assertIn('SetProperty(Starlight.Theme.Refresh,true,home)',
                              [node.text for node in tree.findall('onload')], path.name)
        tree = ET.parse(ROOT / '1080i/Custom_1108.xml')
        self.assertIn('RunScript(script.starlight,theme.restore)',
                      [node.text for node in tree.findall('onload')])

    def test_backdrop_and_settings_entry_are_bound(self):
        tree = ET.parse(ROOT / '1080i/SkinSettings.xml')
        self.assertTrue(any(node.get('content') == 'ThemeSetting' for node in tree.iter('include')))
        for filename in ('Home.xml', 'Includes_Info.xml', 'Includes_Player.xml'):
            self.assertIn('ThemeBackdropTint', (ROOT / '1080i' / filename).read_text())


if __name__ == '__main__':
    unittest.main()
