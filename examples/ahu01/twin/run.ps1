# run.ps1 - trace of the twin run on the server machine by itself, without a session; ends at the plant time given, or after 7 h.
param([double]$End)
$d = 'C:\agentwork\ebo\ht'; $f = "$d\trace.txt"; $m = 'C:\Program Files\mosquitto'
Remove-Item $f, "$d\done.txt" -ErrorAction SilentlyContinue
$p = Start-Process "$m\mosquitto_sub.exe" -ArgumentList '-h 127.0.0.1 -t "Server 1/HT/#" -v' -RedirectStandardOutput $f -WindowStyle Hidden -PassThru
$t = 0; $stop = (Get-Date).AddHours(7)
while ((Get-Date) -lt $stop -and $t -lt $End) {
  Start-Sleep 10; $l = Get-Content $f -Tail 60 | Select-String 'Drv/Out/Time (\S+)' | Select-Object -Last 1; if ($l) { $t = [double]$l.Matches[0].Groups[1].Value } }
Stop-Process -Id $p.Id -Force
"done $(Get-Date -Format s) plant $t" | Set-Content "$d\done.txt"
