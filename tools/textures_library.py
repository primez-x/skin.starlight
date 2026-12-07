"""Create library masks at final card sizes and round person focus surfaces."""
from PIL import Image


def build_library_textures(textures, mask, surface, glow, card_focus=None, focus_accent=None, card_focus_accent=None, lift_glow=None):
    sizes = {'square': (230, 230), 'landscape': (380, 214),
             'poster': (189, 283), 'circle': (210, 210),
             'board': (520, 293), 'expanded': (736, 312),
             'row-landscape': (416, 232), 'row-board': (488, 275),
             'row-poster': (216, 312), 'search': (240, 240),
             'search-poster': (160, 240), 'list-thumb': (96, 54),
             'list-album': (56, 56), 'list-expanded': (284, 160),
             'list-large': (336, 189), 'preview-poster': (430, 645),
             'preview-album': (430, 430)}
    for name, size in sizes.items():
        radius = 105 if name == 'circle' else 8 if name.startswith('list-') else 16
        image = Image.new('RGBA', size, (255, 255, 255, 255))
        image.putalpha(mask(size, radius).resize(size, Image.Resampling.LANCZOS))
        textures[f'library/{name}_mask.png'] = image
    textures['library/key_focus.png'] = surface((46, 46), 23, focus=True)
    if focus_accent:
        textures['library/key_focus_accent.png'] = focus_accent((46, 46), 23)
    textures['library/key_fill.png'] = surface((46, 46), 23, selected=True)
    textures['library/key_glow.png'] = glow((46, 46), 23)
    circle_focus = card_focus((210, 210), 105) if card_focus else surface((210, 210), 105, focus=True)
    textures['library/circle_focus.png'] = circle_focus
    if card_focus_accent:
        textures['library/circle_focus_accent.png'] = card_focus_accent((210, 210), 105)
    textures['library/circle_glow.png'] = glow((210, 210), 105)
    if lift_glow:
        textures['library/circle_lift_glow.png'] = lift_glow(
            (210, 210), 105, y_shift=-6, blur=15, strength=.68, ramp_start=234, ramp_end=258)
