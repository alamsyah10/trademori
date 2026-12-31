# Trademori v0.9 · panduan pengujian

Semua order tetap virtual. Tidak ada endpoint untuk mengirim, membatalkan atau
menutup pesanan bursa. Mode akun opsional hanya dijalankan dari terminal.
Jangan mengandalkan aplikasi ini untuk mengawasi posisi sungguhan.

Contoh berikut menggunakan Docker Compose dari direktori proyek. Untuk menjalankan
secara lokal, ganti `docker compose exec -T trademori python` dengan
`uv run --no-project --python 3.12 --with-requirements requirements.txt python`.
Database Docker dan lokal terpisah.

## Sebelum memperbarui

Hentikan sesi virtual. Pastikan jurnal tersimpan. Untuk server v0.5 yang masih
berjalan, simpan backup di luar volume. Pakai nama baru setiap kali.

```powershell
docker compose exec -T trademori python -c "import sqlite3 as s; a=s.connect('file:data/trademori.db?mode=ro',uri=True); b=s.connect('/tmp/before-v09.db'); a.backup(b); assert b.execute('PRAGMA quick_check').fetchone()[0]=='ok'; b.close(); a.close()"
docker compose cp trademori:/tmp/before-v09.db ./before-v09.db
docker compose stop
```

Pindahkan salinan ke tempat aman. Untuk instalasi uv, hentikan server dan
salin direktori data lengkap. Jangan menjalankan versi lama dengan database
yang telah dimigrasikan. Startup v0.9 menjalankan migrasi berurutan v2 dan v3.

## Simulasi dan kendali

Sesudah rebuild, buka http://127.0.0.1:8765/ dan mulai simulasi. Setelah tiap
candle lengkap, lihat nilai indikator dan syarat yang belum terpenuhi. Tanpa
sinyal sampai menit 90 berarti sesi selesai. Posisi yang sudah terbuka masih
dipantau sampai batas 120 menit. Riwayat lama tidak diisi ulang.

```powershell
docker compose exec -T trademori python -m trademori.ops check
docker compose exec -T trademori python -m trademori.risk status
docker compose exec -T trademori python -m trademori.risk halt --note "uji penghentian"
docker compose exec -T trademori python -m trademori.risk resume --note "sesi berhenti dan jurnal diperiksa"
docker compose exec -T trademori python -m trademori.ops watch
```

Halt memblokir sesi baru dan meminta worker berhenti pada pemeriksaan berikutnya.
Periksa status akhirnya. Jika bid tidak valid, posisi bisa menjadi unresolved.
Resume hanya membuka halt manual. Watch mencetak perubahan dan bunyi terminal
jika didukung setiap pemeriksaan 15 detik. Hentikan dengan Ctrl+C. Check keluar
dengan kode 1 jika ada peringatan, termasuk saat memegang posisi. Health HTTP
memeriksa heartbeat 60 detik dan akses jurnal, tanpa menjamin data pasar segar.
Hanya satu server boleh menggunakan file jurnal pada filesystem lokal yang sama.

Batas awal simulasi ditetapkan dalam risk.py untuk seluruh jurnal, termasuk
riwayat sebelum upgrade. Batas berbasis realisasi memakai JST, minggu mulai
Senin. Blokir saat hasil harian ≤ −¥75, mingguan ≤ −¥150, tiga entry per hari,
30 menit setelah rugi, 24 jam setelah tiga rugi beruntun, atau drawdown hasil
kumulatif dari puncak ≥ ¥250. Batas drawdown berlaku permanen pada jurnal ini.
Untuk eksperimen baru setelah evaluasi, arsipkan jurnal dan gunakan instalasi
terisolasi baru. Spread maksimum 0,3% dari bid. Modal virtual maksimal ¥5.000
per sesi. Angka ini asumsi pengujian. Risiko aktual dan rugi posisi terbuka
tidak dibatasi oleh angka tersebut. Uji historis tidak menerapkan batas jurnal.

Jika posisi unresolved, periksa detail sesi dan penyebabnya dahulu. Ganti
SESSION_ID dengan id dari risk status. Review hanya untuk posisi simulasi.
Tidak mengubah P&L. Restart server jika posisi masih ada di memori.

```powershell
docker compose exec -T trademori python -m trademori.risk review --session SESSION_ID --note "alasan peninjauan"
docker compose restart trademori
docker compose exec -T trademori python -m trademori.shadow SESSION_ID
```

Shadow tersedia untuk sesi baru dengan entry WebSocket. Sampai 20 level per
sisi dipakai dalam rentang slippage. Sisa yang tidak terisi dibatalkan secara
virtual. Jumlah jual dibatasi hasil beli. Jika ada sisa BTC, net_jpy tetap
null. Shadow menggunakan kuantitas dan biaya paper, tanpa antrean, latensi,
atau validasi lot bursa. Laporan bisa berbeda dari hasil paper.

## Riset terpisah

```powershell
docker compose exec -T trademori python -m trademori.research fetch --days 365 --hours 8 14 20
docker compose exec -T trademori python -m trademori.research run --days 365 --hours 8 14 20 --train 60 --test 30
docker compose exec -T trademori python -m trademori.research list
docker compose exec -T trademori python -m trademori.research show --id 1
```

Gunakan --end YYYY-MM-DD yang sama agar tanggal tidak bergeser. Jam 06–22 JST.
Unduh saat paper idle, satu proses saja. Rate limiter terpisah per proses.
Ulangi fetch bila terputus untuk melanjutkan hari yang belum tersimpan.
Hari yang sudah tersimpan tidak diunduh ulang. Periksa cakupan sebelum
menginterpretasikan hasil. Hari tanpa 60 candle pemanasan dan 24 candle sesi
yang lengkap dengan volume positif dikeluarkan. Fold kosong dilewati.
Setiap jam dinilai terpisah. Pemenang dipilih dari net periode latihan,
atau cash bila tidak ada hasil positif. Modal direset per fold. Periksa
selected_net, stress_net (slippage dua kali), regime_net (perubahan pemanasan
di atas atau di bawah ±0,5%) dan unused_tail. Bootstrap mengambil ulang net
transaksi dengan pengembalian 1.000 kali, seed 42, minimal dua transaksi.
Korelasi waktu dan kerugian intratransaksi tidak dimodelkan. Simpan sampel
baru yang belum dipakai untuk memilih jam atau parameter.

## Akun opsional

Buat key khusus dengan izin baca saja. Jangan izinkan trading atau penarikan.
Gunakan terminal interaktif tanpa -T. Ganti angka dengan saldo tersedia yang
diharapkan. Jangan kirim key, secret atau keluaran privat ke GitHub.

```powershell
docker compose exec trademori python -m trademori.account --jpy 5000 --btc 0
```

Input key dan secret memakai getpass. Hanya GET assets, activeOrders,
latestExecutions dan symbols. Selisih saldo, order aktif atau halaman eksekusi
penuh memerlukan pemeriksaan manual. Cakupan hanya halaman pertama BTC spot,
maksimal 100 baris per daftar. Hasil tidak mengautentikasi izin key dan tidak
mencocokkan setiap fill bursa dengan ledger lokal. Aturan lot dari symbols
hanya ditampilkan. Lihat [dokumentasi GMO](https://api.coin.z.com/docs/en/).
Integrasi ini diuji dengan fixture, tanpa akun nyata.

## Backup dan pemulihan

```powershell
docker compose exec -T trademori python -m trademori.ops backup /tmp/journal-01.db
docker compose cp trademori:/tmp/journal-01.db ./journal-01.db
```

Backup hanya mencakup trademori.db. Simpan salinan di luar container. Untuk
uji pemulihan, gunakan volume baru terpisah, salin backup ke direktori proyek
sebagai journal-01.db dan jalankan perintah berikut dari PowerShell.

```powershell
docker compose -p trademori-restore run --rm --no-deps --build -v "${PWD}:/input:ro" trademori python -m trademori.ops restore /input/journal-01.db
docker compose -p trademori-restore run --rm --no-deps trademori python app.py --history
```

Restore menolak tujuan yang sudah ada. Gunakan nama proyek berbeda untuk
pengujian berikutnya. Startup server pertama mengubah sesi lama yang aktif
menjadi interrupted atau unresolved. Jangan gunakan down -v pada volume asli.
