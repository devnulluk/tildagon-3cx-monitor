# Caller announcements

Waveshare firmware 0.15.0 supports a soft chime and one spoken caller announcement, followed by the existing repeating ringtone. Answering, silence, mute and phone presence stop speech as well as the ringtone. An explicitly silent ringtone assignment also suppresses announcements. Spaceagon remains responsible for call display and LEDs.

## Mission Control

The **Caller announcements** panel appears when the broker has Piper configured. Use it to choose a voice, enable/disable speech, set its volume independently (0–75), edit the normal and partner announcement sentences, and override name pronunciation by extension or external number. The initial installed choices are Majel Barrett, HAL 9000, J.A.R.V.I.S., GLaDOS, Alexa and Alfred Pennyworth. The catalog offers 20 voices, with more downloaded on demand. Majel remains the default, including when upgrading existing settings.

Supported placeholders are `{caller}` and `{route}`. The latter expands to “ through …” for a known queue or ring group, or an empty string. Default wording is “Incoming transmission from {caller}{route}.” The partner default is “Priority transmission from {caller}.” Existing partner settings supply the partner's name.

Pronunciation overrides use one entry per line, for example `223 = Tim Brown`. Unknown numbers are announced as an unknown caller rather than read aloud. Names marked as guesses by the broker retain “likely” in speech.

**Hear voice sample in browser** speaks a short Starfleet Command example in the selected voice. **Preview announcement in browser** uses the caller and route entered below. Both create a browser audio player with play/pause, seeking and volume controls, and attempt immediate playback after your click. If the browser blocks autoplay, press Play in the player. Sample generation has a 30-second timeout and a Cancel button. Sample controls unlock once the audio is ready, independently of browser playback or status polling; a pending autoplay promise never requires a page reload. Trying a voice does not alter live calls: press **Save announcements** to apply it. The panel always shows the saved call voice separately from the voice being tried. **Play preview on Waveshare** enables only after that exact file is reported cached by Waveshare. Device playback still obeys mute and presence, and is rejected during an active call. A successful command acknowledgement confirms dispatch; a listening check confirms the speaker result.

## Install more voices

In **Caller announcements → Install more voices**, select a catalog voice and press **Install selected voice**. The panel shows download progress, validation, completion or a retryable failure. Once installed, the voice appears in the main selector automatically, without reloading the page or restarting Piper. Preview it there, then use **Save announcements** if you want it for calls. Installation alone never changes the saved voice.

The catalog includes the original six plus Optimus Prime, Homer Simpson, Bart Simpson, Montgomery Burns, Ned Flanders, Barney Gumble, Apu, Nelson Muntz, Russ Bray, Yoda, Siri (classic), Rick Sanchez, Kronk and DankPods. Already-installed entries are marked and cannot be downloaded again through this control. This is a catalog installer, not an arbitrary model/URL upload endpoint.

Downloads run in a background thread, one at a time, from fixed HTTPS GitHub release URLs. The installer bounds download/archive sizes and elapsed time, checks free space, validates the model/config pair and refuses archive traversal/symlinks. Files are staged privately; the model is moved into place last, so an incomplete download is not advertised as installed. Existing models, service credentials and call settings are preserved.

## Private server deployment

Build the `piper/` image separately from the broker. Its pinned Python runtime and `piper-tts==1.9.1` are isolated from the broker's Python environment. Download the requested [Majel Barrett model](https://github.com/Code-Genious/Piper-voices) separately; model files and generated personal announcements are not included in this public repository.

Mount a private read-only `/models` directory in the Piper worker containing `service.token` and model/config pairs for the voices already installed, all readable by UID 10001. Each pair is named after its voice ID: `majel.onnx` / `majel.onnx.json`, `hal9000`, `jarvis`, `glados`, `alexa` and `alfred`. Keep that same catalog in both image builds; it is copied into the broker and worker images. Generate an independent random service token of at least 32 characters, and put a matching private copy at `/data/piper.token` for the broker.

Connect broker and Piper to a dedicated Docker network with `internal: true`. Do not publish the Piper port. The broker keeps its existing networks and authentication, with these environment additions:

```yaml
PIPER_URL: http://piper:5000
PIPER_TOKEN_FILE: /data/piper.token
ANNOUNCEMENTS_DB: /data/announcements.sqlite3
PIPER_MODELS_DIR: /voice-models
```

For web installation, also mount the same physical model directory into the broker at `/voice-models` with read/write access, owned by UID/GID 10001. Keep the worker mount read-only. Without `PIPER_MODELS_DIR`, existing speech still works but installation is disabled. The installer uses the existing protected administrator device-action route; no public route or extra network port is added.

Run the worker as UID/GID 10001, with a read-only root filesystem, a small `/tmp` tmpfs, no added capabilities and no-new-privileges. The deployed worker is limited to two CPUs and 768 MB. `/health` is local to the private network; `/speak` requires the separate service token. Text is bounded to 240 characters, output to 18 seconds of mono PCM, and processing is serialized. Only one voice model is loaded at a time, so changing voices does not accumulate model memory. Unlisted voice IDs and arbitrary model paths are rejected. Neither text nor credentials are logged. ONNX runtime telemetry is disabled.

The broker asynchronously converts speech to normalized mono 44.1 kHz WAV with fades and a soft leading chime. Its private SQLite cache retains up to 8,192 clips and persistent settings. Cache keys include the voice ID and spoken text, so changing voices never reuses speech from another voice. Queued synthesis captures its voice before processing begins, even if settings change while it waits. Visible 3CX contacts, team members, configured contacts, unknown callers and the partner are warmed on startup, including configured route variants. Mission Control shows progress and can rerun preparation. Other wording is generated as needed. A new/uncached caller may initially use the normal ringtone while speech is being prepared and downloaded. Piper/storage failures leave normal call monitoring and ringtones working.

Waveshare retrieves speech through the existing bearer-protected `/v1/state?ringtone=…` path. Files use the same bounded, streamed, SHA256-verified flash cache as uploaded ringtones. No extra public route, cloud speech service or microSD is required. Saving templates/pronunciations starts preparation of the new wording; old cache entries expire by capacity.

## Validation and recovery

Tests cover fragmented HTTP audio, persistence, deduplication, unknown/likely names, incoming-only generation, silent assignments, protected preview routes and once-per-call selection. Firmware host tests also cover rejected IDs, volume bounds, mute/away gating and answered calls. Hardware installation verifies physical device identity, application flash and unchanged NVS without writing the existing audio filesystem.

Keep the prior application image and Compose file for rollback. Disabling announcements in Mission Control leaves all existing ringtone rules intact. Removing the Piper environment additions disables this feature without deleting its private database. Restore the previous image/Compose only if the wider broker needs rollback; preserve `/data` and the calendar's current connection settings.

Voice-selector validation: all six actual models generated distinct 44.1 kHz browser/device clips on the server. An isolated browser check using the production control code and real generated samples confirmed playback readiness, advancing playback, separate saved/trial voices and explicit Save behaviour. This check does not claim that production Authentik access was restored.

Installer/replay validation: 946 Python checks passed, plus the Node pending-playback/cancellation regression. An isolated browser check played five consecutive real voice samples without reloading and exercised progress and dynamic availability. The real server separately downloaded Optimus Prime through the installer and synthesized a valid sample without restarting the worker; the saved Majel selection was preserved.

See [preparation progress, cache limits and three-device previews](ANNOUNCEMENT-CACHE-AND-PREVIEWS.md).
