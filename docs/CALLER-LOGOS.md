# Caller images and full-screen names

Spaceagon 0.27.4 wraps matched incoming caller names across the round screen and
chooses the largest font that fits the complete name. Layout is cached; it is
not recalculated on every frame. Keziah keeps her dedicated bunny screen.

Waveshare 0.11.0 can show a saved caller logo while ringing. The phonebook at
`/lookup` provides an image preview, a company website field and these choices:

- **Fit logo (default):** show the whole image, with a contrasting background.
- **Fill entire screen:** crop to cover the 360-pixel round display.
- **Upload caller logo:** PNG, JPEG, WebP, GIF, ICO or self-contained SVG, up to 2 MB.
- **Find website logo:** discover a logo/icon from the saved company website.
- **Remove logo:** stop automatic replacement until you explicitly search again.

Images are stored in SQLite alongside the existing number book, on the same
persistent Docker volume. The original upload is retained so changing fit mode
does not repeatedly resample an already resized image. Caller names and incoming
call indication remain readable over full-screen images.

![Example fitted company logo](caller-logo-example.png)

The example is from [Connectix Cabling Systems](https://www.connectixcablingsystems.com/).
Automatic discovery is best effort; a website icon may be used when no suitable
logo is found. An AI-suggested company remains **Likely** even when it has a logo.
New number searches can supply a sourced official website without an additional
AI request. Existing cached matches can have their website entered manually.
Directory-site logos are not used as substitutes for company logos.

Device images use the existing authenticated `/v1/state?logo=HASH` resource;
phonebook previews/uploads use the existing protected review endpoints. No new
public route, token or wider API permission is needed. The broker converts images
to a bounded 360x360 RGB565 asset; the firmware downloads and caches only changed
assets. Images contain no executable SVG on the device. Website requests reject
private/local addresses, credential-bearing URLs and redirects to private hosts.
Externally linked SVG resources are rejected.
