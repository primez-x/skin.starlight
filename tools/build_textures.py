#!/usr/bin/env python3
"""Render foundation PNGs with Pillow. Geometry comes from Includes_Constants.xml."""
import argparse
import math
from pathlib import Path
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageDraw, ImageFilter
from build_branding import horizon, rasterize
from textures_library import build_library_textures

ROOT = Path(__file__).resolve().parents[1]
SCALE = 4
WHITE = (255, 255, 255)
FROST = (244, 247, 251)
CONSTANTS = {node.get('name'): int(node.text) for node in
             ET.parse(ROOT / '1080i/Includes_Constants.xml').iter('constant')}


def rgba(rgb, alpha):
    return (*rgb, round(alpha * 255))


def mask(size, radius, inset=0):
    canvas = Image.new('L', (size[0] * SCALE, size[1] * SCALE))
    ImageDraw.Draw(canvas).rounded_rectangle(
        (inset * SCALE, inset * SCALE,
         (size[0] - inset) * SCALE - 1, (size[1] - inset) * SCALE - 1),
        radius=max(0, radius - inset) * SCALE, fill=255)
    return canvas


def gradient(size, stops):
    canvas = Image.new('RGBA', (size[0] * SCALE, size[1] * SCALE))
    draw = ImageDraw.Draw(canvas)
    for y in range(canvas.height):
        pos = y / (canvas.height - 1)
        left, right = next((a, b) for a, b in zip(stops, stops[1:]) if a[0] <= pos <= b[0])
        blend = (pos - left[0]) / (right[0] - left[0])
        color = tuple(round(a + (b - a) * blend) for a, b in zip(left[1], right[1]))
        draw.line((0, y, canvas.width, y), fill=color)
    return canvas


def glass_base(size, radius, opacity=.42):
    """Pure white rounded fill at target glass opacity for runtime ColorSurface tinting."""
    canvas = Image.new('RGBA', (size[0] * SCALE, size[1] * SCALE), rgba(WHITE, opacity))
    canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'), mask(size, radius)))
    return canvas.resize(size, Image.Resampling.LANCZOS)


def glass_sheen(size, radius):
    """Theme-neutral specular sheen, 1px hairline and curved top highlight rim."""
    canvas = gradient(size, [(0, rgba(WHITE, .12)), (1, rgba(WHITE, .04))])
    shape = mask(size, radius)
    canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'), shape))
    edge = ImageChops.subtract(shape, mask(size, radius, 1))
    rim = Image.new('RGBA', canvas.size, (255, 255, 255, 0))
    rim.putalpha(edge.point(lambda a: round(a * .09)))
    canvas = Image.alpha_composite(canvas, rim)
    band = ImageChops.subtract(shape, mask(size, radius, 1))
    top_rim = Image.new('RGBA', canvas.size)
    ImageDraw.Draw(top_rim).rectangle((0, 0, top_rim.width, round(radius * SCALE)), fill=rgba(WHITE, .32))
    top_rim.putalpha(ImageChops.multiply(top_rim.getchannel('A'), band))
    canvas = Image.alpha_composite(canvas, top_rim)
    return canvas.resize(size, Image.Resampling.LANCZOS)


def glass_btn_mask(size, radius, opacity=.60):
    """Single-slot pure white capsule mask for native button texturenofocus + ColorGlassBtn."""
    canvas = Image.new('RGBA', (size[0] * SCALE, size[1] * SCALE), rgba(WHITE, opacity))
    canvas = Image.alpha_composite(canvas, gradient(size, [
        (0, rgba(WHITE, .24)), (1, rgba(WHITE, .06))]))
    shape = mask(size, radius)
    canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'), shape))
    band = ImageChops.subtract(shape, mask(size, radius, 1))
    rim = Image.new('RGBA', canvas.size)
    ImageDraw.Draw(rim).rectangle((0, 0, rim.width, rim.height), fill=rgba(WHITE, .22))
    ImageDraw.Draw(rim).rectangle((0, 0, rim.width, round(radius * SCALE)), fill=rgba(WHITE, .56))
    rim.putalpha(ImageChops.multiply(rim.getchannel('A'), band))
    canvas = Image.alpha_composite(canvas, rim)
    return canvas.resize(size, Image.Resampling.LANCZOS)


def focus_glass(size, radius):
    """Focus G neutral smoked glass body, top specular sheen and crisp white top rim."""
    canvas = Image.new('RGBA', (size[0] * SCALE, size[1] * SCALE), rgba((12, 12, 14), .38))
    canvas = Image.alpha_composite(canvas, gradient(size, [
        (0, rgba(WHITE, .32)), (.65, rgba(WHITE, .12)), (1, rgba(WHITE, .02))]))
    shape = mask(size, radius)
    canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'), shape))
    edge = ImageChops.subtract(shape, mask(size, radius, 1))
    rim = Image.new('RGBA', canvas.size, (255, 255, 255, 0))
    rim.putalpha(edge.point(lambda a: round(a * .22)))
    canvas = Image.alpha_composite(canvas, rim)
    band = ImageChops.subtract(shape, mask(size, radius, 1.5))
    top_rim = Image.new('RGBA', canvas.size)
    ImageDraw.Draw(top_rim).rectangle((0, 0, top_rim.width, round(radius * SCALE)), fill=rgba(WHITE, .82))
    top_rim.putalpha(ImageChops.multiply(top_rim.getchannel('A'), band))
    canvas = Image.alpha_composite(canvas, top_rim)
    return canvas.resize(size, Image.Resampling.LANCZOS)


def focus_accent(size, radius):
    """Focus G pure white lower glow and curved bottom rim for runtime ColorAccent tinting."""
    canvas = gradient(size, [(0, rgba(WHITE, 0)), (.55, rgba(WHITE, 0)), (1, rgba(WHITE, .28))])
    shape = mask(size, radius)
    canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'), shape))
    band = ImageChops.subtract(shape, mask(size, radius, 1.5))
    bottom_rim = Image.new('RGBA', canvas.size)
    ImageDraw.Draw(bottom_rim).rectangle((0, (size[1] - radius) * SCALE, bottom_rim.width, bottom_rim.height),
                                         fill=rgba(WHITE, .92))
    bottom_rim.putalpha(ImageChops.multiply(bottom_rim.getchannel('A'), band))
    canvas = Image.alpha_composite(canvas, bottom_rim)
    return canvas.resize(size, Image.Resampling.LANCZOS)


def focus_btn_mask(size, radius):
    """Single-slot smoked Focus G mask: quiet translucent interior with crisp glowing accent border."""
    canvas = gradient(size, [
        (0, rgba(WHITE, .15)), (.55, rgba(WHITE, .08)), (1, rgba(WHITE, .20))])
    shape = mask(size, radius)
    canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'), shape))
    band = ImageChops.subtract(shape, mask(size, radius, 1.5))
    rim = Image.new('RGBA', canvas.size)
    draw = ImageDraw.Draw(rim)
    draw.rectangle((0, 0, rim.width, rim.height), fill=rgba(WHITE, .30))
    draw.rectangle((0, 0, rim.width, round(radius * SCALE)), fill=rgba(WHITE, .86))
    draw.rectangle((0, (size[1] - radius) * SCALE, rim.width, rim.height), fill=rgba(WHITE, .94))
    rim.putalpha(ImageChops.multiply(rim.getchannel('A'), band))
    canvas = Image.alpha_composite(canvas, rim)
    return canvas.resize(size, Image.Resampling.LANCZOS)


def surface(size, radius, focus=False, selected=False, opacity=.42):
    """Selected frost fill or focus glass helper retained for library texture builder."""
    if selected:
        canvas = Image.new('RGBA', (size[0] * SCALE, size[1] * SCALE), rgba(WHITE, .16))
        shape = mask(size, radius)
        canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'), shape))
        edge = ImageChops.subtract(shape, mask(size, radius, 1))
        rim = Image.new('RGBA', canvas.size, (255, 255, 255, 0))
        rim.putalpha(edge.point(lambda a: round(a * .16)))
        canvas = Image.alpha_composite(canvas, rim)
        return canvas.resize(size, Image.Resampling.LANCZOS)
    if focus:
        return focus_glass(size, radius)
    return glass_sheen(size, radius)


def card_focus(size, radius):
    """Rim-only white upper frame for image cards (zero interior wash, zero warm tint)."""
    canvas = focus_glass(size, radius)
    inner = mask(size, radius, 2).resize(canvas.size)
    zero = Image.new('L', canvas.size, 0)
    canvas.putalpha(Image.composite(zero, canvas.getchannel('A'), inner))
    return canvas


def card_focus_accent(size, radius):
    """Rim-only pure white lower rim for image cards, tinted at runtime by ColorAccent."""
    canvas = focus_accent(size, radius)
    inner = mask(size, radius, 2).resize(canvas.size)
    zero = Image.new('L', canvas.size, 0)
    canvas.putalpha(Image.composite(zero, canvas.getchannel('A'), inner))
    return canvas


def card_focus_mask(size, radius):
    """Single-slot pure white rim frame for native card buttons + ColorFocusBtn."""
    canvas = focus_btn_mask(size, radius)
    inner = mask(size, radius, 2).resize(canvas.size)
    zero = Image.new('L', canvas.size, 0)
    canvas.putalpha(Image.composite(zero, canvas.getchannel('A'), inner))
    return canvas


def glow(size, radius):
    padding = CONSTANTS['glow_padding']
    full = (size[0] + padding * 2, size[1] + padding * 2)
    silhouette = Image.new('L', (full[0] * SCALE, full[1] * SCALE))
    silhouette.paste(mask(size, radius), (padding * SCALE, (padding + 14) * SCALE))
    silhouette = silhouette.filter(ImageFilter.GaussianBlur(16 * SCALE))
    cutout = Image.new('L', silhouette.size)
    cutout.paste(mask(size, radius), (padding * SCALE, padding * SCALE))
    silhouette = ImageChops.subtract(silhouette, cutout).point(lambda a: round(a * .7))
    canvas = Image.new('RGBA', silhouette.size, (*WHITE, 0))
    canvas.putalpha(silhouette)
    return canvas.resize(full, Image.Resampling.LANCZOS)


def point_sprite(twinkle=False):
    size = 64
    canvas = Image.new('RGBA', (size * SCALE, size * SCALE))
    halo = Image.new('RGBA', canvas.size)
    draw = ImageDraw.Draw(halo)
    draw.ellipse((20 * SCALE, 20 * SCALE, 44 * SCALE, 44 * SCALE), fill=rgba(WHITE, .65))
    canvas = Image.alpha_composite(canvas, halo.filter(ImageFilter.GaussianBlur(7 * SCALE)))
    draw = ImageDraw.Draw(canvas)
    if twinkle:
        points = [(32, 12), (34, 29), (48, 32), (34, 34), (32, 52), (30, 34), (16, 32), (30, 29)]
        draw.polygon([(x * SCALE, y * SCALE) for x, y in points], fill=rgba(WHITE, .95))
    else:
        draw.ellipse((28 * SCALE, 28 * SCALE, 36 * SCALE, 36 * SCALE), fill=(255, 255, 255, 255))
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def busy_frame(frame, orbit=True):
    size = 96
    canvas = horizon((size * SCALE, size * SCALE), 13 * SCALE, neutral=True).copy()
    if orbit:
        angle = 2 * math.pi * frame / 24
        x, y = 48 + 20 * math.cos(angle), 48 + 23 * math.sin(angle)
        point = point_sprite().resize((40 * SCALE, 40 * SCALE), Image.Resampling.LANCZOS)
        canvas.alpha_composite(point, (round((x - 20) * SCALE), round((y - 20) * SCALE)))
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


ICON_PATHS = {
    'search': '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',
    'home': '<path d="m3 10 9-7 9 7M5 9v12h5v-7h4v7h5V9"/>',
    'movies': '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4m-4 6h4m10-6h4m-4 6h4"/>',
    'tv': '<rect x="3" y="5" width="18" height="13" rx="2"/><path d="M8 22h8m-4-4v4"/>',
    'music': '<path d="M9 18V5l11-2v13M9 9l11-2"/><ellipse cx="6" cy="18" rx="3" ry="2.5"/><ellipse cx="17" cy="16" rx="3" ry="2.5"/>',
    'discover': '<circle cx="12" cy="12" r="9"/><path d="m16 8-2.5 5.5L8 16l2.5-5.5Z"/>',
    'settings': '<circle cx="12" cy="12" r="3.3"/><path d="m10 2-.6 3-2 .9-2.7-1.1-2 3.5L5 10v3l-2.3 1.7 2 3.5 2.7-1.1 2 .9.6 3h4l.6-3 2-.9 2.7 1.1 2-3.5L19 13v-3l2.3-1.7-2-3.5-2.7 1.1-2-.9L14 2Z"/>',
    'play': '<path d="m7 4 13 8-13 8Z" fill="#ffffff" stroke="none"/>',
    'restart': '<path d="M4 9a8 8 0 1 1 0 6M4 3v6h6"/>',
    'watched': '<circle cx="12" cy="12" r="9"/><path d="m7 12 3 3 7-7"/>',
    'check': '<path d="m5 12 4 4L19 6"/>',
    'more': '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    'shuffle': '<path d="m16 3 5 0v5M3 21 21 3M21 16v5h-5M14 14l7 7M3 3l6 6"/>',
    'speaker': '<path d="M3 9v6h4l5 4V5L7 9ZM16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12"/>',
    'muted': '<path d="M3 9v6h4l5 4V5L7 9ZM16 9l6 6M22 9l-6 6"/>',
    'notification': '<path d="M6 8a6 6 0 0 1 12 0c0 6 3 9 3 9H3s3-3 3-9M10 21h4"/>',
    'warning': '<path d="m12 3 10 18H2ZM12 9v5M12 17v.5"/>',
    'error': '<circle cx="12" cy="12" r="9"/><path d="m8 8 8 8M16 8l-8 8"/>',
    'media': '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18"/>',
    'library': '<path d="M4 19V5h4v14ZM10 19V5h4v14ZM16 19 18 5l4 .5L20 19Z"/>',
    'services': '<path d="M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19.5" r="1"/>',
    'interface': '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
    'addons': '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M17.5 14v7M14 17.5h7"/>',
    'profiles': '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    'files': '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
    'filter': '<path d="M4 6h16M7 12h10M10 18h4"/>',
    'sort': '<path d="M8 18V6M4 10l4-4 4 4M16 6v12M12 14l4 4 4-4"/>',
    'view_grid': '<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/>',
}


def icon_svg(name):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
            'width="48" height="48" fill="none" stroke="#ffffff" stroke-width="1.7" '
            'stroke-linecap="round" stroke-linejoin="round">' + ICON_PATHS[name] + '</svg>')


def backdrop_shade():
    canvas = Image.new('RGBA', (480, 270))
    pixels = canvas.load()
    for y in range(270):
        ny = y / 269
        bottom = .80 * max(0, (ny - .54) / .46)
        for x in range(480):
            nx = x / 479
            if nx <= .45:
                left = .58 - .36 * (nx / .45)
            else:
                left = .22 * max(0, 1 - (nx - .45) / .27)
            pixels[x, y] = (255, 255, 255, round((1 - (1 - left) * (1 - bottom)) * 255))
    return canvas


def player_shade():
    canvas = Image.new('RGBA', (480, 270))
    pixels = canvas.load()
    for y in range(270):
        ny = y / 269
        for x in range(480):
            nx = x / 479
            dist = math.hypot((nx - .5) / .72, (ny - .42) / .72)
            edge = min(.38, .08 + .30 * min(1, dist * dist))
            bottom = .42 * max(0, (ny - .60) / .40)
            pixels[x, y] = (255, 255, 255, round((1 - (1 - edge) * (1 - bottom)) * 255))
    return canvas


def art_falloff():
    canvas = Image.new('RGBA', (500, 300), (255, 255, 255, 0))
    pixels = canvas.load()
    for y in range(300):
        for x in range(500):
            radius = math.hypot((x / 500 - .72) / .62, (y / 300 - .28) / .70)
            pixels[x, y] = (255, 255, 255, round(255 * min(1, max(0, (1 - radius) / .55))))
    return canvas


def feature_focus():
    return card_focus((104, 104), 26)


def feature_shade():
    size = (880, 495)
    canvas = Image.new('RGBA', size)
    pixels = canvas.load()
    for y in range(size[1]):
        pos = y / (size[1] - 1)
        bottom = .9 - .35 * pos / .35 if pos <= .35 else .55 * max(0, (.62 - pos) / .27)
        for x in range(size[0]):
            left = .5 * max(0, 1 - x / ((size[0] - 1) * .55))
            pixels[x, size[1] - 1 - y] = (255, 255, 255, round((1 - (1 - left) * (1 - bottom)) * 255))
    shape = mask(size, 26).resize(size, Image.Resampling.LANCZOS)
    canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'), shape))
    return canvas


def person_art(rim=False):
    size = 396 if rim else 300
    canvas = Image.new('RGBA', (size * SCALE, size * SCALE))
    draw = ImageDraw.Draw(canvas)
    if rim:
        halo = Image.new('RGBA', canvas.size)
        ImageDraw.Draw(halo).ellipse((48 * SCALE, 48 * SCALE, 348 * SCALE, 348 * SCALE),
                                     outline=rgba(WHITE, .5), width=8 * SCALE)
        canvas = halo.filter(ImageFilter.GaussianBlur(18 * SCALE))
        ImageDraw.Draw(canvas).ellipse((48 * SCALE, 48 * SCALE, 348 * SCALE, 348 * SCALE),
                                       outline=rgba(WHITE, .55), width=2 * SCALE)
    else:
        draw.ellipse((0, 0, size * SCALE - 1, size * SCALE - 1), fill=(18, 18, 20, 255))
        draw.ellipse((105 * SCALE, 60 * SCALE, 195 * SCALE, 150 * SCALE), fill=rgba(FROST, .3))
        draw.ellipse((55 * SCALE, 170 * SCALE, 245 * SCALE, 360 * SCALE), fill=rgba(FROST, .3))
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def corner_shade():
    size = (200, 70)
    canvas = Image.new('RGBA', size)
    for y in range(size[1]):
        for x in range(size[0]):
            alpha = max(0, 1 - math.hypot(x / size[0], y / size[1])) * .8
            canvas.putpixel((x, y), (255, 255, 255, round(255 * alpha)))
    pad = CONSTANTS['card_border'] * 2
    corner = mask((size[0] + pad, size[1] + pad), CONSTANTS['card_border']).crop(
        (0, 0, size[0] * SCALE, size[1] * SCALE)).resize(size, Image.Resampling.LANCZOS)
    canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'), corner))
    return canvas


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    textures = {
        'glass_panel.png': glass_sheen((96, 96), CONSTANTS['panel_border']),
        'glass_panel_base.png': glass_base((96, 96), CONSTANTS['panel_border'], opacity=.88),
        'glass_tile.png': glass_sheen((96, 96), CONSTANTS['panel_border']),
        'glass_tile_base.png': glass_base((96, 96), CONSTANTS['panel_border'], opacity=.42),
        'glass_capsule.png': glass_sheen((132, 64), CONSTANTS['capsule_border']),
        'glass_capsule_base.png': glass_base((132, 64), CONSTANTS['capsule_border'], opacity=.42),
        'glass_capsule_mask.png': glass_btn_mask((132, 64), CONSTANTS['capsule_border']),
        'glass_rail.png': glass_sheen((136, 136), 34),
        'glass_rail_base.png': glass_base((136, 136), 34, opacity=.46),
        'tab_capsule.png': glass_sheen((96, 48), 22),
        'tab_capsule_base.png': glass_base((96, 48), 22, opacity=.42),
        'player/transport_capsule.png': glass_sheen((180, 90), CONSTANTS['transport_border']),
        'player/transport_capsule_base.png': glass_base((180, 90), CONSTANTS['transport_border'], opacity=.42),
        'player/next_pill.png': glass_sheen((160, 80), CONSTANTS['next_pill_border']),
        'player/next_pill_base.png': glass_base((160, 80), CONSTANTS['next_pill_border'], opacity=.42),
        'focus_button.png': focus_glass((132, 64), CONSTANTS['focus_border']),
        'focus_button_accent.png': focus_accent((132, 64), CONSTANTS['focus_border']),
        'focus_button_mask.png': focus_btn_mask((132, 64), CONSTANTS['focus_border']),
        'tab_focus.png': focus_glass((96, 48), 22),
        'tab_focus_accent.png': focus_accent((96, 48), 22),
        'tab_focus_mask.png': focus_btn_mask((96, 48), 22),
        'player/focus_circle.png': focus_glass((68, 68), 34),
        'player/focus_circle_accent.png': focus_accent((68, 68), 34),
        'player/focus_circle_glow.png': glow((68, 68), 34),
        'play_capsule.png': focus_glass((132, 50), 25),
        'play_capsule_accent.png': focus_accent((132, 50), 25),
        'tab_fill.png': surface((96, 48), 22, selected=True),
        'focus_glow.png': glow((132, 64), CONSTANTS['focus_border']),
        'focus_card.png': card_focus((68, 68), CONSTANTS['card_border']),
        'focus_card_accent.png': card_focus_accent((68, 68), CONSTANTS['card_border']),
        'focus_card_mask.png': card_focus_mask((68, 68), CONSTANTS['card_border']),
        'focus_card_glow.png': glow((68, 68), CONSTANTS['card_border']),
        'focus_feature.png': feature_focus(),
        'focus_feature_accent.png': card_focus_accent((104, 104), 26),
        'focus_feature_glow.png': glow((104, 104), 26),
        'frost_fill.png': surface((132, 64), CONSTANTS['capsule_border'], selected=True),
        'playhead_glow.png': point_sprite(),
        'progress_playhead.png': point_sprite().crop((16, 16, 48, 48)).resize((8, 8), Image.Resampling.LANCZOS),
        'star_soft.png': point_sprite(),
        'star_twinkle.png': point_sprite(twinkle=True),
        'background_void.png': Image.new('RGBA', (1, 1), (255, 255, 255, 255)),
        'dim_soft.png': Image.new('RGBA', (1, 1), (0, 0, 0, 89)),
        'dim_modal.png': Image.new('RGBA', (1, 1), (0, 0, 0, 153)),
        'home_shade.png': backdrop_shade(),
        'player_shade.png': player_shade(),
        'art_falloff.png': art_falloff(),
        'card_shade.png': gradient((220, 124), [(0, (255, 255, 255, 0)), (.38, (255, 255, 255, 0)),
                                                (.65, (255, 255, 255, 140)), (1, (255, 255, 255, 230))]).resize((220, 124)),
        'feature_shade.png': feature_shade(),
        'feature_mask.png': Image.new('RGBA', (880, 495), (255, 255, 255, 255)),
        'landing_glint.png': point_sprite(twinkle=True).resize((96, 16)),
        'person_rim.png': person_art(rim=True),
        'person_placeholder.png': person_art(),
        'status_corner.png': corner_shade(),
        'keyboard_fade.png': gradient((4, 270), [(0, (255, 255, 255, 0)), (.4, (255, 255, 255, 51)),
                                                  (.62, (255, 255, 255, 191)), (1, (255, 255, 255, 220))]).resize((4, 270)),
        'sweep.png': point_sprite().resize((480, 8)),
        'keyboard_done.png': Image.new('RGBA', (132, 68), (255, 255, 255, 255)),
        'busy_horizon.png': busy_frame(0, orbit=False),
    }
    textures['feature_mask.png'].putalpha(mask((880, 495), 26).resize((880, 495)))
    textures['keyboard_done.png'].putalpha(mask((132, 68), 28).resize((132, 68)))
    for name, size in [('landscape', (335, 189)), ('poster', (160, 240)), ('wide', (416, 232)), ('square', (230, 230))]:
        shape = Image.new('RGBA', size, (255, 255, 255, 255))
        shape.putalpha(mask(size, 16).resize(size, Image.Resampling.LANCZOS))
        textures['home_' + name + '_mask.png'] = shape
    for name in ICON_PATHS:
        textures['icons/' + name + '.png'] = rasterize(icon_svg(name), 96, 96).resize((48, 48), Image.Resampling.LANCZOS)
    for kind, icon in [('Info', 'notification'), ('Warning', 'warning'), ('Error', 'error')]:
        textures['DefaultIcon' + kind + '.png'] = textures['icons/' + icon + '.png'].copy()
    for name, size, radius, color in [
            ('card_mask.png', (68, 68), CONSTANTS['card_border'], (255, 255, 255, 255)),
            ('circle_mask.png', (128, 128), 64, (255, 255, 255, 255)),
            ('player/next_art_mask.png', (60, 60), 14, (255, 255, 255, 255)),
            ('progress_track.png', (132, 8), CONSTANTS['progress_border'], rgba(WHITE, .16)),
            ('progress_frost.png', (132, 8), CONSTANTS['progress_border'], (*WHITE, 255)),
            ('progress_gold.png', (132, 8), CONSTANTS['progress_border'], (*WHITE, 255))]:
        canvas = Image.new('RGBA', (size[0] * SCALE, size[1] * SCALE), color)
        canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'), mask(size, radius)))
        textures[name] = canvas.resize(size, Image.Resampling.LANCZOS)
    for name in ('void', 'frost', 'mist', 'gold'):
        canvas = Image.new('RGBA', (128 * SCALE, 128 * SCALE), (*WHITE, 255))
        canvas.putalpha(mask((128, 128), 64))
        textures[f'palette_{name}.png'] = canvas.resize((128, 128), Image.Resampling.LANCZOS)
    card = gradient((300, 168), [(0, (22, 22, 24, 255)), (1, (6, 6, 8, 255))])
    emblem = busy_frame(0).resize((144 * SCALE, 144 * SCALE), Image.Resampling.LANCZOS)
    card.alpha_composite(emblem, (78 * SCALE, 12 * SCALE))
    card.putalpha(mask((300, 168), CONSTANTS['card_border']))
    textures['card_demo.png'] = card.resize((300, 168), Image.Resampling.LANCZOS)
    for frame in range(24):
        textures[f'busy/frame_{frame:02d}.png'] = busy_frame(frame)
    textures.update(__import__('textures_player').player_textures())
    build_library_textures(textures, mask, surface, glow, card_focus, focus_accent, card_focus_accent)
    for name, texture in sorted(textures.items()):
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        texture.save(target, format='PNG', optimize=False, compress_level=9)
    __import__('textures_settings').build(output)
    __import__('textures_themes').build(output)
    print(f'Rendered {len(textures)} PNGs to {output}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'media')
    build(parser.parse_args().output)
