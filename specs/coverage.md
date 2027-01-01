# Ferelix client coverage

Generated from [parity.json](parity.json) with `pnpm design:generate`. See [the audit](audit.md) for scope and known gaps.
Present means implemented, native means adapted input or playback, partial means a known gap, outside means excluded from the current client, and planned means pending. These are code observations. See CI for executed checks.

| Feature | Web desktop | Web mobile | Android touch | Android TV | Web TV / Samsung | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| [Server selection, sign-in and pairing](access.md) | native | native | native | native | native | Web authorizes a pairing code. Android and Samsung can initiate pairing and enter a server manually. LAN discovery uses DNS-SD on Android and requires optional UDP sockets on Samsung. |
| [Devices and sessions](access.md) | present | present | present | present | present | Check current-device sign-out separately from remote revocation. |
| [Home and continue watching](catalogue.md) | present | present | present | present | native | Continue watching, available Watchlist titles, then configured rows. Hide empty rows. No fallback to recent titles. TV previews the focused title. |
| [Artwork, caption, status and progress](catalogue.md) | present | present | present | present | native | TV focus stays on the image. Web exposes a separate play target. Android long-press opens the menu. |
| [Library directory, rows, grids and filters](catalogue.md) | present | present | present | present | present | Adaptive grids on touch, seven portrait columns on TV. |
| [Local and discovery results](catalogue.md) | present | present | present | present | present | Web also has inline search. Wait for the first local page before inserting remote sections. |
| [Saved and followed titles](catalogue.md) | present | present | present | present | present | Page available and unavailable titles. Opening a new arrival from Watchlist acknowledges it for the account on every device. |
| [Movies, episodes and physical files](details.md) | present | present | present | present | present | Keep file and editorial IDs distinct. The visual case exercises an active movie. |
| [Series, seasons, collections and continuation](details.md) | present | present | present | present | present | Browsing another season must preserve the main continuation target. |
| [Cast, people and remote details](details.md) | present | present | present | present | present | Keep remote identity distinct from local IDs. Only link supported people. |
| [Watched, reset, selection and bulk actions](details.md) | present | present | present | present | present | Watch state and progress are independent. Require a preview for bulk changes. |
| [Player, seek and next episode](playback.md) | native | native | native | native | native | Play now and Back are the only actions for a ready next episode. Both players honor the account autoplay preference. |
| [Audio, subtitles, quality and preload](playback.md) | native | native | native | native | native | Resolve the same absolute stream indexes. Delivery varies with device capabilities. |
| [Skip intro, credits and undo](playback.md) | present | present | present | present | present | Check automatic and manual paths with skip disabled, ask and auto. |
| [History, ratings and favourites](access.md) | present | present | present | present | present | User-specific history, rating and taste changes must survive a refresh. |
| [Playback preferences and device settings](access.md) | present | present | present | present | native | Edit playback defaults on every client, including paired devices. Rendering settings stay local. Manage account security on Web. |
| [Issue reports and notices](access.md) | present | present | present | present | present | Readers can report issues, review their own reports and receive notices. The admin inbox belongs to the Web dashboard. |
| [Setup, dashboard and metadata editing](access.md) | present | present | outside | outside | outside | Only Web desktop and Web mobile administer the server, including the issue inbox. Enforce permissions on the server. |

## Implementations and related tests

### Server selection, sign-in and pairing

- web — `accounts`, `login`, `tv`

[auth.py](../server/app/routers/v1/auth.py) · [pairing.py](../server/app/routers/v1/pairing.py) · [accounts.py](../server/app/services/accounts.py) · [discovery.py](../server/app/services/discovery.py) · [Connect.vue](../clients/web/src/tv/Connect.vue) · [ServerDiscovery.vue](../clients/web/src/tv/ServerDiscovery.vue) · [lanDiscovery.ts](../clients/web/src/services/lanDiscovery.ts) · [browser.ts](../clients/web/src/tv/browser.ts) · [viewerAccounts.ts](../clients/web/src/services/viewerAccounts.ts) · [LoginView.vue](../clients/web/src/views/LoginView.vue) · [TvPairingView.vue](../clients/web/src/views/TvPairingView.vue) · [AccountsView.vue](../clients/web/src/views/AccountsView.vue) · [accounts.ts](../clients/web/src/services/accounts.ts) · [MainActivity.kt](../clients/android/app/src/main/java/app/ferelix/MainActivity.kt) · [Accounts.kt](../clients/android/app/src/main/java/app/ferelix/Accounts.kt) · [Discovery.kt](../clients/android/app/src/main/java/app/ferelix/Discovery.kt) · [Api.kt](../clients/android/app/src/main/java/app/ferelix/Api.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [tizen.test.ts](../clients/tizen/tests/tizen.test.ts) · [discovery.ts](../clients/tizen/src/discovery.ts) · [discovery.worker.ts](../clients/tizen/src/discovery.worker.ts) · [discovery.test.ts](../clients/tizen/tests/discovery.test.ts) · [ferelix-mdns.json](../contracts/fixtures/ferelix-mdns.json) · [AccountsView.spec.ts](../clients/web/tests/unit/components/AccountsView.spec.ts) · [TvPairingView.spec.ts](../clients/web/tests/unit/components/TvPairingView.spec.ts) · [AccountsTest.kt](../clients/android/app/src/test/java/app/ferelix/AccountsTest.kt) · [access.md](../specs/access.md)

### Devices and sessions

- web — `devices`

[users.py](../server/app/routers/v1/users.py) · [Profile.vue](../clients/web/src/tv/Profile.vue) · [DevicesView.vue](../clients/web/src/views/DevicesView.vue) · [Accounts.kt](../clients/android/app/src/main/java/app/ferelix/Accounts.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [access.md](../specs/access.md)

### Home and continue watching

- web — `home`
- android — `home`

[catalogue.py](../server/app/services/catalogue.py) · [continuation.py](../server/app/services/continuation.py) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [navigation.ts](../clients/web/src/tv/navigation.ts) · [HomeView.vue](../clients/web/src/views/HomeView.vue) · [useHomeRows.ts](../clients/web/src/composables/useHomeRows.ts) · [homeShelves.ts](../clients/web/src/services/homeShelves.ts) · [MediaRow.vue](../clients/web/src/components/MediaRow.vue) · [HorizontalRow.vue](../clients/web/src/components/HorizontalRow.vue) · [HomeModel.kt](../clients/android/app/src/main/java/app/ferelix/HomeModel.kt) · [HomeCache.kt](../clients/android/app/src/main/java/app/ferelix/HomeCache.kt) · [Watchlist.kt](../clients/android/app/src/main/java/app/ferelix/Watchlist.kt) · [Catalogue.kt](../clients/android/app/src/main/java/app/ferelix/Catalogue.kt) · [CataloguePreview.kt](../clients/android/app/src/main/java/app/ferelix/CataloguePreview.kt) · [CatalogueRow.kt](../clients/android/app/src/main/java/app/ferelix/CatalogueRow.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [HomeWatchlist.spec.ts](../clients/web/tests/unit/components/HomeWatchlist.spec.ts) · [HorizontalRow.spec.ts](../clients/web/tests/unit/components/HorizontalRow.spec.ts) · [CatalogueTest.kt](../clients/android/app/src/test/java/app/ferelix/CatalogueTest.kt) · [RemoteTest.kt](../clients/android/app/src/androidTest/java/app/ferelix/RemoteTest.kt) · [MobileControlsTest.kt](../clients/android/app/src/androidTest/java/app/ferelix/MobileControlsTest.kt) · [continue.json](../contracts/scenarios/continue.json) · [contracts.spec.ts](../clients/web/tests/unit/contracts.spec.ts) · [ContractsTest.kt](../clients/android/app/src/test/java/app/ferelix/ContractsTest.kt) · [catalogue.md](../specs/catalogue.md)

[Web desktop](../design/references/desktop/home.png) · [Web mobile](../design/references/mobile/home.png) · [Android touch](../design/references/phone/home.png) · [Android TV](../design/references/tv/home.png) · [Web TV / Samsung](../design/references/webtv/home.png)

### Artwork, caption, status and progress

[card_progress.py](../server/app/services/card_progress.py) · [item_catalogue.py](../server/app/services/item_catalogue.py) · [media_file.py](../server/app/models/media_file.py) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [MediaCard.vue](../clients/web/src/components/MediaCard.vue) · [ItemCard.vue](../clients/web/src/components/ItemCard.vue) · [PosterProgress.vue](../clients/web/src/components/PosterProgress.vue) · [PosterImage.vue](../clients/web/src/components/PosterImage.vue) · [cardState.ts](../clients/web/src/services/cardState.ts) · [Catalogue.kt](../clients/android/app/src/main/java/app/ferelix/Catalogue.kt) · [CardState.kt](../clients/android/app/src/main/java/app/ferelix/CardState.kt) · [PosterDetails.kt](../clients/android/app/src/main/java/app/ferelix/PosterDetails.kt) · [GridArtwork.kt](../clients/android/app/src/main/java/app/ferelix/GridArtwork.kt) · [DetailArtwork.kt](../clients/android/app/src/main/java/app/ferelix/DetailArtwork.kt) · [CardViewingState.spec.ts](../clients/web/tests/unit/components/CardViewingState.spec.ts) · [CatalogueTest.kt](../clients/android/app/src/test/java/app/ferelix/CatalogueTest.kt) · [RemoteTest.kt](../clients/android/app/src/androidTest/java/app/ferelix/RemoteTest.kt) · [viewing.json](../contracts/scenarios/viewing.json) · [contracts.spec.ts](../clients/web/tests/unit/contracts.spec.ts) · [ContractsTest.kt](../clients/android/app/src/test/java/app/ferelix/ContractsTest.kt) · [test_client_contracts.py](../server/tests/unit/test_client_contracts.py) · [catalogue.md](../specs/catalogue.md)

### Library directory, rows, grids and filters

- web — `libraries`, `library`
- android — `library`, `library/{id}/{kind}`

[catalogue_filters.py](../server/app/services/catalogue_filters.py) · [items.py](../server/app/routers/v1/items.py) · [Toolbar.vue](../clients/web/src/tv/Toolbar.vue) · [Filters.vue](../clients/web/src/tv/Filters.vue) · [catalogue.ts](../clients/web/src/tv/catalogue.ts) · [ruleFields.ts](../clients/web/src/services/ruleFields.ts) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [LibraryView.vue](../clients/web/src/views/LibraryView.vue) · [LibrariesView.vue](../clients/web/src/views/LibrariesView.vue) · [VirtualLibraryGrid.vue](../clients/web/src/components/VirtualLibraryGrid.vue) · [LibraryFilters.vue](../clients/web/src/components/LibraryFilters.vue) · [Library.kt](../clients/android/app/src/main/java/app/ferelix/Library.kt) · [LibraryFilters.kt](../clients/android/app/src/main/java/app/ferelix/LibraryFilters.kt) · [LibraryDirectory.kt](../clients/android/app/src/main/java/app/ferelix/LibraryDirectory.kt) · [Mobile.kt](../clients/android/app/src/main/java/app/ferelix/Mobile.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [tizen.test.ts](../clients/tizen/tests/tizen.test.ts) · [LibrariesView.spec.ts](../clients/web/tests/unit/components/LibrariesView.spec.ts) · [CatalogueRequestTest.kt](../clients/android/app/src/test/java/app/ferelix/CatalogueRequestTest.kt) · [GridArtworkTest.kt](../clients/android/app/src/test/java/app/ferelix/GridArtworkTest.kt) · [catalogue.md](../specs/catalogue.md)

### Local and discovery results

- web — `search`
- android — `search`

[reader.py](../server/app/routers/v1/reader.py) · [items.py](../server/app/routers/v1/items.py) · [catalogue.ts](../clients/web/src/tv/catalogue.ts) · [cataloguePages.ts](../clients/web/src/services/cataloguePages.ts) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [DiscoveryView.vue](../clients/web/src/views/DiscoveryView.vue) · [SearchResults.vue](../clients/web/src/components/SearchResults.vue) · [InlineSearch.vue](../clients/web/src/components/InlineSearch.vue) · [Reader.kt](../clients/android/app/src/main/java/app/ferelix/Reader.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [DiscoveryView.spec.ts](../clients/web/tests/unit/components/DiscoveryView.spec.ts) · [InlineSearch.spec.ts](../clients/web/tests/unit/components/InlineSearch.spec.ts) · [CatalogueTest.kt](../clients/android/app/src/test/java/app/ferelix/CatalogueTest.kt) · [catalogue.md](../specs/catalogue.md)

[Web desktop](../design/references/desktop/search.png) · [Web mobile](../design/references/mobile/search.png) · [Android touch](../design/references/phone/search.png) · [Android TV](../design/references/tv/search.png) · [Web TV / Samsung](../design/references/webtv/search.png)

### Saved and followed titles

- web — `watchlist`
- android — `watchlist`

[watchlist.py](../server/app/services/watchlist.py) · [watchlist_page.py](../server/app/services/watchlist_page.py) · [followed_titles.py](../server/app/services/followed_titles.py) · [dependencies.py](../server/app/dependencies.py) · [Toolbar.vue](../clients/web/src/tv/Toolbar.vue) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [watchlist.ts](../clients/web/src/services/watchlist.ts) · [cataloguePages.ts](../clients/web/src/services/cataloguePages.ts) · [DiscoveryView.vue](../clients/web/src/views/DiscoveryView.vue) · [useWatchlistArrivals.ts](../clients/web/src/composables/useWatchlistArrivals.ts) · [FollowedTitleCard.vue](../clients/web/src/components/FollowedTitleCard.vue) · [WatchlistButton.vue](../clients/web/src/components/WatchlistButton.vue) · [Watchlist.kt](../clients/android/app/src/main/java/app/ferelix/Watchlist.kt) · [DetailActions.kt](../clients/android/app/src/main/java/app/ferelix/DetailActions.kt) · [Mobile.kt](../clients/android/app/src/main/java/app/ferelix/Mobile.kt) · [TvNavigation.kt](../clients/android/app/src/main/java/app/ferelix/TvNavigation.kt) · [MainActivity.kt](../clients/android/app/src/main/java/app/ferelix/MainActivity.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [WatchlistButton.spec.ts](../clients/web/tests/unit/components/WatchlistButton.spec.ts) · [WatchlistArrivals.spec.ts](../clients/web/tests/unit/components/WatchlistArrivals.spec.ts) · [DiscoveryView.spec.ts](../clients/web/tests/unit/components/DiscoveryView.spec.ts) · [CatalogueTest.kt](../clients/android/app/src/test/java/app/ferelix/CatalogueTest.kt) · [catalogue.md](../specs/catalogue.md)

### Movies, episodes and physical files

- web — `item-detail`, `media-detail`
- android — `item/{id}`, `file/{id}`

[media.py](../server/app/routers/v1/media.py) · [item_catalogue.py](../server/app/services/item_catalogue.py) · [FileTracks.vue](../clients/web/src/tv/FileTracks.vue) · [cataloguePages.ts](../clients/web/src/services/cataloguePages.ts) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [ItemDetailView.vue](../clients/web/src/views/ItemDetailView.vue) · [MediaDetailView.vue](../clients/web/src/views/MediaDetailView.vue) · [ItemHeading.vue](../clients/web/src/components/ItemHeading.vue) · [Catalogue.kt](../clients/android/app/src/main/java/app/ferelix/Catalogue.kt) · [DetailActions.kt](../clients/android/app/src/main/java/app/ferelix/DetailActions.kt) · [DetailMetadata.kt](../clients/android/app/src/main/java/app/ferelix/DetailMetadata.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [ItemDetailView.spec.ts](../clients/web/tests/unit/components/ItemDetailView.spec.ts) · [MediaDetailPreferences.spec.ts](../clients/web/tests/unit/components/MediaDetailPreferences.spec.ts) · [DetailArtworkTest.kt](../clients/android/app/src/test/java/app/ferelix/DetailArtworkTest.kt) · [details.md](../specs/details.md)

[Web desktop](../design/references/desktop/movie.png) · [Web mobile](../design/references/mobile/movie.png) · [Android touch](../design/references/phone/movie.png) · [Android TV](../design/references/tv/movie.png) · [Web TV / Samsung](../design/references/webtv/movie.png)

### Series, seasons, collections and continuation

[continuation.py](../server/app/services/continuation.py) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [ItemDetailView.vue](../clients/web/src/views/ItemDetailView.vue) · [SeasonTab.vue](../clients/web/src/components/SeasonTab.vue) · [posterPlayback.ts](../clients/web/src/services/posterPlayback.ts) · [ContainerDetail.kt](../clients/android/app/src/main/java/app/ferelix/ContainerDetail.kt) · [Catalogue.kt](../clients/android/app/src/main/java/app/ferelix/Catalogue.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [ItemDetailView.spec.ts](../clients/web/tests/unit/components/ItemDetailView.spec.ts) · [CatalogueTest.kt](../clients/android/app/src/test/java/app/ferelix/CatalogueTest.kt) · [details.md](../specs/details.md)

[Web desktop](../design/references/desktop/series.png) · [Web mobile](../design/references/mobile/series.png) · [Android touch](../design/references/phone/series.png) · [Android TV](../design/references/tv/series.png) · [Web TV / Samsung](../design/references/webtv/series.png)

### Cast, people and remote details

- web — `person`, `remote-detail`, `remote-episode`
- android — `person/{id}`, `remote/{kind}/{id}`, `episode/{id}/{number}`

[reader.py](../server/app/routers/v1/reader.py) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [catalogue.ts](../clients/web/src/tv/catalogue.ts) · [PersonView.vue](../clients/web/src/views/PersonView.vue) · [RemoteDetailView.vue](../clients/web/src/views/RemoteDetailView.vue) · [ItemCredits.vue](../clients/web/src/components/ItemCredits.vue) · [Reader.kt](../clients/android/app/src/main/java/app/ferelix/Reader.kt) · [Catalogue.kt](../clients/android/app/src/main/java/app/ferelix/Catalogue.kt) · [DetailMetadata.kt](../clients/android/app/src/main/java/app/ferelix/DetailMetadata.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [tizen.test.ts](../clients/tizen/tests/tizen.test.ts) · [PersonFilmography.spec.ts](../clients/web/tests/unit/components/PersonFilmography.spec.ts) · [CatalogueTest.kt](../clients/android/app/src/test/java/app/ferelix/CatalogueTest.kt) · [details.md](../specs/details.md)

### Watched, reset, selection and bulk actions

[viewing.py](../server/app/services/viewing.py) · [viewing.py](../server/app/routers/v1/viewing.py) · [Bulk.vue](../clients/web/src/tv/Bulk.vue) · [Panel.vue](../clients/web/src/tv/Panel.vue) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [WatchStateMenu.vue](../clients/web/src/components/WatchStateMenu.vue) · [SelectionActions.vue](../clients/web/src/components/SelectionActions.vue) · [MediaList.vue](../clients/web/src/components/MediaList.vue) · [Selection.kt](../clients/android/app/src/main/java/app/ferelix/Selection.kt) · [DetailActions.kt](../clients/android/app/src/main/java/app/ferelix/DetailActions.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [WatchStateMenu.spec.ts](../clients/web/tests/unit/components/WatchStateMenu.spec.ts) · [MediaList.spec.ts](../clients/web/tests/unit/components/MediaList.spec.ts) · [CatalogueTest.kt](../clients/android/app/src/test/java/app/ferelix/CatalogueTest.kt) · [details.md](../specs/details.md)

### Player, seek and next episode

- web — `player`
- android — `play/{item}/{file}/{at}/{audio}/{sub}/{from}`

[playback_session.py](../server/app/services/playback_session.py) · [streaming.py](../server/app/routers/v1/streaming.py) · [stream_builder.py](../server/app/services/stream_builder.py) · [Player.vue](../clients/web/src/tv/Player.vue) · [usePlaybackSession.ts](../clients/web/src/composables/usePlaybackSession.ts) · [playback.ts](../clients/web/src/tv/playback.ts) · [htmlVideo.ts](../clients/web/src/tv/htmlVideo.ts) · [runtime.ts](../clients/web/src/tv/runtime.ts) · [PlayerView.vue](../clients/web/src/views/PlayerView.vue) · [CustomVideoPlayer.vue](../clients/web/src/components/CustomVideoPlayer.vue) · [PlayerControls.vue](../clients/web/src/components/player/PlayerControls.vue) · [NextEpisodeScreen.vue](../clients/web/src/components/player/NextEpisodeScreen.vue) · [usePlayerPlayback.ts](../clients/web/src/composables/usePlayerPlayback.ts) · [Playback.kt](../clients/android/app/src/main/java/app/ferelix/Playback.kt) · [PlayerScreen.kt](../clients/android/app/src/main/java/app/ferelix/PlayerScreen.kt) · [NextEpisodeScreen.kt](../clients/android/app/src/main/java/app/ferelix/NextEpisodeScreen.kt) · [PlayerSeeking.kt](../clients/android/app/src/main/java/app/ferelix/PlayerSeeking.kt) · [PlaybackRecovery.kt](../clients/android/app/src/main/java/app/ferelix/PlaybackRecovery.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [sharedPlayback.spec.ts](../clients/web/tests/unit/services/sharedPlayback.spec.ts) · [samsung.ts](../clients/tizen/src/samsung.ts) · [platform.ts](../clients/tizen/src/platform.ts) · [tizen.test.ts](../clients/tizen/tests/tizen.test.ts) · [PlayerContinuation.spec.ts](../clients/web/tests/unit/components/PlayerContinuation.spec.ts) · [CustomVideoPlayer.spec.ts](../clients/web/tests/unit/components/CustomVideoPlayer.spec.ts) · [PlaybackTest.kt](../clients/android/app/src/test/java/app/ferelix/PlaybackTest.kt) · [PlayerSeekingTest.kt](../clients/android/app/src/test/java/app/ferelix/PlayerSeekingTest.kt) · [PlayerControlsTest.kt](../clients/android/app/src/androidTest/java/app/ferelix/PlayerControlsTest.kt) · [playback.md](../specs/playback.md)

[Web desktop](../design/references/desktop/player.png) · [Web mobile](../design/references/mobile/player.png) · [Android touch](../design/references/phone/player.png) · [Android TV](../design/references/tv/player.png) · [Web TV / Samsung](../design/references/webtv/player.png)

### Audio, subtitles, quality and preload

[playback_preferences.py](../server/app/services/playback_preferences.py) · [media.py](../server/app/routers/v1/media.py) · [FileTracks.vue](../clients/web/src/tv/FileTracks.vue) · [delivery.ts](../clients/web/src/tv/delivery.ts) · [playback.ts](../clients/web/src/tv/playback.ts) · [Player.vue](../clients/web/src/tv/Player.vue) · [PlaybackTrackOptions.vue](../clients/web/src/components/PlaybackTrackOptions.vue) · [playerPlayback.ts](../clients/web/src/services/playerPlayback.ts) · [usePlaybackPreload.ts](../clients/web/src/composables/usePlaybackPreload.ts) · [Capabilities.kt](../clients/android/app/src/main/java/app/ferelix/Capabilities.kt) · [Playback.kt](../clients/android/app/src/main/java/app/ferelix/Playback.kt) · [PlaybackPreload.kt](../clients/android/app/src/main/java/app/ferelix/PlaybackPreload.kt) · [TrackLabels.kt](../clients/android/app/src/main/java/app/ferelix/TrackLabels.kt) · [tizen.test.ts](../clients/tizen/tests/tizen.test.ts) · [AudioTrackLabels.spec.ts](../clients/web/tests/unit/components/AudioTrackLabels.spec.ts) · [SubtitleTrackLabels.spec.ts](../clients/web/tests/unit/components/SubtitleTrackLabels.spec.ts) · [TrackLabelsTest.kt](../clients/android/app/src/test/java/app/ferelix/TrackLabelsTest.kt) · [PlaybackPreloadTest.kt](../clients/android/app/src/test/java/app/ferelix/PlaybackPreloadTest.kt) · [tracks.json](../contracts/scenarios/tracks.json) · [contracts.spec.ts](../clients/web/tests/unit/contracts.spec.ts) · [ContractsTest.kt](../clients/android/app/src/test/java/app/ferelix/ContractsTest.kt) · [test_client_contracts.py](../server/tests/unit/test_client_contracts.py) · [playback.md](../specs/playback.md)

### Skip intro, credits and undo

[segments.py](../server/app/routers/v1/segments.py) · [segments.ts](../clients/web/src/services/segments.ts) · [Profile.vue](../clients/web/src/tv/Profile.vue) · [playback.ts](../clients/web/src/tv/playback.ts) · [PlayerSkip.vue](../clients/web/src/components/player/PlayerSkip.vue) · [SkipPreferencesPanel.vue](../clients/web/src/components/SkipPreferencesPanel.vue) · [Segments.kt](../clients/android/app/src/main/java/app/ferelix/Segments.kt) · [tizen.test.ts](../clients/tizen/tests/tizen.test.ts) · [SegmentsTest.kt](../clients/android/app/src/test/java/app/ferelix/SegmentsTest.kt) · [PlayerControlsTest.kt](../clients/android/app/src/androidTest/java/app/ferelix/PlayerControlsTest.kt) · [playback.md](../specs/playback.md)

### History, ratings and favourites

- web — `profile`
- android — `profile`, `favorites`

[reader_activity.py](../server/app/services/reader_activity.py) · [Profile.vue](../clients/web/src/tv/Profile.vue) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [ProfileView.vue](../clients/web/src/views/ProfileView.vue) · [TasteEditor.vue](../clients/web/src/components/TasteEditor.vue) · [ReaderProfile.kt](../clients/android/app/src/main/java/app/ferelix/ReaderProfile.kt) · [DetailActions.kt](../clients/android/app/src/main/java/app/ferelix/DetailActions.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [ReaderProfile.spec.ts](../clients/web/tests/unit/components/ReaderProfile.spec.ts) · [CatalogueTest.kt](../clients/android/app/src/test/java/app/ferelix/CatalogueTest.kt) · [access.md](../specs/access.md)

### Playback preferences and device settings

- web — `settings`

[users.py](../server/app/routers/v1/users.py) · [Profile.vue](../clients/web/src/tv/Profile.vue) · [delivery.ts](../clients/web/src/tv/delivery.ts) · [Settings.vue](../clients/web/src/tv/Settings.vue) · [playbackPreferences.ts](../clients/web/src/services/playbackPreferences.ts) · [UserSettingsView.vue](../clients/web/src/views/UserSettingsView.vue) · [PlaybackPreferencesForm.vue](../clients/web/src/components/PlaybackPreferencesForm.vue) · [Settings.kt](../clients/android/app/src/main/java/app/ferelix/Settings.kt) · [PlaybackPreferences.kt](../clients/android/app/src/main/java/app/ferelix/PlaybackPreferences.kt) · [ReaderProfile.kt](../clients/android/app/src/main/java/app/ferelix/ReaderProfile.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [UserSettingsView.spec.ts](../clients/web/tests/unit/components/UserSettingsView.spec.ts) · [ViewingSettings.spec.ts](../clients/web/tests/unit/components/ViewingSettings.spec.ts) · [PlaybackPreferencesForm.spec.ts](../clients/web/tests/unit/components/PlaybackPreferencesForm.spec.ts) · [PlaybackTest.kt](../clients/android/app/src/test/java/app/ferelix/PlaybackTest.kt) · [VisualTest.kt](../clients/android/app/src/androidTest/java/app/ferelix/VisualTest.kt) · [preferences.json](../contracts/scenarios/preferences.json) · [contracts.spec.ts](../clients/web/tests/unit/contracts.spec.ts) · [ContractsTest.kt](../clients/android/app/src/test/java/app/ferelix/ContractsTest.kt) · [test_client_contracts.py](../server/tests/unit/test_client_contracts.py) · [access.md](../specs/access.md)

[Web desktop](../design/references/desktop/settings.png) · [Web mobile](../design/references/mobile/settings.png) · [Android touch](../design/references/phone/settings.png) · [Android TV](../design/references/tv/settings.png) · [Web TV / Samsung](../design/references/webtv/settings.png)

### Issue reports and notices

[community.py](../server/app/services/community.py) · [Community.vue](../clients/web/src/tv/Community.vue) · [Profile.vue](../clients/web/src/tv/Profile.vue) · [TvLayout.vue](../clients/web/src/tv/TvLayout.vue) · [Player.vue](../clients/web/src/tv/Player.vue) · [MediaIssues.vue](../clients/web/src/components/MediaIssues.vue) · [InboxPanel.vue](../clients/web/src/components/InboxPanel.vue) · [Notices.vue](../clients/web/src/components/Notices.vue) · [Community.kt](../clients/android/app/src/main/java/app/ferelix/Community.kt) · [tizen.mjs](../clients/web/tests/visual/tizen.mjs) · [Community.spec.ts](../clients/web/tests/unit/components/Community.spec.ts) · [CommunityTest.kt](../clients/android/app/src/test/java/app/ferelix/CommunityTest.kt) · [access.md](../specs/access.md)

### Setup, dashboard and metadata editing

- web — `setup`, `onboarding`, `dashboard`

[dashboard.py](../server/app/routers/v1/dashboard.py) · [metadata.py](../server/app/routers/v1/metadata.py) · [SetupView.vue](../clients/web/src/views/SetupView.vue) · [OnboardingView.vue](../clients/web/src/views/OnboardingView.vue) · [DashboardView.vue](../clients/web/src/views/DashboardView.vue) · [MetadataEditor.vue](../clients/web/src/components/MetadataEditor.vue) · [ItemMetadataActions.vue](../clients/web/src/components/ItemMetadataActions.vue) · [MetadataEditor.spec.ts](../clients/web/tests/unit/components/MetadataEditor.spec.ts) · [DashboardDiagnostics.spec.ts](../clients/web/tests/unit/components/DashboardDiagnostics.spec.ts) · [access.md](../specs/access.md)
