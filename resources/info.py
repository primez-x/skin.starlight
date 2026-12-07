"""Info actions use Kodi database IDs. Person enrichment stays provider-owned."""
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import xbmc
import xbmcgui

_RES = str(Path(__file__).resolve().parent)
_LIB = str(Path(__file__).resolve().parent / 'lib')
for _entry in (_LIB, _RES):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)
from card_geometry import home_card_rect, live_card_rect, person_card_rect
from home import blurred_paths, rpc, rpc_batch, play, clear_home_cache
from home_content import capacity, duration_label, home_context_ids, playback
from info_content import landing_episode, library_id

INFO = 12003
PERSON = 11103


def initialize():
    window = xbmcgui.Window(INFO)
    request = str(time.monotonic_ns())
    window.setProperty('Starlight.Info.Request', request)
    # Read the native dialog record before focus enters a secondary container.
    media = xbmc.getInfoLabel('ListItem.DBTYPE')
    rawid = xbmc.getInfoLabel('ListItem.DBID')
    fanart = xbmc.getInfoLabel('ListItem.Art(fanart)')
    for key in ('Ready', 'Error', 'More', 'cast', 'CastPath', 'seasons', 'ShowID', 'Season', 'NextID',
                'Resume', 'Time', 'Duration', 'Genre', 'Progress', 'Media', 'DBID', 'Watched', 'SeasonCount',
                'Provider', 'ProviderKey', 'ProviderType', 'ProviderIdentity'):
        window.clearProperty('Starlight.Info.' + key)
    # Replace the previous record's backdrop at once. A cold backdrop shows the dark void layer
    # until warm_blur() loads the resized texture after the focus lands, so a slow decode never
    # delays the dialog or the focus.
    blurred = blurred_paths([fanart], warm=False)[fanart]
    if blurred:
        window.setProperty('Starlight.Info.Blurred', blurred)
    else:
        window.clearProperty('Starlight.Info.Blurred')

    def warm_blur():
        nonlocal blurred
        if blurred or window.getProperty('Starlight.Info.Request') != request:
            return
        blurred = blurred_paths([fanart])[fanart]
        if blurred and window.getProperty('Starlight.Info.Request') == request:
            window.setProperty('Starlight.Info.Blurred', blurred)

    def ready():
        window.setProperty('Starlight.Info.Ready', 'true')

    raw_genre = xbmc.getInfoLabel('ListItem.Genre')
    if raw_genre:
        parts = [part.strip() for part in re.split(r'\s*(?:/|,|·)\s*', raw_genre) if part.strip()]
        if parts:
            window.setProperty('Starlight.Info.Genre', ' · '.join(parts[:2]))
    if xbmc.getInfoLabel('ListItem.Property(Starlight.InLibrary)') == 'false':
        window.setProperty('Starlight.Info.Provider', 'true')
        key = xbmc.getInfoLabel('ListItem.Property(Starlight.ProviderKey)')
        if re.fullmatch(r'[A-Za-z0-9_-]{1,128}', key) and media in ('movie', 'tvshow'):
            window.setProperty('Starlight.Info.Duration', xbmc.getInfoLabel('ListItem.Duration'))
            window.setProperty('Starlight.Info.ProviderKey', key)
            window.setProperty('Starlight.Info.ProviderIdentity', 'plex.' + key)
            window.setProperty('Starlight.Info.ProviderType', 'show' if media == 'tvshow' else 'movie')
            window.setProperty('Starlight.Info.CastPath',
                               'plugin://plugin.video.plexkodiconnect/starlight/cast?rating_key=' + key)
            ready()
            land(window, 418, request=request)
        warm_blur()
        return
    if media not in ('movie', 'episode', 'tvshow', 'season'):
        ready()
        warm_blur()
        return
    try:
        dbid = library_id(rawid)
        window.setProperty('Starlight.Info.Media', media)
        window.setProperty('Starlight.Info.DBID', str(dbid))
        if media == 'season':
            details = rpc('VideoLibrary.GetSeasonDetails', {'seasonid': dbid,
                          'properties': ['season', 'tvshowid']})['seasondetails']
            showid, season = details['tvshowid'], details['season']
            detail = rpc('VideoLibrary.GetTVShowDetails', {'tvshowid': showid,
                         'properties': ['cast', 'art', 'playcount', 'genre']})['tvshowdetails']
        else:
            fields = ['cast', 'art', 'playcount']
            if media in ('movie', 'tvshow'):
                fields.append('genre')
            if media in ('movie', 'episode'):
                fields += ['runtime', 'resume']
            if media == 'episode':
                fields += ['tvshowid', 'season']
            detail = rpc('VideoLibrary.Get' + {'movie': 'Movie', 'episode': 'Episode',
                         'tvshow': 'TVShow'}[media] + 'Details',
                         {media + 'id': dbid, 'properties': fields})[media + 'details']
        if window.getProperty('Starlight.Info.Request') != request:
            return
        genres = [g.strip() for g in detail.get('genre', []) if isinstance(g, str) and g.strip()]
        if genres:
            window.setProperty('Starlight.Info.Genre', ' · '.join(genres[:2]))
        window.setProperty('Starlight.Info.cast', json.dumps([
            dict(actor, label=actor['name']) for actor in detail.get('cast', [])]))
        window.setProperty('Starlight.Info.CastPath',
                           f'plugin://skin.starlight/?source=cast&record={dbid}&ready={request}')
        window.setProperty('Starlight.Info.Watched', 'true' if detail.get('playcount') else '')
        state = playback(detail)
        templates = (xbmc.getLocalizedString(31039) or '%d h %d m',
                     xbmc.getLocalizedString(31019) or '%d m')
        for key, value in {'Resume': 'true' if state['resume'] else '',
                           'Progress': str(state['progress']),
                           'Time': duration_label(state['minutes'], *templates),
                           'Duration': duration_label(detail.get('runtime', 0) / 60, *templates)}.items():
            window.setProperty('Starlight.Info.' + key, value)
        for control in (9018, 9019):
            window.getControl(control).setPercent(state['progress'])
        # Shows, seasons and library episodes share the combined series view: the selected
        # episode's details above its season's episode row and the season tabs.
        if media in ('tvshow', 'season', 'episode'):
            showid = {'tvshow': dbid, 'season': showid if media == 'season' else 0,
                      'episode': detail.get('tvshowid', 0)}[media]
            showid = library_id(str(showid))
            episodes = rpc('VideoLibrary.GetEpisodes', {'tvshowid': showid,
                           'properties': ['season', 'episode', 'playcount', 'resume', 'runtime', 'lastplayed'],
                           'sort': {'method': 'episode', 'order': 'ascending'}}).get('episodes', [])
            if window.getProperty('Starlight.Info.Request') != request:
                return
            upnext = landing_episode(episodes)
            if media == 'episode':
                season = detail['season']
                target = next((row for row in episodes if row['episodeid'] == dbid), None)
            else:
                target = upnext if media == 'tvshow' else landing_episode(
                    [row for row in episodes if row['season'] == season])
                season = target['season'] if target else season if media == 'season' else 1
            seasons = sorted({row['season'] for row in episodes})
            season_fmt = xbmc.getLocalizedString(31040)
            window.setProperty('Starlight.Info.SeasonCount', str(sum(number > 0 for number in seasons)))
            window.setProperty('Starlight.Info.seasons', json.dumps([
                {'label': season_fmt % number, 'season': number} for number in seasons]))
            window.setProperty('Starlight.Info.ShowID', str(showid))
            window.setProperty('Starlight.Info.Season', str(season))
            marker = upnext if media == 'episode' else target
            window.setProperty('Starlight.Info.NextID', str(marker['episodeid']) if marker else '')
        ready()
        if media in ('tvshow', 'season', 'episode'):
            land(window, 550, target['episodeid'] if target else None, request)
        else:
            land(window, 9 if state['resume'] else 8, request=request)
    except (RuntimeError, ValueError, KeyError) as error:
        if window.getProperty('Starlight.Info.Request') != request:
            return
        xbmc.log('Starlight info: ' + str(error), xbmc.LOGERROR)
        window.setProperty('Starlight.Info.Error', 'true')
        ready()
        land(window, 8, request=request)
    warm_blur()


def rows_ready(control, request):
    """True when the container finished a listing that the current dialog request started.

    Video Info stays in memory, so 550 and 560 show the previous title's rows until the new
    listing replaces them. Each row carries the request of its listing in Starlight.Request.
    """
    return (not xbmc.getCondVisibility(f'Container({control}).IsUpdating')
            and int(xbmc.getInfoLabel(f'Container({control}).NumItems') or 0) > 0
            and xbmc.getInfoLabel(f'Container({control}).ListItemAbsolute(0).Property(Starlight.Request)') == request)


def land(window, control, target=None, request=None):
    monitor = xbmc.Monitor()
    deadline = time.monotonic() + 5
    while xbmc.getCondVisibility('Window.IsVisible(movieinformation)') and time.monotonic() < deadline:
        if request and window.getProperty('Starlight.Info.Request') != request:
            return
        if control != 550:
            window.setFocusId(control)
            return
        if rows_ready(control, request) and rows_ready(560, request):
            listing = window.getControl(control)
            count = int(xbmc.getInfoLabel(f'Container({control}).NumItems') or 0)
            tabs = window.getControl(560)
            season = window.getProperty('Starlight.Info.Season')
            for index in range(int(xbmc.getInfoLabel('Container(560).NumItems') or 0)):
                if xbmc.getInfoLabel(f'Container(560).ListItemAbsolute({index}).Property(Starlight.Season)') == season:
                    tabs.selectItem(index)
                    break
            index = next((n for n in range(count)
                          if xbmc.getInfoLabel(f'Container({control}).ListItemAbsolute({n}).DBID') == str(target)), 0)
            listing.selectItem(index)
            # Focus starts on Play; the row already selects the episode that Play starts.
            window.setFocusId(420)
            return
        if monitor.waitForAbort(.05):
            return
    if xbmc.getCondVisibility('Window.IsVisible(movieinformation)'):
        window.setFocusId(560)


def open_person():
    person = xbmcgui.Window(PERSON)
    info = xbmcgui.Window(INFO)
    name = xbmc.getInfoLabel('Container(250).ListItem.Label')
    if not name:
        return
    identity = {'name': name}
    if info.getProperty('Starlight.Info.Provider') == 'true':
        path = urlsplit(xbmc.getInfoLabel('Container(250).ListItem.FileNameAndPath'))
        args = parse_qs(path.query)
        if (path.scheme != 'plugin' or path.netloc != 'plugin.video.plexkodiconnect'
                or path.path != '/starlight/person' or path.fragment
                or any(len(values) != 1 for values in args.values())):
            return
        if ('person_key' in args and set(args) <= {'person_key', 'name'}
                and re.fullmatch(r'[0-9a-f]{24}', args['person_key'][0])
                and ('name' not in args or args['name'][0] == name)):
            identity = {'person_key': args['person_key'][0]}
        elif set(args) == {'name'} and args['name'][0] == name and len(name) <= 256:
            identity = {'name': name}
        else:
            return
    for key in ('Name', 'Thumb', 'Meta', 'Biography', 'CreditsPath', 'ImagesPath', 'ProviderKey'):
        person.clearProperty('Starlight.Person.' + key)
    person.setProperty('Starlight.Person.Name', name)
    person.setProperty('Starlight.Person.Thumb', xbmc.getInfoLabel('Container(250).ListItem.Art(thumb)'))
    person.setProperty('Starlight.Person.Meta', xbmc.getLocalizedString(31042))
    person.setProperty('Starlight.Person.Blurred', info.getProperty('Starlight.Info.Blurred'))
    person.setProperty('Starlight.Person.Tab', 'library')
    person.setProperty('Starlight.Person.Request', str(time.monotonic_ns()))
    # Close the modal info dialog before opening a normal custom window.
    xbmc.executebuiltin('Dialog.Close(movieinformation)')
    xbmc.executebuiltin('ActivateWindow(11103)')
    if xbmc.getCondVisibility('System.HasAddon(plugin.video.plexkodiconnect)'):
        path = 'plugin://plugin.video.plexkodiconnect/starlight/person?' + urlencode({
            **identity, 'request': person.getProperty('Starlight.Person.Request')})
        xbmc.executebuiltin('RunPlugin(' + path + ')')


def open_credit():
    media = xbmc.getInfoLabel('Container(700).ListItem.DBTYPE')
    if media not in ('movie', 'tvshow'):
        return
    dbid = library_id(xbmc.getInfoLabel('Container(700).ListItem.DBID'))
    detail = rpc('VideoLibrary.Get' + ('Movie' if media == 'movie' else 'TVShow') + 'Details',
                 {media + 'id': dbid, 'properties': ['title', 'file', 'art']})[media + 'details']
    path = f'videodb://tvshows/titles/{dbid}/' if media == 'tvshow' else detail['file']
    selected = xbmcgui.ListItem(label=detail['title'], path=path)
    selected.setArt(detail.get('art', {}))
    tag = selected.getVideoInfoTag()
    tag.setMediaType(media)
    tag.setDbId(dbid)
    xbmcgui.Dialog().info(selected)


def watched():
    window = xbmcgui.Window(INFO)
    media = window.getProperty('Starlight.Info.Media')
    dbid = library_id(window.getProperty('Starlight.Info.DBID'))
    value = 0 if window.getProperty('Starlight.Info.Watched') else 1
    if media in ('tvshow', 'season'):
        rows = rpc('VideoLibrary.GetEpisodes', {
            'tvshowid': library_id(window.getProperty('Starlight.Info.ShowID')),
            'properties': ['season']}).get('episodes', [])
        selected_season = window.getProperty('Starlight.Info.Season')
        calls = [
            ('VideoLibrary.SetEpisodeDetails', {'episodeid': row['episodeid'], 'playcount': value})
            for row in rows
            if media == 'tvshow' or str(row['season']) == selected_season
        ]
        for start in range(0, len(calls), 100):
            rpc_batch(calls[start:start + 100])
    elif media == 'episode':
        # An episode page marks the episode selected in the row; the header follows that episode.
        episode = selected_episode()
        if episode is None:
            return
        value = 0 if int(xbmc.getInfoLabel('Container(550).ListItem.PlayCount') or 0) else 1
        rpc('VideoLibrary.SetEpisodeDetails', {'episodeid': episode, 'playcount': value})
    elif media == 'movie':
        rpc('VideoLibrary.SetMovieDetails', {'movieid': dbid, 'playcount': value})
    window.setProperty('Starlight.Info.Watched', 'true' if value else '')
    window.setProperty('Starlight.Info.Revision', str(time.monotonic_ns()))
    clear_home_cache()


def selected_episode():
    """The episode selected in the row, or None while the row still holds the previous title."""
    request = xbmcgui.Window(INFO).getProperty('Starlight.Info.Request')
    if xbmc.getInfoLabel('Container(550).ListItem.Property(Starlight.Request)') != request:
        return None
    return library_id(xbmc.getInfoLabel('Container(550).ListItem.DBID'))


def play_episode(resume=True):
    dbid = selected_episode()
    if dbid is None:
        return
    xbmc.executebuiltin('Dialog.Close(movieinformation)', wait=True)
    play('episode', str(dbid), resume)


def show_more():
    window = xbmcgui.Window(INFO)
    window.setProperty('Starlight.Info.More', 'true')
    monitor = xbmc.Monitor()
    deadline = time.monotonic() + 2
    while xbmc.getCondVisibility('Window.IsVisible(movieinformation)') and time.monotonic() < deadline:
        for control in (6, 7, 10, 11, 12, 13, 14, 15, 411):
            if xbmc.getCondVisibility(f'Control.IsVisible({control}) + Control.IsEnabled({control})'):
                window.setFocusId(control)
                return
        if monitor.waitForAbort(.05):
            return


def show_cast():
    window = xbmcgui.Window(INFO)
    window.clearProperty('Starlight.Info.More')
    window.setProperty('Starlight.Info.Cast', 'true')
    monitor = xbmc.Monitor()
    deadline = time.monotonic() + 3
    settle = None
    while xbmc.getCondVisibility('Window.IsVisible(movieinformation)') and time.monotonic() < deadline:
        if xbmc.getCondVisibility('Control.IsVisible(250)'):
            if int(xbmc.getInfoLabel('Container(250).NumItems') or 0):
                window.setFocusId(250)
                return
            # A show loads cast only after the Cast tab opens. Give the listing time to start
            # and finish before the focus falls back to the tab row.
            settle = settle or time.monotonic() + .5
            if time.monotonic() >= settle and not xbmc.getCondVisibility('Container(250).IsUpdating'):
                window.setFocusId(400)
                return
        if monitor.waitForAbort(.05):
            return
    # A cast listing still loading at the deadline must not leave the focus on a hidden control.
    if xbmc.getCondVisibility('Window.IsVisible(movieinformation) + Control.IsVisible(250)'):
        window.setFocusId(400)


def context():
    if xbmcgui.getCurrentWindowDialogId() != 10106:
        return
    dialog = xbmcgui.Window(10106)
    underlying = xbmcgui.Window(xbmcgui.getCurrentWindowId())
    # A page may supply the focused card's screen rectangle before a native menu.
    raw = underlying.getProperty('Starlight.Context.CardRect')
    underlying.clearProperty('Starlight.Context.CardRect')
    count = 0
    while count < 100 and xbmc.getInfoLabel(f'Control.GetLabel({1001 + count})'):
        count += 1
    height = min(704, max(62, count * 64)) + 28
    width = 760
    x, y = (1920 - width) // 2, (1080 - height) // 2
    modal = any(xbmc.getCondVisibility(f'Window.IsVisible({window_id})')
                for window_id in (10100, 10101, 10103, 10147, 12000, 12002, INFO))
    if not raw and not modal:
        rect = context_anchor(underlying)
        raw = ','.join(map(str, rect)) if rect else ''
    if raw:
        try:
            left, top, cardwidth, cardheight = [int(value) for value in raw.split(',')]
            if min(left, top, cardwidth, cardheight) < 0 or not cardwidth or not cardheight:
                raise ValueError('Invalid card rectangle')
            width = 480
            x = left + cardwidth + 28 if left + cardwidth + 28 + width <= 1880 else left - width - 28
            x = min(1880 - width, max(40, x))
            y = min(1040 - height, max(40, top + (cardheight - height) // 2))
            dialog.setProperty('Starlight.Context.Card', 'true')
        except ValueError:
            dialog.clearProperty('Starlight.Context.Card')
    else:
        dialog.clearProperty('Starlight.Context.Card')
    if xbmcgui.getCurrentWindowDialogId() != 10106:
        return
    try:
        dialog.getControl(997).setPosition(x, y)
        dialog.getControl(997).setWidth(width)
        dialog.getControl(998).setWidth(width)
        dialog.getControl(998).setHeight(height)
        for index in range(count):
            dialog.getControl(1001 + index).setWidth(width - 28)
        dialog.setProperty('Starlight.Context.Ready', 'true')
    except RuntimeError:
        # The user closed the context menu while layout was running.
        return


def context_anchor(window):
    focused = window.getFocusId()
    window_id = xbmcgui.getCurrentWindowId()
    home = window_id == 10000 and focused in home_context_ids()
    person = window_id == PERSON and focused in {700, 710, 720}
    live = window_id == 11107 and focused in {610, 620}
    if not (home or person or live):
        from library import library_context_anchor
        return library_context_anchor(window, window_id, focused)
    top_nav = xbmc.getCondVisibility('Skin.String(Hub.Navigation,top_left) | Skin.String(Hub.Navigation,top_centre)')
    if person:
        return person_card_rect(focused, 0, top_nav)
    cursor = int(window.getControl(5502).getLabel() or 0)
    if live:
        return live_card_rect(focused, cursor, top_nav)
    scroll = int(window.getControl(5501).getLabel().split('/')[0] or 0)
    slot_count = capacity()[1]
    slots = [
        {
            'id': xbmc.getInfoLabel(f'Skin.String(Home.Widget.{slot}.Id)'),
            'state': xbmc.getInfoLabel(f'Skin.String(Home.Widget.{slot}.State)'),
            'layout': xbmc.getInfoLabel(f'Skin.String(Home.Widget.{slot}.Layout)'),
            'shape': xbmc.getInfoLabel(f'Skin.String(Home.Widget.{slot}.Shape)'),
            'target': xbmc.getInfoLabel(f'Skin.String(Home.Widget.{slot}.Target)'),
            'mode': xbmc.getInfoLabel(f'Skin.String(Home.Widget.{slot}.BoardMode)'),
        }
        for slot in range(1, slot_count + 1)
    ]
    return home_card_rect(focused, cursor, scroll, top_nav, slots)


if __name__ == '__main__':
    actions = {'initialize': initialize, 'person': open_person, 'credit': open_credit,
               'watched': watched, 'context': context,
               'more': show_more, 'cast': show_cast, 'play-episode': play_episode,
               'restart-episode': lambda: play_episode(resume=False)}
    try:
        if len(sys.argv) == 2 and sys.argv[1] in actions:
            actions[sys.argv[1]]()
    except (RuntimeError, ValueError) as error:
        xbmc.log('Starlight info action: ' + str(error), xbmc.LOGERROR)
        xbmcgui.Dialog().notification('Starlight', xbmc.getLocalizedString(31063))
