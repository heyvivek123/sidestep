# Click through the installer as a person does, with VB-CABLE ticked, and look at every page. Run by build.yml.
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms
$cable = 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME'
Get-ChildItem sidestep/backends/cable -Filter *.cat | ForEach-Object { # as the person does when Windows asks
  (Get-AuthenticodeSignature $_.FullName).SignerCertificate | Export-Certificate -FilePath signer.cer | Out-Null
  Import-Certificate signer.cer -CertStoreLocation Cert:\LocalMachine\TrustedPublisher | Out-Null
}
Start-Service audiosrv

function Pages($seen) {
  $setup = Start-Process dist/Rybbon-Setup.exe -PassThru
  $last = ''
  for ($i = 0; $i -lt 90 -and -not $setup.HasExited; $i++) {
    Start-Sleep 1
    $setup.Refresh()
    if (-not $setup.MainWindowHandle) { continue }
    $all = [Windows.Automation.AutomationElement]::FromHandle($setup.MainWindowHandle).FindAll('Descendants', [Windows.Automation.Condition]::TrueCondition)
    $shown = $all | Where-Object { -not $_.Current.IsOffscreen -and $_.Current.Name }
    $text = ($shown | ForEach-Object { $_.Current.Name }) -join ' | '
    if ($text -ne $last) { Write-Host "PAGE: $text"; $last = $text; $seen.Add($text) }
    $run = $shown | Where-Object { $_.Current.Name -match '^&?Run Rybbon' } | Select-Object -First 1
    if ($run) { $run.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Toggle() }
    $next = $shown | Where-Object { $_.Current.Name -match '^&?(Next|Install|Finish)' -and $_.Current.IsEnabled -and $_.Current.ControlType.ProgrammaticName -match 'Button' } | Select-Object -First 1
    if ($next) { $next.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() }
  }
  if (-not $setup.HasExited) { $setup.Kill(); throw 'The installer did not get to its end' }
}

if (Test-Path $cable) { throw 'VB-CABLE was here before' }
$first = [Collections.Generic.List[string]]::new()
Pages $first
if (-not (Test-Path $cable)) { throw 'The installer did not install VB-CABLE' }
if (-not ($first -match 'Microphone sharing') -or -not ($first -match 'donationware')) { throw 'It does not say whose VB-CABLE is' }
Write-Host 'Again, with VB-CABLE there already'
$second = [Collections.Generic.List[string]]::new()
Pages $second
if (($second -match 'Microphone sharing') -or ($second -match 'donationware')) { throw 'It still offers VB-CABLE' }
