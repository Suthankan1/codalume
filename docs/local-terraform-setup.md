# Local Terraform setup in development builds

Codalume can verify and use an existing Terraform 1.16.3 executable. The
managed download remains deferred under the
[tool distribution decision](tool-distribution-matrix.md).

```sh
codalume setup --tool terraform --offline
codalume check --managed --language terraform --format json-v2
codalume format --managed --language terraform --diff
```

Setup probes only the version from a temporary directory with checkpoint
network requests disabled. Only a compatible trusted PATH executable can
qualify. A missing or incompatible version reports that distribution is
deferred. Formatting uses the existing `terraform fmt` adapter and its
explicit write requirement. Setup and checks never initialize providers,
plan, or apply infrastructure.
[Terraform 1.16.3 license](https://github.com/hashicorp/terraform/blob/v1.16.3/LICENSE)

Local discovery on macOS recognizes directories writable by the system
administrator group, including common Homebrew layouts. The private
cache still requires private ownership and permissions.
[Apple filesystem permissions](https://developer.apple.com/library/archive/documentation/FileManagement/Conceptual/FileSystemProgrammingGuide/FileSystemDetails/FileSystemDetails.html)
