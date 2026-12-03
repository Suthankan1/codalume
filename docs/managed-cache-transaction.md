# Managed cache publication and reuse

Each tool, version and platform entry has a persistent file lock. The
operating system releases it when the file closes or the process exits.
Threads and processes wait for a bounded time before returning an actionable
busy error. The lock file remains in place so contenders always coordinate
through the same object.

A cache hit requires a valid activation marker and a private executable that
matches the pinned binary SHA-256. The reviewed archive digest still governs
transport. The raw Biome files use the same digest for transport and reuse.
The pin for each Ruff executable comes from the verified upstream archive.
Read-only cache lookup can report corruption without creating files or
attempting a download.

Setup with consent has a second lookup after acquiring the lock. It recovers
the reserved pending directory, verifies a private replacement and renames
it to an immutable generation. It then atomically advances the activation
marker. An interrupted or corrupt generation cannot be returned as ready.
Previous generations remain available for processes that already opened their
executables. A later cleanup operation can handle inactive generations.

Write operations require the trusted user-local cache path. Windows cache
locations must remain below the user's profile. Directory and file ownership
and ACL checks reject shared write access except for LocalSystem and local
administrators. POSIX roots and files use ownership and private permissions.
These checks protect against other local accounts and assume the current
account and administrators are trusted.
