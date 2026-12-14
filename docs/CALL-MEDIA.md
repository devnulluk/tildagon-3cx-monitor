# Call ringtones and caller photos

Open Mission Control at `/admin`, sign in, and find **Ringtones and caller photos**.

## Upload and assign

Choose an audio file supported by your browser (including MP3 and WAV). The browser prepares the first 20 seconds as mono 44.1 kHz PCM; the broker removes DC offset, limits peaks and fades the ends to avoid loop clicks. The private library holds ten ringtones. Use Preview on the PC, then assign a saved sound to:

1. An individual caller: internal extension or external phone number.
2. The priority list.
3. A queue or ring group: exact number or name, matched without case sensitivity.
4. A call type: internal, queue, ring_group, ddi or external.
5. All other calls.

That is also the matching order. Silent suppresses the matched ringtone; Inherit removes that assignment. Existing partner effects and volume overrides continue to apply. An explicitly assigned individual sound can replace the partner melody. Mute, presence gating, call answer and Silence still stop audio.

The Waveshare caches assigned sounds automatically, and downloads a missing matching sound when needed. Until it is cached, the existing tone plays. Play on Waveshare previews a cached sound; it is rejected during a call or before caching finishes. The cache count is shown in Mission Control. Device flash space limits how many uploaded files can be cached at once, so the broker remains the durable source of truth.

## Caller photos

Enter an internal extension (or external number), choose an image and choose Fit or Fill. No external caller-lookup entry is needed for internal extensions. Photos override company logos for the matching caller, and appear on Waveshare for ringing and connected/outgoing calls. The library holds 100 caller photos. Existing call name/status overlays remain visible. Private image metadata is discarded from the prepared preview.

## Storage and access

`/data/call-media.sqlite3` stores canonical audio, caller portraits and assignments. It shares the broker's persistent data volume and is only managed through the existing administrator session/capability. Devices retrieve content through the existing authenticated `/v1/state` endpoint. There are no new public routes or external audio/image lookup services. Uploaded files, employee photographs and the user's IT Crowd recording are not published in this repository.

## Audio playback

Custom files play natively at 44.1 kHz. Legacy 22.05 kHz files and the locally generated Christmas bells are interpolated, and the bell phrases are pre-rendered offline into PCM so startup and playback never run expensive synthesis. Bell note ends fade to zero; output has digital headroom. Audio DMA writes retry partial writes instead of discarding the remainder. These changes target clicks and underruns; speaker quality still needs an actual listening check.

Large general-purpose allocations, including TLS record buffers, use the Waveshare's PSRAM; DMA and FreeRTOS allocations retain their internal-memory requirements. USB status exposes ringtone download HTTP status, byte count and cache stage for verification. Built-in flash is sufficient for a small library; additional storage does not replace download working memory.

Ringtone downloads stream directly into a temporary flash file while verifying SHA256, avoiding a whole-clip RAM allocation. Cache paths encode the complete SHA256 identifier in URL-safe base64 split across short directory and filename components, keeping final and temporary paths within LittleFS limits. The first download of a long clip can take a minute; wait for the cache count before using Play on Waveshare.

## Spoken caller announcements

Optional private Piper speech can introduce a caller once before their ringtone. See [Caller announcements](CALLER-ANNOUNCEMENTS.md) for Mission Control settings, pronunciation overrides, Docker deployment and cache behaviour.
