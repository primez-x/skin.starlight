"""Native audio queue snapshots, formatting, and checked position playback."""


def track_duration(value):
    """Format audio duration as m:ss (or h:mm:ss). Normalizes raw milliseconds (>86400)."""
    try:
        total = int(float(value))
    except (TypeError, ValueError):
        return ''
    if total <= 0:
        return ''
    if total > 86400:
        total //= 1000
    minutes, seconds = divmod(total, 60)
    if minutes >= 60:
        hours, minutes = divmod(minutes, 60)
        return '%d:%02d:%02d' % (hours, minutes, seconds)
    return '%d:%02d' % (minutes, seconds)


def track_artist(row):
    display = row.get('displayartist') or ''
    if display:
        return str(display)
    artist = row.get('artist')
    if isinstance(artist, list):
        return ' / '.join(str(part) for part in artist if part)
    if artist:
        return str(artist)
    return str(row.get('album') or '')


def track_thumb(row):
    art = row.get('art') or {}
    return (art.get('thumb') or art.get('poster') or art.get('icon')
            or row.get('thumbnail') or '')


def audio_state(rpc):
    active = rpc('Player.GetActivePlayers', {})
    player = next((p for p in active if p.get('type') == 'audio'), None)
    if player is None:
        return None
    state = rpc('Player.GetProperties', {'playerid': player['playerid'],
                'properties': ['playlistid', 'position', 'repeat', 'shuffled']})
    playlist_id = state.get('playlistid')
    return state if playlist_id in (0, 1) and state.get('position', -1) >= 0 else None


def queue_snapshot(rpc):
    state = audio_state(rpc)
    if state is None:
        return None
    playlist_id = state['playlistid']
    position = state['position']
    rows = []
    total = 1
    while len(rows) < total:
        start = len(rows)
        result = rpc('Playlist.GetItems', {'playlistid': playlist_id, 'limits': {'start': start, 'end': start + 200},
                     'properties': ['title', 'artist', 'displayartist', 'album', 'art', 'thumbnail', 'file', 'duration']})
        page = result.get('items', [])
        total = result.get('limits', {}).get('total', start + len(page))
        if not page and start < total:
            raise RuntimeError('The audio queue changed during refresh')
        rows.extend(dict(row, position=start + index) for index, row in enumerate(page))
    if audio_state(rpc) != state:
        raise RuntimeError('The audio queue changed during refresh')
    upcoming = [r for r in rows if r['position'] > position]
    if state.get('repeat') == 'all':
        upcoming += [r for r in rows if r['position'] < position]
    return {'next': upcoming,
            'played': list(reversed([r for r in rows if r['position'] < position])),
            'position': position, 'total': total,
            'repeat': state.get('repeat', 'off'), 'shuffled': state.get('shuffled', False)}


def play_queue_item(position, expected_file, rpc):
    if not isinstance(position, str) or not position.isdecimal() or not expected_file:
        return False
    state = audio_state(rpc)
    if state is None:
        return False
    playlist_id = state['playlistid']
    index = int(position)
    result = rpc('Playlist.GetItems', {'playlistid': playlist_id, 'properties': ['file'],
                 'limits': {'start': index, 'end': index + 1}}).get('items', [])
    if len(result) != 1 or result[0].get('file') != expected_file:
        return False
    rpc('Player.Open', {'item': {'playlistid': playlist_id, 'position': index}})
    return True


def pill_geometry(text_width):
    width = max(300, min(1000, int(text_width))) + 144
    return (1920 - width) // 2, width
