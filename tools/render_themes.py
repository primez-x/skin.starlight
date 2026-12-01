#!/usr/bin/env python3
"""Render actual theme XML with the established Home, library and player fixtures."""
import argparse
import re
from pathlib import Path
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont

from render_home import HomePreview, ROOT
from render_library import LibraryPreview
from render_player import PlayerPreview
from render_settings import SettingsPreview
from themes import THEMES, colors


def activate(preview, theme):
    preview.theme = theme
    preview.theme_name = theme['name']
    preview.colors.update(colors(theme))
    return preview


class PickerPreview(HomePreview):
    def __init__(self, art, theme, focused=None):
        self.properties = {'Starlight.Theme.Picker.Group': (focused or theme)['group']}
        super().__init__(art, settings={'_theme': theme['name']})
        self.focus = 619 if self.properties['Starlight.Theme.Picker.Group'] == 'single' else 620
        self.selected = {}
        for ident, group in ((619, 'single'), (620, 'multi')):
            rows = [row for row in THEMES if row['group'] == group]
            self.selected[ident] = next((n for n, row in enumerate(rows) if row == (focused or theme)), 0)
            self.containers[ident] = [
                {'Label': row['name'], 'art': {'thumb': 'themes/previews/' + row['id'] + '.png',
                                               'icon': 'themes/swatches/' + row['id'] + '.png'},
                 'properties': {'Theme.Setting': row['setting']}} for row in rows]
        self.home = self.expand(ET.parse(ROOT / '1080i/Custom_1108.xml').getroot())

    def info(self, text):
        if text == 'Window(home).Property(Starlight.Theme.Picker.Group)':
            return self.properties['Starlight.Theme.Picker.Group']
        if text == 'Window(home).Property(Starlight.Hub)':
            return 'settings'
        match = re.fullmatch(r'Container\((619|620)\)\.(ListItem\..*)', text)
        if match:
            ident = int(match[1])
            saved = self.item
            self.item = self.containers[ident][self.selected[ident]]
            try:
                return super().info(match[2])
            finally:
                self.item = saved
        return super().info(text)


def render(art, output):
    output.mkdir(parents=True, exist_ok=True)
    chosen = [row for row in THEMES if row['id'] in ('event-horizon', 'quasar', 'orion', 'pillars-of-creation')]
    for theme in chosen:
        folder = output / theme['id']
        folder.mkdir(exist_ok=True)
        previews = [('home', HomePreview(art, settings={'_theme': theme['name']})),
                    ('library', activate(LibraryPreview(art, 'video', 4202), theme)),
                    ('music', activate(PlayerPreview(art, 'music-M2'), theme)),
                    ('settings', activate(SettingsPreview(art, 'SkinSettings', section='Appearance'), theme)),
                    ('picker', PickerPreview(art, theme))]
        for name, preview in previews:
            preview.save(folder / (name + '.png'))
        sheet = Image.new('RGB', (1920, 1190), '#03050A')
        draw = ImageDraw.Draw(sheet)
        font = ImageFont.truetype(str(ROOT / 'fonts/manrope-semibold.ttf'), 24)
        for index, (name, _) in enumerate(previews[:4]):
            x, y = index % 2 * 960, 70 + index // 2 * 560
            with Image.open(folder / (name + '.png')) as image:
                sheet.paste(image.resize((960, 540), Image.Resampling.LANCZOS), (x, y))
            draw.text((x + 20, y - 36), name.title(), fill='#' + theme['roles']['accent'], font=font)
        sheet.save(folder / 'sheet.jpg', quality=90)
    # Prove focus preview changes while Event Horizon remains applied and marked.
    PickerPreview(art, THEMES[0], THEMES[1]).save(output / 'picker-focus-quasar.png')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--art', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=Path('/tmp/starlight-themes-build'))
    args = parser.parse_args()
    render(args.art, args.output)
