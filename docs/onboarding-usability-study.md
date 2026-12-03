# Editor onboarding usability study

Participant observations are pending. Use this protocol with consenting
beginners and experienced developers on the supported desktop VS Code
configurations. Report the outcomes as a small observational sample.

## Prepare a session

Use a disposable profile and the exact verified candidate VSIX and checksum
from the [candidate workflow](vscode-candidate.md). Prepare a local copy of
the synthetic project before the session. Give the participant the matching
VSIX and project folder, with an empty Codalume tool cache and no extra
formatters installed for the fixture. Preserve any accessibility settings
the participant needs. The [reviewed candidate run](https://github.com/Suthankan1/codalume/actions/runs/47101624000)
provides the four platform VSIX files and their sidecars. Record the exact
source revision and target used in each session. Facilitator setup takes
place before the timed tasks.

```sh
uv run --locked python -m scripts.create_usability_fixture /path/to/new-study-project
```

Offer a consent choice before starting. Explain that participation is
optional and that notes cover task completion, steps, timings and friction.
Use anonymous session IDs. Collect feedback only with permission. Avoid
recording the participant's real files, account details or credentials.
Stop and record an environment blocker if the operating system asks for
credentials during the study.

## Participant tasks

Give one task at a time. Allow participants to explore without coaching.
Record optional assistance separately if they request it.

1. Install the candidate in VS Code and open the sample inventory project.
2. Get to the first Codalume findings. Decide what to do if the editor asks
   about workspace trust or tool downloads.
3. Find an issue in a source file. Explain what the editor says about the
   issue and any checks it could not perform.
4. Preview the safe lint change for the Python sample. Explain what the
   preview would change. Cancel or apply it on a guarded-write platform.
   Where guarded writes are unavailable, ask the participant to identify
   that limit in the editor.
5. Repeat the navigation with the keyboard or the participant's usual
   assistive setup when they agree to do so.

Use `--include-partial` for a follow-up synthetic folder when testing
whether a participant recognizes incomplete coverage. That variant includes
Terraform, which requires a compatible local tool.

## Observation form

| Field | Observation |
| --- | --- |
| Anonymous session ID and experience band | |
| Candidate revision, target and editor version | |
| Tool-cache state and accessibility paths exercised | |
| Clicks or keyboard actions to the first findings | |
| Elapsed time and terminal commands entered | |
| Setup failures, prompts and assistance | |
| Finding navigation and explanation understood | |
| Preview reviewed and decision completed | |
| Coverage limitation recognized | |
| Feedback retained with consent | |

Start the timer when the participant begins installing the VSIX with the
archive and sample project available. Stop at the first visible Codalume
finding, or mark the task incomplete if the participant stops first. Record
first findings with partial coverage separately from later full Python
coverage. Count clicks, keyboard actions, and participant-entered terminal
commands separately, including retries. Record any manually installed tool.
If a participant opts out of note retention, discard their session record
and exclude it from the aggregate. Record failures, recovered retries,
and why a participant stopped. Preserve the distinction between independent
completion and completion after help. Report only aggregate results and
consented anonymized examples.

## Scripted baseline and follow-up

The [four-platform installed VSIX run](https://github.com/Suthankan1/codalume/actions/runs/47100947702)
verified installation, upgrade, Restricted Mode, a first synthetic finding
with empty tool PATH, and uninstall. The [guarded editor smoke](https://github.com/Suthankan1/codalume/pull/218)
verified native diff content and unsaved-buffer refusal. Those checks cover
the mechanics and can be rerun after a change. A terminal run of the study
fixture produced the expected unused-import and nested-control-flow
findings, previewed the safe fix without writing, and applied the reviewed
bytes. Human click counts and observations are pending.

After the sessions, prioritize recurring blockers and failures that prevent
first analysis or safe review. Rerun the affected scripted task after each
fix and repeat it with a consenting participant when feasible.
