# Menjalankan Trademori 0.2.0 di Windows

Sebelum memperbarui, hentikan simulasi lama dan unduh CSV. Sesi v0.1.x tidak bisa dipindahkan otomatis. Jika menjalankan Python lokal, tekan Ctrl+C di terminal lama. Gunakan folder proyek yang sama. Di halaman baru, pastikan terlihat **0.2.0**.

## Jika data GMO Coin terputus

- Sebelum memulai sesi, klik **Cek koneksi GMO Coin**. Tunggu hasil status pasar (status), harga terkini (ticker) dan contoh riwayat candle kemarin (klines). Ketiganya harus OK untuk pemeriksaan lengkap. Gunakan juga tombol ini setelah terjadi kesalahan.
- Perintah alternatif untuk pemeriksaan tanpa membuka browser adalah `uv run --no-project --python 3.12 python app.py --check`.
- Untuk gangguan sementara, aplikasi mencoba ulang satu kali. Jika koneksi tetap gagal atau harga tidak cukup baru, simulasi dihentikan dan tidak meneruskan posisi lama. Log sesi tersimpan di SQLite. Memuat ulang halaman akan mengambil sesi selama server yang sama masih berjalan. Catat pesan yang muncul di **Aktivitas sesi** sebelum memulai sesi baru.
- Bila **HTTP 429** muncul, tutup sesi lain dan tunggu sebelum mencoba lagi. Untuk **DNS** atau **Timeout**, periksa koneksi. Untuk **TLS**, periksa waktu Windows dan sertifikat tanpa mematikan verifikasi. Untuk **MAINTENANCE** atau **PREOPEN**, tunggu hingga pasar OPEN.
- Jika pemeriksaan berhasil namun simulasi kembali terputus, gunakan pesan yang muncul saat gagal. Cek koneksi yang berhasil setelahnya tidak meniadakan gangguan sebelumnya.

## Memulai

1. Ekstrak ZIP. Buka folder yang berisi `app.py` di File Explorer, klik kanan, pilih **Open in Terminal**.
2. Jalankan `uv run --no-project --python 3.12 python app.py`. Jika Python 3.11 atau lebih baru sudah tersedia, bisa juga pakai `py app.py`.
3. Buka http://127.0.0.1:8765/ jika browser tidak terbuka sendiri. Tampilan pertama berisi **data buatan**. Hasil pengujian pasar ada di [study/RESULTS.md](study/RESULTS.md).
4. Gunakan **Uji historis** lalu pilih **GMO Coin · Historis** untuk harga riil. Untuk simulasi ke depan, buka **Simulasi langsung** dan tekan **Mulai simulasi**. Harga dari internet, saldo dan posisi sepenuhnya virtual.
5. Untuk menguji sesi pukul 20.00, klik mulai sekitar pukul 19.59 JST. Sinyal paling cepat sekitar pukul 20.20. Tidak ada keharusan bertransaksi. Biarkan program Python dan laptop menyala. Jangan tutup layar atau aktifkan sleep selama uji.
6. Klik **Hentikan simulasi** bila ingin keluar lebih awal. Unduh jurnal CSV bila ada transaksi. Tekan Ctrl+C di PowerShell untuk mematikan server.

Tidak perlu membuka akun. Tidak ada kolom untuk kredensial. Jangan mengirim uang atau menempelkan API key. Aplikasi tidak mengirim order sungguhan. Jurnal simulasi langsung disimpan di SQLite. Hasil uji historis tetap perlu diekspor ke CSV.

Dokumentasi teknis dan format CSV tersedia di [README.md](README.md).

## Alternatif: Docker Desktop

Hentikan aplikasi lokal, lalu jalankan `docker compose up -d --build` di folder project. Buka http://127.0.0.1:8765/ secara manual. Gunakan `docker compose logs -f` untuk log dan `docker compose ps` untuk status. Hentikan sesi dan unduh CSV sebelum `docker compose down`. Laptop harus tetap menyala selama simulasi. Docker tidak menghilangkan gangguan koneksi GMO Coin.

## Memeriksa riwayat simulasi

Server membuat database saat pertama kali dijalankan. Pilih satu perintah sesuai cara kamu menjalankan aplikasi.

```powershell
# Docker
docker compose exec -T trademori python app.py --history | ConvertFrom-Json | Format-Table created_at,status,trade_status,net_pnl,final_balance

# Python lokal
uv run --no-project --python 3.12 python app.py --history | ConvertFrom-Json | Format-Table created_at,status,trade_status,net_pnl,final_balance
```

Perintah menampilkan maksimal 20 sesi terbaru. Jika belum ada sesi, hasilnya kosong. Gunakan **Simulasi langsung** untuk membuat catatan pertama. Sesi yang dihentikan manual berstatus `stopped`. Sesi yang selesai normal berstatus `completed`.

- Docker memakai volume `trademori-data` di `/app/data`. Python lokal memakai `data/trademori.db` di folder proyek. Keduanya terpisah.
- Gunakan nama proyek Compose yang sama. Hindari `docker compose down -v` karena akan menghapus volume beserta riwayatnya.
- Setelah restart, sesi aktif sebelumnya dicatat sebagai `interrupted`. Jika ada posisi terbuka, statusnya `unresolved` tanpa harga jual atau laba akhir. Sesi baru dimulai dengan saldo virtual baru. Dashboard belum menampilkan riwayat sesi lama.
- Jika penulisan gagal, periksa ruang disk dan izin folder data. Biarkan server mencoba menyimpan ulang sebelum memulai ulang aplikasi.
