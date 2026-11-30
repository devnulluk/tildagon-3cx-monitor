# Partner speed dial and incoming-call effects

Mission Control (`/admin`) has a **Your favourite person** panel. It uses the same Authentik administrator session as the other controls.

| Setting | Behaviour |
|---|---|
| First name / surname | The partner display and crowned speed-dial card use these names. Known callers do not need a number displayed. |
| Speed-dial number | The existing crowned **D** shortcut calls this target through the broker. Changing it invalidates old call confirmations. |
| Incoming numbers | Up to eight exact full telephone numbers, independently editable from the dial target. UK national, international and formatted forms are normalised. No partial or initials-based live matching. |
| Screen animation | Waving bunny, gentle hearts, or standard named-caller display. Waveshare retains its matching partner display treatment when a special animation is selected. |
| Matrix | Heart, normal caller-name/call-timer behaviour, or off for this call. |
| LED effect | Existing normal/priority effect, a gentle 2.4-second pulse, or steady custom colour. Custom colour and brightness apply to both the ring and EEH while this incoming call rings. |
| Priority | Makes the matched numbers priority callers. Independent route/extension priority rules still apply. |
| Ringtone | Partner melody, priority tone, normal direct-call tone or silent. |
| Volume | `-1` follows the existing normal/priority volume; `0–75` sets a per-partner override. Presence detection, permanent mute and per-alert silence remain effective. |

Saving preferences performs no phone action and plays no sound. The existing deliberate call confirmation is retained.

## Saved versus applied

The broker atomically stores preferences in `/data/partner-settings.json`, with private file permissions and a revision. The file is part of the existing persistent data volume, separate from the caller-book SQLite database and provider credentials. Settings survive broker restarts.

Devices receive the profile in their existing authenticated state feed. The badge applies a complete validated revision in memory; Waveshare applies the profile when parsing the new snapshot. Both report `partner_revision` with their existing settings reports. Mission Control shows each device as **applied**, **waiting to apply**, **waiting for device**, or **firmware update required**. Saving on the broker alone is not reported as successful application to hardware.

Normal device report timing means confirmation can take around ten seconds after the next successful poll. Offline devices receive the latest preferences when they reconnect. Device reports retain the existing shared read-capability trust model; the revision is an acknowledgement, not a new cryptographic device identity.

The form preserves unsaved edits during polling. A revision check rejects saves based on older settings from another tab. Use **Reload saved settings** to load the current revision.

## Deployment

- Broker `0.15.0` or later, Spaceagon `0.28.0` or later and Waveshare `0.12.0` or later.
- Preserve all existing tokens, OIDC settings/network address, volumes, Wi-Fi, phone pairing and audio assets.
- Optional `PARTNER_SETTINGS_FILE` selects the persistent file (default `/data/partner-settings.json`).
- Optional private `PARTNER_PROFILE_JSON` supplies first-start defaults; an existing saved file takes precedence. Seed from the installed private configuration to retain the existing name, surname and incoming numbers. Do not publish the seed or saved file.
- Defaults retain bunny, matrix heart, normal call/priority LED behaviour, partner melody and inherited volume. The production seed should preserve the previously configured numbers.
- Device firmware updates retain their existing credentials and settings. Flash only the Waveshare application partition for an upgrade; do not erase NVS or the audio filesystem.

The editor uses the existing authenticated `POST /admin/api/device` route with `device: broker`, `action: partner_settings` and a full revisioned value. No new public ingress route or administrator grant is required. The standard device/control/notification/Homepage capabilities cannot edit these preferences.

Tests cover durable saves/reload, concurrent edits, invalid input, disk failure, old/new number matching, retired managed priority numbers, protected API access, old-confirmation invalidation, revision acknowledgement, badge effects and Waveshare ringtone/volume parsing. Synthetic reserved numbers are used throughout.
