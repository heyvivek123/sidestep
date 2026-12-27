# Click through the installer as a person does, with VB-CABLE ticked, and look at every page. Run by build.yml.
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms
Add-Type -Namespace Win -Name Api -MemberDefinition '[DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr w, uint m, IntPtr a, IntPtr b); [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr w, uint m, IntPtr a, IntPtr b);'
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
    $window = $setup.MainWindowHandle
    if ($window -eq 0) { continue }
    $all = [Windows.Automation.AutomationElement]::FromHandle($window).FindAll('Descendants', [Windows.Automation.Condition]::TrueCondition)
    $shown = $all | Where-Object { -not $_.Current.IsOffscreen -and $_.Current.Name }
    $text = ($shown | ForEach-Object { $_.Current.Name }) -join ' | '
    if ($text -ne $last) { Write-Host "PAGE: $text"; $last = $text; $seen.Add($text) }
    # How many parts there are to choose from: the names in that list cannot be read from here.
    $list = $all | Where-Object { $_.Current.AutomationId -eq '1032' } | Select-Object -First 1
    if ($list) { $parts = "PARTS $([Win.Api]::SendMessage([IntPtr]$list.Current.NativeWindowHandle, 0x1105, 0, 0))"; Write-Host $parts; $seen.Add($parts) }
    $run = $shown | Where-Object { $_.Current.Name -match '^&?Run Rybbon' } | Select-Object -First 1
    if ($run) { [Win.Api]::SendMessage([IntPtr]$run.Current.NativeWindowHandle, 0xF1, 0, 0) | Out-Null }
    $next = $shown | Where-Object { $_.Current.Name -match '^&?(Next|Install|Finish)' -and $_.Current.IsEnabled -and $_.Current.AutomationId -eq '1' } | Select-Object -First 1
    # What Windows tells a dialog when its main button is clicked. It works without being the window in front.
    if ($next) { [Win.Api]::PostMessage($window, 0x111, 1, [IntPtr]$next.Current.NativeWindowHandle) | Out-Null }
  }
  if (-not $setup.HasExited) { $setup.Kill(); throw 'The installer did not get to its end' }
}

if (Test-Path $cable) { throw 'VB-CABLE was here before' }
$first = [Collections.Generic.List[string]]::new()
Pages $first
if (-not (Test-Path $cable)) { throw 'The installer did not install VB-CABLE' }
if (-not ($first -match 'PARTS 2') -or -not ($first -match 'donationware')) { throw 'It does not say whose VB-CABLE is' }
Write-Host 'Again, with VB-CABLE there already'
$second = [Collections.Generic.List[string]]::new()
Pages $second
if (-not ($second -match 'PARTS 1') -or ($second -match 'donationware')) { throw "It still offers VB-CABLE: $second" }
