# Trademori 0.9.9 · panduan eksperimen

Aplikasi tetap simulasi. Tidak perlu kunci API. Tidak ada pengaturan untuk membuka order asli.

## Uji adaptif

1. Buka Research Lab dan Eksperimen baru. Isi tanggal lengkap, rentang, jam JST,
   modal, biaya, spread penuh, cadangan akhir, dan opsi snapshot BTC seperti sebelumnya.
   Unduh candle bila diperlukan. Audit cache tetap memeriksa sesi dua jam.
2. Pada bagian Validasi strategi tetap, pilih Adaptif atau satu aturan dan durasi
   2, 4 atau 8 jam. Klik Uji adaptif. Tombol Jalankan riset tetap menjalankan
   walk-forward empat strategi lama. Nilai latihan, uji, min transaksi dan optimasi
   tidak memengaruhi Uji adaptif. Gunakan rentang lebih panjang dari cadangan.
3. Periksa tanggal bersama. Unduh JSON validasi sebelum menjalankan pekerjaan
   lain. File ini untuk analisis terpisah. Pembaca laporan lama hanya menerima
   format eksperimen walk-forward. Output memuat daftar hari, tanggal yang
   ditolak per jam, konfigurasi, hash candle dan setiap transaksi di rows[].fills.

Contoh setelah cache tersedia, dari PowerShell di root proyek

```powershell
docker compose exec -T trademori python -m trademori.research bench --end 2026-12-30 --days 365 --hours 8 14 20 --reserve 30 --spread 0.05 --duration 2 --mode adaptive | Set-Content -Encoding utf8 validation.json
```

CLI di atas memakai biaya manual. Tambahkan --rules-id dengan ID snapshot yang
ada untuk memodelkan tick dan lot. Jangan menjalankan dua pekerjaan sekaligus.

## Aturan dan batas interpretasi

- Jendela berjalan 60 candle 5 menit yang sudah tutup. Agregasi JST hanya
  menggunakan interval 15, 30 dan 60 menit yang lengkap. Tren memakai empat
  jam lengkap, EMA 4/10 pada 15 menit, konfirmasi 30 menit dan ADX Wilder 14.
  ATR 14 relatif harus 0,02–1,2%. Ambang merupakan hipotesis awal.
- Saat tren naik dan ADX minimal 23, uji breakout tertinggi 12 candle dengan
  volume relatif minimal 1,5 atau pemulihan EMA 9 dengan volume minimal rata-rata.
  Pada pasar mendatar (ADX di bawah 20 dan perubahan absolut di bawah 0,5%),
  uji pemulihan melewati VWAP 12 candle dikurangi satu ATR. VWAP memakai
  harga tipikal candle. Kondisi lain menunggu.
- Tiap jam memakai hari yang sama. Hari tanpa 60 candle awal dan seluruh sesi
  valid dikeluarkan. Kalender Sabtu 09.00 hingga sebelum 11.10 JST hanya
  pendekatan jadwal pemeliharaan dan pre-open. Cadangan akhir tidak diuji.
  Kalender ini tidak memperbaiki data hilang. Laporan lama tidak diubah.
- Entry pertama pada open berikutnya. Jarak stop dua ATR relatif dibatasi
  0,4–2%, target dua kali jarak itu. Risiko terencana 0,5% dari modal virtual,
  dengan pemeriksaan lot dan fee. Setelah kenaikan satu jarak stop, trailing
  mengikuti close dan tidak turun lagi. Lantai harga masuk masih terkena biaya.
  Gap dapat melebihi rencana. Stop didahulukan bila candle menyentuh dua batas.
- Modal diatur ulang per sesi. Kolom tanpa biaya memakai harga mentah pada
  transaksi, jumlah BTC dan waktu exit yang sama. Selisih berasal dari fee,
  spread, slippage dan tick. Ini bukan simulasi ulang yang mengubah ukuran order.
  Hari yang sudah dilihat tidak independen. Jangan menyimpulkan keuntungan dari
  hasil sintetis, jumlah transaksi kecil atau pemilihan jam setelah melihat data.

## Simulasi langsung

Centang Adaptif pada tab Simulasi langsung agar pilihan strategi biasa diabaikan.
Mulai dari satu sesi. Pilih 1–12 sesi untuk pengulangan. Tiap sesi berdurasi
maksimum dua jam, dengan maksimal satu transaksi dan batas masuk 90 menit.
Sesi berikutnya dimulai pada batas lima menit setelah sesi sebelumnya selesai,
termasuk bila tidak ada sinyal. Batas risiko diperiksa ulang. Stop manual,
halt, status terputus atau posisi belum selesai menghentikan rangkaian.
Sesi tidak dilanjutkan otomatis setelah restart.

Paper memakai ask/bid aktual dan trailing per pembaruan harga. Entry adaptif
memerlukan imbalance lima level nonnegatif, dihitung sebagai selisih volume
bid dan ask dibagi jumlahnya. Sampel disimpan sekitar tiap 10 detik. Backtest
candle tidak memiliki riwayat depth dan memakai trailing per close, sehingga
hasilnya bisa berbeda. Pantau aktivitas sesi dan jalankan perintah berikut.

```powershell
docker compose exec -T trademori python -m trademori.ops check
docker compose exec -T trademori python -m trademori.gateway
```

## Adapter terkunci

Adapter membentuk payload BTC spot LIMIT FAS. GMO.submit selalu menolak.
Hanya tes offline yang memakai simulator untuk memeriksa pencatatan intent,
timeout, duplikasi, pembatalan, transaksi parsial dan perbedaan saldo.
UNKNOWN memblokir percobaan berikutnya dan memerlukan pemeriksaan manual.
Rekonsiliasi menerima riwayat lengkap satu order yang sudah dikenali.
Tidak ada pengiriman, pembatalan, pencarian otomatis order ambigu atau
pemulihan akun riil. Periksa spesifikasi di https://api.coin.z.com/docs/
sebelum mengembangkan transport terpisah.
