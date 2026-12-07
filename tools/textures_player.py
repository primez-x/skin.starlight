"""Original player textures. No spectrum simulation ships in the skin."""
import math
from PIL import Image, ImageDraw, ImageFilter
from build_branding import rasterize


def player_textures():
    textures = {}
    size, scale = 600, 3
    ring = Image.new('RGBA', (size * scale, size * scale))
    draw = ImageDraw.Draw(ring)
    for n in range(160):
        angle = n * math.tau / 160
        x, y = 300 + 192 * math.cos(angle), 300 + 192 * math.sin(angle)
        draw.ellipse(((x - 1.7) * scale, (y - 1.7) * scale, (x + 1.7) * scale, (y + 1.7) * scale),
                     fill=(255, 255, 255, 140))
    textures['player/dotted_ring.png'] = ring.resize((size, size), Image.Resampling.LANCZOS)
    halo = Image.new('RGBA', (600, 600))
    ImageDraw.Draw(halo).ellipse((125, 125, 475, 475), outline=(255, 255, 255, 60), width=12)
    textures['player/halo.png'] = halo.filter(ImageFilter.GaussianBlur(22)).resize((150, 150), Image.Resampling.LANCZOS)
    rim = Image.new('RGBA', (972, 972))
    ImageDraw.Draw(rim).ellipse((3, 3, 968, 968), outline=(255, 255, 255, 155), width=5)
    textures['player/cover_rim.png'] = rim.resize((324, 324), Image.Resampling.LANCZOS)
    shade = Image.new('RGBA', (4, 270))
    for y in range(270):
        top_t = max(0.0, 1.0 - y / 74.0)
        bot_t = max(0.0, (y - 152.0) / 118.0)
        alpha = max(0.78 * top_t * top_t * (3.0 - 2.0 * top_t),
                    0.94 * bot_t * bot_t * (3.0 - 2.0 * bot_t))
        ImageDraw.Draw(shade).line((0, y, 4, y), fill=(255, 255, 255, round(255 * alpha)))
    textures['player/video_shade.png'] = shade
    paths = {
        'pause': '<path d="M8 5v14M16 5v14" stroke-width="4"/>',
        'stop': '<rect x="5" y="5" width="14" height="14" rx="3"/>',
        'previous': '<path d="M19 20 9 12l10-8ZM5 19V5"/>',
        'next': '<path d="m5 4 10 8-10 8ZM19 5v14"/>',
        'repeat': '<path d="m17 2 4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4M21 13v2a3 3 0 0 1-3 3H3"/>',
        'repeat_one': '<path d="m17 2 4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4M21 13v2a3 3 0 0 1-3 3H3M11 10l2-1v6"/>',
        'heart': '<path d="M12 20S3 15 3 9a5 5 0 0 1 9-3 5 5 0 0 1 9 3c0 6-9 11-9 11Z"/>',
        'heart_filled': '<path d="M12 20S3 15 3 9a5 5 0 0 1 9-3 5 5 0 0 1 9 3c0 6-9 11-9 11Z" fill="#ffffff"/>',
        'down': '<path d="m6 9 6 6 6-6"/>',
        'rewind': '<path d="M4 9a8 8 0 1 1 0 6M4 3v6h6"/>',
        'forward': '<path d="M20 9a8 8 0 1 0 0 6M20 3v6h-6"/>',
        'subtitles': '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M7 12h4m2 0h4M7 16h10"/>',
        'chapters': '<path d="M4 6h16M4 12h16M4 18h10"/>',
        'video_settings': '<path d="M4 7h6m4 0h6M4 12h10m4 0h2M4 17h4m4 0h8"/><circle cx="12" cy="7" r="2"/><circle cx="16" cy="12" r="2"/><circle cx="10" cy="17" r="2"/>',
        'info': '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><circle cx="12" cy="8" r=".7" fill="#ffffff"/>',
        'album': '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/>',
        'playlist': '<path d="M3 6h12M3 12h12M3 18h7M18 13v8M14 17h8"/>',
        'radio': '<circle cx="12" cy="12" r="2"/><path d="M8 16a6 6 0 0 1 0-8m8 0a6 6 0 0 1 0 8M5 19a10 10 0 0 1 0-14m14 0a10 10 0 0 1 0 14"/>',
        'artist': '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
        'follow': '<circle cx="10" cy="8" r="4"/><path d="M2 21a8 8 0 0 1 13-6M19 14v6M16 17h6"/>',
    }
    for name, path in paths.items():
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="48" height="48" fill="none" stroke="#ffffff" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' + path + '</svg>'
        textures['player/' + name + '.png'] = rasterize(svg, 96, 96).resize((48, 48), Image.Resampling.LANCZOS)
    album_icon = Image.new('RGBA', (320, 320), (12, 14, 19, 255))
    # Rasterize the placeholder glyph at its drawn size; enlarging the 48 px icon blurred it.
    disc = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="320" height="320" fill="none" '
            'stroke="#ffffff" stroke-width="1.15" stroke-linecap="round">'
            '<circle cx="12" cy="12" r="9.4"/><circle cx="12" cy="12" r="2.6"/>'
            '<circle cx="12" cy="12" r="6.9" stroke-opacity=".28" stroke-width=".45"/>'
            '<circle cx="12" cy="12" r="5.2" stroke-opacity=".2" stroke-width=".45"/></svg>')
    icon = rasterize(disc, 320, 320).resize((160, 160), Image.Resampling.LANCZOS)
    mist_icon = Image.new('RGBA', icon.size, (180, 190, 204, 255))
    mist_icon.putalpha(icon.getchannel('A'))
    album_icon.alpha_composite(mist_icon, (80, 80))
    textures['player/album_placeholder.png'] = album_icon
    # Neutral white icon on a clear field. PlayerArt tints the icon with ColorMist when no cover exists.
    neutral_icon = Image.new('RGBA', (320, 320), (255, 255, 255, 0))
    neutral_icon.alpha_composite(icon, (80, 80))
    textures['player/album_icon.png'] = neutral_icon
    default_album = Image.new('RGBA', (320, 320), (16, 16, 18, 255))
    default_album.alpha_composite(icon, (80, 80))
    textures['DefaultAlbumCover.png'] = default_album
    textures['player/slider_track.png'] = Image.new('RGBA', (132, 64))
    for name in ('on', 'off'):
        toggle = Image.new('RGBA', (32, 32))
        ImageDraw.Draw(toggle).ellipse((4, 4, 28, 28), outline=(255, 255, 255, 255), width=2)
        if name == 'on':
            ImageDraw.Draw(toggle).ellipse((10, 10, 22, 22), fill=(255, 255, 255, 255))
        textures['player/toggle_' + name + '.png'] = toggle
    return textures
