# Starlight

- `addon.xml`: Kodi 21 manifest and release news.
- `1080i/`: windows, fonts, defaults, and shared controls.
- `1080i/Includes_Constants.xml`: texture radii, borders, and layout spacing.
- `colors/`: semantic palette. `media/`: generated PNG textures.
- `fonts/`: Manrope static TTF weights and the original OFL.
- `language/`: English source strings, IDs 31000 and above.
- `tools/`: procedural texture, brand, and Home preview renderers.
- `tests/`: foundation contract checks.

## Build

- Run `python3 tools/build_textures.py`. Requires Pillow, system librsvg, and Cairo.
- The emblem, splash, busy frames, icon and fanart are ray-traced offline by `python3 tools/render_cosmos.py --skin .` (NumPy and Pillow). Commit the masters in `tools/art`, `icon.png` and `fanart.jpg`. The same tool renders `--screensaver`, `--script` and `--visualization` art for the sibling add-ons.
- `tools/build_branding.py` only loads those masters and rasterizes SVG for the Pillow build.
- Run `python3 tools/render_home.py --art /path/to/sample/art --output /tmp/starlight-step2/home.png`.
- Add `--rail-open` for the expanded rail preview.
- Run `python3 -m unittest discover -s tests`.
- Keep generated assets in Git. Kodi needs no renderer packages.
- Use the border constants in every nine-slice texture reference.
- Supply rounded artwork to `CardWithLift`. Use the generated card mask during image preparation.

## Sources

- Do not add helper dependencies for the foundation.
- Manrope source: `https://github.com/google/fonts/tree/b31870aff700ab7a1d74fa0c6887d95beb9e0037/ofl/manrope`.
- The bundled static fonts use weight values 300, 400, 600, and 700 from the official variable font.
- License: GPL-2.0-or-later (`LICENSE.txt`). The Manrope fonts keep the OFL; preserve `fonts/OFL.txt`.
- Kodi 21.3 GUI API: `https://github.com/xbmc/xbmc/blob/21.3-Omega/addons/xbmc.gui/addon.xml`.
- Native image transforms: `https://github.com/xbmc/xbmc/blob/21.3-Omega/xbmc/TextureCacheJob.cpp`.
- Library query fields: `https://github.com/xbmc/xbmc/blob/21.3-Omega/xbmc/interfaces/json-rpc/schema/types.json`.

## Home contracts

- `HubRail` is shared by Home and the temporary Search, Discover, and Settings windows.
- `HomeWidget` chooses a ready widget, a state slot, or a hidden placeholder at window load. A ready widget is a Board, Hero, or row.
- Board containers share one native library source. The feature uses record 1. The grid uses records 2–5.
- The skin's content extension reads Kodi JSON-RPC. No server login or external helper is required.
- Continue watching merges in-progress movies and episodes by last play time.
- The evaluated PKC `browseplex` On Deck route requests Plex server data. Native queries keep widget metadata available without that request.
- Next up selects the first unwatched regular episode from each started, unfinished series.
- Recently added sources use `VideoLibrary.GetRecentlyAddedMovies` and `VideoLibrary.GetRecentlyAddedEpisodes`.
- Widget lists contain at most 20 videos. Next up examines the 50 most recently played unfinished series.
- A Home card click runs `home.py select`: a validated database ID, then Kodi's Videos > Default select action (`myvideos.selectaction`): Show information opens the info dialog, Play offers Resume or Play from beginning, Resume resumes, Queue item queues, and Choose shows all four.
- Background blur uses Kodi's native image cache at 16×9 pixels, then linear enlargement.
- Bind the resized cache file (`special://masterprofile/Thumbnails/...`), never the `image://...?width=16&height=9` URL. Kodi draws the full-size source on the first load of that URL. `resolve_blurred` stores the paths in `starlight-board-cache.db`, so a warm load sends no RPC.
- Library art stays outside the repository. Native episode cards prefer the episode thumbnail.
- The static renderer expands the actual XML with sample records. The renderer does not emulate Kodi timing or navigation.

## Home configuration and appearance

- `Skin.String(Hub.Navigation)`: `rail` (default), `icons`, `top_left`, or `top_centre`.
- `Skin.String(Hub.RailStyle)`: `compact` (default condensed top-left pill), `split` (condensed top-left pill + bottom-left Settings orb), `slim` (80 px full-height), or `classic` (96 px full-height).
- `script.starlight` 1.1.0 owns the JSON document in `special://profile/addon_data/script.starlight/home.json` and the default hubs and widgets.
- The helper writes `home.json` atomically and projects `Hub.N.*` and `Home.Widget.N.*` with stock Kodi `Skin.SetString` and `Skin.Reset` builtins. `Starlight.Config.Applied` clears before updates and sets last to gate the native controls.
- `Starlight.Config.Status` is `ready` or `damaged`. A damaged Home says the saved file is kept and offers `config.reset` (preserving the old bytes in `home.json.rejected`).
- `Home.Widget.N.State` is `ready`, `unavailable`, or `unsupported`. Only `ready` expands a provider. Other states show the title, the reason, and an Edit widget button.
- Native Boards work on stock Kodi 21: the helper projects `FeaturePath` and `TilesPath` to `plugin://skin.starlight/?source=native&part=feature|tiles&media=...&path=...`. The skin plugin shares one SQLite-locked snapshot across the two Board halves.
- `resources/configuration.json` (`"v":2`) declares the native slot counts and the adapter sources. Disabled entries retain data without a visible slot.
- Each adapter has `id`, `label`, `label_prefix`, `requires`, `target`, `path`, `feature`, and `tiles`. Labels are string IDs. Prefix 0 means no prefix.
- The helper reads the manifest in-process and keeps only adapters whose `requires` add-on is enabled. The skin has no adapter route and no second adapter list.
- A hub click runs `config.open,id=ID`. The helper opens the action, or a native menu with the hub first, then the submenu entries.
- Direction keys always return to content. No directional submenu command exists.
- Fixed hubs set `Starlight.Hub` to `home`, `search`, or `settings`. A configured hub is `Starlight.Hub=custom` with `Starlight.Hub.Id=ID`.
- The helper owns configured identity. Markers and focus compare `Starlight.Hub.Id` with `Skin.String(Hub.N.Id)`, so reorder keeps the selection.
- Music, Discover, Live TV, and video pages run `config.focus` at load. The command takes no argument and resolves the active hub.
- The Edit widget button runs `config.widgets,id=ID` with `Home.Widget.N.Id` captured at click time.
- Back from a hub root returns to Home.
- Widget layouts are `board`, `hero`, and `row`. Shapes are `poster`, `landscape`, and `square`.
- Native Row and Hero sources bind directly to the provider. Native Board parts read `plugin://skin.starlight/?source=native` with one locked snapshot shared between feature and tiles.
- Native cards read `ListItem.PercentPlayed` for progress and fall back to `ListItem.Icon` for art. Hero art falls back from fanart to the show fanart, landscape, thumb, icon, and the skin image.
- Every layout owns a focusable empty button 6nn4: Board, Hero, row, state slot, and native Live TV.
- A ready Home widget with zero records shows the neutral text 31477. The text names no media type or source.
- `Container(id).IsUpdating` shows the spinner while the provider job runs. A settled empty container shows the text instead. Button 6nn4 stays visible in both states.
- On Home, button 6nn4 reads Edit widget and runs `config.widgets,id=ID` with the slot ID captured at click time.
- Board takes `empty_text`, `empty_label`, and `empty_action`. The defaults keep the Discover Board message and `SetFocus(9000)`. Hero, row, and native Live TV serve Home only.
- Empty buttons carry one `onclick`. No empty action replaces a native provider click.
- Home Live TV binds the stored native path with the stored target. No sort or limit applies. The Live TV page keeps the last-played view with a limit of 10.
- Each row shape owns one geometry definition: `HomeRowPoster`, `HomeRowWide`, and `HomeRowSquare`.
- Structure edits outside Home need no `ReloadSkin()`. Kodi evaluates conditional includes again when Home opens (`GUIWindow.cpp` NeedLoad, `GUIIncludes.cpp` conditions).
- Over Home, the helper defers one reload until the public editor, pin, or repair command exits. The helper never reloads inside the select loop.
- `Skin.String(Home.Art.Mode)`: `blurred` (default) or `bound`.
- `bound` adds sharp art at the upper right, with elliptical falloff over the blurred background.
- `Skin.HasSetting(AmbientEffects.Disabled)`: false by default. Present the inverse as “Ambient effects”.
- Disable “Ambient effects” to stop the arrival glint and the three faint background twinkles.
- Progress feedback remains visible when ambient effects are disabled.
- Home runs `config.repair` on every load. When `Starlight.Config.Applied` is empty, `Starlight.Config.Status` is `damaged`, or the Home property `Starlight.Service` is empty, Home uses `RunScript(script.starlight,config.repair)`. Every other Home load sends `NotifyAll(script.starlight,config.repair)` to the running service. The `script.starlight` service sets `Starlight.Service` only while the service listens and runs one repair at start. Every skin `NotifyAll(script.starlight,...)` action and the Search helper pair NotifyAll with a `RunScript` route on that property, so a command sent at boot, during an update restart, or after a crash still runs. The repair signature covers the `script.starlight` version and the enabled state of each adapter add-on, so an update or a mid-session add-on change reaches Home. Home keeps `Starlight.Board.Token` across returns so the 15-second board snapshot cache stays warm. Skin playback and watched-state actions clear the token and cache. The `script.starlight` service clears the token on Kodi library updates, removals, finished scans, and playback stop. A repair with no change writes nothing and reloads nothing.
- Startup starts no script. No permanent configuration service runs.

## Info and dialog contracts

- `DialogVideoInfo.xml` keeps native play 8, resume 9, and plot 4. Restart 408 sends a native click to 8.
- Native cast 50 remains bound offscreen. Provider-backed cast 250 opens the person page instead of Kodi's native actor search.
- Omit optional native toggle 5. Kodi otherwise hides cast while the plot shows.
- Source: `https://github.com/xbmc/xbmc/blob/21.3-Omega/xbmc/video/dialogs/GUIDialogVideoInfo.cpp#L474-L535`.
- TV and season episode container 550 reads the skin provider. The provider queries `videodb://tvshows/titles/<showid>/<season>/` through `Files.GetDirectory`.
- The provider adds the shared duration, resume, and next-up properties. Kodi's native cast binding cannot supply that row.
- Landing focus chooses the most recently resumed regular episode, then the first unwatched regular episode, then the first regular episode.
- Season 560 changes the database season path. Specials remain selectable. Empty rows show a static horizon and message.
- `Window(home).Property(Starlight.Hub)` records the active hub. The info and person pages leave that property unchanged.
- Kodi 21 loads `DialogConfirm.xml` for yes/no, OK, and modal progress. Both busy modes load `DialogBusy.xml`.
- Source: `https://github.com/xbmc/xbmc/tree/21.3-Omega/xbmc/dialogs`.
- Confirmation defaults to No, native 10. Native callers can explicitly request a different default.
- Set `Window(home).Property(Starlight.Confirm.Destructive)` to `true` before a destructive confirmation. The dialog clears the flag on close.
- Standard Delete and Remove labels also select red confirmation text. Kodi provides no general destructive-action flag.
- Status order: volume, notification, background progress, busy. Each active predecessor reserves a slot below the hub bar.
- Busy and background progress retain the event horizon and sparkles when Ambient effects are disabled.
- `Starlight.Context.CardRect` on the underlying window accepts `left,top,width,height` in 1920x1080 screen coordinates.
- Supply the rectangle before each native menu. The context adapter consumes and clears the rectangle.
- The context dialog places the popover beside that rectangle. Home and person pages compute focused rectangles from the shared XML and native scroll metrics.
- Without a rectangle, the context dialog uses the centred options sheet. Later library views must supply the actual focused card rectangle.
- Home scrollbar 5500 exposes the widget scroll offset. Hidden buttons 5501 and 5502 expose native offset and cursor labels.
- `resources/lib/skin_xml.py` shares include expansion between the native context adapter and both preview renderers.
- Native metric sources: `GUIControlGroupList.cpp:62`, `GUIScrollBarControl.cpp:378`, and `GUIButtonControl.h:56` in Kodi 21.3.
- Hidden native bounds 999 keep the context dim at screen origin. Group 997 contains the movable sheet and native grouplist 996.
- Python cannot access native grouplist controls directly. The context adapter moves group 997 instead.
- Native keyboard edit 312 stays above the bottom sheet, in the page-field position. No edit field appears inside the sheet.
- Keyboard IDs 100–179 preserve all four native rows and twenty columns. Extra layout characters scroll horizontally.
- The auxiliary keyboard controls appear when edit 312 holds focus. Native callbacks retain phone, hardware, and password input.
- Search keyboard Up confirms the query and returns focus to results. Other keyboard callers return Up to native edit 312.
- `tools/render_window.py` expands the actual XML with local sample records. The renderer does not execute Kodi actions or emulate native input.
- Run `python3 tools/render_window.py --art /path/to/sample/art --output /tmp/starlight-step3` for all nine previews.

## PKC person hook

- Custom window 11103 owns every `Starlight.Person.*` property. No network metadata provider runs in the skin.
- The cast action clears old enrichment before a new person opens. The action sets `Name`, `Thumb`, `Meta`, `Blurred`, `Tab`, and `Request`.
- `Request` identifies the current person request. A future provider must compare `Request` before each asynchronous update.
- The library tab reads native movie and TV actor filters. Credits merge by year, newest first. Labels show role and year.
- The future PKC provider sets `Meta` to department, born date with age, and birthplace. `Biography` accepts plain text, clamped to three lines.
- `ProviderKey` holds the Plex person identifier. `CreditsPath` and `ImagesPath` hold provider-owned Kodi directory URLs.
- Leave unavailable values empty. Empty biography, credits, and images have visible fallback messages.
- Credit records need native video tags and poster art. `Starlight.RoleYear` supplies the role and year label.
- Image records need thumb art. Credit activation and image activation use the provider's normal Kodi directory actions.
- The provider must restrict directory URLs to trusted PKC routes. Never embed credentials in a URL or window property.
- `Tab` accepts `library`, `credits`, or `images`. The library tab is the default. Focus lands on the first library poster when available.

## Publish

- Follow `https://github.com/primez-x/kodi.addons/blob/main/VERSIONING.md`.
- Change one version component per release. Reset later components to zero.
- Add release news with the new version on the first line.
- Run the configured tests before a publish.
- Preserve the shared publish validator. Run `python3 .githooks/publish_check.py check` against a commit.
- The hook checks committed exports. A working-tree test run does not replace the hook.

## Step 4 player contracts

- `MusicVisualisation.xml` owns the fixed music stage. Back returns to the previous window via Kodi native navigation. Down opens queue window 11104.
- MusicOSD keeps native transport controls in one capsule. More opens modal window 11105 above a 35% dim.
- `MyPlaylist.xml` redirects Kodi's MusicPlaylist entry to window 11104. Up and Back return to the music stage.
- Queue rows 510 and 520 read one skin-owned snapshot through native directory bindings. Kodi dispatches the row actions.
- Queue reads use 200-record pages. Notifications refresh metadata. A one-second player-state check detects track and shuffle changes.
- Queue activation checks the selected native position against the current file before `Player.Open`. The adapter never rebuilds a playlist.
- Repeat all wraps the Up next row. Played shows preceding queue records, newest first, rather than a separate playback history.
- Queue properties belong to window 11104: `Starlight.Queue.Request`, `Ready`, `Error`, `Count`, and `NextCount`.
- `resources/player.py` owns `Window(home).Property(Starlight.Player.Blurred)` and `Starlight.Player.Monitor`.
- The passive next-track pill reads only the documented `Starlight.NextTrack.*` properties from `script.starlight`.
- The pill pads countdown seconds, measures native labels 601 and 604, and resizes group 600, background 602, and progress 603.
- The capsule stays at y=832, height 90. The pill starts at y=972. The gap is 50 pixels.
- `script.starlight` supplies next-track data and music provider actions. Search requires the helper dependency.
- Transport (round 47 A, play on the screen centre): Like | shuffle, previous, play/pause, next, repeat | More. The music bar has no Stop button.
- The heart always shows. `$EXP[PlayerLikeAvailable]` enables the heart when Spotify (`Spotify.CurrentTrackId`) or YTM4K (`YTM4K.CurrentTrackId`) owns the track. Otherwise the heart is a dim placeholder that cannot take focus.
- Liked state reads `<prefix>.CurrentTrackLiked`. `RunScript(script.starlight,music.like)` sends `Other.ToggleLike` to the owning add-on.
- Without the helper, the pill hides.
- Spotify More commands: `spotify.playlist`, `spotify.radio`, `music.artist`, `music.album`, and `spotify.follow`.
- Non-Spotify More shows only `music.artist` and `music.album`. The helper resolves local library identities.
- Visualisation control 2 occupies `(600,22,720,720)`. The centre is `(960,382)`. Album art occupies `(800,222,320,320)`.
- The separate visualisation add-on supplies the live spectrum. Kodi's selected visualisation runs inside control 2.
- `Skin.HasSetting(Player.Visualiser.Disabled)` stores the inverse of the Visualiser preference. Empty means enabled.
- Step 6 must place include `PlayerVisualiserSetting` in the settings page. Parameters: `id`, `x`, `y`, `width`, `up`, and `down`.
- String 31231 supplies the Visualiser help text. Disabled, paused, or unavailable visualisation states show the static dotted ring.
- Ambient effects never disable the playhead glow or busy feedback. The music stage has no idle animation.
- `tools/textures_player.py` owns new player assets. The shared builder calls that module once.
- `tools/render_player.py` expands the actual player XML. The preview spectrum is sample data and never ships as a skin texture.
- Render: `python3 tools/render_player.py --art /home/user/task-scratch/starlight-design/art --output /tmp/starlight-step4`.
- Tests: `python3 -m unittest discover -s tests -p test_step4_player.py`.
- Kodi 21.3 source: `xbmc/music/windows/GUIWindowVisualisation.cpp` requires visualisation control 2.
- Native playlist source: `xbmc/music/windows/GUIWindowMusicPlaylist.cpp` loads `MyPlaylist.xml`.
- Native label width source: `xbmc/guilib/GUILabelControl.cpp:173`; Python wrapper reads width in `xbmc/interfaces/legacy/Window.cpp:332`.
- Real Kodi checks remain required: remote navigation, seek focus, playlist notifications, stale selection, shuffle, repeat, and empty/error queues.
- Also check pill width, long text, countdown pause/seek/stop cleanup, Spotify account actions, local artist/album routes, and spectrum placement.
- Verify native video OSD, seek feedback, full-screen info, process info, and buffering feedback during playback.
- Audio and subtitle OSD buttons use native `DialogSettings.xml`. Step 6 owns that shared settings dialog.
- `VideoOSDBookmarks.xml` provides native list 11 and Add bookmark 2. Kodi supplies chapters and bookmark actions.
- The queue reuses `HomePlayCapsule` for Play actions, as the global play-card rule requires.
- `DefaultAlbumCover.png` supplies Kodi’s native missing-art fallback. Menu album icons use a separate texture.

## Step 6 settings and Live TV

- `Includes_Settings.xml` owns the settings templates, Live TV rows, and native EPG layouts.
- `Settings.xml` and rail destination `Custom_1102.xml` share the three-column settings home.
- `SkinSettings.xml` exposes native hub, widget, art, Ambient effects, and visualiser preferences.
- Choice dialog 11106 writes the selected skin string, closes, and reloads the skin.
- `Player.Visualiser.Disabled` is false by default. Step 4 consumes the inverse for the visualiser.
- The screensaver action calls `Addon.Default.Set(xbmc.ui.screensaver)` to open the native selector. No screensaver dependency exists.
- Native settings use category group 3, settings group 5, and templates 7 through 15.
- Category template 10 uses a toggle button. Kodi retains the selected category after focus moves into the settings.
- `DialogSettings.xml` also serves native profile settings. Numeric input and popup sliders have separate native windows.
- `FileManager.xml` retains native lists 20 and 21. `FileBrowser.xml` retains native chooser views 450 and 451.
- `Custom_1107.xml` owns the Live TV hub. Home also shows the recent-channel row.
- Native PVR groups populate control 11. Favourites appear when the PVR backend defines that group.
- Recent channels use the native last-played directory, sorted by last play time.
- SmartTube supplies `plugin://plugin.video.smarttube/live_now`. Cards read `Starlight.Source` and show no invented schedule or progress.
- `MyPVRGuide.xml` uses native grid 50. A ruler unit of 6 shows half-hour labels.
- Kodi EPG grid clicks retain the current Kodi select action. The native context menu exposes programme options.
- Recent-channel and YouTube cards supply the shared context adapter with native cursor metrics and actual lifted bounds.
- Full pages reuse `InfoContentMotion` for the rail and top navigation layouts.
- The native Guide currently uses the existing centred context sheet. Exact programme-cell anchoring needs a native grid geometry source.
- Startup uses an asynchronous two-second alarm, short native animations, and cancellation on exit. No helper service delays startup.
- `Pointer.xml` provides the four native pointer states. `tools/textures_settings.py` generates every step 6 texture.
- Render each new window with `python3 tools/render_settings.py --art /path/to/sample/art --output /tmp/starlight-step6`.
- Previews expand shipped XML and supply native-control fixtures. YouTube preview cards are explicit synthetic fixtures without schedule fields.
- Verify remote navigation, native setting persistence, add-on settings, file selection, PVR actions, and startup on the integration box.
- Verify PVR programme art, native progress, variable-width EPG cells, pointer motion, and guide scrolling on the integration box.

## Step 5: libraries, Search and Discover

- `Includes_Library.xml` owns the 26 locked library views and the named View menu.
- Library view IDs use the Starlight block 4200–4225, grouped by family. Design names remain vocabulary only.
- Walls use 4200–4205. Rows use 4206–4211. Lists use 4212–4216. Category views use 4217–4225.
- Home, Discover, queue, settings, and Kodi-mandated controls keep their window-local IDs.
- Native view state stores the new IDs. Old saved views use Kodi's fallback. Select the preferred view again when needed.
- Kodi 21.3 accepts container IDs from the window's explicit `<views>` list. IDs must fit the low 16 bits of the view mode.
- Source: `https://github.com/xbmc/xbmc/blob/21.3-Omega/xbmc/windows/GUIMediaWindow.cpp#L126-L149`.
- Stored-view fallback: `https://github.com/xbmc/xbmc/blob/21.3-Omega/xbmc/view/GUIViewControl.cpp#L53-L75`.

| Family | Design name | View ID |
| --- | --- | --- |
| Wall | 510B square | 4200 |
| Wall | 511B landscape | 4201 |
| Wall | 512A poster | 4202 |
| Wall | 513B circle | 4203 |
| Wall | 514A board | 4204 |
| Wall | 515A poster details | 4205 |
| Row | 500B square | 4206 |
| Row | 501B landscape | 4207 |
| Row | 502A poster | 4208 |
| Row | 503B circle | 4209 |
| Row | 504A board | 4210 |
| Row | 505B expanding poster | 4211 |
| List | 506B video | 4212 |
| List | 507A music | 4213 |
| List | 507B music columns | 4214 |
| List | 508A expanded with poster | 4215 |
| List | 508B expanded full width | 4216 |
| Category | 520 square row | 4217 |
| Category | 521 landscape row | 4218 |
| Category | 522 poster row | 4219 |
| Category | 523 circle row | 4220 |
| Category | 524 board row | 4221 |
| Category | 526A genre list | 4222 |
| Category | 526B genre poster wall | 4223 |
| Category | 528A tabs with poster | 4224 |
| Category | 528B tabs full width | 4225 |

- Card dimensions use a 4-pixel grid: 736×312 wide, 416×232 landscape, and 216×312 poster.
- Wide ratio: 2.359:1. Landscape ratio: 1.793:1, within 0.9% of 16:9. Poster ratio: 0.692:1.
- Preserve card gaps, label offsets, capsule insets, bottom-edge zoom centres, and 48-pixel glow padding when dimensions change.
- Movies and TV use `MyVideoNav.xml`. Music uses `MyMusicNav.xml`. The spec defines no separate hub pages.
- Kodi owns native folders, sort order, selected-item actions, queues and context menus.
- Combined selectors read native genre directories. The current library path remains a native database path.
- Search keeps custom window 11100. Discover keeps custom window 11101. Rail return paths reach page controls.
- Search uses the required `script.starlight` dependency. Native selection commands pass `window=11100` explicitly.
- Search controls 610–619 hold native cached source rows. Control 620 holds the source wall.
- The Search monitor owns query edits, request tokens, Busy, and visible results. Native `NotifyAll` events preserve input order.
- A short SQLite transaction serializes owner claims, state changes, and cleanup across Python interpreters.
- Keyboard carries the monitor token. Busy carries the request token. Page conditions require matching tags.
- Each monitor clears only owned tags after the final state change, including late changes after page unload.
- A separate Search script fetches backdrop art. The input monitor promotes only art that matches the current selection.
- Search workers write only `Starlight.Search.Response.<request>` JSON with rows, counts, errors, and done. The monitor promotes the current response.
- Request tokens contain the numeric monitor token, a period, and an increasing positive counter. Superseded workers clear only their response slots.
- Search text travels through the Home query property. Never interpolate query text into Kodi command strings.
- Native keyboard onload records the Search owner before the page controller reads edit 312.
- The page controller preserves final text after keyboard closure. Generic keyboard callers keep their original field position and Up action.
- Up from the keyboard top row confirms text and returns focus to Top results. The native sheet remains the sole keyboard.
- Keyboard completion acknowledges native focus before the monitor clears Keyboard. Search return targets allow focus before the next visibility update.
- Discover uses `HomeBoardWidget`. New Board parameters preserve the Home defaults.
- The skin reads PKC directories through `Files.GetDirectory`, including native `customproperties`.
- Every Discover card opens the exact provider `Starlight.InfoPath`. No title or year match creates a library identity.
- A 30-second ordered snapshot supplies Board record 1, grid records 2–5, and remaining records below.
- A temporary exclusive file lock prevents concurrent Board loads from fetching separate snapshots.
- Provider-only titles reuse `DialogVideoInfo.xml`. Control 418 owns the provider watchlist action.
- Provider-only shows expose cast and hide native episode rows, season tabs and library actions.
- Watchlist feedback reads matching `PKC.Watchlist.Detail.Identity`, `Pending`, `State` and `Error` properties.
- The PKC contract names that property namespace but omits the exact state fields. Confirm the fields during integration.
- `script.starlight` reads the selected native record property. The skin retains the documented selection command.
- Kodi dispatches container XML click actions only for native providers. Search and queue directories read cached data.
- Search song records lack capsule runtime fields in the helper contract. Search shows Play without a fabricated runtime.
- Library context anchors use retained native cursor labels and the shared XML geometry. Search anchors retain the result shape.
- Render previews with `python3 tools/render_library.py --art /path/to/design/art --output /tmp/starlight-step5`.
- Preview images use sample records. Verify input, native focus, provider mutations and playback in the parent Kodi integration round.
