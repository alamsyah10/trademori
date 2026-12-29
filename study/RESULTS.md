# Uji awal BTC/JPY spot · 30 September–28 Desember 2026

**Keputusan sementara: lanjutkan simulasi saja.** Pada sesi pukul 20.00–22.00 JST, strategi ini tertinggal dari menyimpan modal sebagai kas. Uji ini menggunakan candle historis, bukan transaksi yang terjadi di akun nyata.

| Metrik | Hasil |
|---|---:|
| Modal awal | ¥5.000 |
| Hari kalender | 90 |
| Sesi dengan data lengkap | 81 |
| Sesi lengkap tanpa sinyal | 46 |
| Transaksi | 35 |
| Untung / rugi setelah biaya | 9 / 26 |
| Target / stop / penutupan karena waktu | 3 / 3 / 29 |
| Laba setelah slippage, sebelum fee, untuk ukuran posisi yang sama | +¥43,04 |
| Estimasi fee | ¥140 |
| Hasil bersih sebelum pajak | −¥96,96 (−1,94%) |
| Saldo akhir | ¥4.903,04 |
| Penurunan maksimum dari puncak saldo akhir sesi | 2,15% |
| Rata-rata hasil per transaksi | −¥2,77 |
| Hasil jika asumsi slippage dua kali lipat | −¥169,69 |

## Interpretasi

Sebanyak 29 dari 35 posisi ditutup karena sesi berakhir. Target 1,6% jarang tercapai dalam jendela ini. Meskipun selisih jual dan beli secara agregat positif setelah slippage, jumlahnya belum cukup untuk menutup biaya dalam model. Menaikkan modal akan mengubah ukuran risiko dan pembulatan, tanpa memberi bukti bahwa sinyalnya bagus.

Dua potongan waktu di bawah diuji terpisah dengan saldo awal ¥5.000 masing-masing. Hasil kedua potongan tidak persis menjumlah ke hasil keseluruhan karena ukuran posisi bergantung pada saldo.

| Periode | Transaksi | Hasil bersih |
|---|---:|---:|
| 30 Sep–28 Nov 2026 | 20 | −¥88,79 |
| 29 Nov–28 Des 2026 | 15 | −¥7,15 |

## Cara memeriksa

1. Di aplikasi pilih **GMO Coin · Historis**, 90 hari, hari terakhir 2026-12-28, sesi 20.00–22.00 JST. Pertahankan modal ¥5.000, fee 0,05% dan slippage 0,05% per sisi. Jalankan uji. Data dari API bisa direvisi oleh penyedia.
2. Periksa `sessions.csv` untuk saldo per hari. Sembilan sesi tidak memiliki 24 candle lengkap dengan volume positif. Hasil periode tersebut tidak diketahui. Pengabaian sesi ini dapat memengaruhi estimasi.
3. Periksa `transactions.csv`. Kolom `qty` dalam BTC. Kolom `entry` dan `exit` sudah menyertakan slippage. `planned` adalah estimasi rugi di stop. `net` sudah dikurangi fee. Jam keluar menunjukkan awal candle, bukan detik eksekusi.
4. Jika mengubah aturan, catat hipotesisnya sebelum menguji dan sisihkan periode baru yang belum pernah dipakai untuk merancang aturan. Bandingkan lagi dengan tetap memegang kas.

Sumber harga: [GMO Coin Public API](https://api.coin.z.com/docs/en/), klines, simbol BTC spot, interval 5min. Estimasi biaya dibulatkan ke atas per sisi dengan satu eksekusi, tanpa pengembalian pecahan biaya dari bursa. Hasil aktual dapat berbeda karena pengembalian biaya, spread, likuiditas, eksekusi parsial, pajak dan waktu respons. Lihat [aturan bursa](https://coin.z.com/jp/corp/product/info/exchange/). Hasil ini belum menguji order riil, daya tahan saat laptop mati, ataupun keuntungan di masa depan.
