# Managed tool cache layout

The internal cache locator derives a user-local path with the layout
`codalume/v1/tool-<tool>/<version>/<target>`. It validates the existing
filesystem path without creating directories or running tools.

| Platform | Base directory |
| --- | --- |
| Linux | Absolute `XDG_CACHE_HOME` or `~/.cache` |
| macOS | `~/Library/Caches` |
| Windows | Local `LOCALAPPDATA` or `~/AppData/Local` |

Platform selection normalizes x64 and arm64 names. Artifact availability
and the runtime ABI are separate from the cache's platform identifier.
See the [artifact matrix](tool-distribution-matrix.md) for managed targets.

The locator ignores relative XDG overrides, rejects parent traversal and
direct Windows share paths, and treats repository configuration as outside
the cache location contract. Existing directories cannot be symlinks or
Windows reparse points. Existing application cache directories on POSIX
must be owned by the current user, accessible to that user, and closed to
group and other users. Existing POSIX ancestors must be owned by the user
or the system, with shared writable ancestors allowed only when sticky.

A successful lookup is a point-in-time result. The installer must enforce
private directory creation and revalidate the path at use. Windows
ownership and ACL verification, concurrent installation and publication
are part of the cache writing work.
[Cache integrity issue](https://github.com/Suthankan1/codalume/issues/141)
