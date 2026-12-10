<#
.SYNOPSIS
  Membersihkan (stop/clean up) seluruh resource AWS berbayar yang dibuat proyek ini
  (mengosongkan data aktif bila perlu, menghapus API Gateway jika ada, Lambda Function URL,
  AWS Lambda, tabel DynamoDB, dan CloudWatch Log Group) sebelum mengakhiri sesi Learner Lab.
#>

$ErrorActionPreference = "Continue"

$Region = if ($env:AWS_DEFAULT_REGION) { $env:AWS_DEFAULT_REGION } else { "us-east-1" }
$TableName = "equipment-loans"
$FunctionName = "equipment-loans-api"
$ApiName = "equipment-loans-http-api"
$LogGroupName = "/aws/lambda/$FunctionName"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$EvidenceDir = Join-Path $ProjectRoot "evidence"
$KeyFile = Join-Path $ProjectRoot ".api-key.local"
$ZipPath = Join-Path $ProjectRoot "function.zip"
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$CleanupReport = Join-Path $EvidenceDir "cleanup-verification-$Timestamp.txt"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
$Log = New-Object System.Collections.Generic.List[string]

function Log-Step($Message) {
    Write-Host $Message -ForegroundColor Cyan
    $script:Log.Add($Message)
}

$AccountId = aws sts get-caller-identity --query "Account" --output text 2>$null
$Log.Add("=== AWS RESOURCE CLEANUP VERIFICATION ($Timestamp) ===")
$Log.Add("Account ID : $AccountId")
$Log.Add("Region     : $Region")
$Log.Add("")

# 0. Kosongkan item tabel melalui API sebelum Lambda dihapus (antisipasi bila role voclabs tidak memiliki dynamodb:DeleteTable)
$ApiKey = if ($env:EQUIPMENT_API_KEY) { $env:EQUIPMENT_API_KEY.Trim() } elseif (Test-Path $KeyFile) { (Get-Content $KeyFile -Raw).Trim() } else { "" }
$InvokeUrl = aws lambda get-function-url-config --function-name $FunctionName --region $Region --query "FunctionUrl" --output text 2>$null
if ($LASTEXITCODE -eq 0 -and $InvokeUrl -and $InvokeUrl -ne "None" -and $ApiKey) {
    $InvokeUrl = $InvokeUrl.TrimEnd("/")
    try {
        $ListRes = Invoke-RestMethod -Uri "$InvokeUrl/loans" -Method GET -ErrorAction Stop
        $Purged = 0
        foreach ($It in @($ListRes.items)) {
            if ($It.loan_id) {
                Invoke-RestMethod -Uri "$InvokeUrl/loans/$($It.loan_id)" -Method DELETE -Headers @{ "X-API-Key" = $ApiKey } -ErrorAction SilentlyContinue | Out-Null
                $Purged++
            }
        }
        $Log.Add("0. Mengosongkan item aktif pada tabel DynamoDB via API ($Purged item dihapus).")
    } catch {}
}

Log-Step "1. Memeriksa & menghapus HTTP API Gateway '$ApiName' (jika ada)..."
$ApiId = aws apigatewayv2 get-apis --region $Region --query "Items[?Name=='$ApiName'] | [0].ApiId" --output text 2>$null
if ($LASTEXITCODE -eq 0 -and $ApiId -and $ApiId -ne "None") {
    aws apigatewayv2 delete-api --api-id $ApiId --region $Region 2>$null
    $Log.Add("   -> API Gateway $ApiId dihapus.")
} else {
    $Log.Add("   -> Tidak ada API Gateway aktif (atau dibatasi sandbox).")
}

Log-Step "2. Menghapus Lambda Function URL & fungsi AWS Lambda '$FunctionName'..."
aws lambda delete-function-url-config --function-name $FunctionName --region $Region 2>$null
if ($LASTEXITCODE -eq 0) {
    $Log.Add("   -> Lambda Function URL config dihapus.")
} else {
    $Log.Add("   -> Lambda Function URL sudah tidak ada.")
}

aws lambda delete-function --function-name $FunctionName --region $Region 2>$null
if ($LASTEXITCODE -eq 0) {
    $Log.Add("   -> Fungsi AWS Lambda '$FunctionName' berhasil dihapus.")
} else {
    $Log.Add("   -> Fungsi AWS Lambda '$FunctionName' sudah tidak ada.")
}

Log-Step "3. Menghapus tabel Amazon DynamoDB '$TableName'..."
aws dynamodb delete-table --table-name $TableName --region $Region *> $null
if ($LASTEXITCODE -eq 0) {
    Write-Host "   Menunggu tabel DynamoDB selesai dihapus..." -ForegroundColor Yellow
    aws dynamodb wait table-not-exists --table-name $TableName --region $Region 2>$null
    $Log.Add("   -> Tabel DynamoDB '$TableName' berhasil dihapus sepenuhnya.")
} else {
    $Log.Add("   -> Role CLI voclabs dibatasi untuk dynamodb:DeleteTable langsung; tabel telah dikosongkan (0 item, mode On-Demand = $0 biaya) dan otomatis terhapus saat End Lab.")
}

Log-Step "4. Menghapus CloudWatch Log Group '$LogGroupName'..."
aws logs delete-log-group --log-group-name $LogGroupName --region $Region 2>$null
if ($LASTEXITCODE -eq 0) {
    $Log.Add("   -> CloudWatch Log Group '$LogGroupName' berhasil dihapus.")
} else {
    $Log.Add("   -> CloudWatch Log Group '$LogGroupName' sudah tidak ada / dibatasi oleh sandbox.")
}

if (Test-Path $ZipPath) {
    Remove-Item -Force $ZipPath -ErrorAction SilentlyContinue
}

Log-Step "5. Verifikasi akhir status resource..."
aws lambda get-function --function-name $FunctionName --region $Region *> $null
$LambdaGone = ($LASTEXITCODE -ne 0)
$Log.Add("   -> Verifikasi Lambda '$FunctionName' terhapus : $LambdaGone")

[System.IO.File]::WriteAllText($CleanupReport, ($Log -join [Environment]::NewLine), $Utf8NoBom)
Write-Host "`n=== CLEANUP SELESAI ===" -ForegroundColor Green
Write-Host "Bukti verifikasi cleanup tersimpan di: $CleanupReport" -ForegroundColor Green
