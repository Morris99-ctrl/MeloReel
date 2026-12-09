[CmdletBinding()]
param(
    [string]$NsisCompilerPath
)

$ErrorActionPreference = "Stop"
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $repositoryRoot

try {
    $versionCommand = "import tomllib; from pathlib import Path; print(tomllib.loads(Path('pyproject.toml').read_text(encoding='utf-8'))['project']['version'])"
    $version = (& python -c $versionCommand).Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($version)) {
        throw "Could not read the project version from pyproject.toml."
    }

    $versionParts = $version.Split(".")
    if ($versionParts.Count -ne 3 -or ($versionParts | Where-Object { $_ -notmatch '^\d+$' })) {
        throw "Windows packaging currently requires a stable three-part numeric version. Found: $version"
    }

    $versionTuple = "($($versionParts[0]), $($versionParts[1]), $($versionParts[2]), 0)"
    $versionString = "$version.0"
    $versionTemplate = [System.IO.File]::ReadAllText(
        (Join-Path $repositoryRoot "packaging/version_info.template.txt")
    )
    $versionResource = $versionTemplate.Replace("@VERSION_TUPLE@", $versionTuple).Replace(
        "@VERSION_STRING@", $versionString
    )

    $buildDirectory = Join-Path $repositoryRoot "build"
    $distDirectory = Join-Path $repositoryRoot "dist"
    $workDirectory = Join-Path $buildDirectory "pyinstaller"
    $versionResourcePath = Join-Path $buildDirectory "version_info.txt"
    New-Item -ItemType Directory -Path $buildDirectory -Force | Out-Null
    [System.IO.File]::WriteAllText(
        $versionResourcePath,
        $versionResource,
        [System.Text.UTF8Encoding]::new($false)
    )

    $applicationDirectory = Join-Path $distDirectory "MeloReel"
    $portableDirectory = Join-Path $distDirectory "MeloReel-Portable"
    $installerDirectory = Join-Path $distDirectory "installer"
    $releaseDirectory = Join-Path $distDirectory "release"

    foreach ($path in @($applicationDirectory, $portableDirectory, $installerDirectory, $releaseDirectory, $workDirectory)) {
        if (Test-Path $path) {
            Remove-Item -Path $path -Recurse -Force
        }
    }

    New-Item -ItemType Directory -Path $installerDirectory -Force | Out-Null
    New-Item -ItemType Directory -Path $releaseDirectory -Force | Out-Null

    python -m PyInstaller --noconfirm --clean --distpath $distDirectory --workpath $workDirectory packaging/meloreel.spec
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE."
    }

    $applicationExecutable = Join-Path $applicationDirectory "MeloReel.exe"
    if (!(Test-Path $applicationExecutable)) {
        throw "The packaged MeloReel.exe was not created."
    }

    $fileVersion = (Get-Item $applicationExecutable).VersionInfo.ProductVersion
    if ([string]::IsNullOrWhiteSpace($fileVersion) -or !$fileVersion.StartsWith($version)) {
        throw "The executable version resource '$fileVersion' does not match project version '$version'."
    }

    $mediaPlugin = Get-ChildItem -Path $applicationDirectory -Filter "ffmpegmediaplugin.dll" -File -Recurse |
        Select-Object -First 1
    if ($null -eq $mediaPlugin) {
        throw "Qt's FFmpeg multimedia plugin was not bundled."
    }

    foreach ($assetName in @("shell.html", "home.html", "studio.html", "shell.css", "home.css", "studio.css", "tokens.css", "shell.js", "home.js", "studio.js")) {
        $asset = Get-ChildItem -Path $applicationDirectory -Filter $assetName -File -Recurse |
            Select-Object -First 1
        if ($null -eq $asset) {
            throw "The bundled HTML interface asset '$assetName' is missing."
        }
    }

    $webEngineProcess = Get-ChildItem -Path $applicationDirectory -Filter "QtWebEngineProcess.exe" -File -Recurse | Select-Object -First 1
    if ($null -eq $webEngineProcess) {
        throw "Qt WebEngine's helper process was not bundled."
    }

    $webEngineResources = Get-ChildItem -Path $applicationDirectory -Filter "qtwebengine_resources.pak" -File -Recurse | Select-Object -First 1
    if ($null -eq $webEngineResources) {
        throw "Qt WebEngine's browser resources were not bundled."
    }

    foreach ($library in @("avcodec", "avformat", "avutil", "swresample", "swscale")) {
        $found = Get-ChildItem -Path $applicationDirectory -Filter "$library*.dll" -File -Recurse |
            Select-Object -First 1
        if ($null -eq $found) {
            throw "The Qt FFmpeg runtime library '$library' was not bundled."
        }
    }

    $selfCheck = Start-Process -FilePath $applicationExecutable -ArgumentList "--self-check" -Wait -PassThru
    if ($selfCheck.ExitCode -ne 0) {
        throw "The packaged application self-check failed with exit code $($selfCheck.ExitCode)."
    }

    New-Item -ItemType Directory -Path $portableDirectory -Force | Out-Null
    Copy-Item -Path (Join-Path $applicationDirectory "*") -Destination $portableDirectory -Recurse -Force
    Copy-Item -Path "packaging/portable/Start-MeloReel.cmd" -Destination $portableDirectory
    Copy-Item -Path "packaging/portable/README.txt" -Destination $portableDirectory

    $portableArchive = Join-Path $distDirectory "MeloReel-Portable-$version-x64.zip"
    if (Test-Path $portableArchive) { Remove-Item -Path $portableArchive -Force }
    Compress-Archive -Path (Join-Path $portableDirectory "*") -DestinationPath $portableArchive -CompressionLevel Optimal

    if ([string]::IsNullOrWhiteSpace($NsisCompilerPath)) {
        $compilerCommand = Get-Command "makensis.exe" -ErrorAction SilentlyContinue
        if ($null -ne $compilerCommand) {
            $NsisCompilerPath = $compilerCommand.Source
        }
    }

    if ([string]::IsNullOrWhiteSpace($NsisCompilerPath)) {
        $compilerCandidates = @(
            (Join-Path $env:ProgramFiles "NSIS/makensis.exe"),
            (Join-Path ${env:ProgramFiles(x86)} "NSIS/makensis.exe"),
            (Join-Path $env:LOCALAPPDATA "Programs/NSIS/makensis.exe")
        )
        $NsisCompilerPath = $compilerCandidates |
            Where-Object { Test-Path $_ } |
            Select-Object -First 1
    }

    if ([string]::IsNullOrWhiteSpace($NsisCompilerPath) -or !(Test-Path $NsisCompilerPath)) {
        throw "NSIS was not found. Install it with: winget install --exact --id NSIS.NSIS --silent --accept-source-agreements --accept-package-agreements"
    }

    Push-Location (Join-Path $repositoryRoot "packaging")
    try {
        & $NsisCompilerPath "/DAPP_VERSION=$version" "meloreel.nsi"
        if ($LASTEXITCODE -ne 0) {
            throw "NSIS failed with exit code $LASTEXITCODE."
        }
    }
    finally {
        Pop-Location
    }

    $installer = Join-Path $installerDirectory "MeloReel-Setup-$version-x64.exe"
    if (!(Test-Path $installer)) {
        throw "The NSIS installer was not created at $installer."
    }

    Copy-Item -Path $portableArchive -Destination $releaseDirectory
    Copy-Item -Path $installer -Destination $releaseDirectory

    $checksumLines = Get-ChildItem -Path $releaseDirectory -File |
        Sort-Object Name |
        ForEach-Object {
            $hash = (Get-FileHash -Path $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
            "$hash  $($_.Name)"
        }
    [System.IO.File]::WriteAllLines(
        (Join-Path $releaseDirectory "SHA256SUMS.txt"),
        $checksumLines,
        [System.Text.UTF8Encoding]::new($false)
    )

    Write-Host "MeloReel $version Windows packages created:"
    Get-ChildItem -Path $releaseDirectory -File | Select-Object Name, Length
}
finally {
    Pop-Location
}
