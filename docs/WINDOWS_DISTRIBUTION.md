# Windows distribution

MeloReel's Windows distribution is built on Windows with Python 3.14 and PyInstaller. The build is an onedir application: the executable and its private runtime files are kept together. Do not move only `MeloReel.exe` out of its folder. The bundle includes the Qt WebEngine helper process and browser resources alongside the local navigation shell, Home dashboard and Music Studio HTML, CSS and JavaScript assets.

## Build outputs

The **Windows Packages** GitHub Actions workflow runs for pull requests to `main`, manual dispatches and version tags. It builds and validates:

- `MeloReel-Setup-<version>-x64.exe`: a per-user NSIS installer.
- `MeloReel-Portable-<version>-x64.zip`: a portable application folder with its own data directory.
- `SHA256SUMS.txt`: SHA-256 checksums for both packages.

A pushed tag such as `v0.6.0` must match the version in `pyproject.toml`. After the package job succeeds, the workflow publishes the installer, portable ZIP and checksum file as GitHub release assets. Pull request and manual runs upload the same files as a 14-day Actions artifact.

## Installer

The installer is designed for Windows 10 and Windows 11, 64-bit. It installs into the current user's local programs directory and does not require administrator privileges. Close MeloReel before installing an update.

The standard installer uses the normal per-user data location:

```text
%LOCALAPPDATA%\MeloReel\
    meloreel.db
    artwork\
    logs\
    backups\
```

An in-place upgrade uses the same installation directory. Uninstall removes the application files and Start Menu shortcut only. It deliberately does not delete `%LOCALAPPDATA%\MeloReel`, including the database, artwork, logs or backups. A later reinstall can use the existing library again.

Before a major update, create and verify a database backup from Settings. The app's automatic backup is useful protection, not a substitute for keeping a separate copy of important data.

## Portable ZIP

Extract the complete ZIP into a writable folder and launch `Start-MeloReel.cmd`. The launcher sets `MELOREEL_DATA_DIR` to the `Data` folder beside the executable. The portable copy therefore keeps its own database, artwork, logs and backups alongside the application.

Keep the complete extracted folder together when moving or backing up the portable copy. Do not extract it into a read-only directory such as `Program Files`. Close MeloReel before replacing or moving the folder.

Launching `MeloReel.exe` directly instead of `Start-MeloReel.cmd` bypasses the portable data setting and uses the normal Windows per-user data directory.

## Build locally

From a PowerShell terminal at the repository root:

```powershell
python -m pip install -e ".[package]"
winget install --exact --id NSIS.NSIS --silent --accept-source-agreements --accept-package-agreements
.\scripts\build_windows_package.ps1
```

The build script creates `dist\release` with the installer, portable ZIP and SHA-256 manifest. It reads the version from `pyproject.toml` and generates the Windows executable version resource automatically.

The PyInstaller spec keeps Alembic migration source files as external bundle data because the application loads migrations from a real directory at startup. The package build also checks that Qt's FFmpeg multimedia plugin and its runtime libraries are present, then runs the frozen executable's `--self-check` command against a temporary database. The self-check never opens or changes the user's normal library database.

## Runtime boundaries

The standard package contains the normal application dependencies. The PyInstaller spec explicitly excludes the optional local genre-AI modules (PyTorch, Transformers, PyAV, Hugging Face Hub and NumPy), even when they happen to be installed in the build environment. The downloaded model is not bundled. The application remains offline-first after installation and does not fetch movie metadata or media information from a remote service.

Qt Multimedia uses its bundled FFmpeg backend and libraries, but actual media playback and codec support can still vary with the media file and codec licensing. The package CI verifies the FFmpeg plugin and required runtime DLLs are present; it cannot prove that every file in every personal library will decode correctly.

The Windows installer and executable are not code-signed in this phase. Windows SmartScreen or antivirus software may therefore show an unfamiliar-app warning. Verify downloaded files against `SHA256SUMS.txt` and obtain packages from the project's GitHub release or Actions artifacts. Before public distribution, review and satisfy the applicable third-party notices and redistribution terms for Qt for Python and the other bundled libraries.

The installer is generated with NSIS. Its source code, plug-ins and standard components use the licenses described by the NSIS project; the NSIS license permits commercial applications. See the [NSIS license](https://nsis.sourceforge.io/License) for the exact terms.


## Music Studio audio

The local Music Studio uses the Web Audio API bundled with Qt WebEngine for its built-in synthesizer and for temporary audition of a file selected by the user. Its local file input creates a browser object URL; it does not import, copy, rename or modify source media. The Studio EQ affects only its own audio graph. It does not replace the Qt Multimedia library player, change the persistent queue or add Studio auditions to library listening analytics. Studio, Music and Cinema playback are coordinated so that a newly started engine pauses the other active audio engines.
