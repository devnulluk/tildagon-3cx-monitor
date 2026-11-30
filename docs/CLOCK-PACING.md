# Idle clock pacing and reconnect LEDs

Spaceagon 0.27.5 draws normal idle clock faces once per second. Clock animation
time is stepped to the same one-second cadence. The foreground update loop keeps
servicing inputs, LEDs, expansions and call state between frames. Calls, menus,
settings, welcome screens and notifications bypass idle-clock pacing immediately.
The animated demonstration tour retains its original cadence.

Unknown or expired call/presence data now uses dim amber rather than near-black
for the outer LEDs and EEH. Brightness settings remain authoritative; zero still
means off. This does not extend call freshness or make stale calls ring. Away
mode still turns EEH off deliberately, as configured previously.

Validation: 834 tests passed, including one-second redraw boundaries, immediate
call/menu takeover, amber stale status and zero-brightness behaviour. App files
were read back byte-for-byte after installation; configuration and CA were
preserved. Reconnect colour addresses the visible blanking during stale periods;
it does not establish or eliminate the cause of every network timeout.
