"""Generate native palettes, picker data, neutral masks and compound variants."""
from functools import lru_cache
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from themes import MASKS, THEMES, VARIANTS, colors

ROOT = Path(__file__).resolve().parents[1]
FOCUS = {'focus_button.png', 'focus_card.png', 'focus_feature.png', 'play_capsule.png',
         'tab_focus.png', 'library/key_focus.png', 'library/circle_focus.png',
         'player/focus_circle.png'}
GLASS = {'glass_panel.png', 'glass_capsule.png', 'glass_rail.png', 'glass_tile.png', 'tab_capsule.png',
         'player/transport_capsule.png', 'player/next_pill.png'}


def save(image, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format='PNG', optimize=False, compress_level=9)


def recolor(image, theme, name):
    roles = theme['roles']
    accent = tuple(bytes.fromhex(roles['accent_2' if name in FOCUS else 'accent']))
    surface = tuple(bytes.fromhex(roles['surface']))

    @lru_cache(maxsize=None)
    def pixel(value):
        old = value[:3]
        warmth = max(0, min(1, (old[0] - old[2]) / 123))
        cool = (min(old) / 251) ** 4 * (1 - warmth)
        shade = 1 - min(1, max(old) / 100) if name in GLASS else 0
        return tuple(round(max(0, min(255, channel + warmth * (target - base)
                          + cool * (highlight - frost) + shade * (panel - original))))
                     for channel, target, base, highlight, frost, panel, original in
                     zip(old, accent, (245, 194, 122), (244, 247, 251), (244, 247, 251),
                         surface, (8, 12, 20))) + (value[3],)

    result = Image.new('RGBA', image.size)
    result.putdata([pixel(value) for value in image.getdata()])
    return result


def write_xml(root, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(root, space='  ')
    path.write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                    + ET.tostring(root, encoding='unicode') + '\n')


def control(parent, kind, x, y, width, height, **fields):
    node = ET.SubElement(parent, 'control', type=kind)
    for tag, value in dict(left=x, top=y, width=width, height=height, **fields).items():
        ET.SubElement(node, tag).text = str(value)
    return node


def label(parent, x, y, width, height, text, font='font_body_large', color='frost'):
    return control(parent, 'label', x, y, width, height, label=text, font=font, textcolor=color)


def includes(root):
    tree = ET.Element('includes')
    prefix = ET.SubElement(tree, 'variable', name='ThemeTexturePrefix')
    title = ET.SubElement(tree, 'variable', name='ThemeName')
    fallback = ET.SubElement(tree, 'variable', name='ThemeFallback')
    blurred = ET.SubElement(tree, 'variable', name='ThemeFallbackBlur')
    for theme in THEMES[1:]:
        condition = 'String.IsEqual(Skin.CurrentColourTheme,' + theme['setting'] + ')'
        ET.SubElement(prefix, 'value', condition=condition).text = 'themes/' + theme['id'] + '/'
        ET.SubElement(title, 'value', condition=condition).text = theme['name']
        ET.SubElement(fallback, 'value', condition=condition).text = 'special://skin/media/themes/' + theme['id'] + '/fanart.jpg'
        ET.SubElement(blurred, 'value', condition=condition).text = 'image://special%3A%2F%2Fskin%2Fmedia%2Fthemes%2F' + theme['id'] + '%2Ffanart.jpg/?width=16&height=9'
    ET.SubElement(prefix, 'value').text = ''
    ET.SubElement(title, 'value').text = THEMES[0]['name']
    ET.SubElement(fallback, 'value').text = 'special://skin/fanart.jpg'
    ET.SubElement(blurred, 'value').text = 'image://special%3A%2F%2Fskin%2Ffanart.jpg/?width=16&height=9'
    for key in ('Preview', 'Name', 'Swatch'):
        variable = ET.SubElement(tree, 'variable', name='ThemePicker' + key)
        label_name = {'Preview': 'Art(thumb)', 'Name': 'Label', 'Swatch': 'Art(icon)'}[key]
        ET.SubElement(variable, 'value', condition='String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),multi)').text = '$INFO[Container(620).ListItem.' + label_name + ']'
        ET.SubElement(variable, 'value').text = '$INFO[Container(619).ListItem.' + label_name + ']'
    body = ET.SubElement(ET.SubElement(tree, 'include', name='ThemeBackdropTint'), 'definition')
    control(body, 'image', 0, 0, 1920, 1080, texture='themes/backdrop.png', colordiffuse='theme_wash')
    control(body, 'image', 0, 0, 1920, 1080, texture='themes/backdrop_warm.png', colordiffuse='theme_wash_2')
    body = ET.SubElement(ET.SubElement(tree, 'include', name='ThemeSetting'), 'definition')
    node = control(body, 'button', 0, 0, 1644, 76, label='$LOCALIZE[31900]', label2='$VAR[ThemeName]',
                   visible='String.IsEqual(Window.Property(Starlight.Settings.Section),Appearance)',
                   onfocus='SetProperty(Starlight.Settings.Help,$LOCALIZE[31905])', onclick='ActivateWindow(11108)')
    node.set('id', '720')
    ET.SubElement(node, 'include').text = 'SettingsRowStyle'
    body = ET.SubElement(ET.SubElement(tree, 'include', name='ThemePicker'), 'definition')
    bar = control(body, 'image', 196, 144, 344, 48, visible='Control.HasFocus(617) | Control.HasFocus(618)')
    ET.SubElement(bar, 'texture', border='tab_border').text = '$VAR[ThemeTexturePrefix]tab_capsule.png'
    for key, x, width, ident, other in (('single', 196, 104, 617, 618), ('multi', 308, 232, 618, 617)):
        fill = control(body, 'image', x, 144, width, 48, visible=('!String.IsEqual' if key == 'single' else 'String.IsEqual') + '(Window(home).Property(Starlight.Theme.Picker.Group),multi)')
        ET.SubElement(fill, 'texture', border='tab_border').text = '$VAR[ThemeTexturePrefix]tab_fill.png'
        focused = control(body, 'image', x, 144, width, 48, visible=f'Control.HasFocus({ident})')
        ET.SubElement(focused, 'texture', border='tab_border').text = '$VAR[ThemeTexturePrefix]tab_focus.png'
        node = control(body, 'button', x, 144, width, 48,
                       label='$LOCALIZE[31901]' if key == 'single' else '$LOCALIZE[31902]',
                       font='font_label',
                       onfocus=f'SetProperty(Starlight.Theme.Picker.Group,{key},home)',
                       onclick=f'SetFocus({619 if key == "single" else 620})',
                       ondown=str(619 if key == 'single' else 620), onleft='9000' if key == 'single' else str(other), onright=str(other))
        node.set('id', str(ident))
        ET.SubElement(node, 'texturefocus').text = ''
        ET.SubElement(node, 'texturenofocus').text = ''
    for group, ident, tab in (('single', 619, 617), ('multi', 620, 618)):
        node = control(body, 'list', 196, 240, 660, 624, orientation='vertical',
                       visible=('!String.IsEqual' if group == 'single' else 'String.IsEqual') + '(Window(home).Property(Starlight.Theme.Picker.Group),multi)',
                       onleft='9000', onright='618' if group == 'single' else '617', onup=str(tab), ondown=str(ident), scrolltime=180)
        node.set('id', str(ident))
        for layout in ('itemlayout', 'focusedlayout'):
            row = ET.SubElement(node, layout, width='660', height='78')
            if layout == 'focusedlayout':
                glow = control(row, 'image', -48, -48, 756, 160)
                ET.SubElement(glow, 'texture', border='focus_glow_border', colordiffuse='focus_glow').text = 'focus_glow.png'
                focus = control(row, 'image', 0, 0, 660, 64)
                ET.SubElement(focus, 'texture', border='focus_border').text = '$VAR[ThemeTexturePrefix]focus_button.png'
            control(row, 'image', 20, 15, 34, 34, texture='$INFO[ListItem.Art(icon)]')
            label(row, 76, 0, 420, 64, '$INFO[ListItem.Label]')
            label(row, 510, 0, 130, 64, '$LOCALIZE[31903]', 'font_body', 'mist')
            row[-1].append(ET.Element('visible'))
            row[-1][-1].text = 'String.IsEqual(Skin.CurrentColourTheme,ListItem.Property(Theme.Setting))'
        content = ET.SubElement(node, 'content')
        for theme in THEMES:
            if theme['group'] != group:
                continue
            item = ET.SubElement(content, 'item')
            ET.SubElement(item, 'label').text = theme['name']
            ET.SubElement(item, 'thumb').text = 'themes/previews/' + theme['id'] + '.png'
            ET.SubElement(item, 'icon').text = 'themes/swatches/' + theme['id'] + '.png'
            ET.SubElement(item, 'property', name='Theme.Setting').text = theme['setting']
            ET.SubElement(item, 'onclick').text = 'RunScript(script.starlight,theme,' + theme['name'] + ')'
    control(body, 'image', 936, 240, 880, 495, texture='$VAR[ThemePickerPreview]')
    label(body, 936, 764, 880, 56, '$VAR[ThemePickerName]', 'font_heading')
    label(body, 936, 820, 880, 40, '$LOCALIZE[31904]', 'font_body', 'mist')
    control(body, 'image', 936, 872, 34, 34, texture='$VAR[ThemePickerSwatch]')
    label(body, 196, 950, 1644, 64, '$LOCALIZE[31905]', 'font_body', 'mist')
    write_xml(tree, root / '1080i/Includes_Themes.xml')


def metadata(root):
    for theme in THEMES:
        tree = ET.Element('colors')
        for name, value in colors(theme).items():
            ET.SubElement(tree, 'color', name=name).text = value
        filename = 'defaults' if theme['setting'] == 'SKINDEFAULT' else theme['name']
        write_xml(tree, root / 'colors' / (filename + '.xml'))
    (root / 'resources').mkdir(parents=True, exist_ok=True)
    (root / 'resources/themes.json').write_text(json.dumps({'themes': THEMES}, indent=2) + '\n')
    includes(root)


def build(output):
    metadata(output.parent)
    sources = {name: Image.open(output / name).convert('RGBA') for name in VARIANTS}
    for name, role in MASKS.items():
        original = Image.open(output / name).convert('RGBA')
        image = Image.new('RGBA', original.size, 'white')
        alpha = original.getchannel('A')
        if role == 'focus_glow':
            r, g, b, _ = original.split()
            intensity = ImageChops.lighter(ImageChops.lighter(r, g), b)
            alpha = ImageChops.multiply(alpha, intensity)
        image.putalpha(alpha)
        save(image, output / name)
    fanart = Image.open(ROOT / 'fanart.jpg').convert('RGBA')
    for theme in THEMES[1:]:
        target = output / 'themes' / theme['id'] / 'fanart.jpg'
        target.parent.mkdir(parents=True, exist_ok=True)
        recolor(fanart, theme, 'fanart.jpg').convert('RGB').save(target, quality=90, subsampling=0)
        for name, source in sources.items():
            save(recolor(source, theme, name), output / 'themes' / theme['id'] / name)
    wash = Image.new('RGBA', (192, 108), 'white')
    mask = Image.new('L', wash.size)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((-30, -35, 140, 95), fill=235)
    draw.ellipse((60, -45, 220, 125), fill=190)
    wash.putalpha(mask.filter(ImageFilter.GaussianBlur(34)))
    save(wash, output / 'themes/backdrop.png')
    warm = Image.new('RGBA', (192, 108), 'white')
    wmask = Image.new('L', warm.size)
    ImageDraw.Draw(wmask).ellipse((80, 30, 225, 145), fill=230)
    warm.putalpha(wmask.filter(ImageFilter.GaussianBlur(36)))
    save(warm, output / 'themes/backdrop_warm.png')
    for theme in THEMES:
        swatch = Image.new('RGBA', (64, 64))
        draw = ImageDraw.Draw(swatch)
        draw.ellipse((1, 1, 62, 62), fill='#' + theme['roles']['accent'])
        if theme['group'] == 'multi':
            draw.pieslice((1, 1, 62, 62), 280, 100, fill='#' + theme['roles']['accent_2'])
        save(swatch, output / 'themes/swatches' / (theme['id'] + '.png'))
    from render_home import HomePreview
    from build_branding import horizon

    def preview_art(theme, index):
        tint = tuple(bytes.fromhex(theme['roles']['backdrop_tint']))
        accent = tuple(bytes.fromhex(theme['roles']['accent']))
        accent2 = tuple(bytes.fromhex(theme['roles']['accent_2']))
        canvas = Image.new('RGBA', (640, 360), (6, 10, 18, 255))
        lobe = Image.new('RGBA', (640, 360))
        draw = ImageDraw.Draw(lobe)
        shifts = [
            ((240, -60, 680, 340), (30, 140, 420, 400)),
            ((-40, -80, 460, 320), (220, 80, 640, 420)),
            ((120, -40, 620, 360), (-40, 120, 380, 380)),
            ((280, 20, 680, 380), (-60, -40, 420, 300)),
            ((60, -80, 560, 280), (180, 140, 640, 420)),
        ]
        box1, box2 = shifts[index % len(shifts)]
        c1 = tuple(min(255, round(v * 2.6)) for v in tint)
        c2 = accent if index % 2 == 0 else accent2
        draw.ellipse(box1, fill=(*c1, 210))
        draw.ellipse(box2, fill=(*c2, 95))
        canvas = Image.alpha_composite(canvas, lobe.filter(ImageFilter.GaussianBlur(72)))
        if index == 0:
            mark = recolor(horizon((360, 360), 66), theme, 'busy_horizon.png')
            canvas.alpha_composite(mark, (275, 0))
        return canvas

    for theme in THEMES:
        preview = HomePreview(ROOT, settings={'_theme': theme['name']})
        original_texture = preview.texture
        art_calls = [0]

        def texture(name):
            if name.endswith('fanart.jpg'):
                image = preview_art(theme, art_calls[0])
                art_calls[0] += 1
                return image
            if not name.startswith(('image://', 'special://')) and not Path(name).is_absolute():
                return Image.open(output / name).convert('RGBA')
            return original_texture(name)

        preview.texture = texture
        for node in preview.home.findall('controls/control'):
            preview.draw(node)
        save(preview.canvas.resize((800, 450), Image.Resampling.LANCZOS),
             output / 'themes/previews' / (theme['id'] + '.png'))
    added = sum(path.stat().st_size for path in (output / 'themes').rglob('*') if path.is_file())
    print(f'Themes: {len(MASKS)} masks, {len(VARIANTS)} compound sources, {added} added media bytes')
