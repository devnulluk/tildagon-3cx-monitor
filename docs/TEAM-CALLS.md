# Team call display

Spaceagon 0.27.3 alternates each busy overview tile every five seconds between
its peer extension (or External) and an mm:ss call timer. The first name remains
below an internal peer. Timers use monotonic elapsed time since this badge first
observed the connected call; refreshes do not reset them. A badge restart starts
new observed timers. A confirmed call end clears its timer.

During a short stale-data interval, the last busy team overview stays visible
with RECONNECTING for up to 15 seconds after the last healthy snapshot, instead
of jumping to a clock. This is display continuity only: call/LED freshness remains
five seconds, and stale snapshots do not authorise alerts or control actions.
A healthy snapshot without calls clears the held overview immediately.
