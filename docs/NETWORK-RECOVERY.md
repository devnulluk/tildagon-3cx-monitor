# Connection recovery update — 30 November 2026

Waveshare 0.10.3 keeps a verified HTTPS connection between polls, consumes response
bodies before reuse, and accepts bounded chunked responses from reverse proxies.
A failed poll closes the connection and retries after 50 ms; reporting settings
runs only after a successful read and is followed immediately by another poll.
Read timeout is 1.2 seconds. Call freshness remains five seconds: expired call
data never starts or sustains a ringtone.

Spaceagon 0.27.2 retries a dropped reusable GET connection once within the original
request deadline. It does not replay call/DND writes, authentication failures,
redirects or malformed framing. Credentials and certificate checks are unchanged.

The authenticated Waveshare `/status` now includes HTTP status, reporting status,
request duration, last-good-feed age, success/failure counters, Wi-Fi RSSI and
uptime. These diagnostics contain no caller details, passwords or tokens.

Validation: 32 focused HTTP and connection-security tests and all 820 tests passed; Waveshare
firmware compiled and application-only flash was verified. Badge files were
read back byte-for-byte and private configuration/CA were preserved. The user
confirmed hearing a test chime. A real incoming-call test remains outstanding.

Wi-Fi power saving remains enabled: disabling it conflicts with Bluetooth
coexistence in this board's firmware. No Wi-Fi credentials, phone pairing or
persistent settings were erased.

The on-device observation still caught occasional request timeouts and brief
expired call-data intervals. Faster recovery improves continuity but is not
evidence that every intermittent network fault has been eliminated.
