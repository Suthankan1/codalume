# Proposed setup and analysis protocol v1

This contract covers future noninteractive setup and analysis entry points.
Existing diagnostic [JSON v1](examples/diagnostics-v1.json),
[JSON v2](examples/diagnostics-v2.json), [doctor v1](examples/doctor-v1.json),
and existing command exit statuses keep their current contracts.

## Output and lifecycle

Status requests return one JSON object followed by a newline. Setup and
analysis operations return newline-delimited UTF-8 JSON. Every line is a
complete envelope in the [v1 schema](schemas/setup-analysis-v1.json).
The caller selects this machine protocol explicitly. Human logs go to
stderr. Prompts and progress bars belong in interactive interfaces.
Status is passive. Setup downloads require explicit authorization from
the caller and offline operations never download. Authorizing a future
analysis operation grants no permission to write source files.

A stream starts with sequence 0 and increases by one per event. Each
request has a single opaque request ID and operation. Progress events
report a stage and, when known, completed and total units for that stage.
A handled operation ends with exactly one result event. A dropped
connection or process exit before that event means an interrupted request.
Consumers discard incomplete or stale runs and correlate results by request
ID. Transport-level cancellation and timeouts belong to the caller. When
the process can handle cancellation, it emits a final cancelled result.

## Coverage and outcomes

Each scope ID identifies one planned capability, such as
`python:check`. Coverage reports every requested scope once in the terminal
result. Status can report `ready`, `missing`, `unsupported`, `skipped` or
`failed`. Analysis uses `analyzed` for completed scopes. Each non-success
state includes a reason code. A `failed` scope represents an attempted
operation that could not complete. `skipped` represents an intentional
omission such as cancellation before that scope began. An unsupported
language is an `unsupported` scope with reason `unsupported-language`.

| Result | Meaning | Proposed exit status |
| --- | --- | --- |
| `ready` | All setup or status scopes are ready | 0 |
| `completed` | Every analysis scope completed | 0 with no findings, 1 with findings |
| `partial` | At least one analysis scope completed and another could not be analyzed | 2 |
| `blocked` | Setup requires action, or no analysis scope can start | 2 |
| `failed` | An operation failed before usable analysis results could be produced | 2 |
| `cancelled` | Caller cancelled the operation | 2 |

The terminal result is authoritative. An analysis result for `completed`
or `partial` embeds a diagnostic JSON v2 document. It contains findings
only for completed scopes. The editor must communicate partial coverage
even if that document has zero findings. The v1 schema checks the nested
document envelope. The diagnostic v2 contract continues to govern each
diagnostic entry. The sequence and coverage invariants apply across
messages and require producer and consumer tests when the commands land.

Keep reason codes stable for machine decisions. Optional messages should
be suitable for users and omit source snippets, raw subprocess output,
credentials, and local absolute paths. Each scope ID is an opaque plan
identifier and carries no workspace filesystem path.

## Evolution

Publish a new schema version for changed meanings, required fields, event
kinds, enum values or framing. Consumers check `schema_version` before
interpreting any fields and surface an incompatibility for unknown versions.
Optional additive metadata belongs in `extensions`, whose keys consumers
ignore unless explicitly implemented. Existing commands retain their
current schemas and errors, including empty diagnostic stdout on status 2.

The [examples](examples/setup-analysis-v1.json) hold one envelope array per
scenario. Each element corresponds to one stdout record. The ready status,
offline miss, failed transfer, cancellation and partial cases illustrate
the lifecycle and nested diagnostic contract.
