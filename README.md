# AWS Equipment Loans API

Proyek individu AWS Cloud Computing Week 14, Track C Serverless, sistem pencatatan peminjaman dan pengembalian alat laboratorium di AWS Learner Lab.

- **Nama:** Juan Christopher Reinaldo Sipayung
- **NIM:** 24/544528/TK/60526
- **Region:** `us-east-1`
- **Laporan Akhir:** [`docs/Laporan_Final_Week14.docx`](docs/Laporan_Final_Week14.docx) dan [`docs/Laporan_Final_Week14.md`](docs/Laporan_Final_Week14.md)
- **Laporan Awal Week 12:** [`docs/Laporan_Week12.pdf`](docs/Laporan_Week12.pdf)

## 1. Arsitektur Akhir

![Arsitektur Akhir](docs/arsitektur-equipment-loans.drawio.png)

Alur sistem berjalan dari Client melalui HTTPS ke Lambda Function URL, diteruskan sebagai event v2.0 ke fungsi AWS Lambda `equipment-loans-api` dengan runtime Python 3.12, lalu membaca dan menulis data ke tabel Amazon DynamoDB `equipment-loans`. Hak akses Lambda ke DynamoDB dan CloudWatch Logs diberikan melalui execution role IAM `LabRole` tanpa menanam kredensial AWS statis di kode.

## 2. Layanan AWS dan Pertimbangan Pemilihan Layanan

| Layanan AWS | Resource | Fungsi pada Sistem |
|---|---|---|
| AWS Lambda Function URL | Endpoint HTTPS publik | Pintu masuk request HTTP format event v2.0 tanpa biaya sewa per jam |
| AWS Lambda | `equipment-loans-api` | Menjalankan halaman Web UI, validasi input, verifikasi `X-API-Key`, dan operasi CRUD |
| Amazon DynamoDB | Tabel `equipment-loans` | Penyimpanan data peminjaman dengan partition key `loan_id` dan mode On-demand |
| AWS IAM | Role `LabRole` | Memberikan izin akses sementara lewat AWS STS dari Lambda ke DynamoDB dan CloudWatch |
| Amazon CloudWatch Logs | `/aws/lambda/equipment-loans-api` | Mencatat log eksekusi, durasi, pemakaian memori, dan jejak error |

Alasan pemilihan layanan dibanding alternatif lain:
1. **Serverless dibanding EC2 dan RDS:** Transaksi peminjaman alat laboratorium hanya ramai saat jam praktikum dan kosong di luar jam kerja. Kombinasi Lambda dan DynamoDB mode On-demand membuat biaya saat tidak ada transaksi mendekati nol serta dapat diprovisi ulang di bawah 1 menit ketika sesi Learner Lab mengalami reset, meskipun memiliki jeda cold start singkat pada pemanggilan awal.
2. **Lambda Function URL dibanding API Gateway dan ALB:** Role sandbox `voclabs` menolak pembuatan API Gateway pada aksi `apigateway:POST` dan `apigateway:PUT`, sedangkan Application Load Balancer membutuhkan VPC dan mengenakan biaya sewa per jam. Function URL diizinkan penuh di sandbox, gratis, dan memakai skema payload v2.0 yang sama dengan API Gateway HTTP API. Ketiadaan fitur authorizer bawaan API Gateway ditangani lewat verifikasi header `X-API-Key` dan batas ukuran request langsung pada kode Lambda.
3. **Web UI langsung dari rute `GET /` Lambda:** Antarmuka web disajikan langsung oleh fungsi Lambda sehingga request `fetch` dari browser berjalan pada origin HTTPS yang sama tanpa memerlukan bucket S3 publik tambahan.

## 3. Entitas Data dan Daftar Endpoint API

### Entitas `EquipmentLoan`
| Atribut | Tipe | Keterangan |
|---|---|---|
| `loan_id` | String | Partition key berupa UUID v4 yang dibuat otomatis saat `POST /loans` |
| `borrower_name` | String | Nama peminjam, wajib diisi maksimal 120 karakter |
| `borrower_id` | String | NIM atau nomor identitas peminjam, wajib diisi |
| `equipment_name` | String | Nama alat laboratorium yang dipinjam, wajib diisi |
| `quantity` | Number | Jumlah unit alat, bilangan bulat antara 1 sampai 1000 |
| `status` | String | Bernilai awal `BORROWED` dan berubah menjadi `RETURNED` saat dikembalikan |
| `borrowed_at` | String | Waktu pencatatan peminjaman dalam format ISO 8601 UTC |
| `due_date` | String | Batas tanggal pengembalian dalam format `YYYY-MM-DD` |
| `returned_at` | String | Waktu pengembalian otomatis saat status diperbarui ke `RETURNED` |
| `updated_at` | String | Waktu pembaruan terakhir saat item diubah melalui `PUT` |

### Daftar Endpoint
| Method | Path | Autentikasi | Kode Status | Fungsi |
|---|---|---|---|---|
| `GET` | `/` | Publik | `200` | Menampilkan halaman Web UI peminjaman alat |
| `OPTIONS` | `/*` | Publik | `204` | Menangani preflight CORS untuk `Content-Type` dan `X-API-Key` |
| `GET` | `/health` | Publik | `200` / `503` | Memeriksa koneksi Lambda ke tabel DynamoDB dan membuat tabel otomatis jika belum tersedia |
| `GET` | `/loans` | Publik | `200` / `400` | Mengambil daftar peminjaman, ringkasan jumlah status, dan mendukung filter `?status=BORROWED` atau `RETURNED` |
| `GET` | `/loans/{loan_id}` | Publik | `200` / `404` | Mengambil detail satu data peminjaman berdasarkan `loan_id` |
| `POST` | `/loans` | Wajib `X-API-Key` | `201` / `400` / `401` | Mencatat transaksi peminjaman baru |
| `PUT` | `/loans/{loan_id}` | Wajib `X-API-Key` | `200` / `400` / `401` / `404` | Memperbarui `status`, `due_date`, `quantity`, atau `equipment_name` |
| `DELETE` | `/loans/{loan_id}` | Wajib `X-API-Key` | `200` / `401` / `404` | Menghapus satu data peminjaman |
| `POST` | `/loans/restore` | Wajib `X-API-Key` | `200` / `400` / `401` | Memulihkan data dari file backup JSON hasil scan DynamoDB |

Contoh pemanggilan API menggunakan `curl`:
```bash
curl -s "$URL/health"

curl -i -X POST "$URL/loans" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"borrower_name":"Siti Aminah","borrower_id":"240544528","equipment_name":"Digital Multimeter Fluke 117","quantity":2,"due_date":"2026-12-22"}'

curl -s "$URL/loans?status=BORROWED"

curl -i -X PUT "$URL/loans/<loan_id>" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"status":"RETURNED"}'
```

## 4. Langkah Pengujian Lokal, Deployment, Evaluasi, dan Cleanup

### Uji Unit Lokal
```powershell
python -m unittest discover -s src -p "*test*.py" -v
```

### Deployment di AWS Learner Lab
1. Nyalakan sesi Learner Lab, buka menu **AWS Details**, lalu set variabel lingkungan `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, dan `AWS_SESSION_TOKEN` pada terminal dengan region `us-east-1`.
2. Jalankan skrip deployment:
   ```powershell
   .\scripts\setup-aws.ps1
   ```
   atau pada lingkungan Linux dan CloudShell:
   ```bash
   bash scripts/setup-aws.sh
   ```
   Skrip membuat nilai `X-API-Key` acak di file lokal `.api-key.local` yang diabaikan oleh `.gitignore`, mengunggah fungsi Lambda `equipment-loans-api`, mengaktifkan Function URL, lalu memanggil `/health` untuk memastikan tabel DynamoDB `equipment-loans` aktif.

### Pengujian Evaluasi Sistem
```powershell
.\scripts\evaluate-week14.ps1
```
Skrip ini menguji 19 skenario pada infrastruktur AWS aktif yang mencakup siklus CRUD, Web UI, penolakan akses tanpa `X-API-Key` dengan `HTTP 401`, penolakan input tidak valid dengan `HTTP 400`, uji persistensi data setelah pergantian kontainer Lambda, serta uji kegagalan koneksi tabel dan pemulihan data dari backup JSON. Hasil log tersimpan di folder `evidence/`.

### Cleanup Resource AWS
Setelah pengujian dan dokumentasi selesai, jalankan skrip pembersihan agar tidak ada resource berbayar yang tertinggal:
```powershell
.\scripts\cleanup-aws.ps1
```
atau:
```bash
bash scripts/cleanup-aws.sh
```

## 5. Struktur Repository

```text
.
├── docs/
│   ├── arsitektur-equipment-loans.drawio.png
│   ├── Laporan_Final_Week14.docx
│   ├── Laporan_Final_Week14.md
│   ├── Laporan_Week12.docx
│   └── Laporan_Week12.pdf
├── evidence/
│   ├── screenshots/
│   ├── week14-evaluation-*.txt
│   ├── aws-evidence-*.txt
│   └── dynamodb-backup-*.json
├── scripts/
│   ├── README.md
│   ├── setup-aws.ps1
│   ├── setup-aws.sh
│   ├── evaluate-week14.ps1
│   ├── restore-dynamodb.ps1
│   ├── save-evidence.ps1
│   ├── cleanup-aws.ps1
│   └── cleanup-aws.sh
├── src/
│   ├── lambda_function.py
│   └── local_test.py
├── requirements.txt
├── .gitignore
└── README.md
```
