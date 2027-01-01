param(
    [Parameter(Mandatory=$true)][string]$Program,
    [Parameter(Mandatory=$true)][ValidateRange(1,500)][int]$Slot,
    [switch]$CheckOnly
)
# Windows accessibility bridge for the English Korg opsix Sound Librarian.
# No cursor coordinates, keyboard shortcuts, global sends or prompt dismissal.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Read-KorgNetwork {
    $devices = @(Get-PnpDevice -PresentOnly -InstanceId 'USB\VID_0944*' -ErrorAction SilentlyContinue |
        Where-Object { $_.Class -eq 'Net' -or $_.FriendlyName -match 'RNDIS|NCM' })
    if ($devices.Count -eq 0) { throw 'No Korg USB network interface. Check the USB cable and network driver.' }
    if ($devices.Count -ne 1) { throw 'Multiple Korg USB interfaces. Connect only the intended opsix.' }
    $dev=$devices[0]
    if ($dev.Status -ne 'OK') {
        throw "Korg $($dev.FriendlyName) error $([int]$dev.ConfigManagerErrorCode). For opsix 3+ use NCM and install Sound Librarian. Older firmware needs RNDIS."
    }
    return $dev.InstanceId
}

function Wait-KorgAction([scriptblock]$Query, [string]$Failure, [int]$Seconds=10) {
    $end=[DateTime]::UtcNow.AddSeconds($Seconds)
    do {
        try { $answer = & $Query; if ($answer) { return $answer } }
        catch [System.Windows.Automation.ElementNotAvailableException] {}
        Start-Sleep -Milliseconds 250
    } while ([DateTime]::UtcNow -lt $end)
    throw $Failure
}

function Get-KorgWindow {
    $instances=@(Get-Process -Name $script:appName -ErrorAction SilentlyContinue |
        Where-Object { $_.MainWindowHandle -ne 0 -and $_.Path -eq $script:exe })
    if ($instances.Count -gt 1) { throw 'Multiple Librarian windows. Cannot identify a single target.' }
    if ($instances.Count -eq 1) {
        $w=[System.Windows.Automation.AutomationElement]::FromHandle($instances[0].MainWindowHandle)
        if ($w.Current.Name -match 'opsix.*Librarian' -and $w.Current.IsEnabled) { return $w }
    }
}

function Get-KorgChildren($Parent,$Kind) {
    $test=[System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,$Kind)
    $Parent.FindAll([System.Windows.Automation.TreeScope]::Descendants,$test)
}

function Get-KorgRow($Window) {
    $rows=@(Get-KorgChildren $Window ([System.Windows.Automation.ControlType]::DataItem))
    $rows+=@(Get-KorgChildren $Window ([System.Windows.Automation.ControlType]::ListItem))
    $matchesForSlot=@(foreach ($row in $rows) {
        $label=$row.Current.Name
        if ($label -notmatch "^\s*0*$Slot(?:\s|[.,:|-]|$)") {
            $cells=@(Get-KorgChildren $row ([System.Windows.Automation.ControlType]::Text))
            if (!$cells.Count -or $cells[0].Current.Name -notmatch "^\s*0*$Slot\s*$") { continue }
        }
        $row
    })
    if ($matchesForSlot.Count -eq 1) { return $matchesForSlot[0] }
}

function Test-KorgSelection($Window,[bool]$VerifyName) {
    $r=Get-KorgRow $Window
    if (!$r) { return $false }
    $s=$r.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern)
    if (!$s.Current.IsSelected) { return $false }
    $container=$s.Current.SelectionContainer.GetCurrentPattern([System.Windows.Automation.SelectionPattern]::Pattern)
    if ($container.Current.GetSelection().Length -ne 1) { return $false }
    if (!$VerifyName) { return $true }
    $names=@($r.Current.Name)
    foreach ($cell in (Get-KorgChildren $r ([System.Windows.Automation.ControlType]::Text))) {
        $names+=$cell.Current.Name
    }
    $pattern='(?:^|[\s,:|])'+[regex]::Escape($script:title)+'(?:$|[\s,:|])'
    return [bool]($names -cmatch $pattern)
}

function Get-KorgMenu($Window,[string]$Label) {
    $items=@(Get-KorgChildren $Window ([System.Windows.Automation.ControlType]::MenuItem) |
        Where-Object { ($_.Current.Name.Split([char]9)[0] -replace '&','' -replace '\.+$','').Trim() -eq $Label -and $_.Current.IsEnabled })
    if ($items.Count -eq 1) { return $items[0] }
}

try {
    $network=Read-KorgNetwork
    if ($CheckOnly) { Write-Output 'USB network interface ready. No transfer requested.'; exit 0 }
    $file=Get-Item -LiteralPath $Program
    if ($file.Extension -ne '.op6program') { throw 'Expected a single .op6program.' }
    $script:title=$file.BaseName
    $candidates=@(Get-ChildItem -Path "$env:ProgramFiles\KORG" -Filter '*opsix*Librarian*.exe' -File -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -notmatch 'Installer|Uninstall|Setup' })
    if ($candidates.Count -ne 1) { throw 'Install Korg opsix Sound Librarian 1.3 in its default Windows folder.' }
    $script:exe=$candidates[0].FullName
    $script:appName=$candidates[0].BaseName
    $sig=Get-AuthenticodeSignature -LiteralPath $script:exe
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'KORG') { throw 'Could not verify the Korg Librarian signature.' }
    Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
    if (!(Get-Process -Name $script:appName -ErrorAction SilentlyContinue)) {
        Start-Process -FilePath $script:exe -WindowStyle Normal
    }
    $w=Wait-KorgAction { Get-KorgWindow } 'Librarian is not ready. Check for a startup prompt.' 16
    $r=Wait-KorgAction { Get-KorgRow $w } 'Cannot verify the numbered Librarian row using Windows accessibility. Stopped before loading.'
    $r.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    if (!(Test-KorgSelection $w $false)) { throw 'Could not select only the requested program slot.' }
    $menu=Get-KorgMenu $w 'Send/Receive'
    if (!$menu) { throw 'Cannot access the Send/Receive menu. No file loaded.' }
    $owner=$w.Current.ProcessId
    Start-Process -FilePath $script:exe -ArgumentList ('"'+$file.FullName+'"') -WindowStyle Normal
    $null=Wait-KorgAction {
        $window=Get-KorgWindow
        if ($window -and $window.Current.ProcessId -eq $owner) { Test-KorgSelection $window $true }
    } 'Could not verify the imported program in the chosen Librarian slot. No send requested.'
    if ((Read-KorgNetwork) -ne $network) { throw 'The USB device changed. Stopped.' }
    $menu=Get-KorgMenu $w 'Send/Receive'
    $menu.GetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern).Expand()
    $item=Wait-KorgAction { Get-KorgMenu $w 'Send Program' } 'Single-program transfer unavailable. Check the USB connection in Librarian.' 3
    if (!(Test-KorgSelection $w $true)) { throw 'The program selection changed. Stopped.' }
    $item.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
    Write-Output "Requested Send Program for $script:title in slot $Slot. Check the opsix for completion."
} catch {
    Write-Output ("Transfer stopped. "+$_.Exception.Message)
    exit 1
}
