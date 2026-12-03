# Managed tool resolution

Managed resolution uses the approved manifest's version for Ruff and Biome.
It returns the absolute executable path, version, provenance and the reason
for its decision. Other tools retain their current local integration paths.

In automatic managed mode, an explicit caller-supplied override is evaluated
first. A rejected override is reported directly. When no override is set,
Codalume chooses the first trusted PATH candidate with a compatible version,
then checks the verified cache for the same pinned version. It reports
incompatible candidates instead of silently accepting their versions.

Pinned-only resolution accepts only a verified cache entry. It issues a
setup message for a missing or unusable entry, without running a PATH probe.
This provides a deterministic selection policy for later CI setup commands.

Probes run with a limited environment, timeout and bounded capture, outside
the workspace. Relative and remote paths are ineligible. A lexical path
inside the workspace, or an external path that resolves back into it through
a link, is ineligible. Existing CLI and editor consumers of the legacy
commands continue to use their established PATH-based adapter behavior.
