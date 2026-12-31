# Menjalankan Trademori 0.9.9 di Windows

Sebelum memperbarui, hentikan simulasi lama dan unduh CSV. Sesi v0.1.x tidak bisa dipindahkan otomatis. Jika menjalankan Python lokal, tekan Ctrl+C di terminal lama. Gunakan folder proyek yang sama. Di halaman baru, pastikan terlihat **0.9.9**.

## Jika data GMO Coin terputus

- Sebelum memulai sesi, klik **Cek REST GMO Coin**. Hasilnya memeriksa status pasar, respons ticker (waktu transaksi terakhir, bukan usia koneksi), dan candle historis.
- Pada **Simulasi langsung**, klik **Cek WebSocket (20 dtk)** saat tidak ada sesi aktif. Tunggu status transport, snapshot valid dan statistik reconnect. Pemeriksaan ini tidak menciptakan sesi virtual.
- Alternatif PowerShell: `uv run --no-project --python 3.12 --with-requirements requirements.txt python app.py --check-ws`. Jika memakai Docker, gunakan `docker compose exec -T trademori python app.py --check-ws`. Jalankan CLI hanya saat simulasi dan diagnostik dashboard tidak aktif.
- Harga berasal dari satu koneksi WebSocket **orderbooks** untuk BTC spot. Status **Terhubung** berarti socket aktif, sedangkan **Harga valid** berarti snapshot masih layak digunakan. Usia frame dan usia snapshot merupakan pengukuran yang berbeda. Timestamp berulang tidak memicu reconnect sendiri. Riwayat sesi menyimpan ringkasan feed saat sesi berakhir.
- Untuk socket terputus atau tidak ada pesan order book selama 60 detik, aplikasi mencoba reconnect dengan jeda bertahap. Snapshot berusia lebih dari 15 detik tidak dapat digunakan untuk simulasi walaupun socket masih terhubung. Sebelum entry, sesi dapat menunggu hingga batas pemulihan 120 detik jika waktu sinyal belum lewat. Jika posisi sudah terbuka dan data terputus/kedaluwarsa, posisi ditandai `unresolved` tanpa harga jual buatan. Log sesi tersimpan di SQLite.
- Bila **HTTP 429** atau **ERR-5003** muncul, ada pembatasan REST. Aplikasi menunda permintaan secara bersama dalam satu proses. Tunggu cooldown dan jangan menekan cek koneksi berulang-ulang atau menjalankan beberapa instance. Untuk **DNS** atau **Timeout**, periksa koneksi. Untuk **TLS**, periksa waktu Windows dan sertifikat tanpa mematikan verifikasi. Untuk **MAINTENANCE** atau **PREOPEN**, tunggu hingga pasar OPEN.
- Jika pemeriksaan berhasil namun simulasi kembali terputus, gunakan pesan yang muncul saat gagal. Cek koneksi yang berhasil setelahnya tidak meniadakan gangguan sebelumnya.

## Memulai

1. Ekstrak ZIP. Buka folder yang berisi `app.py` di File Explorer, klik kanan, pilih **Open in Terminal**.
2. Jalankan `uv run --no-project --python 3.12 --with-requirements requirements.txt python app.py`. uv akan menyiapkan dependency WebSocket dari requirements.txt.
3. Buka http://127.0.0.1:8765/ jika browser tidak terbuka sendiri. Tampilan pertama berisi **data buatan**. Hasil pengujian pasar ada di [study/RESULTS.md](study/RESULTS.md).
4. Gunakan **Uji historis** lalu pilih **GMO Coin · Historis** untuk harga riil. Untuk simulasi ke depan, buka **Simulasi langsung** dan tekan **Mulai simulasi**. Harga dari internet, saldo dan posisi sepenuhnya virtual.
5. Untuk menguji sesi pukul 20.00, klik mulai sekitar pukul 19.59 JST. Untuk Breakout, sinyal paling cepat sekitar pukul 20.20. Tidak ada keharusan bertransaksi. Biarkan program Python dan laptop menyala. Jangan tutup layar atau aktifkan sleep selama uji.
6. Klik **Hentikan simulasi** bila ingin keluar lebih awal. Unduh jurnal CSV bila ada transaksi. Tekan Ctrl+C di PowerShell untuk mematikan server.

Tidak perlu membuka akun. Tidak ada kolom untuk kredensial. Jangan mengirim uang atau menempelkan API key. Aplikasi tidak mengirim order sungguhan. Jurnal simulasi langsung disimpan di SQLite. Hasil uji historis tetap perlu diekspor ke CSV.

Dokumentasi teknis dan format CSV tersedia di [README.md](README.md).

## Alternatif: Docker Desktop

Hentikan aplikasi lokal, lalu jalankan `docker compose up -d --build` di folder project. Buka http://127.0.0.1:8765/ secara manual. Gunakan `docker compose logs -f` untuk log dan `docker compose ps` untuk status. Hentikan sesi dan unduh CSV sebelum `docker compose down`. Laptop harus tetap menyala selama simulasi. Docker tidak menghilangkan gangguan koneksi GMO Coin.

## Memilih strategi

Di **Pengaturan sesi**, pilih **Strategi**. Coba dulu **Demo sintetis** untuk memeriksa alur tanpa jaringan. Setelah mengubah parameter, jalankan ulang uji. Nama dan parameter pada hasil menunjukkan pengaturan yang benar-benar dipakai.

- **Breakout 15 menit** tetap menjadi pilihan awal. Sinyal pertama bisa muncul setelah empat candle ditutup.
- **EMA Crossover** memakai periode cepat 5 dan lambat 10. Periode cepat harus lebih pendek.
- **RSI Mean Reversion** memakai periode 14 dan ambang 30. Sinyal muncul saat RSI melewati ambang dari bawah.
- **Bollinger Bands** memakai periode 20 dan deviasi 2. Sinyal muncul saat harga penutupan kembali mencapai pita bawah setelah berada di bawahnya.

Tiga strategi indikator memakai 60 candle sebelum sesi. Untuk sesi 20.00–22.00 JST, siapkan CSV berisi 84 candle dari 15.00 sampai 21.55 JST. Semua candle harus berurutan dan volumenya positif. Demo dan GMO Coin mengambil data pemanasan otomatis. Tidak perlu menunggu lima jam setelah menekan **Mulai simulasi**.

Pada simulasi langsung, indikator dapat memberi sinyal sejak penutupan candle pertama. Parameter dikunci selama sesi aktif. Untuk memeriksa koneksi, gunakan **Lihat** di riwayat. Hasil demo memakai harga buatan.

## Membandingkan strategi (v0.5.0)

1. Buka **Uji historis**. Pilih **Demo sintetis** terlebih dahulu.
2. Tentukan jam sesi, modal virtual, fee dan slippage. Klik **Bandingkan semua strategi**.
3. Empat strategi diuji dengan parameter bawaan. Parameter yang sedang diedit
   pada form hanya digunakan oleh tombol **Jalankan uji** dan **Mulai simulasi**.
4. Periksa jumlah sesi valid, P&L bersih, jumlah transaksi, drawdown, profit factor,
   rata-rata hasil per transaksi, dan skenario slippage dua kali lipat.
5. Pilih GMO Coin untuk riset historis 7, 30 atau 90 hari. Perbandingan memuat
   histori sekali, tetap menggunakan pembatas REST dan cache yang sudah ada.
6. Unduh CSV untuk menyimpan laporan. Hasil perbandingan tidak ditulis ke jurnal
   simulasi langsung. Paruh awal dan akhir memakai modal awal masing-masing;
   ini pemeriksaan deskriptif, bukan validasi terhadap data yang belum terlihat.

Lihat [metodologi](docs/STRATEGY_COMPARISON.md). Data demo hanya untuk menguji aplikasi.

## Memeriksa riwayat simulasi

Buka **Riwayat & Analitik** untuk melihat sesi simulasi langsung, termasuk yang sudah tersimpan sejak v0.2.0. Tidak perlu membuat database baru.

1. Pilih rentang tanggal mulai sesi (JST), strategi, dan status. Klik **Terapkan** untuk memuat atau memperbarui hasil.
2. Klik **Lihat** untuk memeriksa pengaturan, harga masuk dan keluar, serta urutan kejadian saat koneksi terganggu.
3. Klik **Unduh CSV** untuk menyimpan seluruh hasil filter. Tabel menampilkan 20 sesi per halaman.
4. Gunakan **Atur ulang** untuk menghapus filter. Saat simulasi berjalan, kembali ke **Simulasi langsung** untuk menghentikannya.

Jika sesi dihentikan tanpa membeli BTC, saldo akhir tetap sama dengan modal awal dan P&L ditampilkan sebagai tanda pisah. Grafik baru muncul setelah ada transaksi tertutup. Grafik menjumlahkan hasil bersih tiap transaksi karena setiap sesi memakai modal awal sendiri. Hasil demo dan uji historis tidak masuk di sini.

Untuk melihat riwayat melalui terminal, pilih satu perintah sesuai cara menjalankan aplikasi.

```powershell
# Docker
docker compose exec -T trademori python app.py --history | ConvertFrom-Json | Format-Table created_at,status,trade_status,net_pnl,final_balance

# Python lokal
uv run --no-project --python 3.12 --with-requirements requirements.txt python app.py --history | ConvertFrom-Json | Format-Table created_at,status,trade_status,net_pnl,final_balance
```

Perintah menampilkan maksimal 20 sesi terbaru. Jika belum ada sesi, hasilnya kosong. Gunakan **Simulasi langsung** untuk membuat catatan pertama. Sesi yang dihentikan manual berstatus `stopped`. Sesi yang selesai normal berstatus `completed`.

- Docker memakai volume `trademori-data` di `/app/data`. Python lokal memakai `data/trademori.db` di folder proyek. Keduanya terpisah.
- Gunakan nama proyek Compose yang sama. Hindari `docker compose down -v` karena akan menghapus volume beserta riwayatnya.
- Setelah restart, sesi aktif sebelumnya dicatat sebagai `interrupted`. Jika ada posisi terbuka, statusnya `unresolved` tanpa harga jual atau laba akhir. Sesi baru dimulai dengan saldo virtual baru.
- Jika penulisan gagal, periksa ruang disk dan izin folder data. Biarkan server mencoba menyimpan ulang sebelum memulai ulang aplikasi.

## Pembaruan v0.9

Buat salinan jurnal sebelum menjalankan server baru. Migrasi otomatis mengubah skema
dari v1 ke v3. Baca [panduan pemulihan dan riset](docs/READINESS.md).
Server tetap khusus simulasi. Jangan masukkan kredensial ke dashboard.

## Research Lab

Buka tab Research Lab untuk membaca JSON v0.9.0 atau menjalankan riset baru.
Ikuti [panduan eksperimen](docs/RESEARCH_LAB.md).

Baca [panduan uji adaptif](docs/ADAPTIVE.md) untuk validasi, pemantauan
dan rangkaian sesi. Perintah `python -m trademori.gateway` hanya menunjukkan
status kunci. Tidak ada mode uang asli.
