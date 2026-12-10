# Scripts

Sesi AWS Learner Lab mereset resource setiap sekitar 3 sampai 4 jam, sehingga pembuatan infrastruktur, pengujian evaluasi, pemulihan backup, dan pembersihan resource dijalankan menggunakan skrip di folder ini.

| Script | Fungsi |
|---|---|
| `setup-aws.ps1` | Membuat token `X-API-Key` lokal di `.api-key.local`, men-deploy Lambda `equipment-loans-api` dengan `LabRole`, mengaktifkan Function URL, dan menguji `/health`. |
| `setup-aws.sh` | Versi Bash untuk Linux, Git Bash, atau AWS CloudShell dengan alur yang sama. |
| `evaluate-week14.ps1` | Menjalankan 19 pengujian live untuk fungsionalitas CRUD, Web UI, keamanan `X-API-Key`, persistensi data, serta skenario kegagalan dan pemulihan, lalu menyimpan log ke `evidence/`. |
| `restore-dynamodb.ps1` | Memulihkan item peminjaman dari file `evidence/dynamodb-backup-*.json` ke tabel DynamoDB `equipment-loans`. |
| `save-evidence.ps1` | Menjalankan uji cepat `/health` dan siklus CRUD dasar beserta pencadangan tabel DynamoDB. |
| `cleanup-aws.ps1` | Mengosongkan item aktif, menghapus Function URL, fungsi Lambda, tabel DynamoDB, dan grup log CloudWatch. |
| `cleanup-aws.sh` | Versi Bash untuk pembersihan resource AWS. |

## Prasyarat
- AWS CLI terpasang.
- Kredensial sesi aktif dari menu **AWS Details** sudah diset di terminal: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, dan `AWS_SESSION_TOKEN` pada region `us-east-1`.

## Urutan Pemakaian
```powershell
.\scripts\setup-aws.ps1
.\scripts\evaluate-week14.ps1
.\scripts\cleanup-aws.ps1
```
