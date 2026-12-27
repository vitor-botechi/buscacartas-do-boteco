<#
Abre o BuscaCartas.exe com uma pasta de dados temporaria, confere a versao, guarda uma imagem da
janela e fecha so o que abriu. Sai com 1 se algo falhar. Nao faz busca nas lojas.
(Sem acentos: o Windows PowerShell 5.1 le errado um .ps1 em UTF-8 sem BOM.)
#>
param(
    [Parameter(Mandatory = $true)][string]$Versao,
    [Parameter(Mandatory = $true)][string]$Imagem,
    [string]$Exe
)
$ErrorActionPreference = 'Stop'
if (-not $Exe) { $Exe = Join-Path $PSScriptRoot '..\..\..\..\dist\BuscaCartas.exe' }
$Exe = (Resolve-Path $Exe).Path
$falhas = @()

$dados = Join-Path $env:TEMP ('buscacartas_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $dados | Out-Null
$env:APPDATA = $dados   # vale so para este processo e para o .exe que ele abre
$raiz = Start-Process $Exe -PassThru

# o .exe de arquivo unico abre um segundo processo, que e o dono da janela
function Get-Aberto {
    $ids = @($raiz.Id) + @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($raiz.Id) AND Name='BuscaCartas.exe'" |
        ForEach-Object { $_.ProcessId })
    Get-Process -Id $ids -ErrorAction SilentlyContinue
}

$janela = $null
for ($i = 0; $i -lt 60 -and -not $janela; $i++) {
    Start-Sleep -Milliseconds 500
    $janela = Get-Aberto | Where-Object { $_.MainWindowTitle -match '\d+\.\d+\.\d+$' } | Select-Object -First 1
}

if ($janela) {
    Start-Sleep 4   # a pagina termina de desenhar
    "janela: $($janela.MainWindowTitle)"
    if (-not $janela.MainWindowTitle.EndsWith(" $Versao")) { $falhas += "a janela nao mostra a versao $Versao" }

    Add-Type -AssemblyName System.Drawing
    Add-Type @'
using System; using System.Runtime.InteropServices;
public class Janela {
    public struct Area { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out Area a);
}
'@
    $area = New-Object Janela+Area
    [Janela]::GetWindowRect($janela.MainWindowHandle, [ref]$area) | Out-Null
    $foto = New-Object Drawing.Bitmap(($area.Right - $area.Left), ($area.Bottom - $area.Top))
    $g = [Drawing.Graphics]::FromImage($foto)
    $dc = $g.GetHdc()
    [Janela]::PrintWindow($janela.MainWindowHandle, $dc, 2) | Out-Null   # 2 = inclui o conteudo do WebView2
    $g.ReleaseHdc($dc)
    $foto.Save($Imagem)
    "imagem: $Imagem"
    $janela.CloseMainWindow() | Out-Null
    for ($i = 0; $i -lt 20 -and (Get-Aberto); $i++) { Start-Sleep -Milliseconds 500 }
} else { $falhas += 'a janela nao abriu em 30 s' }

$resto = @(Get-Aberto)
if ($resto) { $falhas += 'o programa nao fechou sozinho'; $resto | Stop-Process -Force }

$arquivo = (Get-Item $Exe).VersionInfo.FileVersion
"arquivo: $arquivo"
if ($arquivo -ne $Versao) { $falhas += "o arquivo diz $arquivo, nao $Versao" }

Remove-Item -Recurse -Force $dados -ErrorAction SilentlyContinue
if ($falhas) { $falhas | ForEach-Object { "FALHOU: $_" }; exit 1 }
'tudo certo'
