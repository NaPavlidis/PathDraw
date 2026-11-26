@echo off
rem Instalador do PathDraw (antes chamado Trace-Draw): de dois cliques neste arquivo.
rem - Dentro da pasta do programa ja instalada (clone git): roda o instalar.ps1 dela.
rem - Sozinho (baixado do GitHub): roda o "inicio" que esta no fim deste arquivo. Ele instala o
rem   Git (se faltar), pergunta a pasta, baixa o programa com git clone (o repositorio e privado:
rem   na primeira vez o GitHub pede o login) e entao roda o instalar.ps1 da pasta baixada.
setlocal
title Instalador do PathDraw
set "TD_BAT=%~f0"
if exist "%~dp0.git" if exist "%~dp0instalar.ps1" if exist "%~dp0launcher.py" goto local
set "TD_INICIO=%TEMP%\pathdraw-inicio.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$t = [IO.File]::ReadAllText($env:TD_BAT); $m = '#' + '#INICIO-POWERSHELL#' + '#'; $i = $t.LastIndexOf($m); if ($i -lt 0) { exit 3 }; [IO.File]::WriteAllText($env:TD_INICIO, $t.Substring($i + $m.Length), (New-Object Text.UTF8Encoding $true))"
if errorlevel 1 goto falhou
powershell -NoProfile -ExecutionPolicy Bypass -File "%TD_INICIO%"
goto fim
:local
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1" -Pasta "%~dp0."
goto fim
:falhou
echo.
echo Nao deu para preparar o instalador. Baixe o instalar.bat de novo e tente outra vez.
pause
exit /b 1
:fim
rem Codigo 0 ou 1: o instalador ja mostrou o resumo ou o erro e esperou o Enter.
rem Outro codigo: o PowerShell nem rodou o instalador; segura a janela para ler a mensagem.
if errorlevel 2 pause
endlocal
exit /b
##INICIO-POWERSHELL##
# Inicio do instalador do PathDraw (fica no fim do instalar.bat; o .bat copia este trecho
# para a pasta TEMP e roda com o PowerShell). So ASCII, de proposito.
# Instala o Git (se faltar), baixa o programa com git clone e roda o instalar.ps1 dele.
$ErrorActionPreference = 'Continue'
$RepoUrl = 'https://github.com/NaPavlidis/PathDraw.git'
$NomeApp = 'PathDraw'
$NomeAntigo = 'Trace-Draw'     # o nome de antes: uma instalacao na pasta antiga continua valendo

function Fechar($codigo) {
    Write-Host ''
    Read-Host 'Aperte Enter para fechar esta janela' | Out-Null
    exit $codigo
}

function Parar($texto) {
    Write-Host ''
    Write-Host "ERRO: $texto" -ForegroundColor Red
    Write-Host 'A instalacao nao terminou. Corrija o problema acima e rode o instalador de novo.' -ForegroundColor Red
    Fechar 1
}

function Atualizar-Path {
    $maquina = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $usuario = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = (@($maquina, $usuario) | Where-Object { $_ }) -join ';'
}

function Achar-Git {
    if (Get-Command git -ErrorAction SilentlyContinue) { return 'git' }
    foreach ($l in @((Join-Path $env:ProgramFiles 'Git\cmd\git.exe'), (Join-Path $env:LOCALAPPDATA 'Programs\Git\cmd\git.exe'))) {
        if (Test-Path -LiteralPath $l) {
            $env:Path = (Split-Path $l -Parent) + ';' + $env:Path
            return $l
        }
    }
    return $null
}

function Pasta-Vazia($p) {
    return (-not (Get-ChildItem -LiteralPath $p -Force -ErrorAction SilentlyContinue | Select-Object -First 1))
}

try {
    Write-Host '=============================================' -ForegroundColor Cyan
    Write-Host '   Instalador do PathDraw' -ForegroundColor Cyan
    Write-Host '=============================================' -ForegroundColor Cyan
    Write-Host ''
    Write-Host '== Git (para baixar o programa do GitHub) ==' -ForegroundColor Cyan
    $git = Achar-Git
    if (-not $git) {
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
            Parar 'O Git nao esta instalado e este Windows nao tem o winget. Instale o Git pelo site https://git-scm.com/download/win e rode o instalador de novo.'
        }
        Write-Host '   O Git nao foi encontrado. Vou instalar agora com o winget (o Windows pode pedir permissao: clique em Sim).' -ForegroundColor Yellow
        & winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements
        Atualizar-Path
        $git = Achar-Git
        if (-not $git) { Parar 'O Git ainda nao foi encontrado. Feche esta janela e abra o instalador de novo.' }
    }
    Write-Host ('   [OK] ' + (& git --version 2>$null | Out-String).Trim()) -ForegroundColor Green

    Write-Host ''
    Write-Host '== Pasta de instalacao ==' -ForegroundColor Cyan
    $padrao = Join-Path $env:LOCALAPPDATA $NomeApp
    $pastaAntiga = Join-Path $env:LOCALAPPDATA $NomeAntigo
    if (-not (Test-Path -LiteralPath $padrao) -and (Test-Path -LiteralPath (Join-Path $pastaAntiga '.git'))) {
        $padrao = $pastaAntiga     # instalacao de antes da troca de nome: continua nela
    }
    Write-Host '   Onde instalar o programa?'
    Write-Host "   Aperte Enter para usar a pasta padrao: $padrao"
    $resposta = Read-Host '   Pasta'
    if ([string]::IsNullOrWhiteSpace($resposta)) { $pasta = $padrao } else { $pasta = [Environment]::ExpandEnvironmentVariables($resposta.Trim().Trim('"')) }
    try { $pasta = [System.IO.Path]::GetFullPath($pasta).TrimEnd('\') } catch { Parar "A pasta '$pasta' nao e valida." }
    if ((Test-Path -LiteralPath $pasta) -and -not (Test-Path -LiteralPath (Join-Path $pasta '.git')) -and -not (Pasta-Vazia $pasta)) {
        $pasta = Join-Path $pasta $NomeApp
        Write-Host "   Essa pasta ja tem outros arquivos. Vou usar: $pasta"
    }

    $jaBaixado = $false
    if (-not (Test-Path -LiteralPath (Join-Path $pasta '.git'))) {
        if ((Test-Path -LiteralPath $pasta) -and -not (Pasta-Vazia $pasta)) { Parar "A pasta '$pasta' ja tem outros arquivos. Escolha outra pasta." }
        Write-Host ''
        Write-Host "   Baixando o programa do GitHub para $pasta ..."
        Write-Host '   O repositorio e privado: se abrir a janela de login do GitHub, entre com a conta' -ForegroundColor Yellow
        Write-Host '   que tem acesso ao PathDraw (so na primeira vez; depois o Windows lembra).' -ForegroundColor Yellow
        & git clone $RepoUrl $pasta
        if ($LASTEXITCODE -ne 0) { Parar 'Nao deu para baixar o programa. Confira a internet e se o login do GitHub foi feito com a conta que tem acesso ao repositorio.' }
        $jaBaixado = $true
    }
    $ps1 = Join-Path $pasta 'instalar.ps1'
    if (-not (Test-Path -LiteralPath $ps1)) { Parar "Nao achei o instalar.ps1 em '$pasta'." }
    if ($jaBaixado) {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $ps1 -Pasta $pasta -JaBaixado
    } else {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $ps1 -Pasta $pasta
    }
    exit $LASTEXITCODE
} catch {
    Write-Host ''
    Write-Host "ERRO inesperado: $($_.Exception.Message)" -ForegroundColor Red
    Fechar 1
}
