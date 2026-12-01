"""Native Kodi library selection shared by the two board containers."""
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import quote, unquote, urlsplit

CONFIGURATION = Path(__file__).resolve().parents[1] / 'configuration.json'
NATIVE_MEDIA = ('video', 'music', 'tv')
NATIVE_SCHEMES = ('videodb', 'musicdb', 'library', 'plugin', 'pvr', 'special', 'favourites')
NATIVE_SPECIAL = ('videoplaylists', 'musicplaylists', 'profile')
ADDON_ID = re.compile(r'[A-Za-z0-9_.\-]{1,100}')
CONTROL_CHARS = re.compile(r'[\x00-\x1f\x7f]')
NATIVE_VIDEO_PROPERTIES = [
    'title', 'file', 'art', 'thumbnail', 'fanart', 'resume', 'runtime', 'duration',
    'year', 'mpaa', 'playcount', 'showtitle', 'season', 'episode', 'streamdetails',
    'plot', 'rating', 'genre',
]
NATIVE_MUSIC_PROPERTIES = [
    'title', 'file', 'art', 'thumbnail', 'fanart', 'duration', 'year', 'playcount',
    'artist', 'displayartist', 'album', 'track', 'genre',
]
SNAPSHOT_LOCK_TIMEOUT = 20


def capacity():
    """Hub and widget slots that the XML declares. The helper counts enabled entries against these.

    The same manifest lists the adapter sources. The helper reads the adapters from the file."""
    value = json.loads(CONFIGURATION.read_text())
    if value.get('v') != 2:
        raise ValueError('Unsupported configuration capacity')
    return value['hub_slots'], value['widget_slots']


def widget_controls(slot):
    """Fixed native control IDs of one Home widget slot: 6nn0 group through 6nn4 empty button."""
    if type(slot) is not int or not 1 <= slot <= capacity()[1]:
        raise ValueError('Unknown widget slot')
    base = 6000 + slot * 10
    return dict(zip(('group', 'feature', 'tiles', 'row', 'empty'), range(base, base + 5)))


def home_context_ids():
    """Card containers that can hold focus on Home, for context menu placement."""
    return tuple(widget_controls(slot)[name] for slot in range(1, capacity()[1] + 1)
                 for name in ('feature', 'tiles', 'row'))


def continue_items(movies, episodes):
    return sorted([dict(row, media='movie') for row in movies] +
                  [dict(row, media='episode') for row in episodes],
                  key=lambda row: (row.get('lastplayed', ''), row.get('label', '')),
                  reverse=True)[:20]


def partition(rows, part):
    if part == 'feature':
        return rows[:1]
    if part == 'tiles':
        return rows[1:5]
    if part == 'row':
        return rows
    raise ValueError('Unknown board partition')


def next_episode(rows):
    candidates = [row for row in rows if row.get('season', 0) > 0
                  and not row.get('playcount', 0)]
    return min(candidates, key=lambda row: (row['season'], row['episode']), default=None)


def playback(row):
    duration = max(0, row.get('resume', {}).get('total') or row.get('runtime', 0))
    position = min(duration, max(0, row.get('resume', {}).get('position', 0)))
    return {'progress': round(position * 100 / duration) if duration else 0,
            'minutes': math.ceil((duration - position) / 60), 'resume': position}


def duration_label(minutes, hours='%d h %d m', short='%d m'):
    total = max(0, math.ceil(minutes))
    hours = hours or '%d h %d m'
    short = short or '%d m'
    return hours % divmod(total, 60) if total >= 60 else short % total


def blurred_art(art):
    # Kodi's image cache downsamples to 16x9; the GUI's linear filter softens the result.
    path = art or 'special://skin/fanart.jpg'
    if path.startswith('image://'):
        path = unquote(path[8:].split('/')[0])
    return 'image://' + quote(path, safe='') + '/?width=16&height=9'


def rpc_result(response):
    if 'error' in response:
        raise RuntimeError('Kodi library query failed: ' + response['error'].get('message', 'Unknown error'))
    return response['result']


PROPERTIES = ['title', 'file', 'art', 'resume', 'runtime', 'year', 'mpaa', 'lastplayed', 'playcount', 'streamdetails']
EPISODE_PROPERTIES = [p for p in PROPERTIES if p not in ('year', 'mpaa')] + ['showtitle', 'season', 'episode', 'tvshowid']


def library_items(source, rpc):
    """Read the synced library. No Plex server request or section ID is required."""
    if source == 'continue':
        params = {'filter': {'field': 'inprogress', 'operator': 'true', 'value': ''},
                  'sort': {'method': 'lastplayed', 'order': 'descending'}, 'limits': {'end': 20}}
        movies = rpc('VideoLibrary.GetMovies', dict(params, properties=PROPERTIES)).get('movies', [])
        episodes = rpc('VideoLibrary.GetEpisodes', dict(params, properties=EPISODE_PROPERTIES)).get('episodes', [])
        return continue_items(movies, episodes)
    if source in ('movies', 'episodes'):
        media = 'movie' if source == 'movies' else 'episode'
        method = 'VideoLibrary.GetRecentlyAddedMovies' if media == 'movie' else 'VideoLibrary.GetRecentlyAddedEpisodes'
        props = PROPERTIES if media == 'movie' else EPISODE_PROPERTIES
        result = rpc(method, {'properties': props, 'limits': {'end': 20}})
        return [dict(row, media=media) for row in result.get(source, [])]
    if source != 'next':
        raise ValueError('Unknown Home source')
    shows = rpc('VideoLibrary.GetTVShows', {
        'properties': ['lastplayed', 'watchedepisodes', 'episode'],
        'filter': {'field': 'inprogress', 'operator': 'true', 'value': ''},
        'sort': {'method': 'lastplayed', 'order': 'descending'}, 'limits': {'end': 50}}).get('tvshows', [])
    rows = []
    for show in shows:
        result = rpc('VideoLibrary.GetEpisodes', {
            'tvshowid': show['tvshowid'], 'properties': EPISODE_PROPERTIES,
            'filter': {'and': [{'field': 'playcount', 'operator': 'is', 'value': '0'},
                               {'field': 'season', 'operator': 'greaterthan', 'value': '0'}]},
            'sort': {'method': 'episode', 'order': 'ascending'}, 'limits': {'end': 1}})
        row = next_episode(result.get('episodes', []))
        if row:
            rows.append(dict(row, media='episode', next=True))
        if len(rows) == 20:
            break
    return rows


def validate_native_path(path):
    if not isinstance(path, str) or not 1 <= len(path) <= 1024 or CONTROL_CHARS.search(path):
        raise ValueError('That path is not allowed.')
    if path == 'favourites://':
        return path
    parts = urlsplit(path)
    if parts.scheme == 'favourites':
        raise ValueError('That path is not allowed.')
    if parts.scheme not in NATIVE_SCHEMES or (not parts.netloc and parts.scheme not in ('videodb', 'musicdb')):
        raise ValueError('That path is not allowed.')
    if parts.scheme == 'plugin' and not ADDON_ID.fullmatch(parts.netloc):
        raise ValueError('That path is not allowed.')
    if parts.scheme == 'special' and (parts.netloc not in NATIVE_SPECIAL or (
            parts.netloc == 'profile' and not parts.path.startswith('/playlists/'))):
        raise ValueError('That path is not allowed.')
    if any(segment in ('.', '..') for segment in unquote(parts.path).replace('\\', '/').split('/')):
        raise ValueError('That path is not allowed.')
    return path


def native_cache_key(media, path):
    digest = hashlib.sha256((media + '\0' + path).encode('utf-8')).hexdigest()[:16]
    return 'native:' + digest


def native_items(media, path, rpc):
    """Fetch a native Kodi directory through JSON-RPC for Board split rendering."""
    if media not in NATIVE_MEDIA:
        raise ValueError('Unknown native media type.')
    validate_native_path(path)
    rpc_media = 'music' if media == 'music' else 'video'
    props = NATIVE_MUSIC_PROPERTIES if media == 'music' else NATIVE_VIDEO_PROPERTIES
    result = rpc('Files.GetDirectory', {'directory': path, 'media': rpc_media, 'properties': props})
    return list(result.get('files', []))


def shared_snapshot(key, token, ttl, fetcher, db_path, now=time.time):
    """Share one fetched item list across concurrent Board plugin processes with a SQLite mutex."""
    db_file = Path(db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    database = sqlite3.connect(str(db_file), timeout=SNAPSHOT_LOCK_TIMEOUT, isolation_level=None)
    try:
        database.execute(
            'CREATE TABLE IF NOT EXISTS snapshots '
            '(key TEXT PRIMARY KEY, token TEXT NOT NULL, created REAL NOT NULL, payload TEXT NOT NULL)'
        )
        database.execute('BEGIN IMMEDIATE')
        try:
            active_token = token() if callable(token) else token
            current = now()
            row = database.execute(
                'SELECT token, created, payload FROM snapshots WHERE key = ?', (key,)
            ).fetchone()
            if row and row[0] == active_token and 0 <= current - row[1] < ttl:
                database.execute('COMMIT')
                return json.loads(row[2])
            rows = fetcher()
            database.execute(
                'INSERT OR REPLACE INTO snapshots (key, token, created, payload) VALUES (?, ?, ?, ?)',
                (key, active_token, now(), json.dumps(rows)),
            )
            database.execute('COMMIT')
            return rows
        except BaseException:
            if database.in_transaction:
                database.execute('ROLLBACK')
            raise
    finally:
        database.close()


def clear_snapshots(db_path):
    db_file = Path(db_path)
    if not db_file.exists():
        return
    database = sqlite3.connect(str(db_file), timeout=SNAPSHOT_LOCK_TIMEOUT, isolation_level=None)
    try:
        database.execute('BEGIN IMMEDIATE')
        database.execute('DELETE FROM snapshots')
        database.execute('COMMIT')
    except sqlite3.Error:
        if database.in_transaction:
            database.execute('ROLLBACK')
    finally:
        database.close()
