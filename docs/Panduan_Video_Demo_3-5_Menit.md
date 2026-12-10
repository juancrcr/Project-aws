# Panduan & Naskah Rekaman Video Demo (Durasi 3–5 Menit)

Target durasi ideal: **4 menit 00 detik – 4 menit 30 detik** (tepat di tengah rentang wajib **3–5 menit**).  
Komponen rubrik yang dinilai dari video ini: **Demo & Understanding (10 poin)** + pembuktian visual untuk **AWS Deployment (25 poin)**, **Architecture Design (20 poin)**, **Application Functionality (20 poin)**, dan **Security & Testing (15 poin)**.

---

## Persiapan Sebelum Klik *Record* (2 Menit Persiapan)

1. Pastikan `.\scripts\setup-aws.ps1` dan `.\scripts\evaluate-week14.ps1` sudah dijalankan sehingga infrastruktur aktif dan ada minimal 1–2 data contoh di DynamoDB.
2. Catat **Web UI & API URL** dan **Session API Key** yang muncul di terminal (atau baca dari file `.api-key.local`).
3. Siapkan **5 Tab Browser** berurutan dari kiri ke kanan agar transisi mulus tanpa menunggu loading:
   - **Tab 1:** GitHub Repo (`README.md` pada bagian **Diagram Arsitektur Akhir**).
   - **Tab 2:** **Web UI Portal** (`https://<function-url-anda>.lambda-url.us-east-1.on.aws/`) — **kosongkan dulu** kolom `X-API-Key` di awal untuk mendemokan penolakan `401`!
   - **Tab 3:** **AWS Console — Lambda** (`equipment-loans-api`, tab *Configuration → Function URL* & *Permissions / LabRole*).
   - **Tab 4:** **AWS Console — DynamoDB** (`Tables → equipment-loans → Explore items`).
   - **Tab 5:** **AWS Console — CloudWatch Logs** (`/aws/lambda/equipment-loans-api` → log stream terbaru).
4. Siapkan **1 Jendela PowerShell** di folder repo yang menampilkan hasil `[PASS]` dari `.\scripts\evaluate-week14.ps1`, dan siap mengetik `.\scripts\cleanup-aws.ps1` di bagian penutup.

---

## Rundown & Poin Bicara per Menit

### Segmen 1 (`0:00 – 0:50`) — Pembukaan, Arsitektur *As-Built*, & *Trade-offs*
- **Layar:** Tab 1 (`README.md` & Diagram Arsitektur Akhir).
- **Yang disampaikan:**
  - Perkenalkan nama, NIM, dan judul proyek: **Equipment Loans Serverless Portal & CRUD API** untuk pencatatan peminjaman alat laboratorium.
  - Jelaskan alur arsitektur **Track C Serverless** di `us-east-1`: Client (Web Browser & CLI) → **Lambda Function URL** (HTTPS TLS 1.2+) → **AWS Lambda** Python 3.12 (`equipment-loans-api`) dengan execution role **`LabRole`** (STS sementara tanpa *hardcoded credentials*) → **Amazon DynamoDB** (`equipment-loans`, mode *On-Demand*) + **CloudWatch Logs**.
  - **Jelaskan *Trade-offs* (wajib disebut!):**
    1. *Mengapa Serverless dibanding EC2 + RDS?* Beban peminjaman alat lab bersifat periodik (ramai saat jam praktikum, nol di luar jam kerja), sehingga Serverless menghemat biaya *idle* mendekati nol dan dapat di-*deploy* ulang otomatis dalam < 45 detik saat sesi Learner Lab reset, dengan *trade-off* adanya *cold-start* ringan beberapa ratus milidetik.
    2. *Mengapa Lambda Function URL?* Karena role sandbox `voclabs` memblokir pembuatan API Gateway (`apigateway:POST` ditolak). Function URL resmi, gratis, menggunakan format event v2.0 yang sama dengan API Gateway HTTP API, dan ketiadaan authorizer API Gateway dimitigasi dengan autentikasi `X-API-Key` di lapisan aplikasi Lambda.

### Segmen 2 (`0:50 – 1:45`) — *Walkthrough* AWS Console
- **Layar:** Berpindah singkat di Tab 3 (Lambda) → Tab 4 (DynamoDB) → Tab 5 (CloudWatch Logs).
- **Yang disampaikan:**
  - **Tab 3 (Lambda):** Tunjukkan fungsi `equipment-loans-api` aktif di `us-east-1`, endpoint Function URL aktif, environment variables (`TABLE_NAME`, `AUTO_CREATE_TABLE`, `API_KEY`), serta bagian *Permissions* yang memakai IAM `LabRole`.
  - **Tab 4 (DynamoDB):** Tunjukkan tabel `equipment-loans` dengan partition key `loan_id`, kapasitas *On-Demand*, dan menu *Explore items* yang berisi item peminjaman.
  - **Tab 5 (CloudWatch Logs):** Tunjukkan log stream `/aws/lambda/equipment-loans-api` yang merekam `START`, `END`, dan `REPORT` durasi serta pemakaian memori setiap request.

### Segmen 3 (`1:45 – 3:05`) — Demo Aplikasi Berfungsi & Uji Keamanan Live di Web UI
- **Layar:** Tab 2 (**Equipment Loans Serverless Portal** di `GET /`).
- **Langkah aksi di layar:**
  1. Tunjukkan badge hijau di kanan atas: `DynamoDB: equipment-loans (ACTIVE)` dan `X-API-Key: Aktif`.
  2. **Demo Security (`HTTP 401`):** Dalam keadaan kolom `X-API-Key` masih **kosong**, isi form peminjaman baru lalu klik **Simpan Peminjaman**. Tunjukkan kotak log di bawah langsung menampilkan **`POST /loans -> HTTP 401 Unauthorized`**!
  3. **Demo Create (`HTTP 201`):** Tempelkan `Session API Key` yang benar ke kolom `X-API-Key`, klik **Simpan Peminjaman** lagi → berhasil **`HTTP 201`**, angka KPI *Total* dan *BORROWED* bertambah, dan item muncul di tabel.
  4. **Demo Persistensi di AWS Console:** Pindah 5 detik ke Tab 4 (DynamoDB *Explore items*), klik tombol *Run / Refresh* → tunjukkan item baru tersebut benar-benar tersimpan persisten di DynamoDB.
  5. **Demo Filter, Update (`RETURNED`), & Delete:** Kembali ke Tab 2, klik filter `BORROWED`, klik tombol **Kembalikan** (`PUT /loans/{id}` → status berubah hijau `RETURNED`), lalu klik **Hapus** (`DELETE /loans/{id}`) pada salah satu data uji.

### Segmen 4 (`3:05 – 4:00`) — Bukti Evaluasi Otomatis: Persistensi & *Failure/Recovery*
- **Layar:** Jendela PowerShell yang menampilkan output `.\scripts\evaluate-week14.ps1` (atau file `evidence/week14-evaluation-*.txt`).
- **Yang disampaikan:**
  - Tunjukkan bahwa seluruh 4 fase evaluasi lulus `[PASS]`:
    - **Fase 2 (Security):** Penolakan `401` tanpa/salah key, penolakan `400` untuk tanggal/kuantitas tidak valid, dan `0 leaked AWS keys` di repositori.
    - **Fase 3 (Persistence):** Setelah kontainer Lambda dipaksa *recycle* (*cold start*), data di DynamoDB tetap bertahan utuh dengan `loan_id` dan timestamp yang sama.
    - **Fase 4 (Failure & Recovery):** Saat koneksi tabel disimulasikan gagal, `/health` merespons *graceful error* `HTTP 503` (tanpa crash) lalu pulih kembali ke `200 ACTIVE` saat konfigurasi dipulihkan; serta saat data dihapus (simulasi reset sandbox), skrip `restore-dynamodb.ps1` memulihkan 100% item dari backup JSON.

### Segmen 5 (`4:00 – 4:30`) — Eksekusi *Cleanup* Resource & Penutup
- **Layar:** Jendela PowerShell → jalankan `.\scripts\cleanup-aws.ps1` secara langsung di akhir rekaman (atau tunjukkan eksekusinya).
- **Yang disampaikan:**
  - Jelaskan bahwa sesuai praktik terbaik komputasi awan dan instruksi pengumpulan, setelah pengujian selesai seluruh resource AWS berbayar (Function URL, Lambda, tabel DynamoDB, dan CloudWatch Log Group) dibersihkan menggunakan `cleanup-aws.ps1` dan terverifikasi terhapus.
  - Tutup presentasi dan ucapkan terima kasih.
