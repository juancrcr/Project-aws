# Scripts — Deployment, Evaluation, Recovery, & Cleanup

Lingkungan **AWS Academy Cloud Foundations Sandbox (Learner Lab)** mereset resource sekitar setiap 3–4 jam. Seluruh siklus hidup infrastruktur—mulai dari provisi, pengujian evaluasi 4 fase, pemulihan backup (*disaster recovery*), hingga pembersihan resource berbayar (*cleanup*)—diotomatisasi melalui skrip di folder ini.

| Script | Fungsi |
|---|---|
| `setup-aws.ps1` | **Deployment (PowerShell):** Membangkitkan session `X-API-Key` lokal (`.api-key.local`, tidak masuk Git), membuat/memperbarui tabel DynamoDB `equipment-loans`, men-deploy Lambda `equipment-loans-api` (`LabRole`), mengaktifkan Function URL (fallback otomatis dari API Gateway), dan memverifikasi `/health`. |
| `setup-aws.sh` | **Deployment (Bash / CloudShell / Git Bash):** Perilaku identik dengan `setup-aws.ps1`. |
| `evaluate-week14.ps1` | **Evaluasi Akhir 4 Fase (PowerShell):** Menjalankan uji **Fungsionalitas & Web UI**, **Keamanan (`401`/`400` & scan kredensial)**, **Persistensi Data (lintas recycle kontainer Lambda)**, serta **Failure & Recovery (simulasi gangguan DB `503`/`500` + hapus & restore backup)**, lalu menyimpan laporan ke `evidence/week14-evaluation-*.txt`. |
| `restore-dynamodb.ps1` | **Disaster Recovery (PowerShell):** Memulihkan seluruh item dari file backup `evidence/dynamodb-backup-*.json` ke tabel DynamoDB `equipment-loans`. |
| `save-evidence.ps1` | **Uji Cepat CRUD (PowerShell):** Menjalankan siklus `/health` + CRUD dasar dengan `X-API-Key` dan menyimpan backup JSON tabel DynamoDB. |
| `cleanup-aws.ps1` | **Cleanup Resource (PowerShell):** Menghapus API Gateway (jika ada), Function URL, Lambda, tabel DynamoDB, dan CloudWatch Log Group, lalu menyimpan bukti verifikasi ke `evidence/cleanup-verification-*.txt`. |
| `cleanup-aws.sh` | **Cleanup Resource (Bash):** Perilaku identik dengan `cleanup-aws.ps1`. |

## Prasyarat
- AWS CLI v2 terpasang.
- Sesi Learner Lab berstatus aktif (indikator hijau) dan kredensial sementara dari menu **AWS Details** sudah diset di sesi terminal:
  `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` (region `us-east-1`).

## Urutan Eksekusi Lengkap (Week 14 Final Submission)
```powershell
# 1. Deploy seluruh infrastruktur + Web UI + Session API Key
.\scripts\setup-aws.ps1

# 2. Jalankan evaluasi otomatis 4 fase (CRUD, Security, Persistence, Failure & Recovery)
.\scripts\evaluate-week14.ps1

# 3. (Opsional) Pulihkan data contoh dari backup untuk keperluan rekaman Video Demo
.\scripts\restore-dynamodb.ps1

# 4. Setelah selesai mengambil screenshot & merekam Video Demo, bersihkan seluruh resource berbayar
.\scripts\cleanup-aws.ps1
```
