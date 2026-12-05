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
SNAPSHOT_DB_TIMEOUT = 1.0
SNAPSHOT_PENDING_TTL = 10.0
SNAPSHOT_POLL_INTERVAL = 0.05
SNAPSHOT_WAIT_LIMIT = 5.0
BLUR_THUMBNAILS = 'special://masterprofile/Thumbnails/'
BLUR_SCHEMA_SQL = 'CREATE TABLE IF NOT EXISTS blur_v1 (url TEXT PRIMARY KEY, cached TEXT NOT NULL)'
TEXTURE_BATCH = 100
# Stored blur paths. A write drops the oldest rows past this count; a dropped path costs one
# Textures.GetTextures lookup. The rows point into Kodi's own texture cache, so no file is deleted.
BLUR_LIMIT = 2000
SQL_BATCH = 500
# Database paths that run in WAL mode. Older files start in rollback-journal mode.
_WAL_VERIFIED = set()


_CAPACITY_CACHE = {}


def capacity():
    """Hub and widget slots that the XML declares. The helper counts enabled entries against these.

    The same manifest lists the adapter sources. The helper reads the adapters from the file."""
    path = CONFIGURATION
    cached = _CAPACITY_CACHE.get(path)
    if cached is not None:
        return cached
    value = json.loads(path.read_text())
    if value.get('v') != 2:
        raise ValueError('Unsupported configuration capacity')
    result = value['hub_slots'], value['widget_slots']
    _CAPACITY_CACHE[path] = result
    return result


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
    hours = hours if isinstance(hours, str) and hours.count('%d') == 2 else '%d h %d m'
    short = short if isinstance(short, str) and short.count('%d') == 1 else '%d m'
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


def library_items(source, rpc, rpc_batch=None):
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
    candidates = [
        show for show in shows
        if not (show.get('episode', 0) > 0 and show.get('watchedepisodes', 0) >= show.get('episode', 0))
    ]
    rows = []
    if rpc_batch is not None:
        index = 0
        while index < len(candidates) and len(rows) < 20:
            batch_shows = candidates[index:index + 20]
            index += len(batch_shows)
            calls = [
                ('VideoLibrary.GetEpisodes', {
                    'tvshowid': show['tvshowid'], 'properties': EPISODE_PROPERTIES,
                    'filter': {'and': [{'field': 'playcount', 'operator': 'is', 'value': '0'},
                                       {'field': 'season', 'operator': 'greaterthan', 'value': '0'}]},
                    'sort': {'method': 'episode', 'order': 'ascending'}, 'limits': {'end': 1}})
                for show in batch_shows
            ]
            for result in rpc_batch(calls):
                row = next_episode(result.get('episodes', []))
                if row:
                    rows.append(dict(row, media='episode', next=True))
                if len(rows) == 20:
                    break
        return rows
    for show in candidates:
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
    try:
        path.encode('utf-8')
    except UnicodeEncodeError:
        raise ValueError('That path is not allowed.')
    if path == 'favourites://':
        return path
    parts = urlsplit(path)
    if parts.scheme == 'favourites':
        raise ValueError('That path is not allowed.')
    if parts.scheme not in NATIVE_SCHEMES or (not parts.netloc and parts.scheme not in ('videodb', 'musicdb')):
        raise ValueError('That path is not allowed.')
    if parts.scheme == 'plugin' and (not ADDON_ID.fullmatch(parts.netloc) or parts.netloc.lower() == 'skin.starlight'):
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


def _is_corrupt_db_error(error):
    if not isinstance(error, sqlite3.DatabaseError):
        return False
    message = str(error).lower()
    if any(word in message for word in ('locked', 'busy', 'readonly', 'permission', 'unable to open', 'disk full')):
        return False
    return (type(error) is sqlite3.DatabaseError
            or 'not a database' in message or 'malformed' in message or 'corrupt' in message)


def _unlink_corrupt_db(db_file):
    _WAL_VERIFIED.discard(str(db_file))
    for suffix in ('', '-journal', '-wal', '-shm'):
        target = Path(str(db_file) + suffix)
        try:
            target.unlink()
        except OSError:
            pass


SNAPSHOT_SCHEMA_SQL = (
    'CREATE TABLE IF NOT EXISTS snapshots_v2 '
    '(key TEXT PRIMARY KEY, token TEXT NOT NULL, created REAL NOT NULL, '
    'status TEXT NOT NULL, payload TEXT NOT NULL)'
)


def _enable_wal(database):
    """Return True when the database runs in WAL mode. A busy database tries again on the next open."""
    try:
        return str(database.execute('PRAGMA journal_mode=WAL').fetchone()[0]).lower() == 'wal'
    except sqlite3.OperationalError as error:
        message = str(error).lower()
        if 'locked' not in message and 'busy' not in message:
            raise
        return False


def _open_snapshot_db(db_file, timeout=SNAPSHOT_DB_TIMEOUT):
    db_file.parent.mkdir(parents=True, exist_ok=True)
    database = sqlite3.connect(str(db_file), timeout=timeout, isolation_level=None)
    try:
        if str(db_file) not in _WAL_VERIFIED and _enable_wal(database):
            _WAL_VERIFIED.add(str(db_file))
        database.execute('PRAGMA synchronous=OFF')
        database.execute('PRAGMA temp_store=MEMORY')
        return database
    except BaseException:
        database.close()
        raise


def _claim_or_read(db_file, key, token, ttl, now, deadline):
    database = _open_snapshot_db(db_file, timeout=SNAPSHOT_DB_TIMEOUT)
    try:
        active_token = token() if callable(token) else token
        current = now()
        schema_ready = True
        try:
            row = database.execute(
                'SELECT token, created, status, payload FROM snapshots_v2 WHERE key = ?', (key,)
            ).fetchone()
        except sqlite3.OperationalError as error:
            if 'no such table' not in str(error).lower():
                raise
            schema_ready = False
            row = None
        if row and row[0] == active_token and row[2] == 'ready' and 0 <= current - row[1] < ttl:
            try:
                decoded = json.loads(row[3])
            except ValueError:
                decoded = None
            if isinstance(decoded, list):
                return 'hit', decoded, active_token
        database.execute('BEGIN IMMEDIATE')
        try:
            if not schema_ready:
                database.execute(SNAPSHOT_SCHEMA_SQL)
            active_token = token() if callable(token) else token
            current = now()
            row = database.execute(
                'SELECT token, created, status, payload FROM snapshots_v2 WHERE key = ?', (key,)
            ).fetchone()
            if row and row[0] == active_token:
                age = current - row[1]
                if row[2] == 'ready' and 0 <= age < ttl:
                    try:
                        decoded = json.loads(row[3])
                    except ValueError:
                        decoded = None
                    if isinstance(decoded, list):
                        database.execute('COMMIT')
                        return 'hit', decoded, active_token
                elif row[2] == 'pending' and 0 <= age < SNAPSHOT_PENDING_TTL and current < deadline:
                    database.execute('COMMIT')
                    return 'wait', None, active_token
            database.execute(
                'INSERT OR REPLACE INTO snapshots_v2 (key, token, created, status, payload) '
                "VALUES (?, ?, ?, 'pending', '')",
                (key, active_token, current),
            )
            database.execute('COMMIT')
            return 'claimed', None, active_token
        except BaseException:
            if database.in_transaction:
                database.execute('ROLLBACK')
            raise
    finally:
        database.close()


def _with_snapshot_db(db_file, work, default=None):
    """Run work(database) on the snapshot database. Any database error returns default."""
    try:
        database = _open_snapshot_db(db_file, timeout=SNAPSHOT_DB_TIMEOUT)
    except (sqlite3.Error, OSError) as error:
        if _is_corrupt_db_error(error):
            _unlink_corrupt_db(db_file)
        return default
    try:
        return work(database)
    except sqlite3.Error as error:
        if database.in_transaction:
            database.execute('ROLLBACK')
        if _is_corrupt_db_error(error):
            database.close()
            _unlink_corrupt_db(db_file)
        return default
    finally:
        database.close()


def _write(database, schema, statement, rows):
    database.execute('BEGIN IMMEDIATE')
    database.execute(schema)
    database.executemany(statement, rows)
    database.execute('COMMIT')


def _release_pending(db_file, key, active_token):
    _with_snapshot_db(db_file, lambda database: _write(
        database, SNAPSHOT_SCHEMA_SQL,
        "DELETE FROM snapshots_v2 WHERE key = ? AND token = ? AND status = 'pending'",
        [(key, active_token)]))


def _store_ready(db_file, key, active_token, rows, now):
    _with_snapshot_db(db_file, lambda database: _write(
        database, SNAPSHOT_SCHEMA_SQL,
        'INSERT OR REPLACE INTO snapshots_v2 (key, token, created, status, payload) '
        "VALUES (?, ?, ?, 'ready', ?)",
        [(key, active_token, now(), json.dumps(rows))]))


def shared_snapshot(key, token, ttl, fetcher, db_path, now=time.time, sleep=time.sleep):
    """Share one fetched list across concurrent Board processes without holding a DB lock during fetch."""
    db_file = Path(db_path)
    deadline = now() + SNAPSHOT_WAIT_LIMIT
    active_token = None
    while True:
        try:
            state, cached, active_token = _claim_or_read(db_file, key, token, ttl, now, deadline)
        except (sqlite3.Error, OSError) as error:
            if _is_corrupt_db_error(error):
                _unlink_corrupt_db(db_file)
            return fetcher()
        if state == 'hit':
            return cached
        if state == 'wait':
            sleep(SNAPSHOT_POLL_INTERVAL)
            continue
        break
    try:
        rows = fetcher()
    except BaseException:
        _release_pending(db_file, key, active_token)
        raise
    _store_ready(db_file, key, active_token, rows, now)
    return rows


def clear_snapshots(db_path):
    db_file = Path(db_path)
    if not db_file.exists():
        return
    try:
        database = sqlite3.connect(str(db_file), timeout=0.1, isolation_level=None)
    except sqlite3.Error as error:
        if _is_corrupt_db_error(error):
            _unlink_corrupt_db(db_file)
        return
    try:
        database.execute('BEGIN IMMEDIATE')
        if database.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'snapshots_v2'"
        ).fetchone():
            database.execute('DELETE FROM snapshots_v2')
        database.execute('COMMIT')
    except sqlite3.Error as error:
        if database.in_transaction:
            database.execute('ROLLBACK')
        if _is_corrupt_db_error(error):
            database.close()
            _unlink_corrupt_db(db_file)
            return
    finally:
        database.close()


def _read_blur(database, urls):
    stored = {}
    for start in range(0, len(urls), SQL_BATCH):
        chunk = urls[start:start + SQL_BATCH]
        try:
            stored.update(database.execute(
                'SELECT url, cached FROM blur_v1 WHERE url IN (%s)' % ','.join('?' * len(chunk)), chunk))
        except sqlite3.OperationalError as error:
            if 'no such table' not in str(error).lower():
                raise
            return {}
    return stored


def _texture_lookup(urls, rpc_batch, exists):
    """Find the Kodi cache file of each blur URL with batched Textures.GetTextures calls."""
    found = {}
    try:
        for start in range(0, len(urls), TEXTURE_BATCH):
            chunk = urls[start:start + TEXTURE_BATCH]
            results = rpc_batch([('Textures.GetTextures', {
                'properties': ['cachedurl'],
                'filter': {'field': 'url', 'operator': 'is', 'value': url}}) for url in chunk])
            for url, result in zip(chunk, results):
                rows = result.get('textures') or []
                path = BLUR_THUMBNAILS + rows[0]['cachedurl'] if rows and rows[0].get('cachedurl') else ''
                if path and exists(path):
                    found[url] = path
    except (RuntimeError, KeyError, ValueError, TypeError, AttributeError):
        pass
    return found


def _store_blur(database, rows):
    """Store new blur paths and drop the oldest rows past BLUR_LIMIT in the same transaction.

    INSERT OR REPLACE gives a stored URL a new rowid, so rowid order is write order.
    """
    database.execute('BEGIN IMMEDIATE')
    database.execute(BLUR_SCHEMA_SQL)
    database.executemany('INSERT OR REPLACE INTO blur_v1 (url, cached) VALUES (?, ?)', rows)
    database.execute('DELETE FROM blur_v1 WHERE rowid <= (SELECT MAX(rowid) FROM blur_v1) - ?', (BLUR_LIMIT,))
    database.execute('COMMIT')


def resolve_blurred(arts, db_path, rpc_batch, exists, warm=None):
    """Map each backdrop to the resized 16x9 file in Kodi's texture cache, or None.

    The first load of an image:// URL draws the full-size source before the resize lands,
    so the skin binds the cache file instead. The snapshot database keeps known paths, so a
    warm load sends no RPC. One batch resolves the other paths. warm(url) makes Kodi create a
    missing file; without warm, a backdrop that Kodi has not resized maps to None.
    """
    db_file = Path(db_path)
    urls = {art: blurred_art(art) for art in arts}
    pending = list(dict.fromkeys(urls.values()))
    stored = _with_snapshot_db(db_file, lambda database: _read_blur(database, pending), {})
    resolved = {url: path for url, path in stored.items() if exists(path)}
    missing = [url for url in pending if url not in resolved]
    found = _texture_lookup(missing, rpc_batch, exists) if missing else {}
    cold = [url for url in missing if url not in found]
    if warm and cold:
        for url in cold:
            warm(url)
        found.update(_texture_lookup(cold, rpc_batch, exists))
    if found:
        _with_snapshot_db(db_file, lambda database: _store_blur(database, list(found.items())))
    resolved.update(found)
    return {art: resolved.get(url) for art, url in urls.items()}
