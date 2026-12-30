# run.ps1 - trace of the twin run and the hand operation at 5 h, on the server machine by itself, without a session.
# Ends by itself after 10 h of plant time. A reading of the driver's own clock starts the hand operation, so no clock is compared.
$d = 'C:\agentwork\ebo\vl'; $f = "$d\trace.txt"; $m = 'C:\Program Files\mosquitto'
Remove-Item $f -ErrorAction SilentlyContinue
$p = Start-Process "$m\mosquitto_sub.exe" -ArgumentList '-h 127.0.0.1 -t "Server 1/VL/#" -v' -RedirectStandardOutput $f -WindowStyle Hidden -PassThru
function Hand($v) {
  foreach ($try in 1..3) { foreach ($x in 'N300','O300','P300','N1800','O1800','P1800') {
    [IO.File]::WriteAllText("$d\msg.json", ('{"pointId": "/Server 1/VL/' + $x + '/Room/Set/HV_Man", "value": ' + $v + '}'))
    & "$m\mosquitto_pub.exe" -h 127.0.0.1 -t 'vl/cmd' -f "$d\msg.json"; Start-Sleep -Milliseconds 300 } } }
function Plant { $l = Get-Content $f -Tail 80 | Select-String 'Drv/Out/Time (\S+)' | Select-Object -Last 1; if ($l) { [double]$l.Matches[0].Groups[1].Value } else { 0 } }
$state = 0; $end = (Get-Date).AddHours(11)
while ((Get-Date) -lt $end) {
  Start-Sleep 5; $t = Plant
  if ($state -eq 0 -and $t -ge 18000) { Hand 100; $on = Get-Date; $state = 1 }
  if ($state -eq 1 -and ((Get-Date) - $on).TotalSeconds -ge 180) { Hand '-1'; $state = 2 }
  if ($t -ge 36000) { break } }
Stop-Process -Id $p.Id -Force
"done $(Get-Date -Format s) state $state plant $(Plant)" | Set-Content "$d\done.txt"
