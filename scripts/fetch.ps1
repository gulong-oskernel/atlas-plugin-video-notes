param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$RestArgs
)
$py = Join-Path (Split-Path $PSScriptRoot -Parent) ".venv\Scripts\python.exe"
$script = Join-Path $PSScriptRoot "fetch.py"
& $py -u $script @RestArgs
exit $LASTEXITCODE
