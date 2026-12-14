# Beaker file replay storage

The first backend uses Beaker's file namespace, shared interprocess lock
and atomic namespace replacement. The server service verifies the signature,
expiry, solution and expected application context before it calls the storage
backend. A successful validation means the challenge has already been consumed.
A context mismatch leaves the challenge available; a later application
failure or database rollback cannot undo an accepted consumption.

## Configuration

The TG2 integration reads these settings during per-application setup.

```ini
altcha.storage_dir = /run/myapp-altcha
altcha.storage_cleanup_interval = 60
```

- Specify a separate, application-private directory, preferably using an
  absolute path. All workers accepting the same signed challenges must use
  the same storage directory and shared lock.
- The application can create the directory (mode 0700) if its parent exists
  and is writable. An existing directory must be owned by the effective
  application UID and have no group or other access permissions.
- The directory and its parent path must be controlled by the application or
  a trusted administrator, including when using a temporary filesystem.
  Beaker uses pickle, which is unsafe to load from untrusted writers.
- For tmpfs storage under /run, an administrator can use systemd-tmpfiles,
  for example `d /run/myapp-altcha 0700 myapp myapp - -`.
  /tmp is not necessarily tmpfs.
- Cleanup is opportunistic under the same exclusive lock; no background
  job or daemon is required. Expired entries can remain until the next
  successful consumption after the cleanup interval.

## Retention, errors and restarts

Evidence is keyed by the authenticated challenge signature, independent of
Base64 representation, JSON field order or reported solve time. Each
entry stores the signed absolute expiry. The backend checks expiry while
holding the shared lock and does not remove entries that may still verify.
It persists the last cleanup time together with the evidence. If the
local wall clock moves backwards across that time, consumption fails closed
rather than allowing previously removed challenges to become reusable.

A read, lock or write failure is not success; corrupted or unreadable storage
is not treated as an empty cache. Initial setup may create an absent evidence
file, but normal consumption will not silently recreate missing evidence or
a missing lock. If a write completes but the request fails afterward, the
challenge remains consumed.

A normal worker recycle, or an application restart retaining the data
directory, preserves the replay evidence. Do not remove the lock files or
manually clear, replace or restore the namespace during operation. Complete
loss of evidence (for example after a system reboot with tmpfs) may permit
previously consumed, still valid challenges to be accepted after a new
initialization. This is the accepted short-lived loss-of-storage risk;
there is no guarantee of durability across total power/storage loss.

This backend requires POSIX file locking and atomic rename semantics.
An in-process mutex is not a safe replacement. Use a local filesystem,
including local tmpfs; separate hosts with independent storage directories
cannot provide common replay protection. The later Redis/KeyDB backend
will address deployments requiring shared distributed evidence.

The file namespace serializes the entire evidence dictionary for updates:
it is intended for low-to-moderate volume. The local concurrent thread,
process and pre-fork tests do not replace practical qualification of real
uWSGI worker configurations, Gevent/monkey patching and cheaper.
Use the [isolated uWSGI qualification](uwsgi-qualification.md) to verify
worker identity, overlap, replay, independent evidence and lifecycle events
with the actual uWSGI executable and Python plugin.
