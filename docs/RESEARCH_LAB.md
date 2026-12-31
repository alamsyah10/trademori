# Research Lab · v0.9.1

Research Lab hanya menjalankan simulasi. Hentikan sesi aktif sebelum memulai pekerjaan.
Buka JSON lokal untuk membaca laporan terdahulu tanpa mengunggahnya ke server
(maksimum 20 MB). Hanya buka laporan dari sumber tepercaya.

## Eksperimen baru

1. Pilih tanggal akhir hari bursa yang sudah lengkap. Masukkan hingga tiga jam JST
   antara 06 dan 22, misalnya 8,14,20. Dashboard menerima hingga 730 hari.
2. Unduh candle dengan rentang dan jam yang sama. Unduhan yang terputus dapat
   diulang karena cache disimpan per hari bursa. Jalankan Audit cache.
   Setiap sesi membutuhkan 60 candle pemanasan dan 24 candle sesi lima menit.
   Slot hilang dan volume nol dihitung terpisah. Data ganda ditolak.
   Penyebab seperti pemeliharaan bursa tidak dapat dipastikan dari candle.
3. Pilih biaya manual atau ambil snapshot aturan publik BTC dari GMO Coin.
   Periksa pilihan sebelum menjalankan riset. Snapshot menggunakan biaya taker,
   batas ukuran, step dan tick. Biaya maker hanya sebagai referensi. Aturan
   saat pengambilan mungkin berbeda dari aturan historis. Spread penuh dibagi
   dua per sisi. Slippage berlaku per sisi dan digandakan dalam uji stres.
   Pembulatan fee ke atas atau presisi penuh adalah asumsi simulasi.
   Candle tidak merekam antrean order atau jumlah yang benar-benar bisa terisi.
4. Jalankan riset. Dashboard mendukung satu pekerjaan sekaligus dengan batas
   30 menit. Jika waktu habis, coba rentang lebih pendek atau satu jam.
   Pilih eksperimen tersimpan untuk meninjau hasil dan unduh JSON jika diperlukan.

## Cara membaca hasil

Optimasi menguji tiga konfigurasi untuk setiap keluarga strategi (breakout,
EMA, RSI, Bollinger) dengan dua pasangan stop/target, total 24 kombinasi.
Tanpa optimasi hanya konfigurasi bawaan yang diuji. Pemilihan memakai
data latihan yang memenuhi minimum transaksi. Jika tidak ada yang memenuhi
minimum dengan P&L positif, pilihan otomatis adalah cash dengan hasil nol.
Baris keluarga dengan sampel kecil menampilkan konfigurasi bawaan untuk
perbandingan. Hasil keluarga itu tidak dipilih otomatis.

Setiap periode pengujian memakai modal awal sendiri. Grafik menjumlahkan
P&L pilihan otomatis tanpa bunga majemuk. Drawdown pada tabel adalah nilai
maksimum per periode. Naik dan turun memakai perubahan lebih dari 0,5%
ke masing-masing arah selama pemanasan. Sisanya masuk kategori datar.
Periode tanpa hari valid di latihan atau pengujian dilewati. Sisa hari yang
tidak membentuk periode penuh dan hari cadangan tidak masuk penilaian.
Cadangan tetap masuk audit data. Data yang pernah ditinjau sebelumnya
tidak menjadi sampel independen hanya karena diberi label cadangan.

## Contoh CLI Docker

Gunakan tanggal akhir yang sudah lengkap. Jalankan unduhan sebelum evaluasi.

```powershell
docker compose exec -T trademori python -m trademori.research fetch --end 2026-12-30 --days 365 --hours 8 14 20
docker compose exec -T trademori python -m trademori.research audit --end 2026-12-30 --days 365 --hours 8 14 20
docker compose exec -T trademori python -m trademori.research run --end 2026-12-30 --days 365 --hours 8 14 20 --train 60 --test 30 --reserve 30 --min-trades 5 --optimize
```

Gunakan rules-fetch dan rules-list untuk snapshot. Tambahkan `--rules-id N`
dengan nomor yang tersedia jika ingin menggunakannya. CLI berjalan terpisah
dari antrean dashboard. Hindari menjalankan keduanya bersamaan.
