# Script para inicializar repositório (se necessário) e criar 3 commits
# ATENÇÃO: revise user.name e user.email antes de empurrar para remotos.
# Uso: abra PowerShell na raiz do projeto e execute: .\commit_changes.ps1

# Verifica se git está disponível
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Error "git não encontrado. Instale o Git for Windows e reabra o PowerShell antes de rodar este script."
    exit 1
}

# Inicializa repositório se preciso
if (-not (Test-Path -Path ".git")) {
    git init
    Write-Output "Repositório inicializado (git init)."
} else {
    Write-Output ".git já existe; pulando git init."
}

# Configura user.name e user.email local caso não existam
$userName = git config user.name
$userEmail = git config user.email
if ([string]::IsNullOrWhiteSpace($userName)) {
    git config user.name "Seu Nome"
    Write-Output "user.name configurado para 'Seu Nome' (substitua conforme necessário)."
} else {
    Write-Output "user.name já configurado: $userName"
}
if ([string]::IsNullOrWhiteSpace($userEmail)) {
    git config user.email "voce@example.com"
    Write-Output "user.email configurado para 'voce@example.com' (substitua conforme necessário)."
} else {
    Write-Output "user.email já configurado: $userEmail"
}

# Commit 1: models
if (Test-Path "invoices\models.py") {
    git add "invoices\models.py"
    git commit -m "feat(models): add total_parcelas helper to MovimentoContas" --no-verify || Write-Output "Nada para commitar em invoices\models.py ou commit falhou."
} else {
    Write-Warning "Arquivo invoices\models.py não encontrado. Verifique o caminho."
}

# Commit 2: forms
if (Test-Path "invoices\forms.py") {
    git add "invoices\forms.py"
    git commit -m "fix(forms): robustificar normalizacao de valor_total" --no-verify || Write-Output "Nada para commitar em invoices\forms.py ou commit falhou."
} else {
    Write-Warning "Arquivo invoices\forms.py não encontrado. Verifique o caminho."
}

# Commit 3: README
if (Test-Path "README.md") {
    git add "README.md"
    git commit -m "docs: add git commit examples and PR guidance to README" --no-verify || Write-Output "Nada para commitar em README.md ou commit falhou."
} else {
    Write-Warning "Arquivo README.md não encontrado. Verifique o caminho."
}

Write-Output "Script finalizado. Revise os commits com 'git log --oneline'."
Write-Output "Se quiser adicionar um remote e enviar: git remote add origin <URL> ; git push -u origin main (ou master)"
