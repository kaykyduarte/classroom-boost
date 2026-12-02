param([ValidateRange(5,86400)][int]$Intervalo = 60, [switch]$ComPush, [switch]$UmaVez)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'comum.ps1')
$raizDemo = Get-DemoRoot
$pythonDemo = Get-DemoPython -Root $raizDemo
Push-Location -LiteralPath $raizDemo
try {
    Test-DemoDatabase -Python $pythonDemo
    $argumentosDemo = @('manage.py','gerar_lembretes','--settings=config.settings_demo')
    if (-not $ComPush) { $argumentosDemo += '--sem-push' }
    Write-Host "Lembretes a cada $Intervalo segundos. Push habilitado: $([bool]$ComPush). Encerre com Ctrl+C."
    do {
        try {
            Write-Host "Execucao: $(Get-Date -Format 'HH:mm:ss')"
            Invoke-DemoPython -Executable $pythonDemo -Arguments $argumentosDemo
        } catch {
            if ($UmaVez) { throw }
            Write-Warning $_.Exception.Message
        }
        if (-not $UmaVez) { Start-Sleep -Seconds $Intervalo }
    } while (-not $UmaVez)
} finally { Pop-Location }
