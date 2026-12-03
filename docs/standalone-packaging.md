# Standalone CLI packaging experiment

Use a **PyInstaller one-folder build** as the candidate for the standalone
release pipeline. A platform-native launcher beside its bundled Python
runtime gives the editor a predictable executable path. Each native build
uses the existing Codalume wheel and its locked runtime requirements.
Formatters remain subject to the [tool distribution matrix](tool-distribution-matrix.md).

| Option | Trade-off |
| --- | --- |
| PyInstaller one-folder | Native launcher with an embedded runtime. Startup uses files already present on disk. Build once on each target OS and architecture. |
| PyInstaller one-file | Smaller payload to move. Launch extracts to a private temporary directory and uses a bootloader process. Startup and cancellation need additional validation. |
| Pex eager scie | Native container wrapping a Python distribution. Adds a parallel interpreter provenance and extraction workflow to evaluate. |

[PyInstaller operating modes](https://pyinstaller.org/en/stable/operating-mode.html)
· [Pex interpreter bundling](https://docs.pex-tool.org/scie.html)

## Reproduce the experiment

Run the probe from a checkout with uv and a CPython 3.11 build interpreter.
It installs the pinned PyInstaller version in uv's tool cache, builds and
installs the wheel in a disposable environment, and creates temporary
bundles for the selected mode. Compare both modes with these commands.

```sh
uv run --no-project --python 3.11 python scripts/probe_standalone.py
uv run --no-project --python 3.11 python scripts/probe_standalone.py --mode onefile
```

The [prototype workflow](../.github/workflows/standalone-prototype.yml) runs
the one-folder smoke on fresh hosted runners for Linux, macOS, and Windows.
It invokes both programs by absolute path with an empty directory on PATH.
It compares plain-terminal help, version, UTF-16 JSON, and exit statuses
0, 1 and 2 with the wheel and checks that the commands preserve the
fixture bytes. The plain renderer gives both Windows launchers the same
help presentation regardless of their console encodings.

On an arm64 macOS development machine with CPython 3.11.18, both bundle
modes matched the wheel. Initial samples put one-folder startup under
100 ms and one-file startup above 400 ms. The uncompressed directory
occupied about 31 MB of file content and the self-extracting file about
18 MB. These are medians of five warm launches for timing and raw byte
counts for size. The one-folder smoke terminates the directly launched
process during a local read-only workload and records the wait time.
Native formatter descendants and editor cancellation need separate tests.

## Release qualification

- The prototype retains the Codalume and build interpreter licenses beside
  the executable, and copies Python distribution metadata for dependency
  notices. PyInstaller documents an exception for generated applications.
  Verify the exact native libraries and notices before redistribution.
  [PyInstaller license](https://pyinstaller.org/en/stable/license.html)
  [CPython license](https://docs.python.org/3.11/license.html)
- Build for the oldest supported OS/runtime combination, then exercise clean
  target machines. The Linux launcher depends on the system glibc baseline.
  A matching OS name alone does not establish architecture or OS-version
  support. [PyInstaller platform guidance](https://pyinstaller.org/en/stable/usage.html)
- Validate library search paths when the frozen CLI invokes a native tool.
  The bootloader can change inherited search behavior. The standalone
  prototype exercises ordinary local Python readability without an external
  executable. [PyInstaller subprocess guidance](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html#launching-external-programs-from-the-frozen-application)
- Check macOS signing and notarization, Windows signing and SmartScreen,
  and antivirus behavior on fresh systems before distributing. The
  prototype uses PyInstaller's default signing behavior and disables UPX.
  [PyInstaller macOS signing](https://pyinstaller.org/en/stable/feature-notes.html#macos-binary-code-signing)
- Record exact build inputs, notices, artifact hashes, and independent
  installation evidence in [release pipeline work](https://github.com/Suthankan1/codalume/issues/160).
