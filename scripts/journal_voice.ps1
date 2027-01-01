param(
    [Parameter(Mandatory = $true)][string]$Source,
    [Parameter(Mandatory = $true)][string]$Destination
)
$ErrorActionPreference = 'Stop'
$voice = New-Object -ComObject SAPI.SpVoice
$tokens = $voice.GetVoices('Language=404')
if ($tokens.Count -lt 1) { throw 'No local Taiwan Mandarin SAPI voice is installed.' }
$voice.Voice = $tokens.Item(0)
$stream = New-Object -ComObject SAPI.SpFileStream
try {
    $stream.Open($Destination, 3, $false)
    $voice.AudioOutputStream = $stream
    $voice.Speak([IO.File]::ReadAllText($Source), 16) | Out-Null
}
finally {
    $stream.Close()
}
