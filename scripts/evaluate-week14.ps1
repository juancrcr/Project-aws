<#
.SYNOPSIS
  Menjalankan rangkaian evaluasi akhir Week 14 secara end-to-end terhadap AWS Learner Lab aktif:
    Fase 1 - Application Functionality & Web UI (GET /, OPTIONS, CRUD lengkap, Filter ?status=...)
    Fase 2 - Security & Credential Hygiene (401 tanpa/salah X-API-Key, 400 input buruk, scan repo 0 key)
    Fase 3 - Data Persistence Test (verifikasi data bertahan lintas recycle/cold-start kontainer Lambda)
    Fase 4 - Failure & Recovery Test (4A: simulasi gangguan DB 503/500 -> recovery 200; 4B: kehilangan data -> restore backup)
  Seluruh bukti log disimpan ke evidence/week14-evaluation-<timestamp>.txt (tanpa membocorkan secret).
#>

$ErrorActionPreference = "Stop"

$Region = if ($env:AWS_DEFAULT_REGION) { $env:AWS_DEFAULT_REGION } else { "us-east-1" }
$TableName = "equipment-loans"
$FunctionName = "equipment-loans-api"
$ApiName = "equipment-loans-http-api"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$EvidenceDir = Join-Path $ProjectRoot "evidence"
$KeyFile = Join-Path $ProjectRoot ".api-key.local"
$RestoreScript = Join-Path $PSScriptRoot "restore-dynamodb.ps1"
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null

$ApiKey = ""
if ($env:EQUIPMENT_API_KEY) {
    $ApiKey = $env:EQUIPMENT_API_KEY.Trim()
} elseif (Test-Path $KeyFile) {
    $ApiKey = (Get-Content -Path $KeyFile -Raw).Trim()
}
if (-not $ApiKey) {
    throw "Session API Key tidak ditemukan di .api-key.local atau env EQUIPMENT_API_KEY. Jalankan .\scripts\setup-aws.ps1 terlebih dahulu."
}
$MaskedKey = if ($ApiKey.Length -gt 8) { $ApiKey.Substring(0, 4) + "****" + $ApiKey.Substring($ApiKey.Length - 4) } else { "****" }

$ErrorActionPreference = "Continue"
$InvokeUrl = ""
$ApiId = aws apigatewayv2 get-apis --region $Region --query "Items[?Name=='$ApiName'] | [0].ApiId" --output text 2>$null
if ($LASTEXITCODE -eq 0 -and $ApiId -and $ApiId -ne "None") {
    $InvokeUrl = aws apigatewayv2 get-api --api-id $ApiId --region $Region --query "ApiEndpoint" --output text
} else {
    $InvokeUrl = aws lambda get-function-url-config --function-name $FunctionName --region $Region --query "FunctionUrl" --output text 2>$null
}
$ErrorActionPreference = "Stop"

if (-not $InvokeUrl -or $InvokeUrl -eq "None") {
    throw "Endpoint publik tidak ditemukan. Jalankan .\scripts\setup-aws.ps1 terlebih dahulu."
}
$InvokeUrl = $InvokeUrl.TrimEnd("/")

$ReportFile = Join-Path $EvidenceDir "week14-evaluation-$Timestamp.txt"
$BackupFile = Join-Path $EvidenceDir "dynamodb-backup-$Timestamp.json"

$Log = New-Object System.Collections.Generic.List[string]
$PassCount = 0
$FailCount = 0

function Write-Section($Title) {
    $Line = ("=" * 76)
    $script:Log.Add("")
    $script:Log.Add($Line)
    $script:Log.Add($Title)
    $script:Log.Add($Line)
    Write-Host "`n$Title" -ForegroundColor Cyan
}

function Invoke-ApiRaw($Method, $Path, $BodyObj = $null, $Headers = @{}) {
    $Uri = "$InvokeUrl$Path"
    $ReqParams = @{
        Uri             = $Uri
        Method          = $Method
        Headers         = $Headers
        UseBasicParsing = $true
    }
    if ($null -ne $BodyObj) {
        $ReqParams["Body"] = ($BodyObj | ConvertTo-Json -Depth 6 -Compress)
        $ReqParams["ContentType"] = "application/json"
    }
    try {
        $Resp = Invoke-WebRequest @ReqParams
        $Code = [int]$Resp.StatusCode
        $Content = [string]$Resp.Content
        $Parsed = $null
        if ($Content -and $Resp.Headers["Content-Type"] -match "application/json") {
            try { $Parsed = $Content | ConvertFrom-Json } catch {}
        }
        return [PSCustomObject]@{ StatusCode = $Code; RawBody = $Content; Json = $Parsed; Headers = $Resp.Headers }
    } catch {
        $Code = 0
        if ($_.Exception.Response) {
            $Code = [int]$_.Exception.Response.StatusCode
        }
        $ErrText = ""
        if ($_.ErrorDetails -and $_.ErrorDetails.Message) {
            $ErrText = $_.ErrorDetails.Message
        } elseif ($_.Exception.Response) {
            try {
                $Reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
                $ErrText = $Reader.ReadToEnd()
                $Reader.Close()
            } catch {}
        }
        if (-not $ErrText) { $ErrText = $_.Exception.Message }
        $ParsedErr = $null
        try { $ParsedErr = $ErrText | ConvertFrom-Json } catch {}
        return [PSCustomObject]@{ StatusCode = $Code; RawBody = $ErrText; Json = $ParsedErr; Headers = @{} }
    }
}

function Assert-Test($Label, [bool]$Condition, $DetailText) {
    if ($Condition) {
        $script:PassCount++
        $StatusTag = "[PASS]"
        Write-Host "  $StatusTag $Label" -ForegroundColor Green
    } else {
        $script:FailCount++
        $StatusTag = "[FAIL]"
        Write-Host "  $StatusTag $Label" -ForegroundColor Red
    }
    $script:Log.Add("$StatusTag $Label")
    if ($DetailText) {
        $script:Log.Add("       $DetailText")
    }
}

$AccountId = aws sts get-caller-identity --query "Account" --output text
$Log.Add("=== WEEK 14 FINAL EVALUATION EVIDENCE ($Timestamp) ===")
$Log.Add("AWS Account ID : $AccountId")
$Log.Add("Region         : $Region")
$Log.Add("Invoke URL     : $InvokeUrl")
$Log.Add("Lambda Name    : $FunctionName")
$Log.Add("DynamoDB Table : $TableName")
$Log.Add("X-API-Key      : $MaskedKey (masked)")

# =========================================================================
# FASE 1: APPLICATION FUNCTIONALITY & WEB UI
# =========================================================================
Write-Section "FASE 1: UJI FUNGSIONALITAS APLIKASI & WEB UI (CRUD + FILTER + CORS)"

$UiRes = Invoke-ApiRaw "GET" "/"
Assert-Test "1.1 Web UI Dashboard (GET /)" ($UiRes.StatusCode -eq 200 -and $UiRes.RawBody -match "Equipment Loans Serverless Portal") `
    "HTTP $($UiRes.StatusCode) | Content-Length: $($UiRes.RawBody.Length) bytes | X-Content-Type-Options: $($UiRes.Headers['X-Content-Type-Options'])"

$OptRes = Invoke-ApiRaw "OPTIONS" "/loans"
Assert-Test "1.2 CORS Preflight (OPTIONS /loans)" ($OptRes.StatusCode -eq 204) `
    "HTTP $($OptRes.StatusCode) | Allow-Headers: $($OptRes.Headers['Access-Control-Allow-Headers'])"

$HealthRes = Invoke-ApiRaw "GET" "/health"
Assert-Test "1.3 Health Check & DynamoDB Active (GET /health)" ($HealthRes.StatusCode -eq 200 -and $HealthRes.Json.table_status -eq "ACTIVE") `
    "HTTP $($HealthRes.StatusCode) | $($HealthRes.RawBody)"

$AuthHeader = @{ "X-API-Key" = $ApiKey }

$Create1 = Invoke-ApiRaw "POST" "/loans" @{
    borrower_name  = "Budi Santoso"
    borrower_id    = "220123456"
    equipment_name = "Oscilloscope Rigol DS1054Z"
    quantity       = 1
    due_date       = "2026-12-20"
} $AuthHeader
$PersistentLoanId = if ($Create1.Json -and $Create1.Json.item) { $Create1.Json.item.loan_id } else { "" }
Assert-Test "1.4 Create Item Persistensi (POST /loans)" ($Create1.StatusCode -eq 201 -and [bool]$PersistentLoanId) `
    "HTTP $($Create1.StatusCode) | loan_id=$PersistentLoanId | status=$($Create1.Json.item.status)"

$Create2 = Invoke-ApiRaw "POST" "/loans" @{
    borrower_name  = "Siti Aminah"
    borrower_id    = "240544528"
    equipment_name = "Digital Multimeter Fluke 117"
    quantity       = 2
    due_date       = "2026-12-22"
} $AuthHeader
$TempLoanId = if ($Create2.Json -and $Create2.Json.item) { $Create2.Json.item.loan_id } else { "" }
Assert-Test "1.5 Create Item Siklus CRUD (POST /loans)" ($Create2.StatusCode -eq 201 -and [bool]$TempLoanId) `
    "HTTP $($Create2.StatusCode) | loan_id=$TempLoanId"

$ListRes = Invoke-ApiRaw "GET" "/loans"
Assert-Test "1.6 Read List & KPI Summary (GET /loans)" ($ListRes.StatusCode -eq 200 -and $ListRes.Json.count -ge 2) `
    "HTTP $($ListRes.StatusCode) | count=$($ListRes.Json.count) | summary=$($ListRes.Json.summary | ConvertTo-Json -Compress)"

$DetailRes = Invoke-ApiRaw "GET" "/loans/$TempLoanId"
Assert-Test "1.7 Read Detail by ID (GET /loans/$TempLoanId)" ($DetailRes.StatusCode -eq 200 -and $DetailRes.Json.item.loan_id -eq $TempLoanId) `
    "HTTP $($DetailRes.StatusCode) | equipment=$($DetailRes.Json.item.equipment_name)"

$UpdateRes = Invoke-ApiRaw "PUT" "/loans/$TempLoanId" @{ status = "RETURNED" } $AuthHeader
Assert-Test "1.8 Update Status ke RETURNED (PUT /loans/$TempLoanId)" ($UpdateRes.StatusCode -eq 200 -and $UpdateRes.Json.item.status -eq "RETURNED" -and [bool]$UpdateRes.Json.item.returned_at) `
    "HTTP $($UpdateRes.StatusCode) | status=$($UpdateRes.Json.item.status) | returned_at=$($UpdateRes.Json.item.returned_at)"

$FilterRes = Invoke-ApiRaw "GET" "/loans?status=BORROWED"
Assert-Test "1.9 Filter Query Status (GET /loans?status=BORROWED)" ($FilterRes.StatusCode -eq 200 -and $FilterRes.Json.count -ge 1) `
    "HTTP $($FilterRes.StatusCode) | borrowed_count=$($FilterRes.Json.count)"

$DeleteRes = Invoke-ApiRaw "DELETE" "/loans/$TempLoanId" $null $AuthHeader
$AfterDelRes = Invoke-ApiRaw "GET" "/loans/$TempLoanId"
Assert-Test "1.10 Delete & Verifikasi 404 (DELETE + GET /loans/$TempLoanId)" ($DeleteRes.StatusCode -eq 200 -and $AfterDelRes.StatusCode -eq 404) `
    "DELETE HTTP $($DeleteRes.StatusCode) -> GET HTTP $($AfterDelRes.StatusCode) ($($AfterDelRes.RawBody))"

# =========================================================================
# FASE 2: SECURITY & CREDENTIAL HYGIENE TEST
# =========================================================================
Write-Section "FASE 2: UJI KEAMANAN (X-API-KEY AUTH, INPUT VALIDATION, & CREDENTIAL SCAN)"

$NoKeyRes = Invoke-ApiRaw "POST" "/loans" @{
    borrower_name  = "Attacker Tanpa Key"
    borrower_id    = "000"
    equipment_name = "Server Rack"
    quantity       = 1
    due_date       = "2026-12-30"
} @{}
Assert-Test "2.1 Tolak POST Tanpa X-API-Key (HTTP 401)" ($NoKeyRes.StatusCode -eq 401) `
    "HTTP $($NoKeyRes.StatusCode) | $($NoKeyRes.RawBody)"

$WrongKeyRes = Invoke-ApiRaw "POST" "/loans" @{
    borrower_name  = "Attacker Key Salah"
    borrower_id    = "000"
    equipment_name = "Server Rack"
    quantity       = 1
    due_date       = "2026-12-30"
} @{ "X-API-Key" = "invalid- forged-key-999" }
Assert-Test "2.2 Tolak POST dengan X-API-Key Salah (HTTP 401)" ($WrongKeyRes.StatusCode -eq 401) `
    "HTTP $($WrongKeyRes.StatusCode) | $($WrongKeyRes.RawBody)"

$UnauthDelRes = Invoke-ApiRaw "DELETE" "/loans/$PersistentLoanId" $null @{}
$VerifyStillExists = Invoke-ApiRaw "GET" "/loans/$PersistentLoanId"
Assert-Test "2.3 Tolak DELETE Tanpa X-API-Key & Data Tetap Aman" ($UnauthDelRes.StatusCode -eq 401 -and $VerifyStillExists.StatusCode -eq 200) `
    "DELETE HTTP $($UnauthDelRes.StatusCode) | Verify GET HTTP $($VerifyStillExists.StatusCode)"

$BadInputRes = Invoke-ApiRaw "POST" "/loans" @{
    borrower_name  = "Uji Input Buruk"
    borrower_id    = "999"
    equipment_name = "Multimeter"
    quantity       = -5
    due_date       = "2026-99-99"
} $AuthHeader
Assert-Test "2.4 Validasi Input Ketat Menolak Payload Tidak Valid (HTTP 400)" ($BadInputRes.StatusCode -eq 400) `
    "HTTP $($BadInputRes.StatusCode) | $($BadInputRes.RawBody)"

$LeakedKeys = Get-ChildItem -Recurse -File $ProjectRoot -Exclude "*.png","*.jpg","*.pdf","*.docx","*.zip","*.pyc",".api-key.local" |
    Where-Object { $_.FullName -notmatch '\\\.git\\' } |
    Select-String -Pattern "(AKIA|ASIA)[A-Z0-9]{16}"
Assert-Test "2.5 Pemindaian Kredensial AWS Statis di Repositori (0 Leaked Keys)" ($null -eq $LeakedKeys -or @($LeakedKeys).Count -eq 0) `
    "Ditemukan $(@($LeakedKeys).Count) kredensial AWS statis pada file sumber/skrip/dokumen."

# =========================================================================
# FASE 3: DATA PERSISTENCE TEST (STATELESS COMPUTE RECYCLE)
# =========================================================================
Write-Section "FASE 3: UJI PERSISTENSI DATA (LINTAS RECYCLE / COLD-START KONTAINER LAMBDA)"

$BeforeRecycle = Invoke-ApiRaw "GET" "/loans/$PersistentLoanId"
$RecycleStamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
aws lambda update-function-configuration `
    --function-name $FunctionName `
    --description "Equipment Loans API - Persistence Recycle Test $RecycleStamp" `
    --region $Region | Out-Null
aws lambda wait function-updated-v2 --function-name $FunctionName --region $Region
Start-Sleep -Seconds 2
$AfterRecycle = Invoke-ApiRaw "GET" "/loans/$PersistentLoanId"

$PersistenceOk = (
    $BeforeRecycle.StatusCode -eq 200 -and
    $AfterRecycle.StatusCode -eq 200 -and
    $BeforeRecycle.Json.item.loan_id -eq $AfterRecycle.Json.item.loan_id -and
    $BeforeRecycle.Json.item.borrowed_at -eq $AfterRecycle.Json.item.borrowed_at
)
Assert-Test "3.1 Persistensi Data di DynamoDB Setelah Recycle Kontainer Lambda" $PersistenceOk `
    "loan_id=$PersistentLoanId | borrowed_at sebelum=$($BeforeRecycle.Json.item.borrowed_at) | sesudah=$($AfterRecycle.Json.item.borrowed_at)"

# =========================================================================
# FASE 4: FAILURE & RECOVERY TEST (2 SKENARIO)
# =========================================================================
Write-Section "FASE 4: UJI KEGAGALAN & PEMULIHAN SISTEM (FAILURE & RECOVERY)"

# Skenario 4A: Simulasi Gangguan Konfigurasi/Tabel DynamoDB & Auto-Recovery
$FaultHealth = $null
$FaultLoans = $null
try {
    aws lambda update-function-configuration `
        --function-name $FunctionName `
        --environment "Variables={TABLE_NAME=${TableName}-missing-fault-sim,AUTO_CREATE_TABLE=false,API_KEY=$ApiKey}" `
        --region $Region | Out-Null
    aws lambda wait function-updated-v2 --function-name $FunctionName --region $Region
    Start-Sleep -Seconds 2

    $FaultHealth = Invoke-ApiRaw "GET" "/health"
    $FaultLoans = Invoke-ApiRaw "GET" "/loans"
} finally {
    aws lambda update-function-configuration `
        --function-name $FunctionName `
        --environment "Variables={TABLE_NAME=$TableName,AUTO_CREATE_TABLE=true,API_KEY=$ApiKey}" `
        --region $Region | Out-Null
    aws lambda wait function-updated-v2 --function-name $FunctionName --region $Region
    Start-Sleep -Seconds 2
}
$RecoveredHealth = Invoke-ApiRaw "GET" "/health"

Assert-Test "4.1a Graceful Failure Saat Tabel DynamoDB Tidak Tersedia (HTTP 503 & 500)" ($FaultHealth.StatusCode -eq 503 -and $FaultLoans.StatusCode -eq 500) `
    "/health -> HTTP $($FaultHealth.StatusCode) ($($FaultHealth.Json.status)) | /loans -> HTTP $($FaultLoans.StatusCode) ($($FaultLoans.Json.error))"

Assert-Test "4.1b Pemulihan Layanan Konfigurasi Tabel (Recovery -> HTTP 200 ACTIVE)" ($RecoveredHealth.StatusCode -eq 200 -and $RecoveredHealth.Json.table_status -eq "ACTIVE") `
    "/health pasca-recovery -> HTTP $($RecoveredHealth.StatusCode) ($($RecoveredHealth.RawBody))"

# Skenario 4B: Backup JSON, Simulasi Kehilangan Data, & Restore Otomatis
$ScanJson = (aws dynamodb scan --table-name $TableName --region $Region --output json) -join [Environment]::NewLine
[System.IO.File]::WriteAllText($BackupFile, $ScanJson, $Utf8NoBom)

$DelSim = Invoke-ApiRaw "DELETE" "/loans/$PersistentLoanId" $null $AuthHeader
$MissingCheck = Invoke-ApiRaw "GET" "/loans/$PersistentLoanId"

& $RestoreScript -BackupPath $BackupFile -TableName $TableName -Region $Region | Out-Null
$RestoredCheck = Invoke-ApiRaw "GET" "/loans/$PersistentLoanId"

Assert-Test "4.2 Disaster Recovery: Hapus Data -> Restore dari Backup JSON DynamoDB" ($DelSim.StatusCode -eq 200 -and $MissingCheck.StatusCode -eq 404 -and $RestoredCheck.StatusCode -eq 200 -and $RestoredCheck.Json.item.loan_id -eq $PersistentLoanId) `
    "Setelah hapus: HTTP $($MissingCheck.StatusCode) | Setelah restore backup: HTTP $($RestoredCheck.StatusCode) (loan_id=$($RestoredCheck.Json.item.loan_id) pulih utuh)"

# =========================================================================
# RINGKASAN AKHIR
# =========================================================================
Write-Section "RINGKASAN HASIL EVALUASI WEEK 14"
$TotalTests = $PassCount + $FailCount
$SummaryLine = "Total Skenario: $TotalTests | PASS: $PassCount | FAIL: $FailCount"
$Log.Add($SummaryLine)

[System.IO.File]::WriteAllText($ReportFile, ($Log -join [Environment]::NewLine), $Utf8NoBom)

Write-Host $SummaryLine -ForegroundColor $(if ($FailCount -eq 0) { "Green" } else { "Yellow" })
Write-Host "Laporan evaluasi tersimpan di : $ReportFile" -ForegroundColor Green
Write-Host "Backup DynamoDB tersimpan di  : $BackupFile" -ForegroundColor Green
