# Go readability feasibility

See the [optional helper distribution study](go-helper-distribution.md)
for archive contents, local installation, and protocol verification.

A useful first Go signal is the number of declared parameters on a named
function or method. Enable it only when the user chooses a maximum. Count
each name in a grouped declaration, one for each unnamed parameter, and
one for a variadic parameter. A method receiver, result, and generic type
parameter have separate roles in a declaration. The count measures inputs
at the call site. A future finding should explain the count and threshold
without treating the metric as a universal quality judgment.

## Probe

The probe reads a single bounded snapshot from stdin and uses the standard
Go parser with object resolution disabled. It inspects declaration nodes
and reports physical positions. It visits function and method declarations
represented by `ast.FuncDecl`. Interface signatures and function
literals would require a separate metric definition. Compile the probe in temporary
storage with the local Go toolchain. The source being analyzed is only
input to the resulting parser executable.
[Go parser](https://pkg.go.dev/go/parser) · [Go token positions](https://pkg.go.dev/go/token#FileSet.PositionFor)

From the Codalume checkout, run:

```sh
probe_dir="$(mktemp -d)"
git show b7ebc8f2ba9ddbdb15ff0ad63ba920b4c14629df:scripts/go_readability_probe.go \
    > "$probe_dir/main.go"
(
    cd "$probe_dir" || exit
    env GOENV=off GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off GOWORK=off \
        GOFLAGS= CGO_ENABLED=0 GOCACHE="$probe_dir/cache" go build -o probe main.go
    ./probe <<'GO'
package demo

func Zero() {}
func Grouped(a, b string, rest ...int) {}
func Unnamed(string, []int) {}
func Identity[T any](value T) T { return value }

//line decoy.go:900
func (receiver Widget) Method(x, y int) (int, error) { return 0, nil }
func init() { panic("fixture must not execute") }
GO
)
```

With Go 1.26.0 on arm64 macOS, the probe returned these facts:

| Declaration | Physical line | Parameters |
| --- | ---: | ---: |
| Zero | 3 | 0 |
| Grouped | 4 | 3 |
| Unnamed | 5 | 2 |
| Identity | 6 | 1 |
| Method | 9 | 2 |
| init | 10 | 0 |

The method used physical line 9 despite the source position directive.
Malformed input and an 8 MiB plus one byte snapshot each returned status 2
with empty stdout. The parser output stayed independent of imports, module
metadata, and source execution. The probe build took 2.07 seconds with an
empty build cache. The resulting binary was 3,394,722 bytes. After one
warm-up, the median of 30 fresh helper processes on the small fixture
was 4.298 ms. That includes process launch and JSON reporting.

## Implementation options

Keep the Python CLI and treat the Go parser as an optional helper. Building
it once with the Go standard library keeps the dependency outside the
Python installation. A packaged helper would add platform-specific
artifacts, CI coverage, and a versioned protocol. Calling `gofmt` alone
provides formatter output. A separate parser dependency in Python would
need its own grammar and distribution review.

A narrowly scoped implementation is feasible with an explicitly installed
helper. See the [Go readability setup](../README.md#review-go-parameter-counts)
for the optional tool. The first implementation should define a small, versioned response,
use the existing snapshot and process limits, and require an explicit
maximum-parameters threshold. It should use physical positions and preserve
source order. Add tests for malformed Go, helper errors and invalid
responses, and verify empty stdout when a scan fails. Package loading,
module fetching, and compiling scanned source are outside this design.
