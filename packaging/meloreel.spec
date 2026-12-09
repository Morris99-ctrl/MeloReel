# PyInstaller onedir build for the standard MeloReel desktop distribution.
# Run scripts/build_windows_package.ps1 so the version resource is generated
# from the project version before this spec is evaluated.

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
VERSION_RESOURCE = ROOT / "build" / "version_info.txt"

if not VERSION_RESOURCE.is_file():
    raise RuntimeError(
        "Missing build/version_info.txt. Run scripts/build_windows_package.ps1 "
        "instead of invoking this spec directly."
    )

# Alembic loads migration revisions from a real filesystem directory at
# runtime. Keep the migration Python files as external data rather than only
# placing their bytecode in PyInstaller's PYZ archive.
migration_package = "meloreel.database.migrations"
datas = collect_data_files(migration_package, include_py_files=True)
vault_app_package = "meloreel.ui.web"
datas += collect_data_files(
    vault_app_package,
    includes=["app.html", "vault.css", "app.js"],
)

# Alembic imports migration modules dynamically, and SQLAlchemy resolves its
# SQLite dialect from the database URL at runtime.
hiddenimports = collect_submodules(migration_package)
hiddenimports += collect_submodules("sqlalchemy.dialects.sqlite")
hiddenimports += [
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
]

analysis = Analysis(
    [str(ROOT / "src" / "meloreel" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # The regular desktop distribution intentionally omits the optional genre-AI
    # stack. Keep builds reproducible even when the developer venv has these
    # packages installed for source development.
    excludes=["torch", "transformers", "av", "huggingface_hub", "numpy"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(analysis.pure)

executable = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="MeloReel",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    version=str(VERSION_RESOURCE),
)

COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="MeloReel",
)
