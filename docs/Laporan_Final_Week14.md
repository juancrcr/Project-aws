# Laporan Proyek Akhir (Week 14): Implementasi & Evaluasi AWS Equipment Loans

- **Nama:** Juan Christopher Reinaldo Sipayung
- **NIM:** 24/544528/TK/60526
- **Proyek:** Equipment Loans Serverless Portal & CRUD API (Sistem Peminjaman Alat Laboratorium)
- **Track:** Track C — Serverless (`Lambda Function URL` + `AWS Lambda` + `Amazon DynamoDB` + `Amazon CloudWatch Logs`)
- **Lingkungan AWS:** AWS Academy Learner Lab / Cloud Foundations Sandbox (`us-east-1`)
- **Repositori Git:** https://github.com/juancrcr/Project-aws
- **Tautan Video Demo (3–5 Menit):** `[Tempelkan tautan publik Video Demo di sini sebelum pengumpulan]`

---

## 1. Desain Arsitektur Akhir (*As-Built Architecture*) & *Trade-offs*

![Arsitektur Akhir Equipment Loans](arsitektur-equipment-loans.drawio.png)

### 1.1 Ringkasan Komponen & Alur Data
Sistem dibangun sepenuhnya menggunakan arsitektur *serverless* di region `us-east-1` tanpa server virtual yang harus menyala terus-menerus:
1. **Lapisan Klien & Antarmuka:** Pengguna dapat berinteraksi melalui **Web UI Dashboard (`GET /`)** di peramban web maupun melalui klien REST (`curl` / PowerShell). Seluruh komunikasi berjalan di atas HTTPS (TLS 1.2+).
2. **Pintu Masuk HTTPS (`AWS Lambda Function URL`):** Menerima trafik publik HTTPS dan meneruskannya ke AWS Lambda dalam format payload event v2.0 (identik dengan skema Amazon API Gateway HTTP API v2.0).
3. **Lapisan Komputasi & Keamanan Aplikasi (`AWS Lambda - equipment-loans-api`):** Berjalan pada runtime Python 3.12 (memori 128 MB, timeout 30 detik). Lapisan ini menangani penyajian Web UI, preflight CORS (`OPTIONS`), autentikasi header `X-API-Key` pada seluruh operasi tulis (`POST`, `PUT`, `DELETE`), validasi domain ketat, serta routing CRUD.
4. **Manajemen Identitas (`AWS IAM - LabRole`):** Lambda menggunakan execution role `LabRole` dengan kredensial sementara AWS STS untuk mengakses DynamoDB dan menulis log ke CloudWatch tanpa menanamkan *access key* statis di kode sumber.
5. **Penyimpanan Persisten (`Amazon DynamoDB - equipment-loans`):** Menyimpan entitas `EquipmentLoan` dengan partition key `loan_id` (UUID v4 String), kapasitas *On-Demand* (`PAY_PER_REQUEST`), dan enkripsi data *at-rest* menggunakan kunci milik AWS.
6. **Observabilitas & Pemulihan (`CloudWatch Logs` & Backup JSON):** Seluruh invokasi tercatat pada grup log `/aws/lambda/equipment-loans-api`. Untuk mengantisipasi sifat *ephemeral* AWS Learner Lab yang mereset sesi secara berkala, sistem dilengkapi fitur *auto-create table* pada `GET /health` serta skrip pencadangan/pemulihan `restore-dynamodb.ps1`.

### 1.2 Evaluasi Keputusan Arsitektur (*Trade-offs*)
| Aspek Desain | Pilihan Implementasi | Alternatif | Pertimbangan Teknis & Biaya (*Trade-offs*) |
|---|---|---|---|
| **Paradigma Komputasi** | **Serverless (Lambda + DynamoDB)** | EC2 + RDS MySQL (Track A) / EC2 + Docker (Track B) | Transaksi peminjaman alat lab hanya ramai pada jam praktikum. Serverless memberikan biaya mendekati nol saat *idle* dan waktu *re-deploy* < 45 detik (sangat penting di sandbox yang reset tiap ~3–4 jam), dengan konsekuensi *cold-start* awal ~100–300 ms. |
| **Ingress HTTP** | **Lambda Function URL** (+ fallback otomatis dari API Gateway) | Amazon API Gateway / Application Load Balancer | Kebijakan IAM sandbox (`voclabs`) menolak `apigateway:POST` dan `apigateway:PUT` (lihat `evidence/screenshots/09-apigateway-access-denied.png`), sedangkan ALB berbiaya sewa per jam. Function URL gratis, resmi, dan kompatibel penuh dengan event v2.0. Ketiadaan *authorizer* di lapisan API Gateway dikompensasi dengan validasi `X-API-Key` di lapisan aplikasi Lambda. |
| **Penyimpanan Data** | **DynamoDB On-Demand** | Amazon RDS MySQL | Tidak memerlukan konfigurasi VPC/subnet khusus maupun *connection pool* dari fungsi Lambda yang bersifat *stateless*, serta langsung aktif dalam hitungan detik dibanding provisi RDS (5–10 menit). |
| **Antarmuka Web UI** | **Embedded HTML Dashboard pada `GET /`** | S3 Static Website | Menghilangkan kebutuhan konfigurasi *public bucket policy* yang kerap dibatasi di sandbox, menjamin komunikasi API bersifat *same-origin* di atas HTTPS, dan tidak menambah komponen berbayar. |

---

## 2. Fungsionalitas Aplikasi (*Application Functionality*)

Aplikasi mengimplementasikan pengelolaan siklus hidup peminjaman inventaris laboratorium secara utuh:
- **Web UI Portal (`GET /`):** Menyajikan ringkasan KPI secara *real-time* (Total Transaksi, `BORROWED`, `RETURNED`), indikator kesehatan koneksi DynamoDB (`/health`), kolom input `X-API-Key`, formulir pencatatan peminjaman baru, tab filter status, tombol pengembalian alat satu klik, tombol penghapusan, serta konsol log respons JSON langsung di halaman web.
- **Health Check & Auto-Provisioning (`GET /health`):** Memeriksa status tabel DynamoDB (`ACTIVE`) dan status fitur keamanan (`auth_enabled`), serta otomatis membuat tabel apabila belum ada saat sesi baru dimulai.
- **Operasi CRUD Lengkap & Filter Query:**
  - `POST /loans`: Validasi 5 atribut wajib, pembangkitan UUID `loan_id`, timestamp UTC `borrowed_at`, dan status awal `BORROWED` (`HTTP 201`).
  - `GET /loans` & `GET /loans?status=BORROWED|RETURNED`: Pengambilan daftar peminjaman terurut waktu terbaru beserta ringkasan statistik (`HTTP 200`).
  - `GET /loans/{loan_id}`: Pengambilan detail satu transaksi (`HTTP 200` / `HTTP 404`).
  - `PUT /loans/{loan_id}`: Pembaruan status ke `RETURNED` (otomatis mencatat `returned_at` dan `updated_at`), kuantitas, maupun tanggal jatuh tempo (`HTTP 200` / `HTTP 404`).
  - `DELETE /loans/{loan_id}`: Penghapusan item terverifikasi (`HTTP 200` / `HTTP 404`).
  - `POST /loans/restore`: Pemulihan batch item tervalidasi dari berkas backup hasil `aws dynamodb scan` melalui `LabRole` (`HTTP 200` / `HTTP 401`), mengatasi batasan IAM `voclabs` yang menolak `dynamodb:PutItem` langsung dari CLI.

---

## 3. Implementasi Keamanan (*Security Implementation*)

1. **Autentikasi Lapisan Aplikasi (`X-API-Key`):**
   - Seluruh operasi pengubah data (`POST`, `PUT`, `DELETE`) diproteksi oleh header `X-API-Key` yang diverifikasi menggunakan perbandingan waktu konstan (`hmac.compare_digest`) terhadap variabel lingkungan `API_KEY` di Lambda.
   - Skrip `setup-aws.ps1` / `setup-aws.sh` membangkitkan token kriptografis acak pada awal sesi dan menyimpannya hanya di file lokal `.api-key.local` yang masuk ke `.gitignore`, sehingga **tidak ada secret yang pernah tersimpan di kode maupun riwayat Git**.
2. **Prinsip Tanpa Kredensial Statis (*Zero Hardcoded AWS Credentials*):**
   - Fungsi Lambda mengandalkan `LabRole` (AWS STS), sementara skrip CLI hanya membaca variabel lingkungan sesi terminal sementara.
3. **Validasi Input & *Security Headers*:**
   - Pembatasan ukuran body maksimum (16 KB), penolakan karakter kontrol, validasi tipe bilangan bulat murni (`1..1000`, menolak boolean), serta validasi kalender ketat `YYYY-MM-DD`.
   - Setiap respons menyertakan header keamanan `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, dan `Cache-Control: no-store`.

---

## 4. Evaluasi & Bukti Pengujian (*Testing Evidence*)

Pengujian dilakukan berlapis melalui **13 unit test offline** (`src/local_test.py`) dan **skrip evaluasi live 4 fase** (`scripts/evaluate-week14.ps1`) terhadap infrastruktur AWS aktif:

### 4.1 Uji Fungsionalitas & Siklus CRUD
- Seluruh 13 *unit test* lokal lulus (`Ran 13 tests ... OK`).
- Pada pengujian live AWS (`evidence/week14-evaluation-*.txt`), endpoint `GET /`, `OPTIONS /loans`, `GET /health`, `POST /loans`, `GET /loans`, `GET /loans?status=BORROWED`, `GET /loans/{id}`, `PUT /loans/{id}`, dan `DELETE /loans/{id}` mengembalikan kode status dan struktur JSON sesuai spesifikasi.

### 4.2 Uji Keamanan (*Security Test*)
- **Akses Tanpa Kredensial:** Pemanggilan `POST /loans` dan `DELETE /loans/{id}` tanpa header `X-API-Key` ditolak secara konsisten dengan **`HTTP 401 Unauthorized`** dan data di DynamoDB terbukti tidak berubah.
- **Kredensial Palsu:** Pemanggilan `POST /loans` dengan `X-API-Key` tidak valid ditolak dengan **`HTTP 401 Unauthorized`**.
- **Injeksi Payload Buruk:** Pengiriman kuantitas negatif (`-5`) dan tanggal tidak valid (`2026-99-99`) ditolak dengan **`HTTP 400 Bad Request`** tanpa membocorkan informasi internal server.
- **Audit Repositori:** Pemindaian pola kunci AWS (`AKIA`/`ASIA`) pada seluruh berkas kerja dan riwayat Git menghasilkan **0 temuan**.

### 4.3 Uji Persistensi Data (*Data Persistence Test*)
- Item peminjaman dibuat melalui `POST /loans` dan diverifikasi tersimpan pada tabel DynamoDB `equipment-loans`.
- Skrip evaluasi kemudian memicu pembaruan konfigurasi fungsi Lambda (`update-function-configuration`) yang memaksa pergantian lingkungan eksekusi (*container recycle* / *cold start*).
- Pemanggilan ulang `GET /loans/{loan_id}` pada kontainer Lambda baru mengembalikan item yang sama persis (`loan_id` dan `borrowed_at` identik), membuktikan bahwa persistensi state sepenuhnya terpisah dari siklus hidup komputasi *stateless* Lambda.

### 4.4 Uji Kegagalan & Pemulihan Sistem (*Failure & Recovery Test*)
Dua skenario gangguan diuji secara terukur pada AWS aktif:
1. **Skenario A — Kegagalan Koneksi/Tabel Penyimpanan & Pemulihan Konfigurasi:**
   - *Simulasi Kegagalan:* Konfigurasi `TABLE_NAME` Lambda diarahkan sementara ke tabel yang tidak ada dengan `AUTO_CREATE_TABLE=false`. Sistem tidak mengalami *unhandled crash*, melainkan mengembalikan respons terstruktur **`HTTP 503 Service Unavailable`** pada `GET /health` dan **`HTTP 500`** pada `GET /loans`, serta mencatat detail `ResourceNotFoundException` ke CloudWatch Logs.
   - *Pemulihan:* Konfigurasi dikembalikan ke tabel `equipment-loans` (`AUTO_CREATE_TABLE=true`), dan `GET /health` segera pulih ke **`HTTP 200 OK (ACTIVE)`**.
2. **Skenario B — Kehilangan Data / Reset Sandbox & Pemulihan dari Backup (*Disaster Recovery*):**
   - *Simulasi Kehilangan Data:* Isi tabel dicadangkan ke `evidence/dynamodb-backup-*.json`, kemudian data dihapus hingga `GET /loans/{loan_id}` mengembalikan `HTTP 404`.
   - *Pemulihan:* Skrip `scripts/restore-dynamodb.ps1` dijalankan untuk memulihkan item dari berkas backup JSON melalui rute terautentikasi `POST /loans/restore` (`LabRole`). Verifikasi ulang `GET /loans/{loan_id}` kembali menghasilkan **`HTTP 200 OK`** dengan seluruh atribut asli utuh 100%.

### 4.5 Ringkasan Log Evaluasi Live (`evidence/week14-evaluation-20261210-164401.txt`)
```text
=== WEEK 14 FINAL EVALUATION EVIDENCE (20261210-164401) ===
AWS Account ID : 562544635771 | Region : us-east-1
Invoke URL     : https://xs5cnitteruo67mai2m2ve4rby0kbtep.lambda-url.us-east-1.on.aws
Lambda Name    : equipment-loans-api | DynamoDB Table : equipment-loans
X-API-Key      : eqp-****7908 (masked)

[PASS] 1.1  Web UI Dashboard (GET /) -> HTTP 200 (13310 bytes, X-Content-Type-Options: nosniff)
[PASS] 1.2  CORS Preflight (OPTIONS /loans) -> HTTP 204 (Allow-Headers: Content-Type, X-API-Key)
[PASS] 1.3  Health Check & DynamoDB Active (GET /health) -> HTTP 200 (ACTIVE, auth_enabled: true)
[PASS] 1.4  Create Item Persistensi (POST /loans) -> HTTP 201 (BORROWED)
[PASS] 1.5  Create Item Siklus CRUD (POST /loans) -> HTTP 201 (BORROWED)
[PASS] 1.6  Read List & KPI Summary (GET /loans) -> HTTP 200 (count=2)
[PASS] 1.7  Read Detail by ID (GET /loans/{id}) -> HTTP 200
[PASS] 1.8  Update Status ke RETURNED (PUT /loans/{id}) -> HTTP 200 (returned_at terisi)
[PASS] 1.9  Filter Query Status (GET /loans?status=BORROWED) -> HTTP 200 (borrowed_count=1)
[PASS] 1.10 Delete & Verifikasi 404 (DELETE + GET /loans/{id}) -> HTTP 200 -> HTTP 404
[PASS] 2.1  Tolak POST Tanpa X-API-Key -> HTTP 401 Unauthorized
[PASS] 2.2  Tolak POST dengan X-API-Key Salah -> HTTP 401 Unauthorized
[PASS] 2.3  Tolak DELETE Tanpa X-API-Key & Data Tetap Aman -> DELETE HTTP 401, GET HTTP 200
[PASS] 2.4  Validasi Input Ketat Menolak Payload Tidak Valid -> HTTP 400 Bad Request
[PASS] 2.5  Pemindaian Kredensial AWS Statis di Repositori -> 0 Leaked Keys
[PASS] 3.1  Persistensi Data di DynamoDB Setelah Recycle Kontainer Lambda -> loan_id & borrowed_at utuh
[PASS] 4.1a Graceful Failure Saat Tabel DynamoDB Tidak Tersedia -> /health HTTP 503, /loans HTTP 500
[PASS] 4.1b Pemulihan Layanan Konfigurasi Tabel -> /health HTTP 200 ACTIVE
[PASS] 4.2  Disaster Recovery: Hapus Data -> Restore dari Backup JSON -> HTTP 404 -> HTTP 200 pulih utuh

Total Skenario: 19 | PASS: 19 | FAIL: 0
```

---

## 5. Pembersihan Resource (*Cleanup*) & Kepatuhan Pra-Submit

Sesuai ketentuan pengumpulan proyek:
1. **Cleanup Resource Berbayar:** Setelah pengujian dan perekaman video demo selesai, skrip `scripts/cleanup-aws.ps1` dijalankan untuk menghapus Lambda Function URL, fungsi AWS Lambda `equipment-loans-api`, tabel DynamoDB `equipment-loans`, serta grup log CloudWatch `/aws/lambda/equipment-loans-api`. Bukti verifikasi tersimpan pada `evidence/cleanup-verification-*.txt`.
2. **Kebersihan Kredensial:** Tidak terdapat `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, maupun `API_KEY` aktif di dalam kode sumber, laporan, maupun riwayat commit Git.
3. **Akses Publik:** Repositori GitHub `https://github.com/juancrcr/Project-aws` dan tautan video demo telah diatur agar dapat diakses oleh penilai.
