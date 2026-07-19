[CmdletBinding()]
param(
    [ValidateSet("menu", "pytest", "regression", "all")]
    [string]$Mode = "menu",
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$RegressionArgs
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$utf8 = [Text.UTF8Encoding]::new($false)
$OutputEncoding = $utf8
[Console]::OutputEncoding = $utf8
chcp 65001 > $null
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

$venvPython = Join-Path $root ".venv\Scripts\python.exe"
if (Test-Path -LiteralPath $venvPython) {
    $python = $venvPython
} else {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $pythonCommand) {
        Write-Host "未找到项目虚拟环境或系统 Python。" -ForegroundColor Red
        Write-Host "请先创建 .venv，或安装 Python 并加入 PATH。"
        Read-Host "按回车键退出"
        exit 1
    }
    $python = $pythonCommand.Source
}

$lastResult = 0

function Invoke-Pytest {
    Write-Host ""
    Write-Host "[TEST] pytest 单元/UI 测试" -ForegroundColor Cyan
    & $python -m pytest | ForEach-Object { Write-Host $_ }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[FAIL] pytest 测试未通过。" -ForegroundColor Red
        return 1
    }
    Write-Host "[PASS] pytest 测试通过。" -ForegroundColor Green
    return 0
}

function Invoke-SampleRegression {
    Write-Host ""
    Write-Host "[TEST] 样例回归检查" -ForegroundColor Cyan
    & $python "scripts\run_sample_regression.py" @RegressionArgs | ForEach-Object { Write-Host $_ }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[FAIL] 样例回归检查未通过。" -ForegroundColor Red
        return 1
    }
    Write-Host "[PASS] 样例回归检查通过。" -ForegroundColor Green
    return 0
}

function Invoke-AllTests {
    $pytestResult = Invoke-Pytest
    $regressionResult = Invoke-SampleRegression
    $result = if ($pytestResult -eq 0 -and $regressionResult -eq 0) { 0 } else { 1 }

    Write-Host ""
    Write-Host "========================================"
    if ($result -eq 0) {
        Write-Host "两个测试全部通过。" -ForegroundColor Green
    } else {
        Write-Host "至少有一个测试未通过。" -ForegroundColor Red
    }
    Write-Host "========================================"
    return $result
}

if ($Mode -ne "menu") {
    switch ($Mode) {
        "pytest" { exit (Invoke-Pytest) }
        "regression" { exit (Invoke-SampleRegression) }
        "all" { exit (Invoke-AllTests) }
    }
}

while ($true) {
    Clear-Host
    Write-Host "========================================"
    Write-Host "         小说排版助手测试菜单"
    Write-Host "========================================"
    Write-Host "[1] 运行 pytest 单元/UI 测试"
    Write-Host "[2] 运行样例回归检查"
    Write-Host "[3] 两个测试全部运行"
    Write-Host "[0] 退出"
    Write-Host ""

    $selection = Read-Host "请选择测试"
    switch ($selection) {
        "1" { $lastResult = Invoke-Pytest }
        "2" { $lastResult = Invoke-SampleRegression }
        "3" { $lastResult = Invoke-AllTests }
        "0" { exit $lastResult }
        default {
            Write-Host "无效选项，请输入 0、1、2 或 3。" -ForegroundColor Yellow
            Start-Sleep -Seconds 1
            continue
        }
    }
    Read-Host "按回车键返回菜单"
}
