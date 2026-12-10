# Laporan Proyek Week 14: Implementasi dan Evaluasi AWS

- **Nama:** Juan Christopher Reinaldo Sipayung
- **NIM:** 24/544528/TK/60526
- **Proyek:** Equipment Loans API, sistem peminjaman alat laboratorium
- **Track:** Track C Serverless: Lambda Function URL, AWS Lambda, dan Amazon DynamoDB
- **Region:** `us-east-1`
- **Repository:** https://github.com/juancrcr/Project-aws

## 1. Arsitektur Akhir dan Pertimbangan Pemilihan Layanan

![Arsitektur Akhir](arsitektur-equipment-loans.drawio.png)

Alur kerja sistem dari client hingga penyimpanan data berjalan sebagai berikut:
1. Client mengakses halaman Web UI pada rute `GET /` lewat browser atau memanggil endpoint REST JSON menggunakan `curl` dan PowerShell melalui koneksi HTTPS TLS 1.2+. Request pengubah data menyertakan header `X-API-Key`.
2. AWS Lambda Function URL meneruskan request HTTP sebagai payload event format v2.0 ke fungsi AWS Lambda `equipment-loans-api` dengan runtime Python 3.12.
3. Fungsi Lambda memverifikasi kecocokan `X-API-Key` pada operasi tulis, memvalidasi format input, lalu menggunakan execution role IAM `LabRole` untuk menjalankan operasi baca dan tulis ke tabel Amazon DynamoDB `equipment-loans` lewat koneksi TLS.
4. Seluruh catatan eksekusi, durasi, pemakaian memori, dan jejak error dikirim otomatis ke Amazon CloudWatch Logs pada grup `/aws/lambda/equipment-loans-api`.
5. Saat terjadi reset sesi sandbox atau kehilangan data, rute `/health` dapat membuat ulang tabel secara otomatis dan rute `POST /loans/restore` memulihkan isi tabel dari file backup JSON hasil scan DynamoDB.

Pertimbangan pemilihan layanan pada arsitektur ini:
- **Serverless dibanding EC2 dan RDS:** Beban transaksi peminjaman alat laboratorium bersifat periodik karena hanya aktif pada jam praktikum. Pemakaian AWS Lambda dan DynamoDB mode On-demand menekan biaya saat sistem menganggur hingga mendekati nol serta memungkinkan provisi ulang otomatis di bawah 1 menit ketika sesi Learner Lab ter-reset. Konsekuensinya adalah adanya jeda cold start beberapa ratus milidetik saat fungsi baru dipanggil kembali.
- **Lambda Function URL dibanding API Gateway dan ALB:** Pada lingkungan AWS Academy Learner Lab, role `voclabs` memblokir aksi `apigateway:POST` dan `apigateway:PUT`, sedangkan Application Load Balancer membutuhkan konfigurasi VPC serta biaya sewa per jam. Lambda Function URL dapat dibuat penuh di sandbox tanpa biaya tambahan dan memakai skema event v2.0 yang sama dengan API Gateway HTTP API. Karena Function URL tidak memiliki authorizer tingkat gateway seperti API Gateway, kontrol akses tulis diterapkan di lapisan aplikasi Lambda menggunakan header `X-API-Key`.
- **DynamoDB On-demand dibanding database relasional:** DynamoDB tidak memerlukan pengelolaan koneksi pool dari fungsi Lambda yang bersifat stateless, langsung aktif dalam hitungan detik, serta menyediakan enkripsi data bawaan AWS.

## 2. Fungsionalitas Aplikasi dan Spesifikasi Endpoint

Aplikasi mengelola satu entitas utama `EquipmentLoan` pada tabel `equipment-loans` dengan partition key `loan_id` bertipe String. Selain endpoint REST JSON, fungsi Lambda menyajikan antarmuka Web Portal langsung pada rute `GET /` sehingga pengguna dapat melihat ringkasan jumlah peminjaman, memfilter status `BORROWED` maupun `RETURNED`, mencatat peminjaman baru, menandai pengembalian alat, dan menghapus transaksi langsung dari browser.

| Method | Path | Autentikasi | Status HTTP | Perilaku Endpoint |
|---|---|---|---|---|
| `GET` | `/` | Publik | `200` | Menyajikan halaman Web Portal peminjaman alat laboratorium |
| `OPTIONS` | `/*` | Publik | `204` | Menangani preflight CORS untuk header `Content-Type` dan `X-API-Key` |
| `GET` | `/health` | Publik | `200` / `503` | Memeriksa status fungsi Lambda dan tabel DynamoDB |
| `GET` | `/loans` | Publik | `200` / `400` | Mengambil daftar peminjaman terurut waktu terbaru, ringkasan status, dan filter `?status=BORROWED` atau `RETURNED` |
| `GET` | `/loans/{loan_id}` | Publik | `200` / `404` | Mengambil satu data peminjaman berdasarkan `loan_id` |
| `POST` | `/loans` | Wajib `X-API-Key` | `201` / `400` / `401` | Memvalidasi input, membangkitkan UUID `loan_id`, dan menyimpan item berstatus `BORROWED` |
| `PUT` | `/loans/{loan_id}` | Wajib `X-API-Key` | `200` / `400` / `401` / `404` | Memperbarui `status`, `due_date`, `quantity`, atau `equipment_name`, serta mengisi `returned_at` saat `RETURNED` |
| `DELETE` | `/loans/{loan_id}` | Wajib `X-API-Key` | `200` / `401` / `404` | Menghapus item dari tabel DynamoDB |
| `POST` | `/loans/restore` | Wajib `X-API-Key` | `200` / `400` / `401` | Memulihkan kumpulan item dari file backup JSON DynamoDB |

## 3. Implementasi Keamanan

1. **Autentikasi Operasi Tulis dengan `X-API-Key`:** Endpoint `POST`, `PUT`, dan `DELETE` mewajibkan header `X-API-Key` yang dicocokkan terhadap variabel lingkungan `API_KEY` di Lambda menggunakan `hmac.compare_digest`. Nilai kunci dibangkitkan secara acak oleh `setup-aws.ps1` ke file lokal `.api-key.local` yang masuk ke `.gitignore`, sehingga tidak ada kunci aktif di kode sumber maupun riwayat Git.
2. **Tanpa Kredensial AWS Statis:** Kode aplikasi tidak menyimpan `AWS_ACCESS_KEY_ID` maupun `AWS_SECRET_ACCESS_KEY`. Akses ke DynamoDB dan CloudWatch Logs menggunakan kredensial sementara AWS STS dari execution role `LabRole`.
3. **Validasi Input dan Header Keamanan:** Ukuran body dibatasi maksimal 16 KB, karakter kontrol ditolak, atribut `quantity` divalidasi sebagai bilangan bulat murni antara 1 sampai 1000, dan `due_date` divalidasi terhadap kalender `YYYY-MM-DD`. Setiap respons HTTP menyertakan header `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, dan `Cache-Control: no-store`.

## 4. Hasil Pengujian Evaluasi

Pengujian dilakukan melalui 14 unit test lokal pada `src/local_test.py` dan 19 pengujian integrasi live pada `scripts/evaluate-week14.ps1` terhadap akun AWS Learner Lab `562544635771` di region `us-east-1`:
- **Uji Fungsionalitas:** Seluruh operasi `GET /`, `OPTIONS /loans`, `GET /health`, `POST /loans`, `GET /loans`, filter `GET /loans?status=BORROWED`, `GET /loans/{id}`, `PUT /loans/{id}` ke status `RETURNED`, `DELETE /loans/{id}`, hingga verifikasi `HTTP 404` setelah penghapusan berjalan sesuai spesifikasi.
- **Uji Keamanan:** Pemanggilan `POST /loans` tanpa kunci, `POST /loans` dengan kunci salah, dan `DELETE /loans/{id}` tanpa kunci ditolak dengan `HTTP 401 Unauthorized` tanpa mengubah isi tabel. Payload dengan jumlah negatif dan tanggal `2026-99-99` ditolak dengan `HTTP 400 Bad Request`. Pemindaian seluruh file repositori menghasilkan 0 kredensial AWS statis.
- **Uji Persistensi Data:** Setelah item ditulis ke tabel `equipment-loans`, konfigurasi fungsi Lambda diperbarui untuk memicu pergantian kontainer eksekusi baru. Pembacaan ulang `GET /loans/{id}` mengembalikan item dengan `loan_id` dan `borrowed_at` yang sama, membuktikan data tersimpan persisten di DynamoDB terlepas dari siklus hidup kontainer Lambda.
- **Uji Kegagalan dan Pemulihan:** Pada skenario pertama, nama tabel pada konfigurasi Lambda diarahkan sementara ke tabel yang tidak ada dengan `AUTO_CREATE_TABLE=false`; endpoint `/health` mengembalikan `HTTP 503` dan `/loans` mengembalikan `HTTP 500` secara terkendali tanpa crash, lalu kembali normal ke `HTTP 200 ACTIVE` segera setelah konfigurasi dipulihkan. Pada skenario kedua, data tabel dicadangkan ke file JSON lalu dihapus hingga menghasilkan `HTTP 404`, kemudian dipulihkan menggunakan `scripts/restore-dynamodb.ps1` dan terverifikasi kembali utuh `HTTP 200`.

## 5. Prosedur Cleanup Resource

Setelah pengujian dan dokumentasi selesai, skrip `scripts/cleanup-aws.ps1` dijalankan untuk mengosongkan item aktif, menghapus konfigurasi Lambda Function URL, menghapus fungsi AWS Lambda `equipment-loans-api`, menghapus tabel DynamoDB `equipment-loans`, serta menghapus grup log CloudWatch `/aws/lambda/equipment-loans-api` sebelum sesi Learner Lab diakhiri.
