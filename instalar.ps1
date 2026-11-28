# Instalador do PathDraw (antes chamado Trace-Draw) para Windows (PowerShell 5.1 ou mais novo).
# Normalmente é aberto pelo instalar.bat (dois cliques). Este arquivo fica em UTF-8 com BOM, para o
# PowerShell 5.1 ler os acentos certo.
#
# O que faz:
#   1. confere o Python 3 (py ou python) e o Git; se faltar, instala com o winget;
#   2. pergunta a pasta (padrão %LOCALAPPDATA%\PathDraw; se já existe uma instalação na pasta antiga,
#      %LOCALAPPDATA%\Trace-Draw, o padrão é ela, que continua funcionando) e baixa o programa com git clone. O
#      repositório é PRIVADO: na primeira vez, o Git Credential Manager abre a janela de login do
#      GitHub (entre com a conta que tem acesso). Se a pasta já tem o programa, só atualiza (o
#      config.local.json, com os seus tamanhos e opções, nunca é apagado);
#   3. instala as dependências em duas partes: primeiro as essenciais (requirements-base.txt: o
#      pywin32, que conversa com o CorelDRAW), depois o requirements.txt (acrescenta o pywebview, a
#      janela nova, e o shapely, o encaixe pelo contorno). Se só um extra falhar, avisa e segue: a
#      janela abre na versão clássica e/ou o encaixe é por retângulo. Por fim, o
#      requirements-opcional.txt, se existir (o PathDraw hoje não tem): se falhar, só avisa e segue;
#   4. prepara a configuração (cria o config.local.json, se houver de onde) e confere o CorelDRAW e o
#      pywin32 (mesmo passo e mesma ordem do instalador do outro programa da família, com o
#      CorelDRAW no lugar do Blender);
#   5. cria os atalhos do launcher na Área de Trabalho e no Menu Iniciar (com o ícone do PathDraw; os
#      atalhos do nome antigo que apontam para a mesma pasta são trocados) e mostra um resumo.
#
# Parâmetros (usados pelo instalar.bat): -Pasta <pasta> (não pergunta a pasta) e -JaBaixado (a
# pasta acabou de ser clonada: não precisa atualizar).

param(
    [string]$Pasta = '',
    [switch]$JaBaixado
)

$ErrorActionPreference = 'Continue'     # os erros dos programas (git, pip) são vistos pelo código de saída
$RepoUrl = 'https://github.com/NaPavlidis/PathDraw.git'
$NomeApp = 'PathDraw'
$NomeAntigo = 'Trace-Draw'              # o nome de antes: a pasta antiga continua valendo
$IconeAtalho = 'assets\icones\pathdraw.ico'
$PythonWinget = 'Python.Python.3.13'

try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUTF8 = '1'

$Resumo = New-Object System.Collections.Generic.List[string]
$Avisos = New-Object System.Collections.Generic.List[string]

function Titulo($texto) {
    Write-Host ''
    Write-Host "== $texto ==" -ForegroundColor Cyan
}

function Certo($texto) {
    Write-Host "   [OK] $texto" -ForegroundColor Green
}

function Avisar($texto) {
    Write-Host "   [!] $texto" -ForegroundColor Yellow
    $script:Avisos.Add($texto)
}

function Fechar($codigo) {
    Write-Host ''
    Read-Host 'Aperte Enter para fechar esta janela' | Out-Null
    exit $codigo
}

function Parar($texto) {
    Write-Host ''
    Write-Host "ERRO: $texto" -ForegroundColor Red
    Write-Host 'A instalação não terminou. Corrija o problema acima e rode o instalador de novo.' -ForegroundColor Red
    Fechar 1
}

function Atualizar-Path {
    # Depois do winget, o PATH novo só vale para janelas novas: lê de novo do registro
    $maquina = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $usuario = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = (@($maquina, $usuario) | Where-Object { $_ }) -join ';'
}

function Instalar-ComWinget($id, $nome, $site) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Parar "O $nome não está instalado e este Windows não tem o winget para instalar sozinho. Instale o $nome pelo site $site e rode o instalador de novo."
    }
    Write-Host "   O $nome não foi encontrado. Vou instalar agora com o winget." -ForegroundColor Yellow
    Write-Host '   Isso pode demorar alguns minutos, e o Windows pode pedir permissão (clique em Sim).' -ForegroundColor Yellow
    & winget install --id $id -e --source winget --accept-package-agreements --accept-source-agreements
    $codigo = $LASTEXITCODE
    Atualizar-Path
    if ($codigo -ne 0) {
        Write-Host "   O winget terminou com o código $codigo. Vou conferir se o $nome ficou instalado mesmo assim..." -ForegroundColor Yellow
    }
}

# ---------------------------------------------------------------- Python

function Testar-Python($exe, $extras) {
    try {
        $saida = & $exe @extras -c 'import sys; print(sys.version_info[0])' 2>$null
        return ($LASTEXITCODE -eq 0 -and ("$saida").Trim() -eq '3')
    } catch {
        return $false
    }
}

function Achar-Python {
    # Devolve @{Exe=...; Extras=@(...)} ou $null. O "python" da Microsoft Store (atalho vazio) não conta.
    $candidatos = @()
    if (Get-Command py -ErrorAction SilentlyContinue) { $candidatos += , @('py', @('-3')) }
    if (Get-Command python -ErrorAction SilentlyContinue) { $candidatos += , @('python', @()) }
    $locais = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Launcher\py.exe'),
        (Join-Path $env:SystemRoot 'py.exe')
    )
    foreach ($l in $locais) { if (Test-Path -LiteralPath $l) { $candidatos += , @($l, @('-3')) } }
    $pastas = @(Get-ChildItem -Path (Join-Path $env:LOCALAPPDATA 'Programs\Python') -Directory -Filter 'Python3*' -ErrorAction SilentlyContinue) +
              @(Get-ChildItem -Path $env:ProgramFiles -Directory -Filter 'Python3*' -ErrorAction SilentlyContinue)
    foreach ($p in ($pastas | Where-Object { $_ } | Sort-Object Name -Descending)) {
        $exe = Join-Path $p.FullName 'python.exe'
        if (Test-Path -LiteralPath $exe) { $candidatos += , @($exe, @()) }
    }
    foreach ($c in $candidatos) {
        if (Testar-Python $c[0] $c[1]) { return @{ Exe = $c[0]; Extras = $c[1] } }
    }
    return $null
}

# ---------------------------------------------------------------- Git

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

# ---------------------------------------------------------------- configuração antes do git pull

function Proteger-Config($pasta) {
    # Mesma proteção do launcher: os valores do usuário no config.json antigo nunca se perdem,
    # e o git pull não trava por causa dele. (O PathDraw não tem config.json: só o config.local.json,
    # que está no .gitignore e o git não toca. Fica aqui para o instalador seguir os mesmos passos.)
    $base = Join-Path $pasta 'config.json'
    $local = Join-Path $pasta 'config.local.json'
    if ((Test-Path -LiteralPath $base) -and -not (Test-Path -LiteralPath $local)) {
        Copy-Item -LiteralPath $base -Destination $local
        Certo 'Os seus valores do config.json foram copiados para o config.local.json.'
    }
    & git -C $pasta ls-files --error-unmatch -- config.json *> $null
    if ($LASTEXITCODE -ne 0) { return }          # config.json não é versionado: nada a fazer
    & git -C $pasta diff --quiet HEAD -- config.json *> $null
    if ($LASTEXITCODE -eq 0) { return }          # sem mudanças locais
    if ((Test-Path -LiteralPath $base) -and (Test-Path -LiteralPath $local)) {
        if ((Get-FileHash -LiteralPath $base).Hash -ne (Get-FileHash -LiteralPath $local).Hash) {
            Copy-Item -LiteralPath $base -Destination (Join-Path $pasta 'config.json.bak') -Force
            Certo 'O config.json alterado foi guardado em config.json.bak.'
        }
    }
    & git -C $pasta checkout HEAD -- config.json *> $null
}

# ---------------------------------------------------------------- programa

function Parece-OPrograma($p) {
    return ((Test-Path -LiteralPath (Join-Path $p 'launcher.py')) -and (Test-Path -LiteralPath (Join-Path $p 'corel.py')))
}

function Pasta-Vazia($p) {
    return (-not (Get-ChildItem -LiteralPath $p -Force -ErrorAction SilentlyContinue | Select-Object -First 1))
}

function Clonar-OuAtualizar($p) {
    if (Test-Path -LiteralPath (Join-Path $p '.git')) {
        Write-Host '   A pasta já tem o programa. Vou só atualizar (os seus tamanhos e opções não são apagados).'
        $ramo = (& git -C $p rev-parse --abbrev-ref HEAD 2>$null | Out-String).Trim()
        if ($ramo -ne 'main') {
            Avisar "A pasta está na branch '$ramo', não na main. Não atualizei o programa."
            $script:Resumo.Add("Programa: não atualizado (branch '$ramo')")
            return
        }
        Proteger-Config $p
        & git -C $p pull --ff-only origin main
        if ($LASTEXITCODE -ne 0) {
            Avisar 'O git não conseguiu atualizar o programa (veja a mensagem acima). Continuei com a versão que já estava na pasta.'
            $script:Resumo.Add('Programa: já estava instalado (não deu para atualizar)')
        } else {
            Certo 'Programa atualizado.'
            $script:Resumo.Add('Programa: atualizado')
        }
        return
    }
    if ((Test-Path -LiteralPath $p) -and -not (Pasta-Vazia $p)) {
        # Instalado antes sem git (zip): vira um clone, mantendo config.local.json, logs etc.
        if (-not (Parece-OPrograma $p)) {
            Parar "A pasta '$p' já existe e tem outros arquivos. Rode o instalador de novo e escolha outra pasta."
        }
        Write-Host '   A pasta já tem o programa (sem git). Vou ligá-la ao GitHub e atualizar.'
        Write-Host '   O repositório é privado: se o GitHub pedir, faça o login na janela que abrir.' -ForegroundColor Yellow
        Proteger-Config $p
        & git -C $p init -q
        & git -C $p remote remove origin *> $null
        & git -C $p remote add origin $RepoUrl
        & git -C $p fetch origin main
        if ($LASTEXITCODE -ne 0) { Parar 'Não deu para baixar o programa do GitHub. Confira a internet e se o login do GitHub foi feito com a conta que tem acesso ao repositório.' }
        & git -C $p checkout -f -B main origin/main
        if ($LASTEXITCODE -ne 0) { Parar 'Não deu para atualizar os arquivos do programa na pasta.' }
        & git -C $p branch --set-upstream-to=origin/main main *> $null
        Certo 'Programa atualizado.'
        $script:Resumo.Add('Programa: atualizado (a pasta agora é atualizada pelo git)')
        return
    }
    Write-Host "   Baixando o programa do GitHub para $p ..."
    Write-Host '   O repositório é privado: se o GitHub pedir, faça o login na janela que abrir' -ForegroundColor Yellow
    Write-Host '   (com a conta que tem acesso ao PathDraw). Isso só acontece na primeira vez.' -ForegroundColor Yellow
    & git clone $RepoUrl $p
    if ($LASTEXITCODE -ne 0) {
        Parar 'Não deu para baixar o programa do GitHub. Confira a internet e se o login do GitHub foi feito com a conta que tem acesso ao repositório.'
    }
    Certo 'Programa baixado.'
    $script:Resumo.Add('Programa: instalado agora')
}

# ---------------------------------------------------------------- atalhos

function Criar-Atalho($arquivo, $alvo, $argumentos, $p) {
    $shell = New-Object -ComObject WScript.Shell
    $atalho = $shell.CreateShortcut($arquivo)
    $atalho.TargetPath = $alvo
    $atalho.Arguments = $argumentos
    $atalho.WorkingDirectory = $p
    $atalho.Description = 'PathDraw: encaixa as peças no CorelDRAW'
    $icone = Join-Path $p $IconeAtalho
    if (Test-Path -LiteralPath $icone) { $atalho.IconLocation = "$icone,0" }
    $atalho.Save()
}

function Apagar-AtalhoAntigo($arquivo, $p) {
    # Só apaga o atalho antigo (Trace-Draw.lnk) se ele é do programa nesta mesma pasta
    if (-not (Test-Path -LiteralPath $arquivo)) { return $false }
    try {
        $shell = New-Object -ComObject WScript.Shell
        $antigo = $shell.CreateShortcut($arquivo)
        if (("$($antigo.WorkingDirectory)").TrimEnd('\') -ieq $p.TrimEnd('\')) {
            Remove-Item -LiteralPath $arquivo -Force
            return $true
        }
    } catch { }
    return $false
}

# ================================================================ início

try {
    Clear-Host
    Write-Host '=============================================' -ForegroundColor Cyan
    Write-Host '   Instalador do PathDraw' -ForegroundColor Cyan
    Write-Host '=============================================' -ForegroundColor Cyan

    # 1. Python
    Titulo '1/6  Python 3'
    $py = Achar-Python
    if (-not $py) {
        Instalar-ComWinget $PythonWinget 'Python 3' 'https://www.python.org/downloads/'
        $py = Achar-Python
        if (-not $py) { Parar 'O Python 3 ainda não foi encontrado. Feche esta janela, abra o instalador de novo e, se continuar, instale o Python pelo site https://www.python.org/downloads/.' }
    }
    $pyArgs = @($py.Extras)              # ex.: -3 para o py; nada para o python
    $versaoPy = (& $py.Exe @pyArgs -c 'import platform; print(platform.python_version())' 2>$null | Out-String).Trim()
    Certo "Python $versaoPy ($($py.Exe))"
    $Resumo.Add("Python: $versaoPy")

    # 2. Git
    Titulo '2/6  Git'
    $git = Achar-Git
    if (-not $git) {
        Instalar-ComWinget 'Git.Git' 'Git' 'https://git-scm.com/download/win'
        $git = Achar-Git
        if (-not $git) { Parar 'O Git ainda não foi encontrado. Feche esta janela, abra o instalador de novo e, se continuar, instale o Git pelo site https://git-scm.com/download/win.' }
    }
    $versaoGit = (& git --version 2>$null | Out-String).Trim()
    Certo $versaoGit
    $Resumo.Add("Git: $versaoGit")

    # 3. Pasta e programa
    Titulo '3/6  Pasta de instalação'
    if ($Pasta) {
        $destino = $Pasta
    } else {
        $padrao = Join-Path $env:LOCALAPPDATA $NomeApp
        $pastaAntiga = Join-Path $env:LOCALAPPDATA $NomeAntigo
        if (-not (Test-Path -LiteralPath $padrao) -and (Parece-OPrograma $pastaAntiga) -and (Test-Path -LiteralPath (Join-Path $pastaAntiga '.git'))) {
            $padrao = $pastaAntiga           # instalação de antes da troca de nome: continua nela
        }
        if ($PSScriptRoot -and (Parece-OPrograma $PSScriptRoot) -and (Test-Path -LiteralPath (Join-Path $PSScriptRoot '.git'))) {
            $padrao = $PSScriptRoot          # rodando de dentro de uma pasta já instalada
        }
        Write-Host '   Onde instalar o programa?'
        Write-Host "   Aperte Enter para usar a pasta padrão: $padrao"
        $resposta = Read-Host '   Pasta'
        if ([string]::IsNullOrWhiteSpace($resposta)) {
            $destino = $padrao
        } else {
            $destino = [Environment]::ExpandEnvironmentVariables($resposta.Trim().Trim('"'))
        }
    }
    try {
        $destino = [System.IO.Path]::GetFullPath($destino).TrimEnd('\')
    } catch {
        Parar "A pasta '$destino' não é válida."
    }
    if ((Test-Path -LiteralPath $destino) -and -not (Test-Path -LiteralPath (Join-Path $destino '.git')) -and -not (Pasta-Vazia $destino)) {
        # Pasta com outras coisas (ex.: Documentos): instala numa subpasta, sem mexer no resto
        $destino = Join-Path $destino $NomeApp
        Write-Host "   Essa pasta já tem outros arquivos. Vou usar: $destino"
    }
    if ($JaBaixado -and (Parece-OPrograma $destino)) {
        Certo 'Programa baixado.'
        $Resumo.Add('Programa: instalado agora')
    } else {
        Clonar-OuAtualizar $destino
    }
    if (-not (Parece-OPrograma $destino)) { Parar "Não achei os arquivos do PathDraw em '$destino'." }
    $Resumo.Insert(0, "Pasta: $destino")

    # 4. Dependências: primeiro as essenciais (pywin32), depois os extras (pywebview e shapely)
    Titulo '4/6  Dependências (pip)'
    $requisitosBase = Join-Path $destino 'requirements-base.txt'
    $requisitos = Join-Path $destino 'requirements.txt'
    $baseOk = $true
    if (Test-Path -LiteralPath $requisitosBase) {
        & $py.Exe @pyArgs -m pip install --disable-pip-version-check -r $requisitosBase
        if ($LASTEXITCODE -ne 0) {
            $baseOk = $false
            Avisar 'O pip não conseguiu instalar o pywin32 (veja a mensagem acima). Sem ele, o PathDraw não fala com o CorelDRAW. O programa tenta de novo quando abrir.'
            $Resumo.Add('Dependências: com problema (o programa tenta de novo ao abrir)')
        } else {
            Certo 'Essenciais instaladas (pywin32).'
        }
    }
    if ($baseOk -and (Test-Path -LiteralPath $requisitos)) {
        & $py.Exe @pyArgs -m pip install --disable-pip-version-check -r $requisitos
        if ($LASTEXITCODE -ne 0) {
            Avisar 'Um extra não pôde ser instalado: a janela nova (pywebview) ou o encaixe pelo contorno (shapely). O PathDraw abre mesmo assim (na versão clássica e/ou encaixando por retângulo) e tenta de novo quando abrir.'
            $Resumo.Add('Dependências: essenciais instaladas; algum extra não (pywebview/shapely)')
        } else {
            Certo 'Extras instalados (pywebview: janela nova; shapely: encaixe pelo contorno).'
            $Resumo.Add('Dependências: instaladas')
        }
    }
    # Opcional (requirements-opcional.txt, se existir). Se falhar, só avisa e segue.
    $requisitosOpcional = Join-Path $destino 'requirements-opcional.txt'
    if ($baseOk -and (Test-Path -LiteralPath $requisitosOpcional)) {
        & $py.Exe @pyArgs -m pip install --disable-pip-version-check -r $requisitosOpcional
        if ($LASTEXITCODE -ne 0) {
            Avisar 'Um pacote opcional não foi instalado; o PathDraw funciona sem ele. O launcher tenta de novo quando abrir.'
            $Resumo.Add('Opcional: não instalado (o PathDraw funciona sem ele)')
        } else {
            Certo 'Pacote opcional instalado.'
        }
    }

    # 5. Configuração e CorelDRAW
    Titulo '5/6  Configuração e CorelDRAW'
    $pythonw = ''
    $linhas = & $py.Exe @pyArgs (Join-Path $destino 'launcher.py') --preparar-config 2>$null
    $json = @($linhas) | Where-Object { "$_".Trim().StartsWith('{') } | Select-Object -Last 1
    if (-not $json) {
        Avisar 'Não deu para preparar a configuração. Abra o PathDraw: o launcher confere tudo de novo.'
        $Resumo.Add('Configuração: com problema (o launcher confere ao abrir)')
    } else {
        $cfg = $json | ConvertFrom-Json
        $pythonw = $cfg.pythonw
        if ($cfg.erro) {
            Avisar $cfg.erro
            $Resumo.Add('Configuração: com problema')
        } else {
            if ($cfg.criado) { Certo 'config.local.json criado.' } else { Certo 'Configuração: o config.local.json é criado pelo programa ao salvar os tamanhos e opções.' }
            $Resumo.Add('Configuração: ' + $(if ($cfg.criado) { 'config.local.json criado' } else { 'config.local.json mantido' }))
        }
        if (-not $cfg.pywin32) { Avisar 'O pywin32 não carregou. Abra o launcher: o cartão Dependências tenta instalar de novo.' }
        if ($cfg.corel_ok) {
            Certo "CorelDRAW: $($cfg.corel)"
            $Resumo.Add("CorelDRAW: $($cfg.corel)")
        } else {
            Avisar "CorelDRAW: $($cfg.corel)"
            $Resumo.Add('CorelDRAW: não conferido (veja o cartão CorelDRAW do launcher)')
        }
    }

    # 6. Atalhos
    Titulo '6/6  Atalhos'
    $pyw = Join-Path $destino 'launcher.pyw'
    if ($pythonw -and (Test-Path -LiteralPath $pythonw)) {
        $alvo = $pythonw
        $argumentos = '"' + $pyw + '"'
    } else {
        $alvo = $pyw                     # o Windows abre o .pyw com o Python, sem console
        $argumentos = ''
    }
    $feitos = 0
    foreach ($lugar in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
        if (-not $lugar) { continue }
        try {
            Criar-Atalho (Join-Path $lugar "$NomeApp.lnk") $alvo $argumentos $destino
            $feitos++
            if (Apagar-AtalhoAntigo (Join-Path $lugar "$NomeAntigo.lnk") $destino) {
                Write-Host "   O atalho antigo '$NomeAntigo' em $lugar foi trocado pelo '$NomeApp'."
            }
        } catch {
            Avisar "Não deu para criar o atalho em $lugar."
        }
    }
    if ($feitos -gt 0) {
        Certo 'Atalhos criados na Área de Trabalho e no Menu Iniciar.'
        $Resumo.Add("Atalhos: Área de Trabalho e Menu Iniciar ($NomeApp)")
    }

    # Resumo
    Write-Host ''
    Write-Host '=============================================' -ForegroundColor Cyan
    if ($Avisos.Count -eq 0) {
        Write-Host '   Pronto! O PathDraw foi instalado.' -ForegroundColor Green
    } else {
        Write-Host '   Instalação terminada, com avisos.' -ForegroundColor Yellow
    }
    Write-Host '=============================================' -ForegroundColor Cyan
    foreach ($linha in $Resumo) { Write-Host "   - $linha" }
    if ($Avisos.Count -gt 0) {
        Write-Host ''
        Write-Host '   Avisos:' -ForegroundColor Yellow
        foreach ($a in $Avisos) { Write-Host "   - $a" -ForegroundColor Yellow }
    }
    Write-Host ''
    Write-Host "   Para abrir o programa, dê dois cliques no atalho '$NomeApp' na Área de Trabalho (com o CorelDRAW aberto e as peças selecionadas)."
    Write-Host '   Para atualizar no futuro, use o botão "Atualizar agora" do launcher (ou rode este instalador de novo).'
    Fechar 0
} catch {
    Write-Host ''
    Write-Host "ERRO inesperado: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'A instalação não terminou. Rode o instalador de novo; se o erro continuar, avise.' -ForegroundColor Red
    Fechar 1
}
