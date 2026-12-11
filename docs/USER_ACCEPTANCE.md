# Validasi dengan pengguna nyata

Status awal: **belum dijalankan; gate pengguna nyata NOT_MET**. Paket ini menyiapkan pengumpulan dan penilaian, tanpa membuat peserta, pertanyaan, atau label keberhasilan fiktif. Jangan mengirim undangan otomatis; pemilik proyek mencari peserta sendiri.

Untuk sesi tanpa formulir teknis, gunakan [lembar peserta](USER_SESSION_FORM.md). Fasilitator memindahkan hasilnya ke berkas terstruktur; peserta tidak perlu mengedit JSON.

## Peserta dan batas keputusan

Cari sedikitnya lima orang yang sesuai sasaran produk: analis kebijakan, peneliti, mahasiswa/asisten riset, atau orang yang benar-benar membutuhkan ringkasan negara berbasis data publik Indonesia. Setiap peserta membawa sedikitnya sepuluh pertanyaan dari pekerjaan atau kebutuhan mereka sendiri, sebelum melihat jawaban aplikasi. Target awal sedikitnya 50 pertanyaan total, minimal 30 redaksi pertanyaan berbeda, dan sepuluh tugas berbeda per peserta. Pertanyaan yang sama dari peserta berbeda tetap disimpan agar frekuensi kebutuhan nyata tidak hilang; satu peserta tidak boleh menguasai lebih dari 40% sampel.

Jelaskan bahwa sumbernya adalah snapshot Wikipedia Indonesia dan indikator Bank Dunia di katalog lokal, bukan seluruh internet atau data waktu nyata. Peserta tidak diminta meniru contoh benchmark. Jangan memasukkan identitas pribadi, password, nomor rekening, data kesehatan pribadi, atau dokumen rahasia. Gunakan kode P01–P05; simpan persetujuan/kontak asli secara terpisah dari repositori. Peserta boleh menolak atau berhenti. Tentukan masa simpan dan akses berkas sebelum meminta persetujuan; hasil yang akan dipublikasikan harus dianonimkan dengan persetujuan peserta.

Protokol [user_acceptance_v1.json](../eval/user_acceptance_v1.json) harus tetap sebelum jawaban dilihat. Diperlukan sedikitnya lima pertanyaan berbeda pada masing-masing irisan DOC, SQL, HYBRID, parsial, dan abstain, serta 40 klaim yang dapat dinilai. Kategori ini ditentukan penilai dari maksud pertanyaan, bukan dipilih agar cocok dengan jawaban sistem. Jika kebutuhan peserta tidak menghasilkan suatu irisan, bukti masih kurang; kumpulkan kebutuhan tambahan secara alami dalam sesi baru. Jangan menulis pertanyaan buatan dan mengakuinya sebagai pertanyaan peserta.

Target penerimaan: cakupan klaim benar dan bersumber minimal 80%, juga per rute; semua angka/satuan/filter benar; seluruh parsial dan abstain yang diperlukan dikenali; nol klaim material tak berdasar dan nol jawaban tidak lengkap yang dinyatakan selesai; peringatan parsial keliru maksimal 10%; keberhasilan tugas peserta minimal 80%; nilai kegunaan rata-rata minimal 4/5; latensi jawaban p95 maksimal 30 detik. Sampel kecil ini bukan bukti representasi seluruh pengguna internet. Pengujian lima pengguna bersamaan dilakukan terpisah oleh pengujian operasional lokal.

## Menyiapkan sesi

Sesi kosong versi aplikasi ini sudah disiapkan di `data/user_validation/session_05`; isi berkasnya tanpa menjalankan init lagi. Untuk sesi baru, gunakan nama yang belum ada pada perintah init dan semua perintah lanjutan. Contoh init opsional berikut memakai `session_06`; langkah setelahnya memakai sesi siap isi `session_05`. Jalankan dari root proyek dengan lingkungan lokal yang sudah terpasang. Semua data peserta disimpan di `data/user_validation/`, yang diabaikan Git. Jangan memindahkannya ke `reports/raw/` atau mengunggahnya tanpa persetujuan.

```powershell
.\.venv\Scripts\python.exe scripts/user_acceptance.py init --dir data/user_validation/session_06
```

Isi `participants.jsonl`, satu objek JSON per baris. Contoh struktur berikut masih tidak sah sampai peserta memberikan persetujuan:

```json
{"participant_id":"P01","consent":null,"target_role":"<peran pengguna yang sebenarnya>"}
```

Isi `questions.jsonl` dari ucapan/tulisan peserta. Pertahankan redaksi mereka; jika ada informasi sensitif, minta peserta merumuskan ulang sebelum dibekukan. `task_goal` menjelaskan tujuan nyata mereka, bukan kunci jawaban dari pengembang.

```json
{"qid":"P01-Q01","participant_id":"P01","origin":"participant","question":"<pertanyaan peserta>","task_goal":"<keputusan atau pekerjaan yang ingin dibantu>"}
```

Kemudian bekukan input sebelum aplikasi menjawab:

```powershell
.\.venv\Scripts\python.exe scripts/user_acceptance.py freeze --dir data/user_validation/session_05
.\.venv\Scripts\python.exe scripts/user_acceptance.py collect --dir data/user_validation/session_05
.\.venv\Scripts\python.exe scripts/user_acceptance.py review-forms --dir data/user_validation/session_05
```

Perintah `collect` menjalankan API loopback terisolasi dengan model/database lokal sungguhan, preload model, dua pekerjaan aktif, tiga tempat tunggu, empat thread CPU dan reranker FP32 batch 15; anggaran API yang disetujui adalah 6 GiB. Tidak ada deployment. Permintaan diperlambat agar tidak sengaja melampaui pembatas IP. Semua respons, termasuk error, direkam; respons tidak boleh diganti atau hanya dipilih yang berhasil. Peran database dan proses milik pengujian dibersihkan setelah selesai. Pertanyaan juga masuk log kueri normal database; fasilitator perlu menerapkan kebijakan retensi yang disepakati pada log tersebut. Berkas capture tidak menyimpan token akses atau password.

## Penilaian peserta dan dua penilai manusia

Tampilkan pertanyaan, jawaban, status, sumber, potongan bukti, dan SQL dari `capture.json` kepada peserta untuk pertanyaan miliknya. Peserta memeriksa apakah jawaban membantu tujuan tugasnya, bukan hanya terdengar masuk akal. Isi `ratings.jsonl` yang dihasilkan: `authored_question`, `read_answer_and_sources`, `task_success` sebagai Boolean; `usefulness_1_to_5` sebagai bilangan 1–5; serta catatan konkret. Nilai kosong tidak dihitung lulus. Jangan mengisi penilaian peserta menggunakan model atau mengganti kegagalan mereka dengan penilaian pengembang.

Minta dua penilai manusia yang memahami sumber/data untuk memeriksa setiap jawaban secara independen. Mereka sebaiknya bukan penulis pertanyaan yang dinilai. Catat R01/R02 di `reviewers.jsonl` dengan `is_human:true` hanya setelah mereka benar-benar menilai. Attestation yang mereka setujui adalah:

> Saya menilai sendiri jawaban, sumber, dan angka; bukan keluaran penilai otomatis.

Isi dua entri per pertanyaan di `reviews.jsonl` yang telah dibuat, tanpa mengubah `response_sha256`. Tentukan `question_route` dan `expected_status` dari kebutuhan pengguna; tandai `answer_complete` dan `unsupported_material_claim`. Untuk klaim yang harus dijawab, isi daftar `required_claims`:

```json
{"claim":"<fakta yang diminta>","source_checked":"<kutipan/sumber yang benar-benar diperiksa>","supported_by_cited_evidence":null,"factually_correct":null}
```

Periksa kebenaran fakta serta dukungan sumber. Menyalin kesalahan snapshot tidak boleh diberi nilai benar hanya karena teksnya sama. Tandai `unsupported_material_claim:true` jika jawaban memuat klaim material yang salah, tak berdasar, atau bertentangan dengan sumber tepercaya, termasuk ketika kesalahan disalin dari snapshot. Untuk SQL/HYBRID, bandingkan negara, indikator, tahun/rentang, satuan, semua baris dan data yang tidak tersedia dengan referensi independen dari warehouse/sumber asal; isi `numeric_values_and_filters_correct` serta `numeric_reference_check` dengan pemeriksaan konkret. Untuk parsial, tulis bagian yang tidak terjawab dalam `unanswered_parts`. Untuk permintaan sepenuhnya di luar cakupan, daftar klaim boleh kosong; jangan mengharuskan sistem mengarang jawabannya.

Simpan salinan penilaian awal sebelum diskusi perbedaan. Perbedaan yang belum diselesaikan membuat gate gagal. Setelah diskusi berbasis bukti, kedua penilai mencatat label yang disepakati dan alasan revisinya. Skrip tidak menggantikan penilaian manusia atau membuktikan identitas mereka.

```powershell
.\.venv\Scripts\python.exe scripts/user_acceptance.py verify --dir data/user_validation/session_05
```

`summary.json` menghitung keputusan dari bukti yang lengkap, termasuk kecocokan hash pertanyaan, capture, dan penilaian. Input kosong, label otomatis, capture tidak lengkap, jawaban yang diedit, aplikasi/protokol yang berubah, dan penilaian yang tidak sesuai versi akan ditolak. Identitas manusia dan asal pertanyaan tetap merupakan pernyataan peserta/fasilitator, bukan fakta yang dapat diautentikasi skrip.

## Sesudah penilaian

Pertahankan sesi gagal beserta penyebabnya. Perbaikan aplikasi memerlukan sesi baru dengan identitas kode yang sesuai; pengulangan pertanyaan lama adalah regresi, bukan holdout baru. Rekrut kebutuhan baru untuk menguji generalisasi. Publikasikan ringkasan teranonimkan hanya setelah izin peserta dan pemeriksaan manual.

Paket ini menilai penerimaan jawaban API oleh pengguna nyata. Ini belum memverifikasi kegunaan UI secara langsung; jika UI akan dibuka ke publik, lakukan sesi pengamatan UI tersendiri. Gate publik tetap memerlukan bukti HTTPS/akses eksternal, kapasitas dan pemulihan di hosting tujuan, serta backup/rollback/monitoring. Lulus lokal tidak mengisi bukti hosting tersebut.
