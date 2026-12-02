param([string]$PythonExe = '', [switch]$Online)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'comum.ps1')
$raizDemo = Get-DemoRoot
if (Test-Path -LiteralPath (Join-Path $raizDemo '.git')) {
    throw 'Execute a preparacao na copia portatil. O ambiente virtual de desenvolvimento sera preservado.'
}

if (-not $PythonExe) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        try { $PythonExe = (& py -3.14 -c 'import sys; print(sys.executable)' 2>$null | Out-String).Trim() }
        catch { $PythonExe = '' }
        if ($LASTEXITCODE -ne 0) { $PythonExe = '' }
    }
    if (-not $PythonExe -and (Get-Command python -ErrorAction SilentlyContinue)) {
        $PythonExe = (& python -c 'import sys; print(sys.executable)' | Out-String).Trim()
    }
}
if (-not $PythonExe) { throw 'Python nao encontrado. Instale-o manualmente ou informe -PythonExe com o caminho do python.exe.' }
$consultaVersao = "import sys,struct,json,sysconfig,platform; print(json.dumps({'versao':sys.version.split()[0],'serie':str(sys.version_info.major)+'.'+str(sys.version_info.minor),'bits':struct.calcsize('P')*8,'maquina':platform.machine().lower(),'livre':bool(sysconfig.get_config_var('Py_GIL_DISABLED'))}))"
$versao = (& $PythonExe -c $consultaVersao | Out-String | ConvertFrom-Json)
if ($LASTEXITCODE -ne 0) { throw 'Nao foi possivel executar o Python selecionado.' }
Write-Host "Python $($versao.versao), $($versao.bits) bits; destino principal: Python 3.14 Windows x64."
if ($versao.serie -notin @('3.13','3.14')) { throw 'Use Python 3.13 ou 3.14. Nenhuma versao sera instalada pelo script.' }
if (-not $Online -and ($versao.bits -ne 64 -or $versao.maquina -notin @('amd64','x86_64') -or $versao.livre)) { throw 'Os wheels offline exigem Windows x64 com GIL padrao. Confirme a arquitetura ou utilize -Online.' }

Push-Location -LiteralPath $raizDemo
try {
    if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
        Invoke-DemoPython -Executable $PythonExe -Arguments @('-m','venv','.venv')
    }
    $pythonDemo = Get-DemoPython -Root $raizDemo
    $venvVersao = (& $pythonDemo -c $consultaVersao | Out-String | ConvertFrom-Json)
    if ($LASTEXITCODE -ne 0 -or $venvVersao.serie -ne $versao.serie -or $venvVersao.bits -ne $versao.bits -or $venvVersao.livre -ne $versao.livre) {
        throw 'A .venv existente e incompativel. Nenhum arquivo foi removido; use outra extracao ou selecione o Python correspondente.'
    }
    if ($Online) {
        Invoke-DemoPython -Executable $pythonDemo -Arguments @('-m','pip','install','-r','requirements.txt')
    } else {
        $rodas = Join-Path $PSScriptRoot 'dependencias'
        if (-not (Test-Path -LiteralPath $rodas)) { throw 'Dependencias offline ausentes. Com internet, execute novamente com -Online.' }
        Write-Host 'Instalando exclusivamente dos arquivos locais. Se faltar um wheel, use -Online quando houver internet.'
        Invoke-DemoPython -Executable $pythonDemo -Arguments @('-m','pip','install','--no-index','--find-links',$rodas,'-r','requirements.txt')
    }
    Invoke-DemoPython -Executable $pythonDemo -Arguments @('-m','config.demo_segredos')
    Test-DemoDatabase -Python $pythonDemo
    Invoke-DemoPython -Executable $pythonDemo -Arguments @('manage.py','check','--settings=config.settings_demo')
    Invoke-DemoPython -Executable $pythonDemo -Arguments @('-m','pip','check')
    Invoke-DemoPython -Executable $pythonDemo -Arguments @('manage.py','migrate','--check','--settings=config.settings_demo')
    Write-Host 'Preparacao concluida. Nenhuma migration foi aplicada. Defina suas senhas locais com changepassword.'
} finally { Pop-Location }
