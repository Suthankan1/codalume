# Managed Biome in development builds

One verified private Biome installation supports both JavaScript and
TypeScript. Explicitly approve the pinned standalone download.

```sh
codalume setup --tool biome
codalume setup --tool biome --yes
codalume check --managed --language javascript --lint --isolated --format json-v2
codalume format --managed --language typescript --isolated --diff
codalume readability --managed --language typescript --max-complexity 10
```

Managed checks and formatting for these two languages require
`--isolated`. They use the existing outside-workspace Biome configuration
and exclude project-supplied plugins. Complexity analysis already uses
that isolated workflow. Legacy PATH-based operations retain their native
configuration support.

`setup --tool biome --offline` checks a previously prepared binary.
Managed analysis reads only the verified cache and attempts no network
activity. The standalone executable needs no npm, Node.js or global PATH
changes. Unsupported platforms receive a missing-coverage error.
[Pinned upstream release](https://github.com/biomejs/biome/releases/tag/%40biomejs%2Fbiome%402.6.9)
