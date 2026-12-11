# NusaLens

**Asisten riset berbahasa Indonesia untuk mencari angka, memahami konteks, dan memeriksa sumbernya.**

NusaLens membantu mahasiswa, peneliti, dan analis kebijakan menjawab pertanyaan tentang data publik. Anda bisa menanyakan angka sosial dan ekonomi dari Bank Dunia, mencari penjelasan dari Wikipedia Indonesia, atau menggabungkan keduanya dalam satu pertanyaan. Jawaban disertai sumber agar bisa diperiksa kembali.

**Status proyek:** sudah lulus pengujian kualitas dan penggunaan lokal yang dijelaskan di bawah. Belum dibuka untuk umum di internet dan belum dinyatakan siap untuk layanan publik. Pengujian dengan peserta nyata serta pemeriksaan lingkungan tempat aplikasi akan dijalankan masih diperlukan.

![Tampilan NusaLens saat menampilkan jawaban angka dan grafik](reports/figures/20_ui_sql_chart.png)

## Mengapa proyek ini dibuat?

Menyusun ringkasan riset sering membutuhkan dua hal sekaligus: angka yang tepat dan penjelasan yang membantu memahami angka tersebut. Keduanya biasanya tersebar di tempat berbeda, sehingga pengguna perlu mencari, mencocokkan tahun dan negara, lalu mencatat sumbernya sendiri.

NusaLens dirancang untuk membantu proses itu. Pengguna cukup bertanya dalam bahasa sehari-hari, lalu melihat jawaban beserta bahan yang mendasarinya. Jika informasi yang tersedia hanya menjawab sebagian pertanyaan, aplikasi memberi tanda. Jika bukti tidak cukup, aplikasi dapat menyatakan bahwa jawabannya belum tersedia.

## Apa yang bisa dilakukan?

- **Mencari angka:** menanyakan indikator yang tersedia, negara, dan tahun tertentu.
- **Membandingkan data:** melihat satu indikator untuk beberapa negara atau perubahan antar tahun.
- **Mencari penjelasan:** membaca ringkasan berdasarkan artikel yang sudah tersimpan.
- **Menggabungkan angka dan konteks:** meminta penjelasan sekaligus data pendukung dalam satu pertanyaan.
- **Memeriksa jawaban:** membuka sumber, kutipan, dan rincian data yang digunakan.

Contoh pertanyaan:

> “Berapa indeks Gini Vietnam pada tahun 2022?”
>
> “Sebenarnya tsunami itu apa?”
>
> “Ringkas pembahasan energi dalam artikel Energi gelombang, lalu sebutkan rasio kematian ibu Indonesia tahun 2023.”

Ketersediaan jawaban bergantung pada isi koleksi data. Pertanyaan yang menyebut “terbaru” memakai tahun terakhir yang tersedia di koleksi tersebut.

## Bagaimana cara kerjanya?

```mermaid
flowchart LR
    A[Anda bertanya] --> B[Mencari data dan bacaan yang sesuai]
    B --> C[Memeriksa kecukupan bukti]
    C --> D[Jawaban beserta sumber]
    C --> E[Memberi tahu bagian yang belum terjawab]
```

Pengolahan jawaban berjalan di komputer sendiri. Setelah data dan model diunduh, aplikasi tidak memerlukan layanan AI berbayar untuk menjawab pertanyaan. Menjalankannya tetap membutuhkan sumber daya komputer dan penyimpanan.

## Hasil yang sudah dibuktikan

Pengujian terbaru memakai dua kumpulan berisi **120 dan 40 pertanyaan simulasi**. Keduanya dibuat dan ditinjau oleh asisten AI selama pengembangan, sehingga hasil ini belum menggantikan penilaian manusia atau pengalaman pengguna nyata.

| Yang diperiksa | Hasil pada pengujian tersebut |
|---|---|
| Informasi yang wajib terjawab dengan dukungan sumber | 68 dari 70 poin (97,1%) pada kumpulan pertama; 24 dari 24 poin (100%) pada kumpulan kedua |
| Kesesuaian hasil angka, negara, dan periode yang diminta | 72 dari 72 pemeriksaan sesuai |
| Penandaan jawaban yang hanya menjawab sebagian pertanyaan | Seluruh 25 kasus yang memerlukan tanda dikenali; tidak ditemukan jawaban tidak lengkap yang dinyatakan lengkap |
| Lima pengguna secara bersamaan | Seluruh 30 permintaan dalam enam putaran selesai di bawah 30 detik; paling lambat 24,74 detik |
| Penggunaan berkelanjutan selama 10 menit | Seluruh 60 permintaan berhasil |
| Pemeriksaan otomatis aplikasi | Seluruh 236 tes lulus |

Pengujian lokal juga memeriksa pemulihan setelah gangguan koneksi dan aplikasi berhenti, serta keberhasilan mengembalikan cadangan data. Hasil kecepatan berlaku untuk komputer, pengaturan, dan pertanyaan yang diuji; belum menjadi jaminan untuk semua kondisi.

Metode, bukti, kegagalan yang ditemukan, dan perbaikannya tersedia dalam [laporan pengujian terbaru](reports/22_local_operations.md). [Riwayat evaluasi jawaban](reports/21_release_validation.md) dan [catatan keputusan pengembangan](docs/DECISIONS.md) menyimpan rincian proses sebelumnya.

## Batasan yang perlu diketahui

- **Data bukan informasi waktu nyata.** Aplikasi memakai salinan data Bank Dunia dan artikel Wikipedia Indonesia yang sudah dikumpulkan. Data BPS belum terhubung.
- **Cakupan pertanyaan masih terbatas.** Pencarian angka mendukung satu indikator per pertanyaan. Sebagian perhitungan atau gabungan permintaan belum didukung dan akan diberi penjelasan.
- **Sumber tetap perlu diperiksa.** Kutipan membantu menelusuri jawaban, tetapi tidak menjamin sumber aslinya bebas kesalahan. Jawaban aplikasi juga dapat keliru atau tidak lengkap.
- **Belum ada hasil peserta nyata.** Paket pengujian sudah disiapkan untuk sedikitnya lima peserta, masing-masing membawa sepuluh pertanyaan dari kebutuhan mereka sendiri.
- **Belum siap dibuka sebagai layanan publik.** Akses aman melalui internet, kemampuan di komputer hosting, pemulihan, pengelolaan cadangan, dan pemantauan masih harus diverifikasi di lingkungan tujuan.

[Panduan validasi pengguna](docs/USER_ACCEPTANCE.md) dan [lembar peserta](docs/USER_SESSION_FORM.md) siap digunakan. Persyaratan sebelum membuka layanan tercatat dalam [panduan layanan publik](docs/PUBLIC_DEPLOYMENT.md).

## Mencoba NusaLens

Untuk melihat hasilnya terlebih dahulu, buka [tampilan jawaban beserta sumber](reports/figures/11_ui_doc.png) dan [contoh ketika bukti belum cukup](reports/figures/11_ui_abstain.png).

Menjalankan aplikasi memerlukan pemasangan awal dan unduhan data yang cukup besar. Data, model AI, serta pengaturan pribadi tidak disertakan dalam repositori ini.

<details>
<summary>Petunjuk singkat menjalankan di komputer sendiri</summary>

Siapkan Python 3.11, uv, Docker Compose, dan Ollama. Nyalakan Docker dan layanan Ollama sebelum memulai. Untuk macOS/Linux, perintah di bawah juga memakai GNU Make.

Sediakan setidaknya 20 GB ruang kosong dan 16 GB RAM sebagai perkiraan awal, bukan jaminan kinerja. Profil lima pengguna diuji pada komputer dengan RAM sekitar 32 GiB; penggunaan memori proses API mencapai 4,47 GiB dari anggaran 6 GiB, di luar kebutuhan database dan layanan model.

Windows PowerShell, dari folder proyek:

```powershell
Copy-Item .env.example .env
.\scripts\bootstrap.ps1
uv run python -m nusalens.cli serve
```

macOS/Linux:

```bash
cp .env.example .env
make bootstrap
make serve
```

Pemasangan awal mengunduh bahan yang diperlukan dan menyiapkan data. Prosesnya dapat memakan waktu, terutama tanpa kartu grafis. Perintah terakhir membuka layanan aplikasi lokal; gunakan alamat yang ditampilkan di terminal.

Untuk memeriksa bukti pengujian yang tersimpan tanpa mengulang seluruh pengujian:

```bash
uv run python scripts/verify_evaluation.py
```

Penjelasan susunan aplikasi tersedia dalam [dokumentasi teknis](docs/ARCHITECTURE.md).

</details>

## Lisensi dan sumber data

Kode NusaLens menggunakan [lisensi MIT](LICENSE). Data berasal dari Bank Dunia (CC BY 4.0) dan Wikipedia Indonesia (CC BY-SA 4.0). Sebagian referensi perumusan pertanyaan pengujian memakai TyDiQA Indonesia (Apache-2.0).

Rincian sumber dan cara pengumpulan tersedia dalam [catatan sumber data](reports/01_data_inventory.md).
