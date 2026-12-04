"""Generate native 4-stop palettes, picker data, backdrop lobes, swatches and previews."""
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from themes import DYNAMIC_COLOR_VARS, MASKS, THEMES, colors

ROOT = Path(__file__).resolve().parents[1]


def save(image, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format='PNG', optimize=False, compress_level=9)


def save_jpeg(image, path, quality=90):
    path.parent.mkdir(parents=True, exist_ok=True)
    image.convert('RGB').save(path, format='JPEG', quality=quality, optimize=True)


def _argb_to_rgba(value):
    alpha, red, green, blue = (int(value[n:n + 2], 16) for n in (0, 2, 4, 6))
    return red, green, blue, alpha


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


def _add_layered_surface(parent, x, y, width, height, base_tex, sheen_tex, border, base_color, visible=None):
    base = control(parent, 'image', x, y, width, height)
    if visible:
        ET.SubElement(base, 'visible').text = visible
    ET.SubElement(base, 'texture', border=border, colordiffuse=base_color).text = base_tex
    sheen = control(parent, 'image', x, y, width, height)
    if visible:
        ET.SubElement(sheen, 'visible').text = visible
    ET.SubElement(sheen, 'texture', border=border).text = sheen_tex


def _add_focus_layers(parent, x, y, width, height, glass_tex, accent_tex, border, visible=None):
    glass = control(parent, 'image', x, y, width, height)
    if visible:
        ET.SubElement(glass, 'visible').text = visible
    ET.SubElement(glass, 'texture', border=border).text = glass_tex
    accent = control(parent, 'image', x, y, width, height)
    if visible:
        ET.SubElement(accent, 'visible').text = visible
    ET.SubElement(accent, 'texture', border=border, colordiffuse='$VAR[ColorAccent]').text = accent_tex


def includes(root):
    tree = ET.Element('includes')

    # Dynamic colour variables: in Custom (Manual) mode read live Window(home).Property(Starlight.Theme.Custom.<key>)
    # with Skin.String(Theme.Custom.<key>) fallback for upgrade safety; otherwise resolve the native named colour.
    for var_name, color_key in DYNAMIC_COLOR_VARS:
        var = ET.SubElement(tree, 'variable', name=var_name)
        ET.SubElement(
            var, 'value',
            condition=f'String.IsEqual(Skin.CurrentColourTheme,Custom) + !String.IsEmpty(Window(home).Property(Starlight.Theme.Custom.{color_key}))',
        ).text = f'$INFO[Window(home).Property(Starlight.Theme.Custom.{color_key})]'
        ET.SubElement(
            var, 'value',
            condition=f'String.IsEqual(Skin.CurrentColourTheme,Custom) + !String.IsEmpty(Skin.String(Theme.Custom.{color_key}))',
        ).text = f'$INFO[Skin.String(Theme.Custom.{color_key})]'
        ET.SubElement(var, 'value').text = color_key

    # Manual live-preview variables read Window(home).Property(Starlight.Theme.Custom.<key>) with safe defaults.
    default_colors = colors(THEMES[0])
    for preview_var, color_key in (
        ('ManualPreviewStop1', 'stop_1'),
        ('ManualPreviewStop2', 'stop_2'),
        ('ManualPreviewStop3', 'stop_3'),
        ('ManualPreviewStop4', 'stop_4'),
        ('ManualPreviewVoid', 'void'),
        ('ManualPreviewSurface', 'surface'),
        ('ManualPreviewWash1', 'theme_wash'),
        ('ManualPreviewWash2', 'theme_wash_2'),
        ('ManualPreviewWash3', 'theme_wash_3'),
        ('ManualPreviewAccent', 'accent'),
        ('ManualPreviewGlow', 'focus_glow'),
        ('ManualPreviewMist', 'mist'),
    ):
        var = ET.SubElement(tree, 'variable', name=preview_var)
        ET.SubElement(
            var, 'value',
            condition=f'!String.IsEmpty(Window(home).Property(Starlight.Theme.Custom.{color_key}))',
        ).text = f'$INFO[Window(home).Property(Starlight.Theme.Custom.{color_key})]'
        ET.SubElement(
            var, 'value',
            condition=f'!String.IsEmpty(Skin.String(Theme.Custom.{color_key}))',
        ).text = f'$INFO[Skin.String(Theme.Custom.{color_key})]'
        ET.SubElement(var, 'value').text = default_colors[color_key]

    for index, default_stop in enumerate(THEMES[0]['stops'], 1):
        var = ET.SubElement(tree, 'variable', name=f'ManualHex{index}')
        ET.SubElement(
            var, 'value',
            condition=f'!String.IsEmpty(Window(home).Property(Starlight.Theme.Custom.hex_{index}))',
        ).text = f'#$INFO[Window(home).Property(Starlight.Theme.Custom.hex_{index})]'
        ET.SubElement(
            var, 'value',
            condition=f'!String.IsEmpty(Skin.String(Theme.Custom.hex_{index}))',
        ).text = f'#$INFO[Skin.String(Theme.Custom.hex_{index})]'
        ET.SubElement(var, 'value').text = '#' + default_stop

    title = ET.SubElement(tree, 'variable', name='ThemeName')
    ET.SubElement(title, 'value', condition='String.IsEqual(Skin.CurrentColourTheme,Custom)').text = '$LOCALIZE[31907]'
    for theme in THEMES[1:]:
        condition = 'String.IsEqual(Skin.CurrentColourTheme,' + theme['setting'] + ')'
        ET.SubElement(title, 'value', condition=condition).text = theme['name']
    ET.SubElement(title, 'value').text = THEMES[0]['name']

    wash_var = ET.SubElement(tree, 'variable', name='ThemeBackdropWash')
    for theme in THEMES[1:]:
        condition = 'String.IsEqual(Skin.CurrentColourTheme,' + theme['setting'] + ')'
        ET.SubElement(wash_var, 'value', condition=condition).text = 'themes/washes/' + theme['id'] + '.png'
    ET.SubElement(wash_var, 'value').text = 'themes/washes/' + THEMES[0]['id'] + '.png'

    backdrop_var = ET.SubElement(tree, 'variable', name='ThemeSettingsBackdrop')
    for theme in THEMES[1:]:
        condition = 'String.IsEqual(Skin.CurrentColourTheme,' + theme['setting'] + ')'
        ET.SubElement(backdrop_var, 'value', condition=condition).text = 'themes/backdrops/' + theme['id'] + '.jpg'
    ET.SubElement(backdrop_var, 'value').text = 'themes/backdrops/' + THEMES[0]['id'] + '.jpg'

    fallback = ET.SubElement(tree, 'variable', name='ThemeFallback')
    ET.SubElement(fallback, 'value').text = 'special://skin/fanart.jpg'
    blurred = ET.SubElement(tree, 'variable', name='ThemeFallbackBlur')
    ET.SubElement(blurred, 'value').text = 'image://special%3A%2F%2Fskin%2Ffanart.jpg/?width=16&height=9'

    vis_mode = ET.SubElement(tree, 'variable', name='VisualiserColorModeLabel')
    ET.SubElement(vis_mode, 'value', condition='String.IsEqual(Skin.String(Visualiser.ColorMode),mono)').text = '$LOCALIZE[31919]'
    ET.SubElement(vis_mode, 'value', condition='String.IsEqual(Skin.String(Visualiser.ColorMode),accent)').text = '$LOCALIZE[31920]'
    ET.SubElement(vis_mode, 'value').text = '$LOCALIZE[31918]'

    for key, label_name in (('Preview', 'Art(thumb)'), ('Name', 'Label'), ('Swatch', 'Art(icon)'), ('Stops', 'Property(Theme.Stops)')):
        variable = ET.SubElement(tree, 'variable', name='ThemePicker' + key)
        ET.SubElement(variable, 'value', condition='String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),palettes)').text = '$INFO[Container(621).ListItem.' + label_name + ']'
        ET.SubElement(variable, 'value', condition='String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),multi)').text = '$INFO[Container(620).ListItem.' + label_name + ']'
        ET.SubElement(variable, 'value').text = '$INFO[Container(619).ListItem.' + label_name + ']'

    # Pre-baked 1-layer atmospheric wash for presets; live 3-lobe wash stack for Custom (Manual) mode.
    body = ET.SubElement(ET.SubElement(tree, 'include', name='ThemeBackdropTint'), 'definition')
    preset_wash = control(body, 'image', 0, 0, 1920, 1080, visible='!String.IsEqual(Skin.CurrentColourTheme,Custom)')
    ET.SubElement(preset_wash, 'texture').text = '$VAR[ThemeBackdropWash]'
    for lobe_tex, wash_color in (
        ('themes/backdrop_1.png', '$VAR[ColorWash1]'),
        ('themes/backdrop_2.png', '$VAR[ColorWash2]'),
        ('themes/backdrop_3.png', '$VAR[ColorWash3]'),
    ):
        lobe = control(body, 'image', 0, 0, 1920, 1080, visible='String.IsEqual(Skin.CurrentColourTheme,Custom)')
        ET.SubElement(lobe, 'texture', colordiffuse=wash_color).text = lobe_tex

    # Skin Settings Appearance entry
    body = ET.SubElement(ET.SubElement(tree, 'include', name='ThemeSetting'), 'definition')
    node = control(body, 'button', 0, 0, 1644, 76, label='$LOCALIZE[31900]', label2='$VAR[ThemeName]',
                   visible='String.IsEqual(Window.Property(Starlight.Settings.Section),Appearance)',
                   onfocus='SetProperty(Starlight.Settings.Help,$LOCALIZE[31905])', onclick='ActivateWindow(11108)')
    node.set('id', '720')
    ET.SubElement(node, 'include').text = 'SettingsRowStyle'

    # Skin Settings Music visualiser colour mode entry
    body = ET.SubElement(ET.SubElement(tree, 'include', name='VisualiserColourSetting'), 'definition')
    node = control(body, 'button', 0, 0, 1644, 76, label='$LOCALIZE[31916]', label2='$VAR[VisualiserColorModeLabel]',
                   visible='String.IsEqual(Window.Property(Starlight.Settings.Section),Music)',
                   onfocus='SetProperty(Starlight.Settings.Help,$LOCALIZE[31917])',
                   onclick='RunScript(script.starlight,theme.visualiser)')
    node.set('id', '721')
    ET.SubElement(node, 'include').text = 'SettingsRowStyle'

    # Theme Picker (4 tabs: Stars, Nebulae & Galaxies, Palettes, Manual)
    body = ET.SubElement(ET.SubElement(tree, 'include', name='ThemePicker'), 'definition')
    tabs_focused = 'Control.HasFocus(617) | Control.HasFocus(618) | Control.HasFocus(623) | Control.HasFocus(624)'
    _add_layered_surface(body, 196, 144, 616, 48, 'tab_capsule_base.png', 'tab_capsule.png',
                         'tab_border', '$VAR[ColorSurface]', visible=tabs_focused)

    tabs = (
        ('single', 196, 104, 617, None, '618', 619, '$LOCALIZE[31901]',
         '!String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),multi) + !String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),palettes) + !String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),manual)'),
        ('multi', 308, 232, 618, '617', '623', 620, '$LOCALIZE[31902]',
         'String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),multi)'),
        ('palettes', 548, 132, 623, '618', '624', 621, '$LOCALIZE[31906]',
         'String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),palettes)'),
        ('manual', 688, 124, 624, '623', '624', 622, '$LOCALIZE[31907]',
         'String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),manual)'),
    )
    for key, x, width, ident, left_id, right_id, down_id, label_text, active_cond in tabs:
        fill = control(body, 'image', x, 144, width, 48, visible=f'![{tabs_focused}] + [{active_cond}]')
        ET.SubElement(fill, 'texture', border='tab_border', colordiffuse='highlight').text = 'tab_fill.png'
        _add_focus_layers(body, x, 144, width, 48, 'tab_focus.png', 'tab_focus_accent.png',
                          'tab_border', visible=f'Control.HasFocus({ident})')
        node = control(body, 'button', x, 144, width, 48,
                       label=label_text, font='font_label',
                       onfocus=f'SetProperty(Starlight.Theme.Picker.Group,{key},home)',
                       onclick=f'SetFocus({down_id})',
                       ondown=str(down_id), onright=right_id)
        node.set('id', str(ident))
        ET.SubElement(node, 'include', content='HubUpNav')
        if left_id is None:
            inc = ET.SubElement(node, 'include', content='HubLeftNav')
            ET.SubElement(inc, 'param', name='fallback', value=str(ident))
        else:
            ET.SubElement(node, 'onleft').text = left_id
        ET.SubElement(node, 'texturefocus').text = ''
        ET.SubElement(node, 'texturenofocus').text = ''

    # Default focus group 616 wraps all 4 tab contents so Custom_1108 defaultcontrol=616 always resolves.
    container_group = ET.SubElement(body, 'control', type='group', id='616')

    preset_groups = (
        ('single', 619, 617,
         '!String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),multi) + !String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),palettes) + !String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),manual)'),
        ('multi', 620, 618,
         'String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),multi)'),
        ('palettes', 621, 623,
         'String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),palettes)'),
    )
    for group_key, ident, tab_id, visible_cond in preset_groups:
        node = control(container_group, 'list', 148, 240, 756, 624, orientation='vertical',
                       visible=visible_cond,
                       onright=str(ident), onup=str(tab_id), ondown=str(ident), scrolltime=180)
        node.set('id', str(ident))
        inc = ET.SubElement(node, 'include', content='HubLeftNav')
        ET.SubElement(inc, 'param', name='fallback', value=str(ident))
        for layout in ('itemlayout', 'focusedlayout'):
            row = ET.SubElement(node, layout, width='756', height='78')
            if layout == 'focusedlayout':
                frost = control(row, 'image', 48, 0, 660, 64, visible=f'!Control.HasFocus({ident})')
                ET.SubElement(frost, 'texture', border='capsule_border', colordiffuse='highlight').text = 'frost_fill.png'
                glow = control(row, 'image', 0, -48, 756, 160, visible=f'Control.HasFocus({ident})')
                ET.SubElement(glow, 'texture', border='focus_glow_border', colordiffuse='$VAR[ColorFocusGlow]').text = 'focus_glow.png'
                _add_focus_layers(row, 48, 0, 660, 64, 'focus_button.png', 'focus_button_accent.png',
                                  'focus_border', visible=f'Control.HasFocus({ident})')
            control(row, 'image', 68, 19, 108, 26, texture='$INFO[ListItem.Art(icon)]')
            label(row, 192, 0, 366, 64, '$INFO[ListItem.Label]')
            current_lbl = label(row, 562, 0, 126, 64, '$LOCALIZE[31903]', 'font_body', '$VAR[ColorMist]')
            ET.SubElement(current_lbl, 'align').text = 'right'
            ET.SubElement(current_lbl, 'visible').text = 'String.IsEqual(Skin.CurrentColourTheme,ListItem.Property(Theme.Setting))'
        content = ET.SubElement(node, 'content')
        for theme in THEMES:
            if theme['group'] != group_key:
                continue
            item = ET.SubElement(content, 'item')
            ET.SubElement(item, 'label').text = theme['name']
            ET.SubElement(item, 'thumb').text = 'themes/previews/' + theme['id'] + '.jpg'
            ET.SubElement(item, 'icon').text = 'themes/swatches/' + theme['id'] + '.png'
            ET.SubElement(item, 'property', name='Theme.Setting').text = theme['setting']
            ET.SubElement(item, 'property', name='Theme.Stops').text = '  ·  '.join('#' + s for s in theme['stops'])
            ET.SubElement(item, 'onclick').text = 'RunScript(script.starlight,theme,' + theme['name'] + ')'

    # Manual 4-stop palette editor (grouplist 622 inside group 616)
    manual_vis = 'String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),manual)'
    manual_list = control(container_group, 'grouplist', 148, 192, 756, 672, orientation='vertical',
                          itemgap=14, visible=manual_vis, onright='Action(noop)', onup='624', ondown='Action(noop)')
    manual_list.set('id', '622')
    ET.SubElement(manual_list, 'include', content='HubLeftNav')
    control(manual_list, 'group', 0, 0, 1, 34)
    manual_slots = (
        (625, 624, 626, '$LOCALIZE[31908]', '$VAR[ManualHex1]', '$VAR[ManualPreviewStop1]', 'RunScript(script.starlight,theme.edit,slot=1)'),
        (626, 625, 627, '$LOCALIZE[31909]', '$VAR[ManualHex2]', '$VAR[ManualPreviewStop2]', 'RunScript(script.starlight,theme.edit,slot=2)'),
        (627, 626, 628, '$LOCALIZE[31910]', '$VAR[ManualHex3]', '$VAR[ManualPreviewStop3]', 'RunScript(script.starlight,theme.edit,slot=3)'),
        (628, 627, 629, '$LOCALIZE[31911]', '$VAR[ManualHex4]', '$VAR[ManualPreviewStop4]', 'RunScript(script.starlight,theme.edit,slot=4)'),
    )
    for ident, up_id, down_id, title_lbl, hex_var, chip_var, action in manual_slots:
        row_group = control(manual_list, 'group', 0, 0, 756, 64)
        glow = control(row_group, 'image', 0, -48, 756, 160, visible=f'Control.HasFocus({ident})')
        ET.SubElement(glow, 'texture', border='focus_glow_border', colordiffuse='$VAR[ColorFocusGlow]').text = 'focus_glow.png'
        _add_layered_surface(row_group, 48, 0, 660, 64, 'glass_capsule_base.png', 'glass_capsule.png',
                             'capsule_border', '$VAR[ColorSurface]', visible=f'ControlGroup(622).HasFocus + !Control.HasFocus({ident})')
        _add_focus_layers(row_group, 48, 0, 660, 64, 'focus_button.png', 'focus_button_accent.png',
                          'focus_border', visible=f'Control.HasFocus({ident})')
        btn = control(row_group, 'button', 48, 0, 660, 64, label='', onclick=action,
                      onup=str(up_id), ondown=str(down_id), onright=str(ident))
        btn.set('id', str(ident))
        inc = ET.SubElement(btn, 'include', content='HubLeftNav')
        ET.SubElement(inc, 'param', name='fallback', value=str(ident))
        ET.SubElement(btn, 'texturefocus').text = ''
        ET.SubElement(btn, 'texturenofocus').text = ''
        control(row_group, 'image', 68, 14, 36, 36, texture='themes/swatch_chip.png', colordiffuse=chip_var)
        label(row_group, 124, 0, 360, 64, title_lbl)
        hex_lbl = label(row_group, 492, 0, 192, 64, hex_var, 'font_body', '$VAR[ColorMist]')
        ET.SubElement(hex_lbl, 'align').text = 'right'

    for ident, up_id, down_id, title_lbl, action, is_apply in (
        (629, 628, 630, '$LOCALIZE[31912]', 'RunScript(script.starlight,theme.copy)', False),
        (630, 629, 630, '$LOCALIZE[31913]', 'RunScript(script.starlight,theme,Custom)', True),
    ):
        row_group = control(manual_list, 'group', 0, 0, 756, 64)
        glow = control(row_group, 'image', 0, -48, 756, 160, visible=f'Control.HasFocus({ident})')
        ET.SubElement(glow, 'texture', border='focus_glow_border', colordiffuse='$VAR[ColorFocusGlow]').text = 'focus_glow.png'
        _add_layered_surface(row_group, 48, 0, 660, 64, 'glass_capsule_base.png', 'glass_capsule.png',
                             'capsule_border', '$VAR[ColorSurface]', visible=f'ControlGroup(622).HasFocus + !Control.HasFocus({ident})')
        _add_focus_layers(row_group, 48, 0, 660, 64, 'focus_button.png', 'focus_button_accent.png',
                          'focus_border', visible=f'Control.HasFocus({ident})')
        btn = control(row_group, 'button', 48, 0, 660, 64, label='', onclick=action,
                      onup=str(up_id), ondown=str(down_id), onright=str(ident))
        btn.set('id', str(ident))
        inc = ET.SubElement(btn, 'include', content='HubLeftNav')
        ET.SubElement(inc, 'param', name='fallback', value=str(ident))
        ET.SubElement(btn, 'texturefocus').text = ''
        ET.SubElement(btn, 'texturenofocus').text = ''
        label(row_group, 72, 0, 460, 64, title_lbl)
        if is_apply:
            cur = label(row_group, 552, 0, 132, 64, '$LOCALIZE[31903]', 'font_body', '$VAR[ColorMist]')
            ET.SubElement(cur, 'align').text = 'right'
            ET.SubElement(cur, 'visible').text = 'String.IsEqual(Skin.CurrentColourTheme,Custom)'

    # Right preview column for preset tabs
    preset_preview_vis = '!String.IsEqual(Window(home).Property(Starlight.Theme.Picker.Group),manual)'
    preset_preview = control(body, 'group', 936, 240, 880, 690, visible=preset_preview_vis)
    preview_img = control(preset_preview, 'image', 0, 0, 880, 495)
    ET.SubElement(preview_img, 'texture', background='true').text = '$VAR[ThemePickerPreview]'
    label(preset_preview, 0, 524, 880, 56, '$VAR[ThemePickerName]', 'font_heading')
    label(preset_preview, 0, 580, 880, 40, '$LOCALIZE[31904]', 'font_body', '$VAR[ColorMist]')
    control(preset_preview, 'image', 0, 632, 168, 36, texture='$VAR[ThemePickerSwatch]')
    label(preset_preview, 188, 632, 692, 36, '$VAR[ThemePickerStops]', 'font_body', '$VAR[ColorMist]')

    # Right live interactive preview stage for Manual tab
    manual_stage = control(body, 'group', 936, 240, 880, 690, visible=manual_vis)
    # Mini atmospheric backdrop preview box (880x495)
    stage_bg = control(manual_stage, 'image', 0, 0, 880, 495)
    ET.SubElement(stage_bg, 'texture', diffuse='feature_mask.png', colordiffuse='$VAR[ManualPreviewVoid]').text = 'background_void.png'
    for lobe_tex, wash_var in (
        ('themes/backdrop_1.png', '$VAR[ManualPreviewWash1]'),
        ('themes/backdrop_2.png', '$VAR[ManualPreviewWash2]'),
        ('themes/backdrop_3.png', '$VAR[ManualPreviewWash3]'),
    ):
        lobe = control(manual_stage, 'image', 0, 0, 880, 495)
        ET.SubElement(lobe, 'texture', diffuse='feature_mask.png', colordiffuse=wash_var).text = lobe_tex
    # Sample smoked glass panel inside preview
    _add_layered_surface(manual_stage, 56, 56, 768, 383, 'glass_panel_base.png', 'glass_panel.png',
                         'panel_border', '$VAR[ManualPreviewSurface]')
    label(manual_stage, 96, 92, 680, 50, '$LOCALIZE[31907]', 'font_heading', 'frost')
    label(manual_stage, 96, 146, 680, 36, '$LOCALIZE[31914]', 'font_body', '$VAR[ManualPreviewMist]')
    # Sample focused Focus G button + outer glow
    mglow = control(manual_stage, 'image', 48, 174, 416, 160)
    ET.SubElement(mglow, 'texture', border='focus_glow_border', colordiffuse='$VAR[ManualPreviewGlow]').text = 'focus_glow.png'
    mglass = control(manual_stage, 'image', 96, 222, 320, 64)
    ET.SubElement(mglass, 'texture', border='focus_border').text = 'focus_button.png'
    macc = control(manual_stage, 'image', 96, 222, 320, 64)
    ET.SubElement(macc, 'texture', border='focus_border', colordiffuse='$VAR[ManualPreviewAccent]').text = 'focus_button_accent.png'
    mbtn_lbl = label(manual_stage, 96, 222, 320, 64, '$LOCALIZE[31913]', 'font_label_large', 'frost')
    ET.SubElement(mbtn_lbl, 'align').text = 'center'
    # Sample toggle ON + progress bar with glowing playhead
    control(manual_stage, 'image', 464, 235, 68, 38, texture='settings/toggle_on.png', colordiffuse='$VAR[ManualPreviewAccent]')
    control(manual_stage, 'image', 96, 336, 688, 8, texture='progress_track.png', colordiffuse='highlight')
    control(manual_stage, 'image', 96, 336, 440, 8, texture='progress_gold.png', colordiffuse='$VAR[ManualPreviewAccent]')
    control(manual_stage, 'image', 524, 328, 24, 24, texture='playhead_glow.png', colordiffuse='$VAR[ManualPreviewGlow]')
    # 4 large colour stop chips below the preview card
    for idx, (chip_var, hex_var) in enumerate((
        ('$VAR[ManualPreviewStop1]', '$VAR[ManualHex1]'),
        ('$VAR[ManualPreviewStop2]', '$VAR[ManualHex2]'),
        ('$VAR[ManualPreviewStop3]', '$VAR[ManualHex3]'),
        ('$VAR[ManualPreviewStop4]', '$VAR[ManualHex4]'),
    )):
        cx = idx * 224
        control(manual_stage, 'image', cx, 536, 204, 68, texture='themes/swatch_chip.png', colordiffuse=chip_var)
        hl = label(manual_stage, cx, 616, 204, 36, hex_var, 'font_body', '$VAR[ColorMist]')
        ET.SubElement(hl, 'align').text = 'center'

    # Footer hint (adapts to preset vs manual tab)
    preset_hint = label(body, 196, 950, 1644, 64, '$LOCALIZE[31905]', 'font_body', '$VAR[ColorMist]')
    ET.SubElement(preset_hint, 'visible').text = preset_preview_vis
    manual_hint = label(body, 196, 950, 1644, 64, '$LOCALIZE[31915]', 'font_body', '$VAR[ColorMist]')
    ET.SubElement(manual_hint, 'visible').text = manual_vis

    write_xml(tree, root / '1080i/Includes_Themes.xml')


def metadata(root):
    colors_dir = root / 'colors'
    colors_dir.mkdir(parents=True, exist_ok=True)
    expected_color_files = set()
    for theme in THEMES:
        tree = ET.Element('colors')
        for name, value in colors(theme).items():
            ET.SubElement(tree, 'color', name=name).text = value
        filename = 'defaults' if theme['setting'] == 'SKINDEFAULT' else theme['name']
        expected_color_files.add(filename + '.xml')
        write_xml(tree, colors_dir / (filename + '.xml'))
    # Custom.xml provides a valid Kodi colour theme entry for Manual mode;
    # live overrides travel through Window(home).Property(Starlight.Theme.Custom.*) via $VAR[Color*].
    custom_tree = ET.Element('colors')
    for name, value in colors(THEMES[0]).items():
        ET.SubElement(custom_tree, 'color', name=name).text = value
    expected_color_files.add('Custom.xml')
    write_xml(custom_tree, colors_dir / 'Custom.xml')
    for existing in colors_dir.glob('*.xml'):
        if existing.name not in expected_color_files:
            existing.unlink()
    (root / 'resources').mkdir(parents=True, exist_ok=True)
    (root / 'resources/themes.json').write_text(json.dumps({'themes': THEMES}, indent=2) + '\n')
    includes(root)


def render_swatch(stops):
    """Draw a 4-stop rounded pill strip (120x32, 4x oversampled)."""
    scale = 4
    width, height = 120, 32
    canvas = Image.new('RGBA', (width * scale, height * scale))
    draw = ImageDraw.Draw(canvas)
    gap = 4 * scale
    seg_w = (width * scale - gap * 3) // 4
    radius = 6 * scale
    for idx, stop in enumerate(stops):
        x0 = idx * (seg_w + gap)
        x1 = x0 + seg_w - 1
        draw.rounded_rectangle((x0, 2 * scale, x1, (height - 2) * scale - 1),
                               radius=radius, fill='#' + stop, outline=(255, 255, 255, 42), width=scale)
    return canvas.resize((width, height), Image.Resampling.LANCZOS)


def build(output):
    metadata(output.parent)
    # Remove any legacy per-theme baked texture folders; keep previews, swatches, washes, and backdrops.
    themes_dir = output / 'themes'
    if themes_dir.exists():
        for entry in list(themes_dir.iterdir()):
            if entry.is_dir() and entry.name not in ('previews', 'swatches', 'washes', 'backdrops'):
                shutil.rmtree(entry)
    previews_dir = themes_dir / 'previews'
    if previews_dir.exists():
        for stale_png in previews_dir.glob('*.png'):
            stale_png.unlink()
    for stale in ('backdrop.png', 'backdrop_warm.png'):
        stale_path = themes_dir / stale
        if stale_path.is_file():
            stale_path.unlink()

    # Ensure every audited mask is pure neutral RGB + alpha.
    for name, role in MASKS.items():
        path = output / name
        if not path.is_file():
            continue
        original = Image.open(path).convert('RGBA')
        r, g, b, alpha = original.split()
        if role == 'focus_glow':
            intensity = ImageChops.lighter(ImageChops.lighter(r, g), b)
            alpha = ImageChops.multiply(alpha, intensity)
            image = Image.new('RGBA', original.size, 'white')
            image.putalpha(alpha)
            save(image, path)
        elif r.tobytes() != g.tobytes() or g.tobytes() != b.tobytes():
            luma = original.convert('L')
            image = Image.merge('RGBA', (luma, luma, luma, alpha))
            save(image, path)

    # 3 smooth radial backdrop lobes for the 4-stop atmospheric gradient wash
    lobes = (
        ('themes/backdrop_1.png', ((-35, -40, 135, 95), (25, -50, 175, 100)), (235, 165), 34),
        ('themes/backdrop_2.png', ((35, -15, 185, 115), (-10, 25, 135, 130)), (215, 150), 36),
        ('themes/backdrop_3.png', ((85, 30, 230, 150),), (235,), 36),
    )
    lobe_images = []
    for rel, boxes, fills, blur_radius in lobes:
        canvas = Image.new('RGBA', (192, 108), 'white')
        mask_img = Image.new('L', canvas.size)
        draw = ImageDraw.Draw(mask_img)
        for box, fill in zip(boxes, fills):
            draw.ellipse(box, fill=fill)
        canvas.putalpha(mask_img.filter(ImageFilter.GaussianBlur(blur_radius)))
        save(canvas, output / rel)
        lobe_images.append(canvas)

    # Pre-bake 1-layer composite washes and 1-layer opaque Settings backdrops per preset.
    fallback_blur = Image.open(ROOT / 'fanart.jpg').convert('RGBA').resize(
        (16, 9), Image.Resampling.LANCZOS).resize((480, 270), Image.Resampling.BILINEAR)
    home_shade_img = Image.open(output / 'home_shade.png').convert('RGBA')
    for theme in THEMES:
        palette = colors(theme)
        composite = Image.new('RGBA', (192, 108), (0, 0, 0, 0))
        for lobe_img, key in zip(lobe_images, ('theme_wash', 'theme_wash_2', 'theme_wash_3')):
            tinted = ImageChops.multiply(lobe_img, Image.new('RGBA', lobe_img.size, _argb_to_rgba(palette[key])))
            composite = Image.alpha_composite(composite, tinted)
        save(composite, output / 'themes/washes' / (theme['id'] + '.png'))

        void_rgba = _argb_to_rgba(palette['void'])
        dim_rgba = _argb_to_rgba(palette['art_dim'])
        settings_bg = Image.new('RGBA', (480, 270), void_rgba)
        dimmed_blur = ImageChops.multiply(fallback_blur, Image.new('RGBA', (480, 270), dim_rgba))
        settings_bg = Image.alpha_composite(settings_bg, dimmed_blur)
        settings_bg = Image.alpha_composite(settings_bg, composite.resize((480, 270), Image.Resampling.BILINEAR))
        tinted_shade = ImageChops.multiply(home_shade_img, Image.new('RGBA', (480, 270), void_rgba))
        settings_bg = Image.alpha_composite(settings_bg, tinted_shade)
        save_jpeg(settings_bg, output / 'themes/backdrops' / (theme['id'] + '.jpg'), quality=92)

    # Neutral rounded chip mask for Manual customizer colour tiles
    chip = Image.new('RGBA', (256, 256))
    ImageDraw.Draw(chip).rounded_rectangle((4, 4, 251, 251), radius=48, fill=(255, 255, 255, 255))
    save(chip.resize((64, 64), Image.Resampling.LANCZOS), output / 'themes/swatch_chip.png')

    for theme in THEMES:
        save(render_swatch(theme['stops']), output / 'themes/swatches' / (theme['id'] + '.png'))

    from render_home import HomePreview
    from build_branding import horizon

    def preview_art(theme, index):
        s1, s2, s3, s4 = (tuple(bytes.fromhex(s)) for s in theme['stops'])
        tint = tuple(bytes.fromhex(theme['roles']['backdrop_tint']))
        accent = tuple(bytes.fromhex(theme['roles']['accent']))
        glow = tuple(bytes.fromhex(theme['roles']['focus_glow']))
        canvas = Image.new('RGBA', (640, 360), (*tuple(bytes.fromhex(theme['roles']['void'])), 255))
        lobe = Image.new('RGBA', (640, 360))
        draw = ImageDraw.Draw(lobe)
        shifts = [
            ((220, -60, 680, 340), (20, 140, 440, 410), (340, 160, 680, 420)),
            ((-40, -80, 460, 320), (220, 80, 640, 420), (-60, 160, 340, 400)),
            ((120, -40, 620, 360), (-40, 120, 380, 380), (300, -40, 660, 280)),
            ((280, 20, 680, 380), (-60, -40, 420, 300), (140, 150, 560, 410)),
            ((60, -80, 560, 280), (180, 140, 640, 420), (-40, 80, 320, 380)),
        ]
        box1, box2, box3 = shifts[index % len(shifts)]
        c1 = tuple(min(255, round(v * 1.45)) for v in tint)
        c2 = s2 if theme['group'] == 'palettes' else accent
        c3 = glow if index % 2 else accent
        draw.ellipse(box1, fill=(*c1, 115))
        draw.ellipse(box2, fill=(*c2, 58))
        draw.ellipse(box3, fill=(*c3, 48))
        canvas = Image.alpha_composite(canvas, lobe.filter(ImageFilter.GaussianBlur(72)))
        if index == 0:
            mark = horizon((360, 360), 66, neutral=True)
            tinted = ImageChops.multiply(mark, Image.new('RGBA', mark.size, (*accent, 255)))
            canvas.alpha_composite(tinted, (275, 0))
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
        save_jpeg(preview.canvas.resize((800, 450), Image.Resampling.LANCZOS),
                  output / 'themes/previews' / (theme['id'] + '.jpg'), quality=90)
    added = sum(path.stat().st_size for path in (output / 'themes').rglob('*') if path.is_file())
    print(f'Themes: {len(THEMES)} presets + Custom, {len(MASKS)} masks, {added} theme asset bytes')
