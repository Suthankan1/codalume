# Managed Go formatting in development builds

```sh
codalume setup --tool gofmt
codalume setup --tool gofmt --yes
codalume check --managed --language go --format json-v2
codalume format --managed --language go --diff
```

Compatible existing Go 1.26.0 installations take precedence. Codalume
checks the selected formatter with its trusted sibling `go` executable
outside the workspace. The probe uses local toolchain mode, turns off
GOENV and disables Go proxy and checksum database access without changing
the user's process environment.

Approved setup can obtain `gofmt` from the pinned official Go release
archive. The archive size is shown before consent. Codalume verifies the
archive and extracted executable hashes and retains only the formatter in
the private cache. The full downloaded archive is temporary. Existing SDKs
and global PATH stay untouched.
[Official Go archives and checksums](https://go.dev/dl/)

Offline setup and managed formatting reuse a compatible existing
formatter or its verified cache. A missing tool reports unavailable
coverage and requests no download. The optional Go readability helper
remains a separate capability.
