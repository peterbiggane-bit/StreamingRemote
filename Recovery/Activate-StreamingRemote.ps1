# Dot-source in Windows PowerShell to activate the Batch 8M toolchain in this session.
$env:IDF_PATH = 'C:\esp\v5.5.6\esp-idf'
$env:IDF_TOOLS_PATH = 'C:\Espressif\tools'
$env:IDF_PYTHON_ENV_PATH = 'C:\Espressif\tools\python\v5.5.6\venv'

& {
    $ErrorActionPreference = 'Stop'
    $python = Join-Path $env:IDF_PYTHON_ENV_PATH 'Scripts\python.exe'
    $gcc = Join-Path $env:IDF_TOOLS_PATH 'riscv32-esp-elf\esp-14.2.0_20260121\riscv32-esp-elf\bin\riscv32-esp-elf-gcc.exe'
    $cmake = Join-Path $env:IDF_TOOLS_PATH 'cmake\3.30.2\bin\cmake.exe'
    $ninja = Join-Path $env:IDF_TOOLS_PATH 'ninja\1.12.1\ninja.exe'
    $idf = Join-Path $env:IDF_PATH 'tools\idf.py'
    $deps = Join-Path $env:IDF_PATH 'tools\idf_tools.py'
    $programs = @($python, $gcc, $cmake, $ninja)
    foreach ($file in ($programs + @($idf, $deps))) {
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing tool: $file" }
    }
    $bins = @($programs | ForEach-Object { Split-Path -Parent $_ })
    $rest = @($env:Path -split ';' | Where-Object { $_ -and $bins -notcontains $_ })
    $env:Path = ($bins + $rest) -join ';'
    foreach ($file in $programs) {
        $resolved = (Get-Command ([IO.Path]::GetFileName($file)) -CommandType Application | Select-Object -First 1).Source
        if ($resolved -ne $file) { throw "PATH resolved a different executable for $file" }
    }
    function Confirm-Version($file, $arguments, $pattern) {
        $result = @(& $file @arguments)
        if ($LASTEXITCODE -ne 0 -or ($result -join ' ') -notmatch $pattern) { throw "Unexpected version for $file ($result)" }
        Write-Output $result[0]
    }
    Confirm-Version $python @('--version') '\b3\.14\.4\b'
    Confirm-Version $gcc @('--version') '\b14\.2\.0\b'
    Confirm-Version $cmake @('--version') '\b3\.30\.2\b'
    Confirm-Version $ninja @('--version') '\b1\.12\.1\b'
    Confirm-Version $python @($idf, '--version') '\bv?5\.5\.6\b'
    & $python $deps check-python-dependencies
    if ($LASTEXITCODE -ne 0) { throw 'ESP-IDF Python dependency check failed.' }
}
