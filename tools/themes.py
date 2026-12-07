"""Approved 4-stop palettes and semantic texture roles. Generated outputs use this table."""

# Cosmic presets: (id, name, group, stop_1, stop_2, stop_3, stop_4, surface, backdrop)
COSMIC_PALETTES = (
    ('event-horizon', 'Event Horizon', 'single', '080C14', '111923', 'F5C27A', 'F5C27A', '080C14', '111923'),
    ('quasar', 'Quasar', 'single', '0E0B19', '1B1530', 'C4AEFF', 'C4AEFF', '0E0B19', '1B1530'),
    ('red-giant', 'Red Giant', 'single', '170D11', '2B1719', 'FFAB96', 'FFAB96', '170D11', '2B1719'),
    ('pulsar', 'Pulsar', 'single', '07131B', '0D2630', '86DDF4', '86DDF4', '07131B', '0D2630'),
    ('blue-supergiant', 'Blue Supergiant', 'single', '090F1C', '101E38', '9CBEFF', '9CBEFF', '090F1C', '101E38'),
    ('white-dwarf', 'White Dwarf', 'single', '0C1118', '17212D', 'DCEBFF', 'DCEBFF', '0C1118', '17212D'),
    ('brown-dwarf', 'Brown Dwarf', 'single', '160C14', '291723', 'E6A8CA', 'E6A8CA', '160C14', '291723'),
    ('solar-flare', 'Solar Flare', 'single', '170F0A', '2B1C14', 'FFBD86', 'FFBD86', '170F0A', '2B1C14'),
    ('andromeda', 'Andromeda', 'multi', '0B101B', '12223A', 'EFD19A', '9EC9FF', '0B101B', '12223A'),
    ('orion', 'Orion', 'multi', '100D1B', '27172F', 'F3ADD1', '9ADCE8', '100D1B', '27172F'),
    ('crab-nebula', 'Crab Nebula', 'multi', '091319', '112A32', 'FFBC91', '8DDDEB', '091319', '112A32'),
    ('carina', 'Carina', 'multi', '0A101B', '12263C', 'F4BE89', '9EC9F4', '0A101B', '12263C'),
    ('horsehead', 'Horsehead', 'multi', '140D16', '2C1724', 'F0A5AF', 'D9B08B', '140D16', '2C1724'),
    ('pillars-of-creation', 'Pillars of Creation', 'multi', '0A1318', '112A30', 'ABD8A3', 'D3B17F', '0A1318', '112A30'),
)

# 4-stop curated palettes: (id, name, group, stop_1, stop_2, stop_3, stop_4)
CURATED_PALETTES = (
    ('ultraviolet', 'Ultraviolet', 'palettes', '1C023E', '6307AD', '8327EA', 'E551C2'),
    ('rose', 'Rose', 'palettes', '0B0B1E', '3A2A8C', 'E0577E', 'FFC58F'),
    ('dusk', 'Dusk', 'palettes', '0D1B4C', '6D4CE8', 'FF7A59', 'FFD29D'),
    ('sunset', 'Sunset', 'palettes', '14002E', '5A189A', 'FF6D00', 'FFD60A'),
    ('tangerine', 'Tangerine', 'palettes', 'FE4801', 'FB6001', 'FDAE01', 'FEDB91'),
    ('amber', 'Amber', 'palettes', '691502', 'FEA403', 'FECA2B', 'F8FAEE'),
    ('candy', 'Candy', 'palettes', 'A18CD1', 'FBC2EB', 'FF9A9E', 'FAD0C4'),
    ('blush', 'Blush', 'palettes', '4250D8', '4096E4', 'CDD7E0', 'FDA5F0'),
    ('reef', 'Reef', 'palettes', '015C88', '02C4A1', '91E0F7', 'F0C0FD'),
    ('lagoon', 'Lagoon', 'palettes', '03045E', '0077B6', '00B4D8', 'CAF0F8'),
    ('neon', 'Neon', 'palettes', '0A0A12', '7C3AED', 'EC4899', '22D3EE'),
    ('ember', 'Ember', 'palettes', '5A0104', 'FE0102', 'FD9503', 'FDE9D6'),
    ('peach', 'Peach', 'palettes', '9D8189', 'F4ACB7', 'FFCAD4', 'FFE5D9'),
    ('sky', 'Sky', 'palettes', '2A5CE6', '5B83EB', '8EAAF0', 'FFFFFF'),
    ('mint', 'Mint', 'palettes', '04140F', '0B3D2E', '2DD4A3', 'E6FFF7'),
    ('horizon', 'Horizon', 'palettes', '0A0D14', '0C3A78', '2F8FD8', 'EFC794'),
    ('lime', 'Lime', 'palettes', '0B0B0B', '1C2A06', 'C9F31D', 'F6FFD9'),
    ('orchid', 'Orchid', 'palettes', '704495', 'FE2785', 'FE687D', 'CFD1DD'),
    ('citrus', 'Citrus', 'palettes', '2B3378', '0278C2', 'F0FEA6', 'FFED03'),
    ('absinthe', 'Absinthe', 'palettes', '024516', '06D4CB', 'D1E77D', 'F6CCE9'),
)

PALETTES = COSMIC_PALETTES + CURATED_PALETTES


def _hex_to_rgb(value):
    return tuple(int(value[n:n + 2], 16) for n in (0, 2, 4))


def _rgb_to_hex(rgb):
    return ''.join(f'{max(0, min(255, round(channel))):02X}' for channel in rgb)


def _blend(first, second, weight):
    return tuple(a * (1.0 - weight) + b * weight for a, b in zip(first, second))


def _luma(rgb):
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255.0


def _scale_peak(rgb, target_peak, floor=5):
    peak = max(rgb)
    if peak < 1:
        return (floor, floor, floor)
    factor = target_peak / peak
    return tuple(max(floor, min(255, channel * factor)) for channel in rgb)


def _lift_luma(rgb, min_luma):
    current = _luma(rgb)
    if current >= min_luma:
        return rgb
    peak = max(rgb)
    if peak < 1:
        value = min_luma * 255.0
        return (value, value, value)
    gain = min(max(peak, 240.0) / peak, min_luma / max(current, 0.01))
    scaled = tuple(min(255.0, channel * gain) for channel in rgb)
    if _luma(scaled) >= min_luma:
        return scaled
    weight = min(0.55, (min_luma - _luma(scaled)) / max(0.01, 1.0 - _luma(scaled)))
    return _blend(scaled, (244.0, 247.0, 251.0), weight)


def derive_roles(stop_1, stop_2, stop_3, stop_4, *, surface=None, backdrop=None, cosmic=False):
    """Derive neutral dark-glass primaries with 4-stop theme accents and subtle ambient washes."""
    r1, r2, r3, r4 = (_hex_to_rgb(s) for s in (stop_1, stop_2, stop_3, stop_4))
    neutral_void = (5, 7, 11)
    neutral_surface = (12, 14, 19)
    neutral_backdrop = (18, 22, 30)
    if cosmic and surface and backdrop:
        raw_surface = _hex_to_rgb(surface)
        raw_backdrop = _hex_to_rgb(backdrop)
        surface_rgb = _blend(neutral_surface, raw_surface, 0.30)
        backdrop_rgb = _blend(neutral_backdrop, raw_backdrop, 0.42)
        void_rgb = (4, 6, 10)
        accent_rgb = r3
        accent2_rgb = r4
        glow_rgb = r4
        wash1_rgb = _blend((24, 28, 38), _scale_peak(raw_backdrop, 86, floor=18), 0.45)
        wash2_rgb = _blend(backdrop_rgb, r4, 0.55)
        frost_rgb = (244, 247, 251)
        mist_rgb = (180, 190, 204)
    else:
        base_hue = _blend(r1, r2, 0.35) if max(r1) < 28 else r1
        surface_rgb = _blend(neutral_surface, _scale_peak(base_hue, 24, floor=8), 0.22)
        backdrop_rgb = _blend(neutral_backdrop, _scale_peak(base_hue, 44, floor=12), 0.35)
        void_rgb = _blend(neutral_void, _scale_peak(base_hue, 12, floor=4), 0.18)
        accent_rgb = _lift_luma(r3, 0.28)
        accent2_rgb = _lift_luma(r2, 0.24)
        glow_rgb = _lift_luma(r4, 0.32)
        wash1_rgb = _blend((24, 28, 38), _scale_peak(base_hue, 88, floor=18), 0.48)
        wash2_rgb = accent2_rgb
        frost_rgb = (244, 247, 251)
        mist_rgb = _blend((176, 185, 198), glow_rgb, 0.06)

    backdrop2_rgb = _blend(backdrop_rgb, wash2_rgb, 0.18)
    return {
        'stop_1': stop_1.upper(),
        'stop_2': stop_2.upper(),
        'stop_3': stop_3.upper(),
        'stop_4': stop_4.upper(),
        'accent': _rgb_to_hex(accent_rgb),
        'accent_2': _rgb_to_hex(accent2_rgb),
        'highlight': 'F4F7FB',
        'text': _rgb_to_hex(frost_rgb),
        'text_muted': _rgb_to_hex(mist_rgb),
        'surface': _rgb_to_hex(surface_rgb),
        'void': _rgb_to_hex(void_rgb),
        'backdrop_tint': _rgb_to_hex(backdrop_rgb),
        'backdrop_tint_2': _rgb_to_hex(backdrop2_rgb),
        'wash_1': _rgb_to_hex(wash1_rgb),
        'wash_2': _rgb_to_hex(wash2_rgb),
        'progress': _rgb_to_hex(accent_rgb),
        'focus_glow': _rgb_to_hex(glow_rgb),
        'success': 'A9D9B2',
        'warning': 'F4D28A',
        'danger': 'FFB4A8',
    }


def theme(row):
    if len(row) == 9:
        key, name, group, c1, c2, c3, c4, surface, backdrop = row
        roles = derive_roles(c1, c2, c3, c4, surface=surface, backdrop=backdrop, cosmic=True)
    else:
        key, name, group, c1, c2, c3, c4 = row
        roles = derive_roles(c1, c2, c3, c4)
    return {
        'id': key,
        'name': name,
        'group': group,
        'setting': 'SKINDEFAULT' if key == 'event-horizon' else name,
        'stops': [c1.upper(), c2.upper(), c3.upper(), c4.upper()],
        'roles': roles,
    }


THEMES = tuple(theme(row) for row in PALETTES)

# Every texture in MASKS is stored as neutral white/grayscale + alpha so Kodi
# tints the asset cleanly at runtime through colordiffuse for all presets and
# Manual custom palettes.
MASKS = {
    'DefaultAddon.png': 'highlight',
    'DefaultAudio.png': 'highlight',
    'DefaultFavourites.png': 'highlight',
    'DefaultFile.png': 'highlight',
    'DefaultFolder.png': 'highlight',
    'DefaultFolderBack.png': 'highlight',
    'DefaultIconError.png': 'highlight',
    'DefaultIconInfo.png': 'highlight',
    'DefaultIconWarning.png': 'highlight',
    'DefaultMusicSongs.png': 'highlight',
    'DefaultPicture.png': 'highlight',
    'DefaultPlaylist.png': 'highlight',
    'DefaultScript.png': 'highlight',
    'DefaultTVShows.png': 'highlight',
    'DefaultUser.png': 'highlight',
    'DefaultVideo.png': 'highlight',
    'DefaultVideoDeleted.png': 'highlight',
    'background_void.png': 'void',
    'c2_pill_accent.png': 'accent',
    'c2_pill_glow.png': 'focus_glow',
    'card_shade.png': 'void',
    'drawer_accent.png': 'accent',
    'drawer_glow.png': 'focus_glow',
    'feature_shade.png': 'void',
    'focus_button_accent.png': 'accent',
    'focus_button_mask.png': 'focus_btn',
    'focus_card_accent.png': 'accent',
    'focus_card_glow.png': 'focus_glow',
    'focus_card_mask.png': 'focus_btn',
    'focus_feature_accent.png': 'accent',
    'focus_feature_glow.png': 'focus_glow',
    'focus_glow.png': 'focus_glow',
    'focus_lift_glow.png': 'focus_glow',
    'frost_fill.png': 'highlight',
    'glass_capsule_base.png': 'surface',
    'glass_capsule_mask.png': 'glass_btn',
    'glass_panel_base.png': 'surface',
    'glass_rail_base.png': 'surface',
    'glass_rail_collapsed_base.png': 'surface',
    'glass_rail_slim_base.png': 'surface',
    'glass_tile_base.png': 'surface',
    'home_shade.png': 'void',
    'icons/addons.png': 'highlight',
    'icons/check.png': 'highlight',
    'icons/discover.png': 'highlight',
    'icons/error.png': 'highlight',
    'icons/files.png': 'highlight',
    'icons/filter.png': 'highlight',
    'icons/home.png': 'highlight',
    'icons/interface.png': 'highlight',
    'icons/library.png': 'highlight',
    'icons/livetv.png': 'highlight',
    'icons/media.png': 'highlight',
    'icons/more.png': 'highlight',
    'icons/movies.png': 'highlight',
    'icons/music.png': 'highlight',
    'icons/muted.png': 'highlight',
    'icons/notification.png': 'highlight',
    'icons/play.png': 'highlight',
    'icons/profiles.png': 'highlight',
    'icons/restart.png': 'highlight',
    'icons/search.png': 'highlight',
    'icons/services.png': 'highlight',
    'icons/settings.png': 'highlight',
    'icons/shuffle.png': 'highlight',
    'icons/sort.png': 'highlight',
    'icons/speaker.png': 'highlight',
    'icons/tv.png': 'highlight',
    'icons/view_grid.png': 'highlight',
    'icons/warning.png': 'highlight',
    'icons/watched.png': 'highlight',
    'keyboard_done.png': 'highlight',
    'keyboard_fade.png': 'void',
    'landing_glint.png': 'focus_glow',
    'library/circle_focus_accent.png': 'accent',
    'library/circle_glow.png': 'focus_glow',
    'library/circle_lift_glow.png': 'focus_glow',
    'library/key_fill.png': 'highlight',
    'library/key_focus_accent.png': 'accent',
    'library/key_glow.png': 'focus_glow',
    'palette_frost.png': 'highlight',
    'palette_gold.png': 'accent',
    'palette_mist.png': 'text_muted',
    'palette_void.png': 'void',
    'person_rim.png': 'focus_glow',
    'play_capsule_accent.png': 'accent',
    'play_orb_accent.png': 'accent',
    'play_orb_glow.png': 'focus_glow',
    'player/album.png': 'highlight',
    'player/artist.png': 'highlight',
    'player/chapters.png': 'highlight',
    'player/cover_rim.png': 'focus_glow',
    'player/dotted_ring.png': 'focus_glow',
    'player/down.png': 'highlight',
    'player/focus_circle_accent.png': 'accent',
    'player/focus_circle_glow.png': 'focus_glow',
    'player/follow.png': 'highlight',
    'player/forward.png': 'highlight',
    'player/halo.png': 'focus_glow',
    'player/heart.png': 'highlight',
    'player/heart_filled.png': 'highlight',
    'player/next.png': 'highlight',
    'player/next_pill_base.png': 'surface',
    'player/pause.png': 'highlight',
    'player/playlist.png': 'highlight',
    'player/previous.png': 'highlight',
    'player/radio.png': 'highlight',
    'player/repeat.png': 'highlight',
    'player/repeat_one.png': 'highlight',
    'player/rewind.png': 'highlight',
    'player/subtitles.png': 'highlight',
    'player/playhead_focus.png': 'focus_glow',
    'player/toggle_off.png': 'text_muted',
    'player/toggle_on.png': 'accent',
    'player/transport_capsule_base.png': 'surface',
    'player/video_shade.png': 'void',
    'player_shade.png': 'void',
    'playhead_glow.png': 'focus_glow',
    'progress_frost.png': 'highlight',
    'progress_gold.png': 'accent',
    'progress_playhead.png': 'focus_glow',
    'progress_track.png': 'highlight',
    'settings/arrow_left.png': 'highlight',
    'settings/arrow_right.png': 'highlight',
    'settings/guide_airing.png': 'highlight',
    'settings/guide_cell.png': 'highlight',
    'settings/guide_now.png': 'accent',
    'settings/pointer_1.png': 'frost',
    'settings/pointer_2.png': 'accent',
    'settings/pointer_3.png': 'accent',
    'settings/pointer_4.png': 'accent',
    'settings/splash_core.png': 'highlight',
    'settings/splash_stars.png': 'highlight',
    'settings/splash_wordmark.png': 'highlight',
    'settings/toggle_off.png': 'text_muted',
    'settings/toggle_on.png': 'accent',
    'star_soft.png': 'accent_2',
    'star_twinkle.png': 'focus_glow',
    'status_corner.png': 'void',
    'sweep.png': 'focus_glow',
    'tab_bar_base.png': 'surface',
    'tab_capsule_base.png': 'surface',
    'tab_fill.png': 'highlight',
    'tab_focus_accent.png': 'accent',
    'tab_focus_mask.png': 'focus_btn',
}


def colors(theme_entry):
    roles = theme_entry['roles']
    result = {key: 'FF' + value for key, value in roles.items()}
    for name, role, alpha in (
        ('frost', 'text', 'FF'),
        ('mist', 'text_muted', 'FF'),
        ('gold', 'accent', 'FF'),
        ('frost_fill', 'highlight', '29'),
        ('frost_dim', 'text', '4D'),
        ('hairline', 'highlight', '14'),
        ('selected_hairline', 'highlight', '29'),
        ('inactive_selected', 'text', 'FF'),
        ('inactive_other', 'text', 'D9'),
        ('glass_base', 'surface', '6B'),
        ('glass_panel_base', 'surface', 'E0'),
        ('glass_rail_base', 'surface', '75'),
        ('glass_top', 'highlight', '21'),
        ('glass_bottom', 'highlight', '0D'),
        ('glass_rim', 'highlight', '59'),
        ('focus_top', 'highlight', '5C'),
        ('focus_bottom', 'highlight', '24'),
        ('focus_warm', 'accent', '38'),
        ('focus_rim', 'highlight', 'D9'),
        ('focus_gold_rim', 'accent', 'E6'),
        ('shadow_dark', 'void', 'FF'),
        ('shadow_soft', 'void', '88'),
    ):
        result[name] = alpha + roles[role]
    accent_rgb = _hex_to_rgb(roles['accent'])
    surface_rgb = _hex_to_rgb(roles['surface'])
    focus_btn_hex = _rgb_to_hex(_blend(accent_rgb, (244, 247, 251), 0.45))
    glass_btn_hex = _rgb_to_hex(_blend(surface_rgb, (244, 247, 251), 0.10))
    result.update(
        focus_btn='FF' + focus_btn_hex,
        glass_btn='D4' + glass_btn_hex,
        dim_soft='59000000',
        dim_modal='99000000',
        transparent='00000000',
        art_dim='FFA8A8A8',
        player_art_dim='FFC4C4C4',
        theme_wash='40' + roles['wash_1'],
        theme_wash_2='1C' + roles['wash_2'],
        theme_wash_3='16' + roles['accent'],
    )
    return result


# Colours identical across every preset and Manual palette; XML references these by literal name.
INVARIANT_COLORS = frozenset({
    'frost',
    'highlight',
    'frost_fill',
    'frost_dim',
    'hairline',
    'selected_hairline',
})

# Semantic colour variables exposed in Includes_Themes.xml so Manual (Custom) mode
# overrides theme-dependent colours live via Window(home).Property(Starlight.Theme.Custom.<key>).
DYNAMIC_COLOR_VARS = (
    ('ColorAccent', 'accent'),
    ('ColorAccent2', 'accent_2'),
    ('ColorFocusGlow', 'focus_glow'),
    ('ColorSurface', 'surface'),
    ('ColorVoid', 'void'),
    ('ColorMist', 'mist'),
    ('ColorGold', 'gold'),
    ('ColorProgress', 'progress'),
    ('ColorFocusBtn', 'focus_btn'),
    ('ColorGlassBtn', 'glass_btn'),
    ('ColorGlassBase', 'glass_base'),
    ('ColorGlassPanelBase', 'glass_panel_base'),
    ('ColorGlassRailBase', 'glass_rail_base'),
    ('ColorShadowDark', 'shadow_dark'),
    ('ColorShadowSoft', 'shadow_soft'),
    ('ColorWash1', 'theme_wash'),
    ('ColorWash2', 'theme_wash_2'),
    ('ColorWash3', 'theme_wash_3'),
    ('ColorStop1', 'stop_1'),
    ('ColorStop2', 'stop_2'),
    ('ColorStop3', 'stop_3'),
    ('ColorStop4', 'stop_4'),
)
