# Menjalankan Trademori 0.1.3 di Windows

Jika mengganti versi lama, tekan Ctrl+C di terminal lama dan tutup tab sebelumnya. Gunakan folder ekstraksi baru. Di halaman baru, pastikan terlihat **0.1.3**.

## Jika data GMO Coin terputus

- Sebelum memulai sesi, klik **Cek koneksi GMO Coin**. Tunggu hasil status pasar (status), harga terkini (ticker) dan contoh riwayat candle kemarin (klines). Ketiganya harus OK untuk pemeriksaan lengkap. Gunakan juga tombol ini setelah terjadi kesalahan.
- Perintah alternatif untuk pemeriksaan tanpa membuka browser adalah `uv run --no-project --python 3.12 python app.py --check`.
- Untuk gangguan sementara, aplikasi mencoba ulang satu kali. Jika koneksi tetap gagal atau harga tidak cukup baru, simulasi dihentikan dan tidak meneruskan posisi lama. Log sesi dipertahankan di halaman sampai mulai ulang. Hindari refresh. Catat pesan yang muncul di **Aktivitas sesi** sebelum memulai sesi baru.
- Bila **HTTP 429** muncul, tutup sesi lain dan tunggu sebelum mencoba lagi. Untuk **DNS** atau **Timeout**, periksa koneksi. Untuk **TLS**, periksa waktu Windows dan sertifikat tanpa mematikan verifikasi. Untuk **MAINTENANCE** atau **PREOPEN**, tunggu hingga pasar OPEN.
- Jika pemeriksaan berhasil namun simulasi kembali terputus, gunakan pesan yang muncul saat gagal. Cek koneksi yang berhasil setelahnya tidak meniadakan gangguan sebelumnya.

## Memulai

1. Ekstrak ZIP. Buka folder yang berisi `app.py` di File Explorer, klik kanan, pilih **Open in Terminal**.
2. Jalankan `uv run --no-project --python 3.12 python app.py`. Jika Python 3.11 atau lebih baru sudah tersedia, bisa juga pakai `py app.py`.
3. Buka http://127.0.0.1:8765/ jika browser tidak terbuka sendiri. Tampilan pertama berisi **data buatan**. Hasil pengujian pasar ada di [study/RESULTS.md](study/RESULTS.md).
4. Gunakan **Uji historis** lalu pilih **GMO Coin · Historis** untuk harga riil. Untuk simulasi ke depan, buka **Simulasi langsung** dan tekan **Mulai simulasi**. Harga dari internet, saldo dan posisi sepenuhnya virtual.
5. Untuk menguji sesi pukul 20.00, klik mulai sekitar pukul 19.59 JST. Sinyal paling cepat sekitar pukul 20.20. Tidak ada keharusan bertransaksi. Biarkan program Python dan laptop menyala. Jangan tutup layar atau aktifkan sleep selama uji.
6. Klik **Hentikan simulasi** bila ingin keluar lebih awal. Unduh jurnal CSV bila ada transaksi. Tekan Ctrl+C di PowerShell untuk mematikan server.

Tidak perlu membuka akun. Tidak ada kolom untuk kredensial. Jangan mengirim uang atau menempelkan API key. Aplikasi tidak mengirim order sungguhan. Data sesi berada di memori selama program berjalan. Pemuatan ulang halaman mengambil sesi yang sedang berjalan. Jika posisi belum terselesaikan, catat detailnya sebelum memulai ulang program.

Dokumentasi teknis dan format CSV tersedia di [README.md](README.md).

## Alternatif: Docker Desktop

Hentikan aplikasi lokal, lalu jalankan `docker compose up -d --build` di folder project. Buka http://127.0.0.1:8765/ secara manual. Gunakan `docker compose logs -f` untuk log dan `docker compose ps` untuk status. Hentikan sesi dan unduh CSV sebelum `docker compose down`. Restart container menghapus status sesi; laptop tetap harus menyala. Docker tidak menghilangkan gangguan koneksi GMO Coin.
