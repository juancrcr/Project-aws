<#
.SYNOPSIS
  Memulihkan (restore) data item ke tabel Amazon DynamoDB 'equipment-loans' dari file backup JSON
  hasil 'aws dynamodb scan' di folder evidence/.
  Mendukung pemulihan melalui endpoint terautentikasi POST /loans/restore (LabRole, kompatibel penuh
  dengan batasan IAM voclabs di Cloud Foundations Sandbox) dengan fallback ke 'aws dynamodb put-item'.
#>

param(
    [string]$BackupPath = "",
    [string]$TableName = "equipment-loans",
    [string]$FunctionName = "equipment-loans-api",
    [string]$ApiName = "equipment-loans-http-api",
    [string]$Region = $(if ($env:AWS_DEFAULT_REGION) { $env:AWS_DEFAULT_REGION } else { "us-east-1" })
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$EvidenceDir = Join-Path $ProjectRoot "evidence"
$KeyFile = Join-Path $ProjectRoot ".api-key.local"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

if (-not $BackupPath) {
    $Candidates = Get-ChildItem -Path $EvidenceDir -Filter "dynamodb-backup-*.json" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending
    if (-not $Candidates) {
        throw "Tidak ditemukan file backup dynamodb-backup-*.json di $EvidenceDir"
    }
    $BackupPath = $Candidates[0].FullName
}

if (-not (Test-Path $BackupPath)) {
    throw "File backup tidak ditemukan: $BackupPath"
}

Write-Host "Membaca backup DynamoDB dari: $BackupPath" -ForegroundColor Cyan
$RawText = [System.IO.File]::ReadAllText($BackupPath).TrimStart([char]0xFEFF)
$Parsed = $RawText | ConvertFrom-Json
$Items = @($Parsed.Items)

if ($Items.Count -eq 0) {
    Write-Host "File backup tidak berisi item (Count = 0); tidak ada item yang dipulihkan." -ForegroundColor Yellow
    exit 0
}

# Utamakan restore lewat endpoint terautentikasi POST /loans/restore (berjalan dengan LabRole)
$ApiKey = ""
if ($env:EQUIPMENT_API_KEY) {
    $ApiKey = $env:EQUIPMENT_API_KEY.Trim()
} elseif (Test-Path $KeyFile) {
    $ApiKey = (Get-Content -Path $KeyFile -Raw).Trim()
}

$ErrorActionPreference = "Continue"
$InvokeUrl = ""
$ApiId = aws apigatewayv2 get-apis --region $Region --query "Items[?Name=='$ApiName'] | [0].ApiId" --output text 2>$null
if ($LASTEXITCODE -eq 0 -and $ApiId -and $ApiId -ne "None") {
    $InvokeUrl = aws apigatewayv2 get-api --api-id $ApiId --region $Region --query "ApiEndpoint" --output text
} else {
    $InvokeUrl = aws lambda get-function-url-config --function-name $FunctionName --region $Region --query "FunctionUrl" --output text 2>$null
}
$ErrorActionPreference = "Stop"

if ($InvokeUrl -and $InvokeUrl -ne "None" -and $ApiKey) {
    $InvokeUrl = $InvokeUrl.TrimEnd("/")
    $PayloadJson = @{ items = $Items } | ConvertTo-Json -Depth 12 -Compress
    $Res = Invoke-RestMethod `
        -Uri "$InvokeUrl/loans/restore" `
        -Method POST `
        -Headers @{ "X-API-Key" = $ApiKey } `
        -ContentType "application/json" `
        -Body $PayloadJson
    Write-Host "Berhasil memulihkan $($Res.restored_count) item melalui POST /loans/restore (LabRole)." -ForegroundColor Green
    exit 0
}

# Fallback langsung ke AWS CLI dynamodb put-item (bila dijalankan di akun dengan izin PutItem)
$TempFile = Join-Path ([System.IO.Path]::GetTempPath()) ("ddb-restore-item-" + [System.Guid]::NewGuid().ToString("N") + ".json")
$RestoredCount = 0

try {
    foreach ($Item in $Items) {
        $ItemJson = $Item | ConvertTo-Json -Depth 10 -Compress
        [System.IO.File]::WriteAllText($TempFile, $ItemJson, $Utf8NoBom)
        aws dynamodb put-item `
            --table-name $TableName `
            --item "file://$TempFile" `
            --region $Region | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw "aws dynamodb put-item gagal (kode keluar $LASTEXITCODE)."
        }
        $RestoredCount++
    }
} finally {
    if (Test-Path $TempFile) {
        Remove-Item -Force $TempFile -ErrorAction SilentlyContinue
    }
}

Write-Host "Berhasil memulihkan $RestoredCount item ke tabel DynamoDB '$TableName'." -ForegroundColor Green
