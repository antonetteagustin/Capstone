$c = Get-Content "c:\Users\82XM011NPH\Downloads\June 5\templates\admin_settings.html"
$stack = 0
$lineNum = 1
foreach ($line in $c) {
    $open = ([regex]::Matches($line, '(?i)<div\b[^>]*>')).Count
    $close = ([regex]::Matches($line, '(?i)</div>')).Count
    $stack = $stack + $open - $close
    if ($stack -lt 0) {
        Write-Host "Unmatched </div> at line $lineNum! Stack: $stack"
        $stack = 0
    }
    $lineNum++
}
Write-Host "Final Stack: $stack"
