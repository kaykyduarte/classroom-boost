$ErrorActionPreference = 'Stop'

function Get-DemoRoot {
    $empacotado = Join-Path $PSScriptRoot 'classroom-boost'
    if (Test-Path -LiteralPath (Join-Path $empacotado 'manage.py')) { return $empacotado }
    $origem = Split-Path -Parent $PSScriptRoot
    if (Test-Path -LiteralPath (Join-Path $origem 'manage.py')) { return $origem }
    throw 'manage.py nao encontrado. Extraia o ZIP completo antes de executar.'
}

function Invoke-DemoPython {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python terminou com erro $LASTEXITCODE. Consulte a mensagem acima." }
}

function Get-DemoPython {
    param([string]$Root)
    $executavel = Join-Path $Root '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $executavel)) { throw 'Ambiente virtual ausente. Execute preparar_demo.ps1 primeiro.' }
    return $executavel
}

function Test-DemoDatabase {
    param([string]$Python)
    $codigoDemo = "import os; os.environ['DJANGO_SETTINGS_MODULE']='config.settings_demo'; import django; django.setup(); from config.demo_utils import validar_banco_demo; validar_banco_demo(); from django.conf import settings; from pathlib import Path; assert Path(settings.DATABASES['default']['NAME']).is_file(), 'db_demo.sqlite3 ausente; copie o banco demo preparado'; print('Banco selecionado: db_demo.sqlite3 (demonstracao)')"
    Invoke-DemoPython -Executable $Python -Arguments @('-c', $codigoDemo)
}
