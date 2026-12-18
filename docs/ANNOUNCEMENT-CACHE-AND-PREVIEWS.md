# Prepared announcements and device previews

## Prepare caller speech

In Mission Control, open **Caller announcements → Prepare your contacts**.
Choose **Prepare team & contact announcements** to read the signed-in 3CX user's
visible company/personal phonebooks and directory. This does not grant additional
3CX permissions. Names and numbers remain in the private broker database.

Preparation also runs at broker startup and after saving announcement settings.
It includes configured contacts, team members, the partner announcement, unknown
callers and variants for configured queues/ring groups. Duplicate phrases share
one recording. The selected voice, wording and pronunciation overrides determine
the cache key; changing them produces new recordings without modifying old audio.

Progress shows ready/total, failures and whether the contact query failed. Retry
after restoring 3CX/Piper connectivity. A completed job does not play any audio.
Recordings survive broker restarts in `announcements.sqlite3`, together with a
private number/name directory. The cache retains up to 8,192 recordings rather
than the previous 64. Contact reads are bounded to 2,000 visible entries, in pages
of 50; preparation is capped at 6,000 unique phrases per run.

**Broker cache and Waveshare cache are different.** Preparation removes the
speech-generation delay. Waveshare retains a small rolling selection in its flash;
an uncached clip still needs to download when a call arrives. A short network delay
is therefore possible on its first playback. The complete phonebook is not promised
to fit in the device's flash. Mute, phone presence and normal ringing rules apply.

## Explore your screens

Use **Open device previews** near the top of Mission Control, or scroll to
**Your three screens**. Select live station data or a simulated event:

- Clock / idle
- Incoming, priority partner and connected calls
- Normal and urgent notifications
- Focus and away mode

**Start demo tour** advances through these scenarios every seven seconds.
**Stop demo tour** leaves the selected scenario visible. The previews never send
calls, notifications or settings to physical devices.

The Fire preview reuses the real Flight Deck HTML renderer, including its navigation.
It runs in a sandboxed frame, receives display-only state and has no tablet token,
storage access or network access. Spaceagon and Waveshare are illustrative canvas
layout previews, not framebuffer captures or pixel-exact firmware emulators.

Both preview documents and preparation controls use existing administrator
authentication. No new public unauthenticated routes are introduced.
