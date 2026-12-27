param([long]$WindowHandle)
# Runs only after the user presses the registered hotkey. Never changes the clipboard.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
function Read-Selection($element) {
    try {
        if ($element.Current.IsPassword) { return $null }
        $pattern = $null
        if (-not $element.TryGetCurrentPattern([Windows.Automation.TextPattern]::Pattern, [ref]$pattern)) { return $null }
        foreach ($range in $pattern.GetSelection()) {
            $selected = $range.GetText(1501)
            if (-not $selected.Trim()) { continue }
            $context = ''
            try {
                if ($selected.Length -le 100) {
                    $start = [Windows.Automation.Text.TextPatternRangeEndpoint]::Start
                    $end = [Windows.Automation.Text.TextPatternRangeEndpoint]::End
                    $unit = [Windows.Automation.Text.TextUnit]::Character
                    $before = $range.Clone()
                    $before.MoveEndpointByRange($end, $range, $start)
                    $null = $before.MoveEndpointByUnit($start, $unit, -650)
                    $after = $range.Clone()
                    $after.MoveEndpointByRange($start, $range, $end)
                    $null = $after.MoveEndpointByUnit($end, $unit, 650)
                    $context = $before.GetText(700) + [char]0 + $after.GetText(700)
                }
            } catch {}
            return @{text=$selected; context=$context}
        }
    } catch {}
    return $null
}
try {
    $root = [Windows.Automation.AutomationElement]::FromHandle([IntPtr]$WindowHandle)
    $focused = [Windows.Automation.AutomationElement]::FocusedElement
    if ($focused -and $focused.Current.IsPassword) { throw 'Protected field' }
    $found = $null
    if ($focused -and $focused.Current.ProcessId -eq $root.Current.ProcessId) {
        # A single WPS process can host multiple top-level document windows.
        $ancestor = $focused
        for ($i=0; $i -lt 64 -and $ancestor -and -not $ancestor.Equals($root); $i++) {
            $ancestor = [Windows.Automation.TreeWalker]::RawViewWalker.GetParent($ancestor)
        }
        if (-not $ancestor -or -not $ancestor.Equals($root)) { throw 'Focus changed' }
        $node = $focused
        for ($i=0; $i -lt 8 -and $node; $i++) {
            $found = Read-Selection $node
            if ($found) { break }
            if ($node.Equals($root)) { break }
            $node = [Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($node)
            if ($node -and $node.Current.ProcessId -ne $root.Current.ProcessId) { break }
        }
    }
    if (-not $found) {
        $condition = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::IsTextPatternAvailableProperty, $true)
        $nodes = $root.FindAll([Windows.Automation.TreeScope]::Descendants, $condition)
        for ($i=0; $i -lt [Math]::Min($nodes.Count, 60); $i++) {
            if ($nodes[$i].Current.IsOffscreen) { continue }
            $found = Read-Selection $nodes[$i]
            if ($found) {
                # This control is visible but may hold an old, unfocused selection.
                $found['review'] = $true
                break
            }
        }
    }
    if (-not $found) { $found = @{text=''; context=''} }
    $found | ConvertTo-Json -Compress
} catch {
    '{"text":"","context":""}'
}
