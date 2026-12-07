"""Expose native library widgets through the skin's own content provider."""
import json
from pathlib import Path
import sys
import uuid
from urllib.parse import parse_qs

import xbmc
import xbmcgui
import xbmcplugin
import xbmcvfs

_LIB = str(Path(__file__).resolve().parent / 'lib')
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)
from home_content import (
    clear_snapshots, duration_label, library_items, native_cache_key, native_items,
    partition, playback, resolve_blurred, rpc_result, shared_snapshot, validate_native_path,
)
from info_content import episode_items, landing_episode, library_id, person_items

BOARD_TOKEN = 'Starlight.Board.Token'
BOARD_TTL = 15
BLUR_FALLBACK = 'special://skin/media/background_void.png'


def snapshot_db():
    return Path(xbmcvfs.translatePath('special://temp/')) / 'starlight-board-cache.db'


def active_board_token():
    home = xbmcgui.Window(10000)
    token = home.getProperty(BOARD_TOKEN)
    if not token:
        token = uuid.uuid4().hex
        home.setProperty(BOARD_TOKEN, token)
    return token


def rpc(method, params):
    return rpc_result(json.loads(xbmc.executeJSONRPC(json.dumps(
        {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}))))


def rpc_batch(calls):
    if not calls:
        return []
    payload = [
        {'jsonrpc': '2.0', 'id': index, 'method': method, 'params': params}
        for index, (method, params) in enumerate(calls, 1)
    ]
    raw = json.loads(xbmc.executeJSONRPC(json.dumps(payload)))
    if not isinstance(raw, list):
        raise RuntimeError('Kodi library batch query failed')
    by_id = {entry.get('id'): entry for entry in raw}
    return [rpc_result(by_id[index]) for index in range(1, len(calls) + 1)]


def warm_texture(url):
    # Opening the image URL makes Kodi decode the source and write the resized cache file.
    try:
        xbmcvfs.File(url).close()
    except (RuntimeError, OSError):
        pass


def blurred_paths(arts, warm=True):
    """Map backdrops to Kodi's resized 16x9 cache files. Without warm, a cold backdrop maps to None."""
    return resolve_blurred(arts, snapshot_db(), rpc_batch, xbmcvfs.exists, warm_texture if warm else None)


def cached_blurred_art(art):
    return blurred_paths([art])[art] or BLUR_FALLBACK


def listing():
    handle = int(sys.argv[1])
    args = parse_qs(sys.argv[2].lstrip('?'))
    source = args.get('source', ['continue'])[0]
    part = args.get('part', ['row'])[0]
    if source == 'queueresults':
        from player import queue_listing
        queue_listing(handle, args)
        return
    if source == 'searchresults':
        from library import search_listing
        search_listing(handle, args)
        return
    if source == 'music':
        from library import music_listing
        music_listing(handle)
        return
    if source == 'discover':
        from library import discover_listing
        discover_listing(handle, args)
        return
    if source in ('infoepisodes', 'person', 'cast', 'episodecast', 'seasons'):
        info_listing(handle, source, args)
        return
    if source == 'native':
        native_listing(handle, args, part)
        return
    if source not in ('continue', 'next', 'movies', 'episodes') or part not in ('feature', 'tiles', 'row'):
        xbmcplugin.endOfDirectory(handle, succeeded=False)
        return
    try:
        rows = shared_snapshot('source:' + source, active_board_token, BOARD_TTL,
                               lambda: library_items(source, rpc, rpc_batch=rpc_batch), snapshot_db())
    except (RuntimeError, ValueError) as error:
        xbmc.log(str(error), xbmc.LOGERROR)
        xbmcplugin.endOfDirectory(handle, succeeded=False)
        return
    add_videos(handle, partition(rows, part), source)
    xbmcplugin.setContent(handle, 'videos')
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def native_listing(handle, args, part):
    media = args.get('media', [''])[0]
    path = args.get('path', [''])[0]
    if part not in ('feature', 'tiles', 'row'):
        xbmcplugin.endOfDirectory(handle, succeeded=False)
        return
    try:
        validate_native_path(path)
        key = native_cache_key(media, path)
        rows = shared_snapshot(key, active_board_token, BOARD_TTL,
                               lambda: native_items(media, path, rpc), snapshot_db())
    except (RuntimeError, ValueError) as error:
        xbmc.log('Starlight native board: ' + str(error), xbmc.LOGERROR)
        xbmcplugin.endOfDirectory(handle, succeeded=False)
        return
    add_native_items(handle, partition(rows, part), media)
    xbmcplugin.setContent(handle, 'songs' if media == 'music' else 'videos')
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def native_art(row):
    art = dict(row.get('art') or {})
    if row.get('thumbnail') and 'thumb' not in art:
        art['thumb'] = row['thumbnail']
    if row.get('fanart') and 'fanart' not in art:
        art['fanart'] = row['fanart']
    return art


def native_backdrop(row):
    art = native_art(row)
    return art.get('fanart') or art.get('tvshow.fanart') or art.get('thumb', '')


def add_native_items(handle, rows, media):
    backdrops = [native_backdrop(row) for row in rows]
    blurred = blurred_paths(backdrops)
    for row, backdrop in zip(rows, backdrops):
        is_folder = row.get('filetype') == 'directory'
        path = row.get('file', '')
        title = row.get('title') or row.get('label', '')
        label = row.get('label') or title
        row_type = row.get('type', '')
        label2 = ''
        if row_type == 'episode' and row.get('season') and row.get('episode'):
            label2 = 'S%d E%d' % (row['season'], row['episode'])
        elif media == 'music' or row_type in ('song', 'album', 'artist'):
            artists = row.get('artist') or []
            artist = row.get('displayartist') or (artists[0] if isinstance(artists, list) and artists else '')
            label2 = artist or row.get('album', '')
        item = xbmcgui.ListItem(label=label, label2=label2, path=path)
        if not is_folder:
            item.setProperty('IsPlayable', 'true')
        item.setArt(native_art(row))
        item.setProperty('Starlight.Blurred', blurred[backdrop] or BLUR_FALLBACK)
        dbid = row.get('id', 0)
        if media == 'music' or row_type in ('song', 'album', 'artist'):
            tag = item.getMusicInfoTag()
            if row_type and row_type != 'unknown':
                tag.setMediaType(row_type)
            if isinstance(dbid, int) and dbid > 0 and row_type in ('song', 'album', 'artist'):
                tag.setDbId(dbid, row_type)
            if title:
                tag.setTitle(title)
            if row.get('artist'):
                artist_text = ', '.join(row['artist']) if isinstance(row['artist'], list) else str(row['artist'])
                tag.setArtist(artist_text)
            if row.get('album'):
                tag.setAlbum(row['album'])
            if row.get('year'):
                tag.setYear(int(row['year']))
            if row.get('duration'):
                tag.setDuration(int(row['duration']))
            if row.get('playcount'):
                tag.setPlayCount(int(row['playcount']))
            if row.get('track'):
                tag.setTrack(int(row['track']))
        else:
            tag = item.getVideoInfoTag()
            if row_type and row_type != 'unknown':
                tag.setMediaType(row_type)
            if isinstance(dbid, int) and dbid > 0:
                tag.setDbId(dbid)
            if title:
                tag.setTitle(title)
            if row.get('year'):
                tag.setYear(int(row['year']))
            if row.get('mpaa'):
                tag.setMpaa(row['mpaa'])
            runtime = int(row.get('runtime') or row.get('duration') or 0)
            if runtime:
                tag.setDuration(runtime)
            if row.get('playcount'):
                tag.setPlaycount(int(row['playcount']))
            resume = row.get('resume') or {}
            pos = resume.get('position') or 0
            total = resume.get('total') or runtime
            if pos and total:
                tag.setResumePoint(pos, total)
            if row.get('showtitle'):
                tag.setTvShowTitle(row['showtitle'])
            if row.get('season'):
                tag.setSeason(int(row['season']))
            if row.get('episode'):
                tag.setEpisode(int(row['episode']))
            if row.get('plot'):
                tag.setPlot(row['plot'])
            for stream in (row.get('streamdetails') or {}).get('video', []):
                tag.addVideoStream(xbmc.VideoStreamDetail(
                    width=stream.get('width', 0), height=stream.get('height', 0),
                    aspect=stream.get('aspect', 0.0), duration=stream.get('duration', 0),
                    codec=stream.get('codec', ''), hdrtype=stream.get('hdrtype', '')))
        xbmcplugin.addDirectoryItem(handle, path, item, isFolder=is_folder)


def video_backdrop(row):
    art = row.get('art', {})
    return art.get('fanart') or art.get('tvshow.fanart') or 'special://skin/fanart.jpg'


def add_videos(handle, rows, source, blur=True, request=''):
    resume_action = xbmc.getLocalizedString(31016) or 'Resume'
    play_action = xbmc.getLocalizedString(31017) or 'Play'
    templates = (xbmc.getLocalizedString(31039) or '%d h %d m',
                 xbmc.getLocalizedString(31019) or '%d m')
    left_fmt = xbmc.getLocalizedString(31018) or '%s left'
    ep_fmt = xbmc.getLocalizedString(31038) or 'S%d E%d · %s'
    blurred = blurred_paths([video_backdrop(row) for row in rows]) if blur else {}
    for row in rows:
        state = playback(row)
        title = row.get('title') or row.get('label', '')
        label = row.get('showtitle') if row['media'] == 'episode' and source in ('continue', 'next') else title
        item = xbmcgui.ListItem(label=label or title, label2=row.get('role', ''), path=row.get('file', ''))
        item.setProperty('IsPlayable', 'true')
        art = row.get('art', {})
        art['fanart'] = video_backdrop(row)
        if row['media'] == 'episode':
            art['landscape'] = art.get('thumb') or art.get('tvshow.landscape') or art['fanart']
        item.setArt(art)
        item.setProperty('Starlight.Media', row['media'])
        tag = item.getVideoInfoTag()
        tag.setMediaType(row['media'])
        tag.setDbId(row[row['media'] + 'id'])
        tag.setTitle(row.get('title') or row.get('label', ''))
        tag.setPlot(row.get('plot', ''))
        tag.setYear(row.get('year', 0))
        tag.setMpaa(row.get('mpaa', ''))
        tag.setDuration(row.get('runtime', 0))
        for stream in row.get('streamdetails', {}).get('video', []):
            tag.addVideoStream(xbmc.VideoStreamDetail(
                width=stream.get('width', 0), height=stream.get('height', 0),
                aspect=stream.get('aspect', 0.0), duration=stream.get('duration', 0),
                codec=stream.get('codec', ''), hdrtype=stream.get('hdrtype', '')))
        tag.setPlaycount(row.get('playcount', 0))
        tag.setResumePoint(state['resume'], row.get('resume', {}).get('total') or row.get('runtime', 0))
        if row['media'] == 'episode':
            tag.setTvShowTitle(row.get('showtitle', ''))
            tag.setSeason(row.get('season', 0))
            tag.setEpisode(row.get('episode', 0))
        if blur:
            item.setProperty('Starlight.Blurred', blurred[art['fanart']] or BLUR_FALLBACK)
        if request:
            # Video Info keeps the previous title's rows until this listing replaces them.
            item.setProperty('Starlight.Request', request)
        item.setProperty('Starlight.Progress', str(state['progress']))
        item.setProperty('Starlight.Resume', 'true' if state['resume'] else '')
        item.setProperty('Starlight.Action', resume_action if state['resume'] else play_action)
        duration = duration_label(state['minutes'], *templates)
        if source == 'infoepisodes' and not state['resume']:
            duration = duration_label(row.get('runtime', 0) // 60, *templates)
        item.setProperty('Starlight.Duration', duration_label(row.get('runtime', 0) / 60, *templates))
        item.setProperty('Starlight.Time', duration)
        detail = left_fmt % duration if state['resume'] else duration
        detail = ep_fmt % (row['season'], row['episode'], detail) if row['media'] == 'episode' else detail
        item.setProperty('Starlight.Detail', detail)
        item.setProperty('Starlight.Next', 'true' if row.get('next') else '')
        role_year = ' · '.join(str(value) for value in (row.get('role'), row.get('year')) if value)
        item.setProperty('Starlight.RoleYear', role_year)
        if source == 'infoepisodes':
            item.setLabel(f"{row.get('episode', 0)}. {title}")
            item.setProperty('Starlight.Detail', detail.split(' · ', 1)[-1])
        xbmcplugin.addDirectoryItem(handle, row.get('file', ''), item, isFolder=row['media'] == 'tvshow')


def info_listing(handle, source, args):
    # Video Info rows carry the dialog request, so the dialog can tell a new listing from old rows.
    request = args.get('request', [''])[0]
    try:
        if source == 'person':
            rows = person_items(xbmcgui.Window(11103).getProperty('Starlight.Person.Name'), rpc)
            add_videos(handle, rows, source, blur=False)
        elif source == 'infoepisodes':
            showid = args.get('showid', [''])[0]
            season = args.get('season', [''])[0]
            rows = episode_items(showid, season, rpc) if showid and season else []
            if args.get('mark', [''])[0] == 'next':
                # The library Combined view marks this season's resume or next episode itself.
                target = landing_episode(rows)
                nextid = str(target['episodeid']) if target else ''
            else:
                nextid = xbmcgui.Window(12003).getProperty('Starlight.Info.NextID')
            add_videos(handle, [dict(row, next=str(row['episodeid']) == nextid) for row in rows], source,
                       blur=False, request=request)
        else:
            info = xbmcgui.Window(12003)
            if source == 'episodecast':
                # The selected episode's own cast, guest stars included.
                episodeid = library_id(args.get('episodeid', [''])[0])
                cast = rpc('VideoLibrary.GetEpisodeDetails', {'episodeid': episodeid, 'properties': ['cast']})
                records = [dict(actor, label=actor['name']) for actor in cast['episodedetails'].get('cast', [])]
            else:
                records = json.loads(info.getProperty('Starlight.Info.' + source) or '[]')
            for record in records:
                item = xbmcgui.ListItem(label=record['label'], label2=record.get('role', ''))
                item.setArt({'thumb': record.get('thumbnail') or 'special://skin/media/person_placeholder.png'})
                item.setProperty('Starlight.Season', str(record.get('season', '')))
                item.setProperty('Starlight.Request', request)
                xbmcplugin.addDirectoryItem(handle, '', item, isFolder=False)
        xbmcplugin.setContent(handle, 'videos' if source == 'infoepisodes' else 'files')
    except (RuntimeError, ValueError) as error:
        xbmc.log('Starlight info: ' + str(error), xbmc.LOGERROR)
        xbmcplugin.endOfDirectory(handle, succeeded=False)
        return
    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)


def clear_home_properties():
    home = xbmcgui.Window(10000)
    home.clearProperty(BOARD_TOKEN)
    for source in ('continue', 'next', 'movies', 'episodes'):
        home.clearProperty('Starlight.Source.' + source)


def clear_home_cache():
    clear_home_properties()
    clear_snapshots(snapshot_db())


# Kodi's Videos > Default select action (myvideos.selectaction) values.
CHOOSE, PLAY, RESUME, INFO, QUEUE = 0, 1, 2, 3, 7


def play(media, dbid, resume=True):
    if media in ('movie', 'episode') and dbid.isdecimal() and int(dbid) > 0:
        clear_home_properties()
        rpc('Player.Open', {'item': {media + 'id': int(dbid)}, 'options': {'resume': resume}})
        clear_snapshots(snapshot_db())


def select_action():
    try:
        return rpc('Settings.GetSettingValue', {'setting': 'myvideos.selectaction'})['value']
    except (RuntimeError, KeyError, TypeError):
        return PLAY


def library_details(media, dbid):
    method = 'VideoLibrary.GetMovieDetails' if media == 'movie' else 'VideoLibrary.GetEpisodeDetails'
    return rpc(method, {media + 'id': int(dbid), 'properties': ['title', 'file', 'art', 'resume']})[
        media + 'details']


def show_info(media, dbid, detail):
    item = xbmcgui.ListItem(label=detail.get('title', ''), path=detail.get('file', ''))
    item.setArt(detail.get('art', {}))
    tag = item.getVideoInfoTag()
    tag.setMediaType(media)
    tag.setDbId(int(dbid))
    xbmcgui.Dialog().info(item)


def resume_label(seconds):
    clock = f'{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}'
    return xbmc.getLocalizedString(12022).replace('{0:s}', clock)


def select(media, dbid):
    """Open a Home card the way Kodi's own library does: follow the Default select action."""
    if media not in ('movie', 'episode') or not dbid.isdecimal() or int(dbid) <= 0:
        return
    action = select_action()
    if action == RESUME:
        play(media, dbid, resume=True)
        return
    if action == QUEUE:
        rpc('Playlist.Add', {'playlistid': 1, 'item': {media + 'id': int(dbid)}})
        return
    detail = library_details(media, dbid)
    position = int((detail.get('resume') or {}).get('position') or 0)
    starts = [(RESUME, resume_label(position))] if position > 0 else []
    starts.append((PLAY, xbmc.getLocalizedString(12021) if position > 0 else xbmc.getLocalizedString(208)))
    if action == CHOOSE:
        choices = starts + [(INFO, xbmc.getLocalizedString(22081)), (QUEUE, xbmc.getLocalizedString(13347))]
    elif action == INFO:
        choices = [(INFO, '')]
    elif position > 0:
        choices = starts
    else:
        choices = [(PLAY, '')]
    index = 0 if len(choices) == 1 else xbmcgui.Dialog().contextmenu([label for _, label in choices])
    if index < 0:
        return
    picked = choices[index][0]
    if picked == INFO:
        show_info(media, dbid, detail)
    elif picked == QUEUE:
        rpc('Playlist.Add', {'playlistid': 1, 'item': {media + 'id': int(dbid)}})
    else:
        play(media, dbid, resume=picked == RESUME)


def open_provider(path):
    """Open one provider item. The provider owns exact library identity and information."""
    from library_content import provider_item
    path = provider_item(path)
    if path:
        xbmc.executebuiltin('RunPlugin(' + path + ')')


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'select':
        select(*sys.argv[2:])
    elif len(sys.argv) == 3 and sys.argv[1] == 'provider':
        open_provider(sys.argv[2])
    else:
        listing()
