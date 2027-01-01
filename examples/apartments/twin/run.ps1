# run.ps1 - trace of the twin run on the server machine by itself, without a session; ends at the plant time given, or after 7 h.
param([double]$End, [string]$Fan)      # Fan: "time:Mode_Ovr,..." (events.py FAN), written to both fan programs in one go
$d = 'C:\agentwork\ebo\at'; $f = "$d\trace.txt"; $m = 'C:\Program Files\mosquitto'
Remove-Item $f, "$d\done.txt" -ErrorAction SilentlyContinue
$p = Start-Process "$m\mosquitto_sub.exe" -ArgumentList '-h 127.0.0.1 -t "Server 1/AT/#" -v' -RedirectStandardOutput $f -WindowStyle Hidden -PassThru
$todo = @($Fan.Split(',') | % { ,($_.Split(':')) }); $n = 0
function Mode($v) {                                               # one process, one connection: both writes arrive together
  $l = 'N','O' | % { '{"pointId": "/Server 1/AT/' + $_ + '/Fan/Set/Mode_Ovr", "value": ' + $v + '}' }
  [IO.File]::WriteAllLines("$d\cmd.txt", $l); cmd /c "`"$m\mosquitto_pub.exe`" -h 127.0.0.1 -t at/cmd -l < `"$d\cmd.txt`"" }
$t = 0; $stop = (Get-Date).AddHours(7)
while ((Get-Date) -lt $stop -and $t -lt $End) {
  Start-Sleep -Milliseconds 900; if ($clock) { $t = $t0 + ((Get-Date) - $clock).TotalSeconds }
  if ($n -lt $todo.Count -and $clock -and $t -ge [double]$todo[$n][0]) { Mode $todo[$n][1]; $n++ }
  if ($clock -and ((Get-Date) - $clock).TotalSeconds -lt 60) { continue }
  $l = Get-Content $f -Tail 60 | Select-String 'Drv/Out/Time (\S+)' | Select-Object -Last 1; if ($l) { $x = [double]$l.Matches[0].Groups[1].Value; if ($x -ne $t0) { $t = $t0 = $x; $clock = Get-Date } } }
Stop-Process -Id $p.Id -Force
"done $(Get-Date -Format s) plant $t" | Set-Content "$d\done.txt"
