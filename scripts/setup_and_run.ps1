param(
    [switch]$NoServe,
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

Write-Host "==> PixelMesh Try-On setup (root: $RepoRoot)" -ForegroundColor Cyan

# 1. Locate uv or a real Python 3.12+ binary (skip restricted WindowsApps stubs).
function Find-Uv {
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = Get-ChildItem -Path "$env:LOCALAPPDATA\Python\pythoncore-*\Scripts\uv.exe" -ErrorAction SilentlyContinue
    if ($candidates) { return $candidates[0].FullName }
    $localBin = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
    if (Test-Path $localBin) { return $localBin }
    return $null
}

function Find-RealPython {
    foreach ($name in @("python", "python3", "py")) {
        $cmds = Get-Command $name -All -ErrorAction SilentlyContinue
        foreach ($c in $cmds) {
            if ($c.Source -like "*WindowsApps*") { continue }
            try {
                $ver = & $c.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                if ($LASTEXITCODE -eq 0 -and $ver -match "^3\.(1[2-9]|[2-9]\d)") {
                    return $c.Source
                }
            } catch {}
        }
    }
    $localPy = Get-ChildItem -Path "$env:LOCALAPPDATA\Python\pythoncore-3.1*\python.exe" -ErrorAction SilentlyContinue
    if ($localPy) { return $localPy[0].FullName }
    return $null
}

$VenvDir = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$UvExe = Find-Uv

if (-not (Test-Path $VenvPython)) {
    if ($UvExe) {
        Write-Host "==> Creating .venv with uv ($UvExe)" -ForegroundColor Cyan
        & $UvExe venv --python 3.12 $VenvDir
        if ($LASTEXITCODE -ne 0) { throw "uv venv failed" }
    } else {
        $RealPy = Find-RealPython
        if (-not $RealPy) {
            throw "Neither uv nor a real Python 3.12+ interpreter was found."
        }
        Write-Host "==> Creating .venv with $RealPy" -ForegroundColor Cyan
        & $RealPy -m venv $VenvDir
        if ($LASTEXITCODE -ne 0) { throw "python -m venv failed" }
    }
}

# 2. Install pinned Python dependencies.
if ($UvExe) {
    Write-Host "==> Installing pinned requirements via uv" -ForegroundColor Cyan
    & $UvExe pip install --python $VenvPython -r (Join-Path $RepoRoot "prototype\requirements.txt")
} else {
    Write-Host "==> Installing pinned requirements via pip" -ForegroundColor Cyan
    & $VenvPython -m pip install -r (Join-Path $RepoRoot "prototype\requirements.txt")
}
if ($LASTEXITCODE -ne 0) { throw "Failed installing prototype/requirements.txt" }

# 3. Compile core-c shared library + C unit test binary (CMake if available, else zig cc).
$BuildDir = Join-Path $RepoRoot "build"
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null
$CoreSrc = Join-Path $RepoRoot "core-c\src\garment_core.c"
$CoreTest = Join-Path $RepoRoot "core-c\tests\test_core.c"
$CoreInc = Join-Path $RepoRoot "core-c\include"
$DllOut = Join-Path $BuildDir "garment_core.dll"
$TestExe = Join-Path $BuildDir "test_core.exe"

$CmakeCmd = Get-Command cmake -ErrorAction SilentlyContinue
if ($CmakeCmd -and (Test-Path (Join-Path $RepoRoot "core-c\CMakeLists.txt"))) {
    Write-Host "==> Building core-c via CMake" -ForegroundColor Cyan
    $CmakeBuildDir = Join-Path $BuildDir "cmake"
    & $CmakeCmd.Source -S (Join-Path $RepoRoot "core-c") -B $CmakeBuildDir -DCMAKE_BUILD_TYPE=Release
    if ($LASTEXITCODE -eq 0) {
        & $CmakeCmd.Source --build $CmakeBuildDir --config Release
        if ($LASTEXITCODE -eq 0) {
            $BuiltDll = Get-ChildItem -Path $CmakeBuildDir -Recurse -Filter "garment_core.dll" -ErrorAction SilentlyContinue | Select-Object -First 1
            $BuiltTest = Get-ChildItem -Path $CmakeBuildDir -Recurse -Filter "test_core.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($BuiltDll) { Copy-Item $BuiltDll.FullName $DllOut -Force }
            if ($BuiltTest) { Copy-Item $BuiltTest.FullName $TestExe -Force }
        }
    }
} elseif (Test-Path $CoreSrc) {
    Write-Host "==> Checking ziglang cc in .venv for core-c compilation" -ForegroundColor Cyan
    & $VenvPython -m ziglang version *> $null
    if ($LASTEXITCODE -eq 0) {
        $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $BuildDir ".zig-global-cache"
        $env:ZIG_LOCAL_CACHE_DIR = Join-Path $BuildDir ".zig-local-cache"
        New-Item -ItemType Directory -Force -Path $env:ZIG_GLOBAL_CACHE_DIR, $env:ZIG_LOCAL_CACHE_DIR | Out-Null
        Write-Host "==> Compiling core-c/src/garment_core.c -> build/garment_core.dll" -ForegroundColor Cyan
        & $VenvPython -m ziglang cc -std=c99 -Wall -Wextra -Wpedantic -O2 -shared -DGC_BUILD_SHARED -I "$CoreInc" "$CoreSrc" -o "$DllOut"
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "zig cc shared library build failed; Python fallback adapter will be used."
        } elseif (Test-Path $CoreTest) {
            Write-Host "==> Compiling core-c/tests/test_core.c -> build/test_core.exe" -ForegroundColor Cyan
            & $VenvPython -m ziglang cc -std=c99 -Wall -Wextra -Wpedantic -g -O1 -fsanitize=undefined -fno-omit-frame-pointer -DGC_STATIC -I "$CoreInc" "$CoreSrc" "$CoreTest" -o "$TestExe"
            if ($LASTEXITCODE -ne 0) {
                Write-Warning "zig cc test binary build failed."
            }
        }
    } else {
        Write-Warning "Neither CMake nor ziglang is available; Python fallback adapter will be used."
    }
}

if (Test-Path $TestExe) {
    Write-Host "==> Running core-c unit tests ($TestExe)" -ForegroundColor Cyan
    & $TestExe
    if ($LASTEXITCODE -ne 0) { throw "core-c test_core.exe failed!" }
}

# 4. Verify vendored Three.js 0.170.0 ESM files (4 files; no three.core.js in 0.170.0).
$VendorDir = Join-Path $RepoRoot "prototype\web\vendor"
$VendorFiles = @(
    @{ Rel = "three.module.js";                Url = "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js" },
    @{ Rel = "controls\OrbitControls.js";      Url = "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/controls/OrbitControls.js" },
    @{ Rel = "loaders\GLTFLoader.js";          Url = "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/loaders/GLTFLoader.js" },
    @{ Rel = "utils\BufferGeometryUtils.js";   Url = "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/utils/BufferGeometryUtils.js" }
)

foreach ($vf in $VendorFiles) {
    $Dest = Join-Path $VendorDir $vf.Rel
    if (-not (Test-Path $Dest) -or (Get-Item $Dest).Length -lt 100) {
        Write-Host "==> Fetching missing vendor file: $($vf.Rel)" -ForegroundColor Cyan
        New-Item -ItemType Directory -Force -Path (Split-Path $Dest -Parent) | Out-Null
        Invoke-WebRequest -Uri $vf.Url -OutFile $Dest -UseBasicParsing
    }
}

# 5. Generate synthetic sample garment PNGs.
Write-Host "==> Ensuring sample garment assets exist" -ForegroundColor Cyan
& $VenvPython -c "from prototype.garment_engine.sample_assets import ensure_sample_assets; ensure_sample_assets()"
if ($LASTEXITCODE -ne 0) { throw "Failed generating sample assets" }

# 6. Run pytest suite.
Write-Host "==> Running pytest suite" -ForegroundColor Cyan
& $VenvPython -m pytest prototype/tests -v
if ($LASTEXITCODE -ne 0) { throw "pytest failed" }

# 7. Start FastAPI + Three.js viewer unless -NoServe is passed.
if (-not $NoServe) {
    $UvicornExe = Join-Path $VenvDir "Scripts\uvicorn.exe"
    Write-Host "==> Serving PixelMesh Try-On at http://127.0.0.1:$Port/" -ForegroundColor Green
    & $UvicornExe prototype.server.app:app --host 127.0.0.1 --port $Port
} else {
    Write-Host "==> Setup and tests complete (-NoServe specified)." -ForegroundColor Green
}
