param([ValidateRange(1024,65535)][int]$Porta = 8000)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'comum.ps1')
$raizDemo = Get-DemoRoot
$pythonDemo = Get-DemoPython -Root $raizDemo
Push-Location -LiteralPath $raizDemo
try {
    Test-DemoDatabase -Python $pythonDemo
    Invoke-DemoPython -Executable $pythonDemo -Arguments @('manage.py','migrate','--check','--settings=config.settings_demo')
    Write-Host "Classroom Boost - dados ficticios: http://127.0.0.1:$Porta/ . Encerre com Ctrl+C."
    Invoke-DemoPython -Executable $pythonDemo -Arguments @('manage.py','runserver',"127.0.0.1:$Porta",'--noreload','--settings=config.settings_demo')
} finally { Pop-Location }
