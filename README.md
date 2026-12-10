# AWS Equipment Loans — Serverless Portal & CRUD API

Proyek Akhir Individu (**Week 14: Final Submission**) mata kuliah Komputasi Awan — **Track C (Serverless)**: sistem manajemen peminjaman dan pengembalian alat laboratorium (*Equipment Loans*) pada infrastruktur **AWS Academy Learner Lab / Sandbox (`us-east-1`)**.

- **Nama:** Juan Christopher Reinaldo Sipayung (`24/544528/TK/60526`)
- **Track:** Track C — Serverless (`Lambda Function URL` + `AWS Lambda` + `Amazon DynamoDB` + `CloudWatch Logs`)
- **Region:** `us-east-1` (AWS Academy Cloud Foundations Sandbox)
- **Video Demo (3–5 Menit):** `[Tempelkan tautan publik Video Demo Google Drive / YouTube di sini sebelum submit]`
- **Dokumen Evaluasi & Laporan:**
  - Laporan Evaluasi Akhir (Week 14): [`docs/Laporan_Final_Week14.md`](docs/Laporan_Final_Week14.md) | Versi Word: [`docs/Laporan_Final_Week14.docx`](docs/Laporan_Final_Week14.docx)
  - Panduan & Naskah Video Demo: [`docs/Panduan_Video_Demo_3-5_Menit.md`](docs/Panduan_Video_Demo_3-5_Menit.md)
  - Laporan Desain Awal (Week 12): [`docs/Laporan_Week12.pdf`](docs/Laporan_Week12.pdf)

---

## 1. Arsitektur Akhir (*As-Built Architecture*)

![Arsitektur Akhir Equipment Loans](docs/arsitektur-equipment-loans.drawio.png)

### Alur Request, Keamanan, dan Persistensi Data
1. **HTTPS Request & Autentikasi (`X-API-Key`):** Pengguna mengakses **Web UI Dashboard (`GET /`)** melalui browser atau memanggil endpoint REST JSON melalui `curl` / PowerShell di atas protokol HTTPS (TLS 1.2+). Seluruh operasi pengubah data (`POST`, `PUT`, `DELETE`) menyertakan header `X-API-Key`.
2. **Invokasi Event v2.0:** **AWS Lambda Function URL** meneruskan request HTTP sebagai payload format v2.0 ke fungsi Lambda `equipment-loans-api` (runtime Python 3.12).
3. **Otorisasi IAM STS & Operasi Data Terenkripsi:** Lambda memverifikasi `X-API-Key` secara *constant-time* (`hmac.compare_digest`), memvalidasi skema & tipe input, lalu mengasumsikan execution role **`LabRole`** (kredensial sementara AWS STS, **tanpa kredensial statis** di kode/Git) untuk mengeksekusi operasi CRUD ke tabel **Amazon DynamoDB `equipment-loans`** lewat koneksi TLS.
4. **Observabilitas & Audit:** Seluruh telemetri eksekusi (`START`, `END`, `REPORT` durasi & memori) serta jejak error dicatat otomatis ke **Amazon CloudWatch Logs** (`/aws/lambda/equipment-loans-api`).
5. **Respons Terproteksi:** Lambda mengembalikan HTML Web UI atau payload JSON dilengkapi *security headers* (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`) dan dukungan preflight CORS (`OPTIONS`).
6. **Backup, Auto-Recovery, & Cleanup:** Endpoint `GET /health` mendukung *auto-provisioning* tabel saat pemulihan, sedangkan skrip `restore-dynamodb.ps1` dan `cleanup-aws.ps1` memastikan pemulihan bencana (*disaster recovery*) dari backup JSON serta penghapusan tuntas seluruh resource berbayar.

---

## 2. Layanan AWS yang Digunakan & Analisis *Trade-offs*

### Daftar Layanan AWS (*Deployed Services*)
| Layanan AWS | Nama Resource / Konfigurasi | Peran dalam Arsitektur |
|---|---|---|
| **AWS Lambda Function URL** | Endpoint HTTPS (`AuthType: NONE` + App-level `X-API-Key`) | Pintu masuk HTTPS publik berformat event v2.0 tanpa biaya per jam. |
| **AWS Lambda** | `equipment-loans-api` (Python 3.12, 128 MB, timeout 30s) | Komputasi *serverless* yang melayani Web UI (`GET /`), validasi, autentikasi `X-API-Key`, dan logika CRUD. |
| **Amazon DynamoDB** | Tabel `equipment-loans` (PK: `loan_id` String, `PAY_PER_REQUEST`) | Penyimpanan NoSQL persisten *serverless* dengan enkripsi *at-rest* bawaan AWS. |
| **AWS IAM** | Execution Role `LabRole` (AWS STS) | Memberikan hak akses operasional Lambda ke DynamoDB dan CloudWatch Logs tanpa *access key* statis. |
| **Amazon CloudWatch Logs** | `/aws/lambda/equipment-loans-api` | Pemantauan log eksekusi, audit latensi/memori, dan pelacakan skenario kegagalan. |

### Alasan Pemilihan Layanan (*Architectural Trade-offs*)
| Keputusan Desain | Opsi yang Dipilih | Alternatif yang Dievaluasi | Analisis *Trade-off* |
|---|---|---|---|
| **Model Komputasi** | **Track C: Serverless (Lambda + DynamoDB)** | Track A (EC2 + RDS MySQL) / Track B (EC2 + Docker + ECR) | Beban peminjaman alat lab bersifat periodik (ramai saat jam praktikum, nol di luar jam kerja). Serverless memangkas biaya *idle* hingga mendekati \$0 dan dapat diprovisi ulang dalam **< 45 detik** saat sesi Learner Lab reset, meski memiliki *cold-start* ringan (~100–300 ms) dibanding VM yang menyala terus. |
| **Lapisan Endpoint HTTP** | **Lambda Function URL** (+ fallback otomatis dari API Gateway di skrip) | Amazon API Gateway / Application Load Balancer (ALB) | Role sandbox `voclabs` memblokir `apigateway:POST` & `PUT` (`AccessDeniedException`), sementara ALB mengenakan biaya sewa per jam dan butuh konfigurasi VPC/subnet. Function URL diizinkan penuh di sandbox, gratis, mendukung TLS 1.2+, dan memakai payload v2.0 yang identik dengan API Gateway HTTP API. *Trade-off* ketiadaan authorizer/throttling bawaan API Gateway dimitigasi dengan autentikasi `X-API-Key` dan batas ukuran payload di lapisan aplikasi Lambda. |
| **Basis Data** | **DynamoDB On-Demand (`PAY_PER_REQUEST`)** | Amazon RDS MySQL | DynamoDB menghilangkan beban *connection pooling* dari Lambda, menyala dalam hitungan detik (RDS butuh 5–10 menit), dan memiliki durabilitas multi-AZ otomatis. *Trade-off*-nya adalah query non-PK membutuhkan `Scan`/GSI, yang sangat memadai untuk skala inventaris laboratorium. |
| **Hosting Web UI** | **Disajikan langsung dari Lambda (`GET /`)** | Amazon S3 Static Website + CloudFront | Menyajikan HTML Dashboard satu halaman langsung dari `GET /` menghilangkan kebutuhan bucket publik tambahan, menjaga seluruh interaksi `fetch()` berada pada *same-origin* HTTPS yang sama, serta nol biaya penyimpanan tambahan. |

---

## 3. Skema Data & Daftar Endpoint API

### Entitas Data: `EquipmentLoan` (Tabel `equipment-loans`)
| Atribut | Tipe | Aturan & Keterangan |
|---|---|---|
| `loan_id` | String | **Partition Key (PK)**, UUID v4 dibangkitkan server saat `POST /loans` |
| `borrower_name` | String | Wajib, 1–120 karakter, tanpa karakter kontrol |
| `borrower_id` | String | Wajib, NIM / identitas peminjam (1–120 karakter) |
| `equipment_name` | String | Wajib, nama dan tipe alat laboratorium (1–120 karakter) |
| `quantity` | Number | Wajib, bilangan bulat murni `1 <= quantity <= 1000` |
| `status` | String | `BORROWED` saat dibuat; dapat diperbarui menjadi `RETURNED` |
| `borrowed_at` | String | Otomatis, waktu pinjam berformat ISO 8601 UTC |
| `due_date` | String | Wajib, tanggal kalender valid `YYYY-MM-DD` |
| `returned_at` | String | Terisi otomatis (ISO 8601 UTC) ketika `status` berubah ke `RETURNED` |
| `updated_at` | String | Terisi otomatis (ISO 8601 UTC) setiap kali item diperbarui (`PUT`) |

### Kontrak Endpoint API
| Method | Path | Auth (`X-API-Key`) | Status HTTP | Deskripsi |
|---|---|---|---|---|
| `GET` | `/` | Publik | `200` | Menampilkan halaman **Web UI Dashboard** interaktif |
| `OPTIONS` | `/*` | Publik | `204` | Penanganan preflight CORS (`Content-Type, X-API-Key`) |
| `GET` | `/health` | Publik | `200` / `503` | Cek status Lambda & tabel DynamoDB (+ *auto-create* jika aktif) |
| `GET` | `/loans` | Publik | `200` / `400` | Daftar seluruh peminjaman + ringkasan KPI (`?status=BORROWED\|RETURNED`) |
| `GET` | `/loans/{loan_id}` | Publik | `200` / `404` | Ambil detail satu peminjaman berdasarkan `loan_id` |
| `POST` | `/loans` | **Wajib** | `201` / `400` / `401` | Buat peminjaman baru berstatus awal `BORROWED` |
| `PUT` | `/loans/{loan_id}` | **Wajib** | `200` / `400` / `401` / `404` | Perbarui `status`, `due_date`, `quantity`, atau `equipment_name` |
| `DELETE` | `/loans/{loan_id}` | **Wajib** | `200` / `401` / `404` | Hapus data peminjaman berdasarkan `loan_id` |
| `POST` | `/loans/restore` | **Wajib** | `200` / `400` / `401` | Pulihkan batch item dari backup JSON DynamoDB via `LabRole` |

### Contoh Pemanggilan API (`curl`)
```bash
# 1. Health Check (Publik)
curl -s "$URL/health"

# 2. Buat Peminjaman Baru (Wajib menyertakan X-API-Key)
curl -i -X POST "$URL/loans" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"borrower_name":"Siti Aminah","borrower_id":"240544528","equipment_name":"Digital Multimeter Fluke 117","quantity":2,"due_date":"2026-12-22"}'

# 3. Filter Peminjaman Aktif (BORROWED)
curl -s "$URL/loans?status=BORROWED"

# 4. Tandai Alat Sudah Dikembalikan (RETURNED)
curl -i -X PUT "$URL/loans/<loan_id>" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"status":"RETURNED"}'

# 5. Uji Keamanan: Request Tanpa X-API-Key (Menghasilkan HTTP 401 Unauthorized)
curl -i -X POST "$URL/loans" -H "Content-Type: application/json" -d '{}'
```

---

## 4. Panduan Uji Lokal, Deployment, Evaluasi, & Cleanup

### A. Pengujian Unit Lokal (Offline Tanpa Kredensial AWS)
Menjalankan 13 skenario *unit test* (Web UI, CORS, CRUD, filter status, autentikasi `X-API-Key`, validasi input ketat, serta simulasi kegagalan DynamoDB `500`/`503`):
```powershell
python -m unittest discover -s src -p "*test*.py" -v
```

### B. Langkah Deployment di AWS Learner Lab Sandbox
1. Klik **Start Lab** pada modul AWS Academy Learner Lab hingga indikator berwarna hijau.
2. Buka menu **AWS Details** → klik **Show** pada **AWS CLI**, lalu set kredensial sesi di terminal (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, region `us-east-1`).
3. Jalankan skrip provisi otomatis:
   ```powershell
   # Windows PowerShell
   .\scripts\setup-aws.ps1

   # Atau Linux / CloudShell / Git Bash
   bash scripts/setup-aws.sh
   ```
   > Skrip akan membangkitkan `X-API-Key` sesi secara acak ke file lokal `.api-key.local` (diabaikan oleh `.gitignore` sehingga **tidak pernah masuk ke Git**), men-*deploy* Lambda + DynamoDB + Function URL, serta menampilkan URL Web UI dan `Session API Key` di terminal.

### C. Pengujian Evaluasi Lengkap (CRUD, Persistence, Security, Failure/Recovery)
Jalankan skrip evaluasi 4 fase terhadap infrastruktur AWS yang sedang aktif:
```powershell
.\scripts\evaluate-week14.ps1
```
Skrip ini memverifikasi dan menyimpan bukti log lengkap ke `evidence/week14-evaluation-<timestamp>.txt`:
- **Fase 1 (Application Functionality):** Web UI `GET /`, preflight `OPTIONS`, `/health`, siklus CRUD lengkap, dan filter `?status=BORROWED`.
- **Fase 2 (Security Testing):** Penolakan `HTTP 401` saat tanpa `X-API-Key` atau key palsu (baik pada `POST` maupun `DELETE`), penolakan `HTTP 400` pada payload tidak valid, serta pemindaian kode bebas kredensial AWS statis.
- **Fase 3 (Data Persistence Test):** Memaksa pembaruan/*recycle* kontainer Lambda (*cold start*) dan membuktikan data tetap bertahan utuh di DynamoDB secara independen dari komputasi *stateless* Lambda.
- **Fase 4 (Failure & Recovery Test):**
  - *Skenario 4A:* Simulasi tabel tidak tersedia (`HTTP 503` pada `/health` & `HTTP 500` pada `/loans` tanpa crash) diikuti pemulihan konfigurasi otomatis kembali ke `HTTP 200 ACTIVE`.
  - *Skenario 4B:* Pencadangan tabel ke JSON, penghapusan data (simulasi kehilangan data / reset sandbox), lalu pemulihan penuh menggunakan `.\scripts\restore-dynamodb.ps1`.

### D. Langkah Cleanup Resource Berbayar (Wajib Sebelum Submit)
Setelah seluruh bukti pengujian diambil dan rekaman video demo selesai, jalankan skrip *cleanup* untuk menghapus Function URL, fungsi Lambda, tabel DynamoDB, dan CloudWatch Log Group:
```powershell
# Windows PowerShell
.\scripts\cleanup-aws.ps1

# Atau Linux / CloudShell / Git Bash
bash scripts/cleanup-aws.sh
```
Bukti verifikasi bahwa seluruh resource telah bersih tersimpan otomatis di `evidence/cleanup-verification-<timestamp>.txt`.

---

## 5. Struktur Repositori & Indeks Bukti Pengujian (`evidence/`)

```text
.
├── docs/
│   ├── arsitektur-equipment-loans.drawio.png   # Diagram arsitektur akhir (as-built)
│   ├── Laporan_Final_Week14.md                 # Laporan evaluasi akhir (Week 14)
│   ├── Panduan_Video_Demo_3-5_Menit.md         # Naskah & alur rekaman video demo 3-5 menit
│   ├── Laporan_Week12.docx                     # Dokumentasi desain awal Week 12 (DOCX)
│   └── Laporan_Week12.pdf                      # Dokumentasi desain awal Week 12 (PDF)
├── evidence/
│   ├── screenshots/                            # Tangkapan layar konsol AWS, Web UI, & log
│   ├── week14-evaluation-*.txt                 # Log bukti uji CRUD, Security, Persistence, & Recovery
│   ├── cleanup-verification-*.txt              # Log bukti pembersihan resource AWS
│   ├── aws-evidence-*.txt                      # Log uji live endpoint CRUD
│   └── dynamodb-backup-*.json                  # Cadangan item DynamoDB untuk disaster recovery
├── scripts/
│   ├── README.md                               # Dokumentasi penggunaan skrip otomasi
│   ├── setup-aws.ps1                           # Otomasi deployment (PowerShell)
│   ├── setup-aws.sh                            # Otomasi deployment (Bash)
│   ├── evaluate-week14.ps1                     # Otomasi uji evaluasi 4 fase Week 14
│   ├── restore-dynamodb.ps1                    # Pemulihan item DynamoDB dari backup JSON
│   ├── save-evidence.ps1                       # Uji cepat siklus CRUD + backup
│   ├── cleanup-aws.ps1                         # Pembersihan seluruh resource AWS (PowerShell)
│   └── cleanup-aws.sh                          # Pembersihan seluruh resource AWS (Bash)
├── src/
│   ├── lambda_function.py                      # Handler AWS Lambda (Web UI + Auth + CRUD)
│   └── local_test.py                           # 13 skenario unit test offline
├── requirements.txt
├── .gitignore
└── README.md
```
