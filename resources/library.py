"""Connect native libraries, ranked search lists, and the shared Discover Board."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlencode

import xbmc
import xbmcgui
import xbmcplugin
import xbmcvfs

_RES = str(Path(__file__).resolve().parent)
_LIB = str(Path(__file__).resolve().parent / 'lib')
for _entry in (_LIB, _RES):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)
from card_geometry import discover_card_rect, library_card_rect, search_card_rect
from home import rpc, cached_blurred_art
from home_content import duration_label, playback
from library_content import HUBS, PKC, board_rows, edit_query, provider_item

SEARCH = 11100
SEARCH_PREFIX = 'Starlight.Search.'
DISCOVER = 11101
SOURCES = ('top', 'movies', 'tvshows', 'episodes', 'music', 'spotify',
           'people', 'collections', 'genres', 'plex')
VIEW_IDS = tuple(range(4200, 4226))
# Combined is the only view for a show's seasons: season tabs (4226) over an episode row (4227).
COMBINED, COMBINED_EPISODES = 4226, 4227
VIEW_LABELS = (
    (4200, 31414), (4201, 31415), (4202, 31416), (4203, 31417), (4204, 31418),
    (4205, 31419), (4206, 31405), (4207, 31406), (4208, 31407), (4209, 31408),
    (4210, 31409), (4211, 31410), (4212, 31411), (4213, 31412), (4214, 31420),
    (4215, 31413), (4216, 31421), (4217, 31422), (4218, 31423), (4219, 31424),
    (4220, 31425), (4221, 31426), (4222, 31427), (4223, 31428), (4224, 31429),
    (4225, 31430),
)


def selected(control, field):
    return xbmc.getInfoLabel(f'Container({control}).ListItem.{field}')


def helper(command, *arguments):
    # Query text stays in the Home property, outside command strings.
    if not xbmcgui.Window(10000).getProperty('Starlight.Service'):
        # NotifyAll reaches only a listening service. At boot, during an update restart or after
        # a crash, RunScript starts the command in a new interpreter.
        xbmc.executebuiltin(','.join(('RunScript(script.starlight', command, *arguments)) + ')')
        return
    payload = {}
    for item in arguments:
        key, sep, value = item.partition('=')
        if sep:
            payload[key] = value
    xbmc.executeJSONRPC(json.dumps({
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'JSONRPC.NotifyAll',
        'params': {'sender': 'script.starlight', 'message': command, 'data': payload},
    }))


@contextmanager
def search_state(connection=None):
    """Serialize Search owner changes across Kodi's separate interpreters."""
    import sqlite3
    owned = connection is None
    if owned:
        connection = sqlite3.connect(
            xbmcvfs.translatePath('special://temp/starlight-search-state.db'),
            timeout=5.0,
            isolation_level=None,
        )
    try:
        connection.execute('BEGIN IMMEDIATE')
        try:
            yield
        finally:
            if connection.in_transaction:
                connection.execute('COMMIT')
    finally:
        if owned:
            connection.close()


class SearchMonitor(xbmc.Monitor):
    """Own ordered input, request generations, and visible Search state."""

    # Seconds without a staged answer before a Busy request ends with the helper error. A lost
    # helper command (a service that stopped after the request) must not spin forever.
    TIMEOUT = 30

    def __init__(self):
        import sqlite3
        import threading
        super().__init__()
        self.window = xbmcgui.Window(SEARCH)
        self.home = xbmcgui.Window(10000)
        self.token = str(time.monotonic_ns())
        self.generation = 0
        self.query = self.response = self.recent = None
        self.request = ''
        self.answered = 0.0
        self.previous_art = None
        self._state_lock = threading.Lock()
        self._db = sqlite3.connect(
            xbmcvfs.translatePath('special://temp/starlight-search-state.db'),
            timeout=5.0,
            isolation_level=None,
            check_same_thread=False,
        )
        try:
            self._db.execute('PRAGMA journal_mode=WAL')
            self._db.execute('PRAGMA synchronous=OFF')
            self._db.execute('PRAGMA temp_store=MEMORY')
        except sqlite3.OperationalError:
            pass
        with self._state_lock, search_state(self._db):
            if xbmcgui.getCurrentWindowId() == SEARCH and not self.home.getProperty(SEARCH_PREFIX + 'Monitor'):
                for name in ('Request', 'Busy', 'Keyboard'):
                    self.home.clearProperty(SEARCH_PREFIX + name)
                self.home.setProperty(SEARCH_PREFIX + 'Monitor', self.token)
                if not self.active():
                    self.clear_owned()

    def active(self):
        return (xbmcgui.getCurrentWindowId() == SEARCH
                and self.home.getProperty(SEARCH_PREFIX + 'Monitor') == self.token)

    def set_query(self, query):
        self.home.setProperty(SEARCH_PREFIX + 'Query', query[:256])

    def onNotification(self, sender, method, data):
        if sender != 'skin.starlight' or not method.startswith('Other.search.'):
            return
        with self._state_lock, search_state(self._db):
            if not self.active():
                return
            event = method[len('Other.search.'):]
            keyboard = self.home.getProperty(SEARCH_PREFIX + 'Keyboard')
            if event.startswith('key.') and not keyboard:
                try:
                    query = edit_query(self.home.getProperty(SEARCH_PREFIX + 'Query'), event[4:])
                except ValueError:
                    return
                self.set_query(query)
            elif event.startswith('recent.') and not keyboard:
                index = event[len('recent.'):]
                recent = json.loads(self.home.getProperty(SEARCH_PREFIX + 'Recent') or '[]')
                if re.fullmatch(r'[1-9][0-9]?', index) and int(index) <= len(recent):
                    self.set_query(recent[int(index) - 1])
            elif event == 'keyboard' and not keyboard:
                self.home.clearProperty(SEARCH_PREFIX + 'Keyboard.Opened.' + self.token)
                self.home.setProperty(SEARCH_PREFIX + 'Keyboard', self.token)
                self.window.clearProperty(SEARCH_PREFIX + 'ReturnResults')
                xbmc.executebuiltin('RunScript(special://skin/resources/library.py,search-keyboard,' + self.token + ')')
            elif event == 'keyboard.closed.' + keyboard and keyboard:
                if self.home.getProperty(SEARCH_PREFIX + 'Keyboard.Opened.' + keyboard) == 'true':
                    keyboard_window = xbmcgui.Window(10103)
                    self.set_query(keyboard_window.getControl(312).getText())
                self.home.clearProperty(SEARCH_PREFIX + 'Keyboard.Opened.' + keyboard)
                self.update_request()
                if self.window.getProperty(SEARCH_PREFIX + 'ReturnResults'):
                    self.window.clearProperty(SEARCH_PREFIX + 'ReturnResults')
                    search_results()
                else:
                    xbmc.executebuiltin('SetFocus(30)', True)
                self.home.clearProperty(SEARCH_PREFIX + 'Keyboard')
            elif event == 'results' and not keyboard:
                search_results()

    def update_request(self):
        query = self.home.getProperty(SEARCH_PREFIX + 'Query')[:256]
        if query == self.query:
            return
        self.query = query
        if self.request:
            self.home.clearProperty(SEARCH_PREFIX + 'Response.' + self.request)
        self.generation += 1
        self.request = self.token + '.' + str(self.generation)
        self.response = None
        self.answered = time.monotonic()
        self.home.setProperty(SEARCH_PREFIX + 'Request', self.request)
        self.home.setProperty(SEARCH_PREFIX + 'Busy', self.request if query.strip() else '')
        if xbmc.getCondVisibility('System.HasAddon(script.starlight)'):
            helper('search', 'plex=true', 'request=' + self.request)
        else:
            self.home.setProperty(SEARCH_PREFIX + 'Errors', 'helper')
            self.home.clearProperty(SEARCH_PREFIX + 'Busy')

    def publish_response(self):
        if not self.request or self.home.getProperty(SEARCH_PREFIX + 'Request') != self.request:
            return
        key = SEARCH_PREFIX + 'Response.' + self.request
        response = self.home.getProperty(key)
        if not response or response == self.response:
            return
        payload = json.loads(response)
        if not self.active():
            return
        self.response = response
        self.answered = time.monotonic()
        self.home.setProperty(SEARCH_PREFIX + 'Results', json.dumps(payload['rows'], ensure_ascii=False, sort_keys=True))
        self.home.setProperty(SEARCH_PREFIX + 'Errors', ','.join(payload['errors']))
        for source in SOURCES:
            self.home.setProperty(SEARCH_PREFIX + 'Count.' + source, str(payload['counts'][source]))
        self.window.setProperty(SEARCH_PREFIX + 'Revision', str(time.monotonic_ns()))
        if payload['done']:
            self.home.clearProperty(SEARCH_PREFIX + 'Busy')
            self.home.clearProperty(key)

    def refresh(self):
        with self._state_lock, search_state(self._db):
            if not self.active():
                return
            if (self.home.getProperty(SEARCH_PREFIX + 'Keyboard') == self.token
                    and self.home.getProperty(SEARCH_PREFIX + 'Keyboard.Opened.' + self.token) == 'true'
                    and xbmc.getCondVisibility('Window.IsVisible(10103)')):
                keyboard_window = xbmcgui.Window(10103)
                self.set_query(keyboard_window.getControl(312).getText())
            self.update_request()
            self.publish_response()
            if (self.request and self.home.getProperty(SEARCH_PREFIX + 'Busy') == self.request
                    and time.monotonic() - self.answered > self.TIMEOUT):
                errors = {name for name in self.home.getProperty(SEARCH_PREFIX + 'Errors').split(',') if name}
                self.home.setProperty(SEARCH_PREFIX + 'Errors', ','.join(sorted(errors | {'helper'})))
                self.home.clearProperty(SEARCH_PREFIX + 'Busy')
            recent = self.home.getProperty(SEARCH_PREFIX + 'Recent')
            if recent != self.recent:
                self.recent = recent
                self.window.setProperty(SEARCH_PREFIX + 'RecentRevision', str(time.monotonic_ns()))
            control = int(self.window.getProperty(SEARCH_PREFIX + 'Container') or 610)
            art = selected(control, 'Art(fanart)') or selected(control, 'Art(thumb)')
            if art != self.previous_art:
                self.previous_art = art
                self.home.setProperty(SEARCH_PREFIX + 'Art.' + self.token, art)
            response = self.home.getProperty(SEARCH_PREFIX + 'ArtResponse.' + self.token)
            if response:
                payload = json.loads(response)
                if payload['art'] == self.previous_art and self.active():
                    self.window.setProperty('Starlight.Library.Blurred', payload['blur'])
                self.home.clearProperty(SEARCH_PREFIX + 'ArtResponse.' + self.token)

    def clear_owned(self):
        for name in ('Monitor', 'Keyboard'):
            if self.home.getProperty(SEARCH_PREFIX + name) == self.token:
                self.home.clearProperty(SEARCH_PREFIX + name)
        for name in ('Request', 'Busy'):
            if self.home.getProperty(SEARCH_PREFIX + name).startswith(self.token + '.'):
                self.home.clearProperty(SEARCH_PREFIX + name)
        for name in ('Art.', 'ArtResponse.', 'Keyboard.Opened.'):
            self.home.clearProperty(SEARCH_PREFIX + name + self.token)
        if self.request:
            self.home.clearProperty(SEARCH_PREFIX + 'Response.' + self.request)

    def close(self):
        with self._state_lock:
            with search_state(self._db):
                self.clear_owned()
            if self._db is not None:
                self._db.close()
                self._db = None

    def __del__(self):
        database = getattr(self, '_db', None)
        if database is not None:
            try:
                database.close()
            except Exception:
                pass
            self._db = None


def search_monitor():
    monitor = SearchMonitor()
    try:
        if monitor.active():
            xbmc.executebuiltin('RunScript(special://skin/resources/library.py,search-art,' + monitor.token + ')')
        while monitor.active():
            monitor.refresh()
            if monitor.waitForAbort(.05):
                break
    finally:
        monitor.close()


def search_art(token):
    """Fetch the latest backdrop without delaying the Search input owner."""
    home = xbmcgui.Window(10000)
    key = SEARCH_PREFIX + 'Art.' + token
    response = SEARCH_PREFIX + 'ArtResponse.' + token
    monitor = xbmc.Monitor()
    previous = None
    current = lambda: (home.getProperty(SEARCH_PREFIX + 'Monitor') == token
                       and xbmcgui.getCurrentWindowId() == SEARCH)
    try:
        while current():
            art = home.getProperty(key)
            if art != previous:
                previous = art
                try:
                    blurred = cached_blurred_art(art) if art else 'special://skin/media/background_void.png'
                except (RuntimeError, ValueError, KeyError, OSError):
                    xbmc.log('Starlight Search backdrop is unavailable.', xbmc.LOGWARNING)
                    blurred = 'special://skin/media/background_void.png'
                if current() and home.getProperty(key) == art:
                    home.setProperty(response, json.dumps({'art': art, 'blur': blurred}))
            if monitor.waitForAbort(.05):
                break
    finally:
        home.clearProperty(key)
        home.clearProperty(response)


def search_listing(handle, args):
    """Read the helper cache through a native provider so Kodi dispatches clicks."""
    source = args.get('row', ['top'])[0]
    if source not in (*SOURCES, 'recent'):
        xbmcplugin.endOfDirectory(handle, succeeded=False)
        return
    home = xbmcgui.Window(10000)
    if source == 'recent':
        for query in json.loads(home.getProperty('Starlight.Search.Recent') or '[]')[:10]:
            item = xbmcgui.ListItem(label=query)
            xbmcplugin.addDirectoryItem(handle, '', item, isFolder=False)
    else:
        rows = json.loads(home.getProperty('Starlight.Search.Results') or '{}').get(source, [])
        shapes = {'movie': 'poster', 'tvshow': 'poster', 'episode': 'landscape', 'song': 'square',
                  'album': 'square', 'artist': 'circle', 'person': 'circle', 'set': 'poster', 'genre': 'square'}
        for record in rows[:20 if source == 'top' else 100]:
            kind = record['type']
            label = {'library': 'Library', 'spotify': 'Spotify', 'plex': 'Plex'}[record['source']]
            artist = record.get('artist') or ''
            artist = ' / '.join(artist) if isinstance(artist, list) else artist
            media_label = {'tvshow': 'TV show', 'set': 'Collection'}.get(kind, kind.title())
            detail = ' · '.join(value for value in (label, media_label, artist) if value)
            path = record.get('path') or 'plugin://skin.starlight/?' + urlencode(
                {'source': 'searchresults', 'row': source, 'record': record['id']})
            item = xbmcgui.ListItem(label=record['title'], label2=detail, path=path)
            item.setArt(record.get('art') or {})
            item.setProperty('Starlight.Search.Record', json.dumps(record, ensure_ascii=False))
            item.setProperty('Starlight.Search.Shape', shapes[kind])
            item.setProperty('Starlight.Search.Type', kind)
            item.setProperty('IsPlayable', 'false')
            xbmcplugin.addDirectoryItem(handle, item.getPath(), item, isFolder=False)
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def music_listing(handle):
    rows = []
    if xbmc.getCondVisibility('System.HasAddon(plugin.audio.spotifykodiconnect)'):
        rows.extend(((31439, 'plugin://plugin.audio.spotifykodiconnect/?action=browse_main_library', 'music'),
                     (31478, 'plugin://plugin.audio.spotifykodiconnect/?action=browse_saved_tracks', 'music'),
                     (31479, 'plugin://plugin.audio.spotifykodiconnect/?action=browse_saved_albums', 'music'),
                     (31480, 'plugin://plugin.audio.spotifykodiconnect/?action=browse_main_explore', 'discover'),
                     (31462, 'plugin://plugin.audio.spotifykodiconnect/?action=search', 'search')))
    rows.extend(((31460, 'musicdb://', 'music'), (31461, 'addons://sources/audio/', 'music')))
    for label, path, icon in rows:
        item = xbmcgui.ListItem(label=xbmc.getLocalizedString(label), path=path)
        item.setArt({'thumb': 'special://skin/media/icons/' + icon + '.png'})
        item.setProperty('IsPlayable', 'false')
        xbmcplugin.addDirectoryItem(handle, path, item, isFolder=True)
    xbmcplugin.setContent(handle, 'files')
    xbmcplugin.setPluginCategory(handle, xbmc.getLocalizedString(31400))
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def search_keyboard(token):
    home = xbmcgui.Window(10000)
    try:
        if (home.getProperty(SEARCH_PREFIX + 'Monitor') != token
                or home.getProperty(SEARCH_PREFIX + 'Keyboard') != token
                or xbmcgui.getCurrentWindowId() != SEARCH):
            return
        window = xbmcgui.Window(SEARCH)
        window.setProperty(SEARCH_PREFIX + 'Source', 'top')
        window.getControl(600).selectItem(0)
        keyboard = xbmc.Keyboard(home.getProperty(SEARCH_PREFIX + 'Query'), '')
        keyboard.doModal()
    finally:
        xbmc.executebuiltin('NotifyAll(skin.starlight,search.keyboard.closed.' + token + ')')


def keyboard_ready():
    # Keep the native window alive while Python holds the borrowed edit control.
    keyboard_window = xbmcgui.Window(10103)
    home = xbmcgui.Window(10000)
    token = home.getProperty(SEARCH_PREFIX + 'Keyboard')
    if (token and token == home.getProperty(SEARCH_PREFIX + 'Monitor')
            and xbmcgui.getCurrentWindowId() == SEARCH):
        field = keyboard_window.getControl(312)
        field.setPosition(196, 46)
        field.setWidth(1424)
    else:
        field = keyboard_window.getControl(312)
        field.setPosition(196, 154)
        field.setWidth(1644)



def search_source():
    source = selected(600, 'Property(Source)')
    if source in SOURCES:
        window = xbmcgui.Window(SEARCH)
        window.setProperty('Starlight.Search.Source', source)
        target = 610 if source == 'top' else 620
        if int(xbmcgui.Window(10000).getProperty('Starlight.Search.Count.' + source) or 0):
            window.setFocusId(target)


def discover_listing(handle, args):
    hub = args.get('hub', ['trending'])[0]
    part = args.get('part', ['feature'])[0]
    if hub not in HUBS or part not in ('feature', 'tiles', 'row'):
        xbmcplugin.endOfDirectory(handle, succeeded=False)
        return
    home = xbmcgui.Window(10000)
    key = 'Starlight.Discover.Snapshot.' + hub
    try:
        snapshot = discover_snapshot(hub, home, key)
        hours_fmt = xbmc.getLocalizedString(31039)
        mins_fmt = xbmc.getLocalizedString(31019)
        for record in board_rows(snapshot['records'], part):
            properties = {name.casefold(): value for name, value in record.get('customproperties', {}).items()}
            path = provider_item(properties.get('starlight.infopath', ''))
            if not path:
                continue
            item = xbmcgui.ListItem(label=record.get('title') or record.get('label', ''), path=path)
            art = record.get('art', {})
            item.setArt(art)
            item.setProperty('IsPlayable', 'false')
            item.setProperty('Starlight.InfoPath', path)
            item.setProperty('Starlight.Source', 'Plex')
            item.setProperty('Starlight.ProviderKey', properties.get('starlight.providerkey', ''))
            item.setProperty('Starlight.Duration', duration_label(record.get('runtime', 0) / 60,
                             hours_fmt, mins_fmt) if record.get('runtime', 0) > 0 else '')
            tag = item.getVideoInfoTag()
            tag.setTitle(record.get('title') or record.get('label', ''))
            tag.setYear(record.get('year', 0))
            tag.setGenres(record.get('genre', []))
            tag.setPlot(record.get('plot', ''))
            tag.setDuration(record.get('runtime', 0))
            xbmcplugin.addDirectoryItem(handle, path, item, isFolder=False)
        xbmcplugin.setContent(handle, 'videos')
        xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    except (RuntimeError, ValueError, KeyError, OSError) as error:
        xbmc.log('Starlight Discover: ' + str(error), xbmc.LOGERROR)
        xbmcplugin.endOfDirectory(handle, succeeded=False)


def discover_snapshot(hub, home, key):
    """Serialize the two Board loads across Kodi's separate plugin interpreters."""
    lock = Path(xbmcvfs.translatePath('special://temp/')) / ('starlight-discover-' + hub + '.lock')
    monitor = xbmc.Monitor()
    deadline = time.monotonic() + 60
    while True:
        snapshot = json.loads(home.getProperty(key) or '{}')
        if time.time() - snapshot.get('time', 0) < 30:
            return snapshot
        try:
            descriptor = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(descriptor)
            break
        except FileExistsError:
            # A process crash leaves no active owner; bound that recovery to an old lock.
            try:
                if time.time() - lock.stat().st_mtime > 180:
                    lock.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() >= deadline or monitor.waitForAbort(.1):
                raise RuntimeError('Discover source did not finish')
    try:
        snapshot = json.loads(home.getProperty(key) or '{}')
        if time.time() - snapshot.get('time', 0) >= 30:
            records = rpc('Files.GetDirectory', {'directory': PKC + 'discover?hub=' + hub,
                          'media': 'video', 'properties': ['title', 'art', 'year', 'runtime', 'genre', 'plot', 'customproperties']}).get('files', [])
            snapshot = {'time': time.time(), 'records': records}
            home.setProperty(key, json.dumps(snapshot))
        return snapshot
    finally:
        lock.unlink(missing_ok=True)


def discover_open():
    control = xbmcgui.Window(DISCOVER).getFocusId()
    if control not in (510, 511, 512):
        return
    path = provider_item(selected(control, 'Property(Starlight.InfoPath)'))
    if path:
        # PKC resolves exact library identity or opens provider-only native information.
        xbmc.executebuiltin('RunPlugin(' + path + ')')


def discover_tab():
    hub = selected(600, 'Property(Hub)')
    if hub in HUBS:
        xbmcgui.Window(DISCOVER).setProperty('Starlight.Discover.Hub', hub)
        xbmcgui.Window(DISCOVER).setFocusId(510)


def views():
    if xbmc.getCondVisibility('Container.Content(seasons)'):
        # Seasons always use Combined; there is nothing else to pick.
        xbmcgui.Window(xbmcgui.getCurrentWindowId()).setFocusId(COMBINED)
        return
    names = [xbmc.getLocalizedString(string_id) for _, string_id in VIEW_LABELS]
    window = xbmcgui.Window(xbmcgui.getCurrentWindowId())
    current = window.getProperty('Starlight.Library.Container')
    index = xbmcgui.Dialog().select(xbmc.getLocalizedString(31431), names,
                                   preselect=VIEW_IDS.index(int(current)) if current.isdecimal() and int(current) in VIEW_IDS else 0)
    if index >= 0:
        identity = VIEW_IDS[index]
        window.setProperty('Starlight.Library.Container', str(identity))
        xbmc.executebuiltin(f'Container.SetViewMode({identity})')
        window.setFocusId(identity)


def category(control):
    path = selected(control, 'FolderPath')
    # Native directory URLs contain only database paths and numeric query values.
    if re.fullmatch(r'(?:videodb|musicdb)://[A-Za-z0-9_/?=&.%-]+', path):
        window = xbmcgui.Window(xbmcgui.getCurrentWindowId())
        window.setProperty('Starlight.Library.Genre', selected(control, 'Label'))
        xbmc.executebuiltin('Container.Update(' + path + ')')
        window.setFocusId(int(window.getProperty('Starlight.Library.Container') or 4212))


def select_next_episode(done):
    """Select the season's resume or next episode in the Combined row once per season listing.

    Returns the season folder whose row has been handled. The row first holds the previous
    season's episodes, so the selection waits until the listing matches the selected tab.
    """
    if not xbmc.getCondVisibility(f'Control.IsVisible({COMBINED})'):
        return None
    key = selected(COMBINED, 'FolderPath')
    if not key or key == done:
        return done
    count = int(xbmc.getInfoLabel(f'Container({COMBINED_EPISODES}).NumItems') or 0)
    season = selected(COMBINED, 'Season')
    first = xbmc.getInfoLabel(f'Container({COMBINED_EPISODES}).ListItemAbsolute(0).Season')
    if (xbmc.getCondVisibility(f'Container({COMBINED_EPISODES}).IsUpdating') or not count
            or (season not in ('', '-1') and first != season)):
        return done
    index = next((n for n in range(count) if xbmc.getInfoLabel(
        f'Container({COMBINED_EPISODES}).ListItemAbsolute({n}).Property(Starlight.Next)') == 'true'), None)
    if index is not None:
        # Control.Move shifts the selection without focus. A Python ControlList wrapper for this
        # media-window list crashed Kodi 21 (p3i) on the first selectItem.
        current = int(xbmc.getInfoLabel(f'Container({COMBINED_EPISODES}).CurrentItem') or 1) - 1
        if index != current:
            xbmc.executebuiltin(f'Control.Move({COMBINED_EPISODES},{index - current})', True)
    return key


def page_monitor(kind):
    window_id = xbmcgui.getCurrentWindowId()
    window = xbmcgui.Window(window_id)
    token = str(time.monotonic_ns())
    window.setProperty('Starlight.Library.Monitor', token)
    monitor = xbmc.Monitor()
    previous = ''
    previous_record = None
    pending_record = None
    pending_since = 0.0
    previous_container = window.getProperty('Starlight.Library.Container')
    combined_key = None
    hours_fmt = xbmc.getLocalizedString(31039)
    mins_fmt = xbmc.getLocalizedString(31019)
    left_fmt = xbmc.getLocalizedString(31018)
    expected = (DISCOVER,) if kind == 'discover' else (10025, 10502)
    while window_id in expected and xbmcgui.getCurrentWindowId() == window_id and window.getProperty('Starlight.Library.Monitor') == token:
        focused = window.getFocusId()
        if (focused in VIEW_IDS or focused == COMBINED) and kind != 'discover':
            focused_str = str(focused)
            if focused_str != previous_container:
                window.setProperty('Starlight.Library.Container', focused_str)
                previous_container = focused_str
        control = focused if kind == 'discover' and focused in (510, 511, 512) else 510 if kind == 'discover' else int(previous_container or 4212)
        art = selected(control, 'Art(fanart)') or selected(control, 'Art(thumb)')
        if art != previous:
            previous = art
            window.setProperty('Starlight.Library.Blurred', cached_blurred_art(art))
        if kind == 'library' and focused != COMBINED_EPISODES:
            combined_key = select_next_episode(combined_key)
        if kind == 'library':
            record = (control, selected(control, 'DBTYPE'), selected(control, 'DBID'))
            if record != previous_record:
                previous_record = record
                window.clearProperty('Starlight.Library.Time')
                media, rawid = record[1:]
                if media in ('episode', 'song') and rawid.isdecimal() and int(rawid) > 0:
                    pending_record = record
                    pending_since = time.monotonic()
                else:
                    pending_record = None
            elif pending_record is not None and time.monotonic() - pending_since >= 0.12:
                _, media, rawid = pending_record
                pending_record = None
                try:
                    if media == 'episode':
                        details = rpc('VideoLibrary.GetEpisodeDetails', {'episodeid': int(rawid),
                                      'properties': ['runtime', 'resume']})['episodedetails']
                        state = playback(details)
                        duration = duration_label(state['minutes'], hours_fmt, mins_fmt)
                        value = left_fmt % duration if state['resume'] else duration
                    else:
                        details = rpc('AudioLibrary.GetSongDetails', {'songid': int(rawid),
                                      'properties': ['duration']})['songdetails']
                        value = duration_label(details.get('duration', 0) / 60, hours_fmt, mins_fmt)
                    window.setProperty('Starlight.Library.Time', value)
                except (RuntimeError, KeyError) as error:
                    xbmc.log('Starlight library duration: ' + str(error), xbmc.LOGWARNING)
        if monitor.waitForAbort(.15):
            break
    if window.getProperty('Starlight.Library.Monitor') == token:
        window.clearProperty('Starlight.Library.Monitor')



def search_results():
    if xbmcgui.getCurrentWindowId() != SEARCH:
        return
    window = xbmcgui.Window(SEARCH)
    source = window.getProperty('Starlight.Search.Source') or 'top'
    home = xbmcgui.Window(10000)
    if not home.getProperty('Starlight.Search.Query'):
        target = 50 if int(xbmc.getInfoLabel('Container(50).NumItems') or 0) else 30
    elif source != 'top':
        target = 620 if int(home.getProperty('Starlight.Search.Count.' + source) or 0) else 600
    else:
        target = next((610 + index for index, name in enumerate(SOURCES)
                       if int(home.getProperty('Starlight.Search.Count.' + name) or 0)), 30)
    xbmc.executebuiltin('SetFocus(' + str(target) + ')', True)


def library_context_anchor(window, window_id, focused):
    """Compute the selected card rectangle from precomputed geometry and scroll metrics."""
    allowed = (set(VIEW_IDS) if window_id in (10025, 10502)
               else set(range(610, 621)) if window_id == SEARCH
               else {510, 511, 512} if window_id == DISCOVER else set())
    if focused not in allowed:
        return None
    top_nav = xbmc.getCondVisibility('Skin.String(Hub.Navigation,top_left) | Skin.String(Hub.Navigation,top_centre)')
    cursor = int(window.getControl(6502).getLabel() or 0)
    if window_id in (10025, 10502):
        return library_card_rect(focused, cursor, top_nav)
    scroll = int(window.getControl(6501).getLabel().split('/')[0] or 0)
    if window_id == DISCOVER:
        return discover_card_rect(focused, cursor, scroll, top_nav)
    home = xbmcgui.Window(10000)
    shape = window.getControl(6503).getLabel()
    counts = {name: int(home.getProperty('Starlight.Search.Count.' + name) or 0) for name in SOURCES}
    keyboard = home.getProperty(SEARCH_PREFIX + 'Keyboard')
    keyboard_active = bool(keyboard and keyboard == home.getProperty(SEARCH_PREFIX + 'Monitor'))
    return search_card_rect(focused, cursor, scroll, top_nav, shape, counts, keyboard_active=keyboard_active)


if __name__ == '__main__':
    actions = {'search-monitor': search_monitor, 'keyboard-ready': keyboard_ready,
               'search-source': search_source, 'discover-tab': discover_tab,
               'discover-open': discover_open, 'views': views,
               'library-monitor': lambda: page_monitor('library'),
               'discover-monitor': lambda: page_monitor('discover')}
    try:
        if len(sys.argv) == 2 and sys.argv[1] in actions:
            actions[sys.argv[1]]()
        elif len(sys.argv) == 3 and sys.argv[1] in ('search-keyboard', 'search-art') and sys.argv[2].isdigit():
            {'search-keyboard': search_keyboard, 'search-art': search_art}[sys.argv[1]](sys.argv[2])
        elif len(sys.argv) == 3 and sys.argv[1] == 'category' and sys.argv[2] in ('700', '701'):
            category(int(sys.argv[2]))
    except (RuntimeError, ValueError, KeyError, OSError) as error:
        xbmc.log('Starlight library: ' + str(error), xbmc.LOGERROR)
