# Maintain the managed tool cache

```sh
codalume cache list
codalume cache update ruff
codalume cache update ruff --yes
codalume cache prune
codalume cache prune --yes
```

`cache list` works offline and shows versions, activation markers, and the
logical size of installed executables and unpublished staging for this
platform. Listing reads cache metadata without running executables. Setup and
analysis still verify the pinned executable before use.

`cache update` uses the version pinned by the installed Codalume build. The
preview reports the download size when that version requires setup. An
approved update verifies the archive and executable before activation. A
failed update leaves earlier installed versions in place.

`cache prune` previews unpublished staging from interrupted installations.
Approval attempts to clear that staging under the original installation lock.
If an installation holds the lock, retry after it finishes. Published
generations and persistent lock files are retained because another invocation
may have resolved an earlier executable. Cleanup operates within the verified
private cache.
