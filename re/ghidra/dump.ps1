# Decompile the functions containing the given addresses:  dump.ps1 <hex> [<hex> ...]  ->  $env:NAUTS_RE\fn\<entry>.c
# Needs: $env:GHIDRA_HOME (e.g. C:\tools\ghidra_11.0.3_PUBLIC), $env:NAUTS_RE (workspace with proj\nauts.gpr),
#        a JDK 17 in $env:JAVA_HOME. The Ghidra project must already contain the analysed Awesomenauts_423.exe.
$ws = if ($env:NAUTS_RE) { $env:NAUTS_RE } else { 'C:\dev\nauts-re' }
$a = @("$ws\proj", 'nauts', '-process', 'Awesomenauts_423.exe', '-noanalysis', '-readOnly',
       '-scriptPath', $PSScriptRoot, '-postScript', 'DumpFuncs.py', "$ws\fn") + $args
& "$env:GHIDRA_HOME\support\analyzeHeadless.bat" @a 2>&1 |
    Where-Object { "$_" -match 'dumped|no function|ERROR' } | ForEach-Object { "$_" }
