# Interactive Codalume in development builds

Run `codalume` from an interactive terminal. Enter the number beside the
action you want and press Enter. The menu offers analysis, tool setup,
Python change previews, and tool status.

- Analysis and status show the existing command reports.
- Setup displays the project's download plan and asks before acquiring tools.
- Review shows a formatting or safe-fix diff using verified cached Ruff.
  Use **Back** to return to the main menu.
- Enter **0** or **q** to leave any menu. Ctrl+C cancels the active prompt.

The numbered menu works without color or full-screen terminal controls.
When input or output is redirected, a bare invocation shows the CLI help
immediately. Explicit commands and `--help` can be called directly from
scripts and editors.
