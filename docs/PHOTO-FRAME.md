# Waveshare photo frame

Open Mission Control at `/admin`, sign in with your existing administrator account, and find **Photos on Waveshare**. Upload JPEG, PNG or WebP photographs (up to 20 MB on your PC); the browser resizes them locally before transferring them to your broker. Up to 24 photographs are supported.

- **Fill** centre-crops to use the full circular display.
- **Fit** keeps the entire photograph inside the circle, with black margins.
- Pause or resume photo rotation, preview images and remove photos from the same panel.
- A photograph joins the idle rotation after the dashboard pages. Each circuit advances to the next photo.
- Calls and notifications take precedence. Away mode hides photos.
- Mission Control reports the last photograph actually drawn by Waveshare, rather than treating an upload as device delivery.

Only normalised display images are stored, in private `/data/photos.sqlite3`; original EXIF/GPS metadata is discarded. Nothing is uploaded to a third-party photo service. `/admin/api/state` previews require the existing administrator session and header. Device assets use the existing bearer-authenticated `/v1/state?photo=<id>` endpoint. No additional public path or access token is needed.

The firmware keeps one RGB565 photograph in PSRAM. A separate, bounded network task downloads it so it cannot block the call-status polling loop. It defers new downloads while calls are active. The existing audio filesystem, phone pairing and Wi-Fi configuration are preserved.

## Christmas additions

The badge's original Christmas clock is centred inside a gold-edged dark-green panel. Waveshare adds a local-calendar **sleeps until Christmas** page and a daily attributed Christmas quotation during the seasonal window. The eight public-domain excerpts rotate by local calendar day, with the author below. See [quotation sources](CHRISTMAS-QUOTES.md).

![Centred Christmas clock, official simulator with synthetic data](christmas-clock.png)

![Waveshare seasonal pages, synthetic host renders](../companion/docs/christmas.png)

Christmas incoming calls use locally synthesised, original bell phrases for different call types. Outside the Christmas window, the regular sounds return. Existing presence, mute, volume, priority volume, partner-silent and call-answer controls still apply. The normal Test sound button previews a short festive bell chime during Christmas. The private first-welcome audio recording is unchanged.

[Listen to a quiet synthetic preview of four festive ringtone phrases](../companion/docs/christmas-ringtones.wav).

Versions: Spaceagon 0.28.9; Waveshare 0.13.4; broker image 0.16.1.


## Christmas bauble and matrix scene

The countdown hangs inside a photographic ruby-glass Christmas bauble with warm window reflections and fine gold sparkle with ribboned presents. The idle matrix shows independent random blinkenlights with smooth fades. It follows the matrix orientation setting used by focus sand and respects the configured matrix brightness. Calls, notifications, focus and away mode retain their existing priority.

![Christmas bauble countdown](christmas-countdown.png)

![Random blinkenlights - simulated LED preview](matrix-blinkenlights.gif)

The Christmas matrix scene uses manufacturer-supported consecutive PWM register writes in blocks of at most 16 pixels. The initial transfer keeps constant-zero mode until the whole image is loaded, then enables PWM. Calls and other matrix modes retain their existing transfer behavior.


The bauble has slow, independently phased rim sparkles. The countdown uses measured glyph bounds to centre text on the glass body, excluding its cap and thread; no sparkle enters the digit area. The blinkenlights use the matrix animation/focus brightness setting (70% on the installed device), and calls retain priority.

![Bauble twinkles](bauble-twinkle.gif)


### Calm LED modes and away blinkenlights

The ring, keyboard and EEH Christmas lights slowly drift through the palette and cycle between fairy twinkles, aurora waves and wandering glows. Each mode lasts 45 seconds; the last eight seconds crossfade into the next. Brightness stays under the saved limits, with no hard scene cuts or synchronized flashing. Calls, notifications and focus retain their priority.

Away mode uses dim random matrix blinkenlights instead of snake, at half the saved matrix animation brightness (35% when the nearby setting is 70%). The ring uses its existing away brightness ceiling with the same calm colour modes; EEH remains off and the keyboard stays dim.
