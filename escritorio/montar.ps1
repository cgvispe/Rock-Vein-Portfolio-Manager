# Monta la carpeta que se descarga. Se ejecuta en Windows, en GitHub.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$out = "$PWD\salida\Rock Vein"
New-Item -ItemType Directory -Force "$out\app", "$out\escritorio" | Out-Null

function Get-Checked($url, $hash, $file) {
  Invoke-WebRequest $url -OutFile $file
  $found = (Get-FileHash $file -Algorithm SHA256).Hash
  Write-Host "$url  $found"
  if ($hash -and $found -ne $hash) { throw "La huella no coincide" }
}

Get-Checked "https://www.python.org/ftp/python/$env:PY/python-$env:PY-embed-amd64.zip" $env:PY_HASH py.zip
Expand-Archive py.zip "$out\python"
$sig = Get-AuthenticodeSignature "$out\python\pythonw.exe"
Write-Host "Firma de Python: $($sig.Status) $($sig.SignerCertificate.Subject)"
if ($sig.Status -ne "Valid") { throw "Python sin firma válida" }
Set-Content "$out\python\python314._pth" "python314.zip`n.`nLib\site-packages`n..\app`nimport site"

python -m pip install --require-hashes --only-binary :all: --no-binary proxy-tools --target "$out\python\Lib\site-packages" -r requirements-escritorio.txt
if ($LASTEXITCODE) { throw "pip" }

Get-Checked "https://get.enterprisedb.com/postgresql/postgresql-$env:PG-1-windows-x64-binaries.zip" $env:PG_HASH pg.zip
Expand-Archive pg.zip pg
# Solo el servidor y las copias: ni pgAdmin, ni documentación, ni cabeceras.
New-Item -ItemType Directory "$out\pgsql" | Out-Null
foreach ($d in "bin", "lib", "share") { Copy-Item -Recurse "pg\pgsql\$d" "$out\pgsql\$d" }
Remove-Item -Recurse -Force "$out\pgsql\share\locale", "$out\pgsql\share\doc", "$out\pgsql\share\man" -ErrorAction SilentlyContinue
Remove-Item "$out\pgsql\lib\*.lib", "$out\pgsql\bin\stackbuilder.exe", "$out\pgsql\bin\wx*.dll" -ErrorAction SilentlyContinue
# PostgreSQL necesita el entorno de Visual C++, que no está en todos los equipos.
$crt = Get-ChildItem "C:\Program Files\Microsoft Visual Studio\*\*\VC\Redist\MSVC\*\x64\Microsoft.VC*.CRT" | Select-Object -Last 1
if (-not $crt) { throw "Sin entorno de Visual C++" }
Copy-Item "$crt\*.dll" "$out\pgsql\bin"

Copy-Item -Recurse cartera, migrations "$out\app"
Copy-Item escritorio\abrir.py "$out\escritorio"
Copy-Item "escritorio\Rock Vein.cmd", "escritorio\Restaurar copia.cmd", escritorio\LEEME.txt, escritorio\LICENCIAS.txt $out
Copy-Item LICENSE "$out\LICENSE.txt"
# Las licencias de PostgreSQL y de sus bibliotecas viajan con ellas.
$to = New-Item -ItemType Directory "$out\licencias-postgresql"
Get-ChildItem -Recurse -File pg | Where-Object { $_.Name -match "licen[cs]e|copyright|copying" -and $_.FullName -notmatch "pgAdmin" } | ForEach-Object {
  $name = [IO.Path]::GetRelativePath("$PWD\pg", $_.FullName) -replace "[\\/]", "_"
  Write-Host "Licencia: $name"
  Copy-Item $_.FullName "$to\$name" }
foreach ($f in "LICENSE.txt", "LICENCIAS.txt", "python\LICENSE.txt") { if (-not (Test-Path "$out\$f")) { throw "Falta $f" } }
"{0:N0} MB sin comprimir" -f ((Get-ChildItem -Recurse $out | Measure-Object Length -Sum).Sum / 1MB)
