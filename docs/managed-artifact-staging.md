# Verified managed artifact staging

The internal staging API uses the installed [artifact manifest](managed-tool-manifest.md).
The caller must supply explicit download consent. Offline mode stops before
opening a connection. Existing CLI commands do not call this API.

Transfers use HTTPS to the approved release host and accept up to three
approved HTTPS redirects. Requests contain the release resource path and
request the original bytes. They carry no repository data or credentials
from the caller. Transport failures report a status or actionable error
without printing signed redirect URLs or response bodies.

Transfers have a connection and I/O timeout, elapsed-time checks during the
transfer, and an exact expected byte count. The complete download must also
match the approved SHA-256 before it can be opened as an archive. Expansion
has its own size limit. The pinned initial ZIP and tar.gz layouts permit
only the expected executable and, for tar.gz, its known containing directory.
Entry paths are compared with exact expected names and are never used as
filesystem destinations. Links, reparse entries and unexpected archive
members cause staging to fail.

The executable becomes visible under its final name inside private staging
only after all checks finish. Leaving the staging context removes partial or
verified temporary files and keeps prior cache entries untouched. Publishing
into the shared cache requires destination revalidation and locking and is
tracked by [#141](https://github.com/Suthankan1/codalume/issues/141).
