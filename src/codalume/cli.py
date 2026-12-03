import json
from base64 import b64encode
from collections import defaultdict
from dataclasses import asdict
from enum import StrEnum
from functools import partial
from pathlib import Path
from typing import Annotated, Never

import typer

from codalume import __version__
from codalume.analysis import AnalysisResult, run_analysis
from codalume.analysis_plan import plan_analysis
from codalume.audit import audit_checks
from codalume.biome import BiomeError, lint_biome
from codalume.cache_maintenance import cache_inventory, cache_update, prune_pending
from codalume.capabilities import CAPABILITIES, tool_availability
from codalume.checks import run_check
from codalume.coordinates import CoordinateError
from codalume.diagnostics import Diagnostic, DiagnosticLimitError, github_annotation
from codalume.discovery import (
    GIT_EXECUTABLE,
    DiscoveryError,
    Language,
    SourceTree,
    discover,
    language_of,
)
from codalume.explanations import FORMAT_FINDINGS, explain
from codalume.external_formatter import (
    BIOME_LANGUAGES,
    ExternalFormatError,
    propose_external_format,
)
from codalume.go_readability import analyze_go
from codalume.improvements import (
    ImprovementOperation,
    apply_improvements,
    propose_improvements,
    review_token,
)
from codalume.managed_artifacts import ManagedArtifactError
from codalume.managed_cache import ManagedCacheError, locate_managed_cache
from codalume.managed_manifest import ManagedManifestError
from codalume.managed_setup import (
    LOCAL_ONLY_TOOLS,
    ManagedSetupError,
    prepare_tool,
    require_analysis_tool,
)
from codalume.policy import PolicyError, load_policy, parse_cli_plan, preview_policy
from codalume.project_setup import (
    Operation,
    ToolReadiness,
    apply_project_setup,
    inspect_project_tools,
    project_tool_groups,
    tool_result,
)
from codalume.readability import ReadabilityError, analyze, load_limits
from codalume.ruff_adapter import RuffError, propose_changes, run_ruff
from codalume.source_edit import SourceChange, apply_changes, supports_write, unified_patch
from codalume.source_io import MAX_SOURCE_BYTES, SourceError
from codalume.terminal_menu import choose_actions, interactive_terminal

app = typer.Typer(
    name="codalume",
    help="Local-first, repository-aware code readability and consistency checks.",
    add_completion=False,
    invoke_without_command=True,
)
cache_app = typer.Typer(help="Inspect and maintain managed tools.", no_args_is_help=True)
app.add_typer(cache_app, name="cache")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"codalume {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the installed version and exit.",
        ),
    ] = False,
) -> None:
    """Codalume: illuminate your code."""
    if ctx.invoked_subcommand is not None:
        return
    if not interactive_terminal():
        help_text = ctx.get_help()
        if help_text:
            typer.echo(help_text)
        raise typer.Exit(2)
    choose_actions(
        "Codalume",
        (
            ("Analyze the workspace", analyze_project),
            ("Set up tools", setup),
            ("Review Python previews", _review_menu),
            ("Show tool status", status),
        ),
        back="Exit",
    )


def _review_menu() -> None:
    choose_actions(
        "Review Python changes",
        (
            ("Preview formatting", partial(format_sources, diff=True, isolated=True, managed=True)),
            ("Preview safe lint fixes", partial(fix, diff=True, isolated=True, managed=True)),
        ),
        back="Back",
    )


def _display(value: str) -> str:
    return value if value.isprintable() else json.dumps(value, ensure_ascii=True)


def _sources(
    path: Path, *, trusted_tools: bool = False, changed: bool = False, file: Path | None = None
) -> SourceTree:
    try:
        return discover(path, trusted_tools=trusted_tools, changed=changed, file=file)
    except DiscoveryError as exc:
        typer.echo(f"codalume: {exc}", err=True)
        raise typer.Exit(2) from exc


class DoctorFormat(StrEnum):
    text = "text"
    json = "json"


@app.command()
def doctor(
    output: Annotated[
        DoctorFormat, typer.Option("--format", help="Tool inventory output format.")
    ] = DoctorFormat.text,
) -> None:
    """Report local tool availability and guarded write support."""
    try:
        availability = tool_availability()
    except OSError as exc:
        typer.echo("codalume: Could not inspect PATH for native tools.", err=True)
        raise typer.Exit(2) from exc

    write_supported = supports_write()
    optional_helpers = {
        row.executable for row in CAPABILITIES if row.optional_helper and row.executable is not None
    }
    if output == DoctorFormat.json:
        typer.echo(
            json.dumps(
                {
                    "schema_version": 1,
                    "platform": {"guarded_writes": write_supported},
                    "tools": [
                        {
                            "name": name,
                            "available": available,
                            "optional_helper": name in optional_helpers,
                        }
                        for name, available in availability.items()
                    ],
                    "versions_verified": False,
                }
            )
        )
        return

    write_status = "supported" if write_supported else "unavailable on this platform"
    typer.echo(f"Guarded writes (--write): {write_status}")
    typer.echo("Native tools on PATH (versions and compatibility are unverified):")
    for name, available in availability.items():
        state = "found" if available else "missing"
        helper = " (optional Go readability helper)" if name in optional_helpers else ""
        typer.echo(f"  {name}: {state}{helper}")

    if any(not available for name, available in availability.items() if name != GIT_EXECUTABLE):
        typer.echo("Install the tools you need and add them to PATH. See the language setup guide:")
        typer.echo("  https://github.com/Suthankan1/codalume#language-support")
    if any(not availability[name] for name in optional_helpers):
        typer.echo("  https://github.com/Suthankan1/codalume#review-go-parameter-counts")
    if not availability[GIT_EXECUTABLE]:
        typer.echo("Install Git and add it to PATH to scan Git working trees.")


@app.command()
def scan(
    path: Annotated[Path, typer.Argument(help="Directory to scan.")] = Path("."),
) -> None:
    """List supported source files under the selected directory."""
    for file in _sources(path).files:
        typer.echo(f"{language_of(file)}\t{_display(file.as_posix())}")


class ReportFormat(StrEnum):
    text = "text"
    json = "json"
    json_v2 = "json-v2"
    github = "github"


class CheckLanguage(StrEnum):
    python = Language.python
    go = Language.go
    java = Language.java
    javascript = Language.javascript
    typescript = Language.typescript
    terraform = Language.terraform
    csharp = Language.csharp


IsolatedOption = Annotated[
    bool, typer.Option("--isolated", help="Ignore Ruff configuration files.")
]
ManagedOption = Annotated[
    bool, typer.Option("--managed", help="Use an approved tool without downloading.")
]


class ManagedToolName(StrEnum):
    ruff = "ruff"
    google_java_format = "google-java-format"
    biome = "biome"
    terraform = "terraform"
    gofmt = "gofmt"
    csharpier = "csharpier"
    go_readability = "codalume-go-readability"


@cache_app.command("list")
def list_cache() -> None:
    """List installed tool versions and cache file sizes for this platform."""
    try:
        inventory = cache_inventory(locate_managed_cache())
    except (ManagedCacheError, ManagedManifestError, OSError) as exc:
        _cache_error(exc)
    for item in inventory:
        active = "active" if item.active else "no active generation"
        unit = "generation" if item.generations == 1 else "generations"
        typer.echo(
            f"{item.tool} {item.version} {active}, {item.generations} {unit}, "
            f"{item.bytes:,} installed bytes, {item.pending_bytes:,} staging bytes."
        )
    if not inventory:
        typer.echo("No managed tool versions installed.")


@cache_app.command("update")
def update_cache(
    tool: Annotated[ManagedToolName, typer.Argument(help="Managed tool to update.")],
    yes: Annotated[bool, typer.Option("--yes", help="Approve the pinned download.")] = False,
) -> None:
    """Preview or explicitly install the version pinned by this Codalume build."""
    try:
        version, size, verified = cache_update(locate_managed_cache(), tool.value, approve=yes)
    except (ManagedArtifactError, ManagedCacheError, ManagedManifestError, OSError) as exc:
        _cache_error(exc)
    if verified:
        typer.echo(f"{tool.value} {version} verified in the managed cache.")
    else:
        typer.echo(
            f"Pinned {tool.value} {version} needs a {size:,}-byte download. Use --yes to approve."
        )


@cache_app.command("prune")
def prune_cache(
    yes: Annotated[
        bool, typer.Option("--yes", help="Remove abandoned unpublished staging.")
    ] = False,
) -> None:
    """Preview or remove unpublished staging from interrupted installations."""
    try:
        cache = locate_managed_cache()
        pending = [item for item in cache_inventory(cache) if item.pending]
        for item in pending:
            if yes:
                prune_pending(cache, item)
            verb = "Checked and cleared" if yes else "Would clear"
            typer.echo(f"{verb} staging for {item.tool} {item.version}.")
    except (ManagedCacheError, ManagedManifestError, OSError) as exc:
        _cache_error(exc)
    if not pending:
        typer.echo("No unpublished staging found.")


def _cache_error(error: Exception) -> Never:
    message = (
        "Cannot access the private managed cache." if isinstance(error, OSError) else str(error)
    )
    typer.echo(f"codalume: {message}", err=True)
    raise typer.Exit(2) from error


_MANAGED_TOOLS = {
    Language.python: ManagedToolName.ruff,
    Language.java: ManagedToolName.google_java_format,
    Language.javascript: ManagedToolName.biome,
    Language.typescript: ManagedToolName.biome,
    Language.terraform: ManagedToolName.terraform,
    Language.go: ManagedToolName.gofmt,
    Language.csharp: ManagedToolName.csharpier,
}


class SetupOutput(StrEnum):
    text = "text"
    json_v1 = "json-v1"


SetupFormatOption = Annotated[
    SetupOutput, typer.Option("--format", help="Setup and readiness output format.")
]
SetupLanguageOption = Annotated[
    list[Language] | None,
    typer.Option("--language", help="Select a project language. Repeat to select several."),
]


def _setup_workspace(path: Path) -> Path:
    if not path.is_dir():
        raise SourceError("Setup requires a workspace directory.")
    workspace = path.resolve()
    return next(
        (parent for parent in (workspace, *workspace.parents) if (parent / ".git").exists()),
        workspace,
    )


def _print_tool_plan(plan: list[ToolReadiness], *, err: bool = False) -> None:
    if not plan:
        typer.echo("No supported source scopes found.", err=err)
    for item in plan:
        size = f" Download size {item.download_bytes:,} bytes." if item.download_bytes else ""
        typer.echo(
            f"{item.tool} {item.state} ({', '.join(item.scopes)}). {item.message}{size}", err=err
        )


def _report_setup(
    operation: Operation, plan: list[ToolReadiness], output: SetupOutput, *, cancelled: bool = False
) -> None:
    code, envelope = tool_result(operation, plan, cancelled=cancelled)
    if output == SetupOutput.json_v1:
        typer.echo(json.dumps(envelope))
    else:
        _print_tool_plan(plan)
        if any(item.reason == "consent-required" for item in plan):
            typer.echo("Use --yes to authorize the listed downloads.", err=True)
    if code:
        raise typer.Exit(code)


@app.command("analyze")
def analyze_project(
    path: Annotated[Path, typer.Argument(help="Workspace to analyze.")] = Path("."),
    plan_only: Annotated[
        bool, typer.Option("--plan", help="Show readiness without analyzing source files.")
    ] = False,
    use_policy: Annotated[
        bool, typer.Option("--policy", help="Use the scoped .codalume.toml plan.")
    ] = False,
    languages: Annotated[
        list[str] | None,
        typer.Option("--language", help="Select a language. Repeat to add scopes."),
    ] = None,
    output: SetupFormatOption = SetupOutput.text,
    explain_findings: Annotated[
        bool,
        typer.Option("--explain", help="Explain rule intent and review options in text output."),
    ] = False,
    changed: Annotated[
        bool, typer.Option("--changed", help="Analyze changed files in the Git working tree.")
    ] = False,
    file: Annotated[
        Path | None, typer.Option("--file", help="Analyze one file inside the selected workspace.")
    ] = None,
) -> None:
    """Analyze discovered source scopes and report findings and coverage."""
    try:
        sources = _sources(path, trusted_tools=True, changed=changed, file=file)
        steps = plan_analysis(
            sources, use_policy=use_policy, selectors=languages, include_readability=True
        )
    except PolicyError as error:
        typer.echo(f"codalume: {error}", err=True)
        raise typer.Exit(2) from error
    except KeyboardInterrupt:
        _report_analysis(AnalysisResult("cancelled", [], []), output)
        return
    if not plan_only:
        _report_analysis(run_analysis(sources, steps), output, explain_findings=explain_findings)
        return
    plan = [step.readiness for step in steps]
    code, envelope = tool_result("status", plan)
    if output == SetupOutput.json_v1:
        envelope["extensions"] = {
            "plan": [
                {
                    "scope": step.readiness.scopes[0],
                    "mode": step.check.mode.value if step.check is not None else "builtin",
                    "tool": step.readiness.tool,
                }
                for step in steps
                if step.check is not None or step.readability
            ]
        }
        typer.echo(json.dumps(envelope))
    elif not steps:
        typer.echo("No supported source scopes found.")
    else:
        for step in steps:
            mode = f" ({step.check.mode.value})" if step.check is not None else ""
            if step.readability:
                mode = " (builtin)"
            typer.echo(
                f"{step.readiness.scopes[0]}{mode} {step.readiness.state}. {step.readiness.message}"
            )
    if code:
        raise typer.Exit(code)


def _report_analysis(
    result: AnalysisResult, output: SetupOutput, *, explain_findings: bool = False
) -> None:
    if output == SetupOutput.json_v1:
        typer.echo(json.dumps(result.envelope()))
    else:
        _print_tool_plan(result.coverage)
        grouped: dict[tuple[str, str, str], list[Diagnostic]] = defaultdict(list)
        for finding in result.diagnostics:
            language = language_of(Path(finding.path))
            category = "lint"
            if finding.code in FORMAT_FINDINGS:
                category = "formatting"
            elif finding.code.startswith("PY"):
                category = "readability"
            grouped[
                (language.value if language is not None else "source", finding.severity, category)
            ].append(finding)
        for (language, severity, category), findings in sorted(grouped.items()):
            typer.echo(f"{language} {_display(severity)} {category} ({len(findings)})")
            for finding in findings:
                location = f"{_display(finding.path)}:{finding.line}:{finding.column}"
                typer.echo(f"  {location} {_display(finding.code)} {_display(finding.message)}")
                if explain_findings:
                    detail = explain(finding, formatting=category == "formatting")
                    typer.echo(f"    {detail.title}. {detail.reason}")
                    typer.echo(f"    {detail.action} {detail.fix}")
        typer.echo(f"Analysis {result.outcome}. {len(result.diagnostics)} findings.")
    if result.exit_code:
        raise typer.Exit(result.exit_code)


@app.command()
def policy(
    path: Annotated[
        Path, typer.Argument(help="Repository or directory for the shared policy.")
    ] = Path("."),
) -> None:
    """Preview a shared audit policy for the detected languages."""
    try:
        typer.echo(preview_policy(_sources(path, trusted_tools=True)), nl=False)
    except PolicyError as error:
        typer.echo(f"codalume: {error}", err=True)
        raise typer.Exit(2) from error


@app.command()
def status(
    path: Annotated[Path, typer.Argument(help="Workspace to inspect.")] = Path("."),
    languages: SetupLanguageOption = None,
    output: SetupFormatOption = SetupOutput.text,
) -> None:
    """Report cached tool readiness for the project's available source scopes."""
    sources = _sources(path, trusted_tools=True)
    group = project_tool_groups(sources, set(languages) if languages is not None else None)
    plan = inspect_project_tools(sources.repository or sources.root, group)
    _report_setup("status", plan, output)


@app.command()
def setup(
    path: Annotated[Path, typer.Argument(help="Workspace to prepare.")] = Path("."),
    tool: Annotated[
        ManagedToolName | None, typer.Option(help="Prepare one explicitly selected managed tool.")
    ] = None,
    languages: SetupLanguageOption = None,
    output: SetupFormatOption = SetupOutput.text,
    yes: Annotated[
        bool, typer.Option("--yes", help="Approve the pinned official download.")
    ] = False,
    offline: Annotated[
        bool, typer.Option("--offline", help="Use the verified cache only.")
    ] = False,
) -> None:
    """Check or prepare just the managed tools needed by the selected scopes."""
    interactive = (
        output == SetupOutput.text
        and typer.get_text_stream("stdin").isatty()
        and typer.get_text_stream("stderr").isatty()
    )
    try:
        if tool is not None and languages is not None:
            raise SourceError("Use either --tool or --language.")
        if tool is not None:
            root = _setup_workspace(path)
            if tool.value in LOCAL_ONLY_TOOLS and output == SetupOutput.json_v1:
                scope = (f"{tool.value}:setup",)
                try:
                    selection = prepare_tool(tool.value, root, offline=offline)
                    readiness = ToolReadiness(
                        tool.value, scope, "ready", f"Verified local version {selection.version}."
                    )
                except ManagedSetupError as error:
                    readiness = ToolReadiness(
                        tool.value, scope, "unsupported", str(error), "unsupported-platform"
                    )
                _report_setup("setup", [readiness], output)
                return
            if output == SetupOutput.text and (
                yes or offline or not interactive or tool.value in LOCAL_ONLY_TOOLS
            ):
                selection = prepare_tool(tool.value, root, consent=yes, offline=offline)
                typer.echo(f"{tool.value} {selection.version} ready.")
                return
            groups = {tool.value: (f"{tool.value}:setup",)}
        else:
            sources = _sources(path, trusted_tools=True)
            root = sources.repository or sources.root
            groups = project_tool_groups(sources, set(languages) if languages is not None else None)
    except (ManagedSetupError, SourceError) as exc:
        typer.echo(f"codalume: {exc}", err=True)
        raise typer.Exit(2) from exc
    plan = inspect_project_tools(root, groups)
    cancelled = False
    if (
        not yes
        and not offline
        and interactive
        and any(item.download_bytes is not None for item in plan)
    ):
        _print_tool_plan(plan, err=True)
        try:
            yes = typer.confirm("Download the listed tools?", err=True)
        except (KeyboardInterrupt, typer.Abort):
            yes = False
        cancelled = not yes
    completed, cancelled = apply_project_setup(
        root, plan, consent=yes, offline=offline, cancelled=cancelled
    )
    _report_setup("setup", completed, output, cancelled=cancelled)


def _managed_executable(
    sources: SourceTree, language: Language, tool: ManagedToolName | None
) -> Path | None:
    if tool is None or not sources.files_for(language):
        return None
    return require_analysis_tool(tool.value, sources.repository or sources.root)


def _managed_format_tool(
    language: Language, *, managed: bool, isolated: bool
) -> ManagedToolName | None:
    if not managed:
        return None
    tool = _MANAGED_TOOLS.get(language)
    if tool is None:
        raise ManagedSetupError(f"--managed is unavailable for {language.value}.")
    if tool == ManagedToolName.biome and not isolated:
        raise ManagedSetupError("Managed Biome requires --isolated for checking and formatting.")
    return tool


@app.command()
def check(
    path: Annotated[Path, typer.Argument(help="Directory to check.")] = Path("."),
    output: Annotated[
        ReportFormat, typer.Option("--format", help="Diagnostic output format.")
    ] = ReportFormat.text,
    isolated: Annotated[
        bool,
        typer.Option(
            "--isolated", help="Use built-in settings for Python, JavaScript or TypeScript."
        ),
    ] = False,
    language: Annotated[
        CheckLanguage, typer.Option(help="Language to check.")
    ] = CheckLanguage.python,
    lint_rules: Annotated[
        bool,
        typer.Option(
            "--lint", help="Lint JavaScript or TypeScript with Biome. Requires --isolated."
        ),
    ] = False,
    managed: ManagedOption = False,
) -> None:
    """Report lint or formatting findings for the selected language."""
    selected_language = Language(language)
    try:
        tool = _managed_format_tool(selected_language, managed=managed, isolated=isolated)
        if lint_rules and (selected_language not in BIOME_LANGUAGES or not isolated):
            raise BiomeError(
                "Use --lint --isolated with --language javascript or --language typescript."
            )
        if (
            isolated
            and selected_language != Language.python
            and selected_language not in BIOME_LANGUAGES
        ):
            raise SourceError(
                "--isolated is only available for Python, JavaScript, and TypeScript checks."
            )
        sources = _sources(path, trusted_tools=managed)
        findings, empty_message = run_check(
            sources,
            selected_language,
            isolated=isolated,
            lint_rules=lint_rules,
            utf16=output == ReportFormat.json_v2,
            executable_path=_managed_executable(sources, selected_language, tool),
        )
    except (
        BiomeError,
        CoordinateError,
        DiagnosticLimitError,
        ExternalFormatError,
        ManagedSetupError,
        RuffError,
        SourceError,
    ) as exc:
        typer.echo(f"codalume: {exc}", err=True)
        raise typer.Exit(2) from exc

    _report(findings, output, sources, empty_message=empty_message)


def _report(
    findings: list[Diagnostic],
    output: ReportFormat,
    sources: SourceTree,
    *,
    empty_message: str = "No findings.",
) -> None:
    if output in {ReportFormat.json, ReportFormat.json_v2}:
        report: dict[str, object] = {"schema_version": 1}
        if output == ReportFormat.json_v2:
            report.update(schema_version=2, column_encoding="utf-16")
        report["diagnostics"] = [asdict(d) for d in findings]
        typer.echo(json.dumps(report))
    elif output == ReportFormat.github:
        prefix = sources.root.relative_to(sources.repository) if sources.repository else Path()
        for finding in findings:
            file = (prefix / finding.path).as_posix()
            typer.echo(github_annotation(finding, file))
    else:
        for finding in findings:
            location = f"{_display(finding.path)}:{finding.line}:{finding.column}"
            typer.echo(f"{location} {_display(finding.code)} {_display(finding.message)}")
        if not findings:
            typer.echo(empty_message)
    if findings:
        raise typer.Exit(1)


DirectoryArgument = Annotated[Path, typer.Argument(help="Directory to analyze.")]
DiffOption = Annotated[bool, typer.Option("--diff", help="Show a unified diff.")]
WriteOption = Annotated[bool, typer.Option("--write", help="Apply proposed changes.")]


@app.command()
def audit(
    path: DirectoryArgument = Path("."),
    checks: Annotated[
        list[str] | None,
        typer.Option("--check", help="Select LANGUAGE[:MODE]. Repeat to add checks."),
    ] = None,
    use_policy: Annotated[
        bool, typer.Option("--policy", help="Use the scoped .codalume.toml policy.")
    ] = False,
    output: Annotated[
        ReportFormat, typer.Option("--format", help="Diagnostic output format.")
    ] = ReportFormat.text,
) -> None:
    """Check multiple languages using an explicit read-only plan."""
    try:
        if use_policy == bool(checks):
            raise PolicyError("Choose one of --policy or one or more --check options.")
        if use_policy:
            sources = _sources(path)
            plan = load_policy(sources)
        else:
            plan = parse_cli_plan(checks or [])
            sources = _sources(path)
        findings = audit_checks(sources, plan, utf16=output == ReportFormat.json_v2)
    except (
        PolicyError,
        BiomeError,
        CoordinateError,
        DiagnosticLimitError,
        ExternalFormatError,
        RuffError,
        SourceError,
    ) as exc:
        typer.echo(f"codalume: {exc}", err=True)
        raise typer.Exit(2) from exc

    _report(findings, output, sources)


def _edit(
    path: Path,
    *,
    diff: bool,
    write: bool,
    lint_fixes: bool,
    isolated: bool,
    language: Language = Language.python,
    managed: bool = False,
) -> None:
    if diff and write:
        typer.echo("codalume: Choose one of --diff and --write.", err=True)
        raise typer.Exit(2)
    try:
        tool = _managed_format_tool(language, managed=managed, isolated=isolated)
        if isolated and language != Language.python and language not in BIOME_LANGUAGES:
            raise SourceError(
                "--isolated is only available for Python, JavaScript, and TypeScript formatting."
            )
        if write and not supports_write():
            raise SourceError(
                "Writing changes requires a platform with directory-descriptor support."
            )
        sources = _sources(path, trusted_tools=managed)
        selected = _managed_executable(sources, language, tool)
        if language == Language.python:
            changes = propose_changes(
                sources,
                lint_fixes=lint_fixes,
                isolated=isolated,
                executable_path=selected,
            )
        else:
            changes = propose_external_format(
                sources, language, isolated=isolated, executable_path=selected
            )
        if write:
            apply_changes(sources.root, changes)
    except (ExternalFormatError, ManagedSetupError, RuffError, SourceError) as exc:
        typer.echo(f"codalume: {exc}", err=True)
        raise typer.Exit(2) from exc

    if diff:
        _write_diff(changes)
    elif write:
        noun = "file" if len(changes) == 1 else "files"
        typer.echo(f"Updated {len(changes)} {noun}.")
    else:
        for change in changes:
            typer.echo(f"Would change {_display(change.file.as_posix())}")
        if not changes:
            typer.echo("No changes needed.")

    if changes and not write:
        raise typer.Exit(1)


def _write_diff(changes: list[SourceChange]) -> None:
    output = typer.get_binary_stream("stdout")
    for change in changes:
        for line in unified_patch(change):
            if output.isatty():
                line = "".join(
                    char if char.isprintable() or char in "\t\n" else "?"
                    for char in line.decode("utf-8", errors="replace")
                ).encode("utf-8")
            output.write(line)
    output.flush()


@app.command()
def improve(
    path: DirectoryArgument = Path("."),
    file: Annotated[
        Path | None, typer.Option("--file", help="Select one Python file inside the workspace.")
    ] = None,
    operation: Annotated[
        ImprovementOperation, typer.Option(help="Select safe lint fixes, formatting, or both.")
    ] = ImprovementOperation.both,
    approval: Annotated[
        str | None, typer.Option("--apply", help="Apply the reviewed change token from a preview.")
    ] = None,
    output: Annotated[SetupOutput, typer.Option("--format", help="Improvement output format.")] = (
        SetupOutput.text
    ),
) -> None:
    """Preview or explicitly apply safe Python improvements with verified Ruff."""
    try:
        if output == SetupOutput.json_v1 and file is None:
            raise SourceError("Select one file with --file for machine-readable improvements.")
        sources = _sources(path, trusted_tools=True, file=file)
        if file is not None and not sources.python_files:
            raise SourceError("The selected file must be Python.")
        changes = propose_improvements(sources, operation)
        if approval is None:
            if output == SetupOutput.json_v1:
                report: dict[str, object] = {
                    "schema_version": 1,
                    "operation": operation.value,
                    "guarded_writes": supports_write(),
                    "state": "clean",
                }
                if changes:
                    change = changes[0]
                    report.update(
                        state="preview",
                        path=change.file.as_posix(),
                        token=review_token(sources, operation, changes),
                        before=b64encode(change.before.content).decode("ascii"),
                        after=b64encode(change.after).decode("ascii"),
                    )
                typer.echo(json.dumps(report))
                raise typer.Exit(int(bool(changes)))
            if changes:
                _write_diff(changes)
                typer.echo(f"Review token {review_token(sources, operation, changes)}", err=True)
                raise typer.Exit(1)
            typer.echo("No changes needed.")
            return
        apply_improvements(sources, operation, changes, approval)
        if output == SetupOutput.json_v1:
            typer.echo(
                json.dumps(
                    {
                        "schema_version": 1,
                        "operation": operation.value,
                        "state": "applied",
                        "path": changes[0].file.as_posix(),
                    }
                )
            )
            return
        noun = "file" if len(changes) == 1 else "files"
        typer.echo(f"Updated {len(changes)} {noun}.")
        tool = _managed_executable(sources, Language.python, ManagedToolName.ruff)
        findings, _ = run_check(
            sources, Language.python, isolated=True, lint_rules=False, executable_path=tool
        )
    except KeyboardInterrupt as error:
        typer.echo("codalume: Improvement operation cancelled.", err=True)
        raise typer.Exit(2) from error
    except (DiagnosticLimitError, ManagedSetupError, RuffError, SourceError) as error:
        typer.echo(f"codalume: {error}", err=True)
        raise typer.Exit(2) from error
    _report(findings, ReportFormat.text, sources, empty_message="No remaining lint findings.")


@app.command("format")
def format_sources(
    path: DirectoryArgument = Path("."),
    diff: DiffOption = False,
    write: WriteOption = False,
    language: Annotated[Language, typer.Option(help="Language to format.")] = Language.python,
    isolated: Annotated[
        bool,
        typer.Option("--isolated", help="Ignore Ruff or Biome configuration files."),
    ] = False,
    managed: ManagedOption = False,
) -> None:
    """Check formatting or explicitly preview or write changes."""
    _edit(
        path,
        diff=diff,
        write=write,
        lint_fixes=False,
        isolated=isolated,
        language=language,
        managed=managed,
    )


@app.command("format-buffer", hidden=True)
def format_buffer(
    path: DirectoryArgument = Path("."),
    *,
    file: Annotated[Path, typer.Option("--file", help="Existing Python file for the buffer.")],
) -> None:
    """Read a UTF-8 editor snapshot and return formatting without editing a file."""
    try:
        stream = typer.get_binary_stream("stdin")
        if stream.isatty():
            raise SourceError("Supply a UTF-8 source buffer on stdin.")
        sources = _sources(path, trusted_tools=True, file=file)
        if not sources.python_files:
            raise SourceError("Select an included Python file.")
        content = stream.read(MAX_SOURCE_BYTES + 1)
        if len(content) > MAX_SOURCE_BYTES:
            raise SourceError("The editor buffer is larger than 8 MiB.")
        if b"\0" in content:
            raise SourceError("The editor buffer contains a null byte.")
        try:
            content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise SourceError("The editor buffer must be UTF-8.") from error
        tool = require_analysis_tool("ruff", sources.repository or sources.root)
        result = run_ruff(
            str(tool), sources.root, sources.python_files[0], content, "format", "--isolated"
        )
        if result.returncode or len(result.stdout) > MAX_SOURCE_BYTES:
            raise RuffError("Ruff did not return a supported formatted buffer.")
    except (ManagedSetupError, RuffError, SourceError) as error:
        typer.echo(f"codalume: {error}", err=True)
        raise typer.Exit(2) from error
    output = typer.get_binary_stream("stdout")
    output.write(result.stdout)
    output.flush()


@app.command()
def fix(
    path: DirectoryArgument = Path("."),
    diff: DiffOption = False,
    write: WriteOption = False,
    isolated: IsolatedOption = False,
    managed: ManagedOption = False,
) -> None:
    """Check for Ruff's safe lint fixes or explicitly preview or write them."""
    _edit(path, diff=diff, write=write, lint_fixes=True, isolated=isolated, managed=managed)


class ReadabilityLanguage(StrEnum):
    python = Language.python
    go = Language.go
    javascript = Language.javascript
    typescript = Language.typescript


@app.command()
def readability(
    path: DirectoryArgument = Path("."),
    output: Annotated[
        ReportFormat, typer.Option("--format", help="Diagnostic output format.")
    ] = ReportFormat.text,
    max_function_lines: Annotated[
        int | None, typer.Option(min=1, help="Maximum function span in lines.")
    ] = None,
    max_nesting: Annotated[
        int | None, typer.Option(min=0, help="Maximum control-flow depth in a function.")
    ] = None,
    max_parameters: Annotated[
        int | None, typer.Option(min=0, help="Opt-in maximum declared parameters in a function.")
    ] = None,
    language: Annotated[
        ReadabilityLanguage, typer.Option(help="Language to analyze.")
    ] = ReadabilityLanguage.python,
    max_complexity: Annotated[
        int | None,
        typer.Option(min=1, max=254, help="Opt-in Biome cognitive complexity limit for JS or TS."),
    ] = None,
    managed: ManagedOption = False,
) -> None:
    """Report readability findings for Python, Go, JavaScript, or TypeScript."""
    selected_language = Language(language)
    utf16 = output == ReportFormat.json_v2
    try:
        if managed and selected_language not in (*BIOME_LANGUAGES, Language.go):
            raise ManagedSetupError(
                "Managed readability is available for Go, JavaScript and TypeScript."
            )
        if max_complexity is not None and selected_language not in BIOME_LANGUAGES:
            raise ReadabilityError("--max-complexity requires --language javascript or typescript.")
        if selected_language in BIOME_LANGUAGES:
            if max_complexity is None:
                raise ReadabilityError(
                    "JavaScript and TypeScript readability require --max-complexity."
                )
            if any(
                limit is not None for limit in (max_function_lines, max_nesting, max_parameters)
            ):
                raise ReadabilityError(
                    "JavaScript and TypeScript readability support --max-complexity."
                )
            sources = _sources(path, trusted_tools=managed)
            tool = ManagedToolName.biome if managed else None
            findings = lint_biome(
                sources,
                selected_language,
                max_complexity=max_complexity,
                utf16=utf16,
                executable_path=_managed_executable(sources, selected_language, tool),
            )
        elif language == ReadabilityLanguage.go:
            if max_parameters is None and max_function_lines is None and max_nesting is None:
                raise ReadabilityError(
                    "Go readability requires an explicit --max-parameters, "
                    "--max-function-lines, or --max-nesting."
                )
            sources = _sources(path, trusted_tools=managed)
            tool = ManagedToolName.go_readability if managed else None
            findings = analyze_go(
                sources,
                max_parameters,
                max_function_lines=max_function_lines,
                max_nesting=max_nesting,
                utf16=utf16,
                executable_path=_managed_executable(sources, selected_language, tool),
            )
        else:
            sources = _sources(path)
            limits = load_limits(
                sources,
                max_function_lines=max_function_lines,
                max_nesting=max_nesting,
                max_parameters=max_parameters,
            )
            findings = analyze(sources, limits, utf16=utf16)
    except (
        BiomeError,
        CoordinateError,
        DiagnosticLimitError,
        ManagedSetupError,
        ReadabilityError,
        SourceError,
    ) as exc:
        typer.echo(f"codalume: {exc}", err=True)
        raise typer.Exit(2) from exc
    _report(findings, output, sources)
