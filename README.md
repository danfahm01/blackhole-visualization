# Black Hole Visualization

Simulasi black hole Schwarzschild yang bisa diputar langsung di browser, lengkap dengan versi render sinematik di Blender. Lintasan cahaya untuk setiap piksel dihitung dengan mengintegrasikan persamaan geodesik di GPU. Lengkungan disk, photon ring, dan distorsi bintang berasal dari perhitungan itu, bukan digambar manual.

**[Buka demo interaktif](https://blackholevisualization.netlify.app)** (tanpa instalasi, butuh browser dengan WebGL2)

![Render black hole dengan disk akresi yang melengkung akibat gravitational lensing](output/blackhole_preview.png)

## Daftar isi

- [Fitur](#fitur)
- [Mulai cepat](#mulai-cepat)
- [Kontrol](#kontrol)
- [Yang terlihat di gambar](#yang-terlihat-di-gambar)
- [Fisika](#fisika)
- [Validasi](#validasi)
- [Render dengan Blender](#render-dengan-blender)
- [Konfigurasi](#konfigurasi)
- [Struktur proyek](#struktur-proyek)
- [Deploy](#deploy)
- [Batasan](#batasan)
- [Referensi](#referensi)

## Fitur

- **Gravitational lensing numerik.** Setiap sinar diintegrasikan dengan RK4 dan langkah adaptif.
- **Disk akresi relativistik** dengan rotasi Kepler, profil suhu Shakura-Sunyaev, Doppler beaming, dan gravitational redshift.
- **Kamera bebas.** Putar, zoom, dan geser secara real-time. Saat dijeda, gambar dihaluskan sampai 96 sampel.
- **Pembacaan di kursor:** radius disk, pergeseran frekuensi g, dan kecepatan gas di titik yang ditunjuk.
- **Tampilan analisis:** peta pergeseran frekuensi dan urutan citra disk.
- **Uji solver di browser**, yang membandingkan hasil GPU dengan solver presisi ganda.
- **Film 1080p** 10 detik (300 frame), dirender dengan Blender Cycles: [blackhole_animation.mp4](output/blackhole_animation.mp4).

## Mulai cepat

### Langsung di browser

Buka [demo online](https://blackholevisualization.netlify.app), atau unduh [deploy/index.html](deploy/index.html) dan buka di browser. File itu berdiri sendiri dan tidak membutuhkan internet.

### Menjalankan di localhost

Butuh Python 3, tanpa paket tambahan.

```bash
git clone https://github.com/danfahm01/blackhole-visualization.git
cd blackhole-visualization
python web/server.py
```

Browser terbuka di `http://localhost:8137`. Hentikan server dengan `Ctrl+C`. Opsi yang tersedia: `--port 9000` dan `--no-browser`.

## Kontrol

| Aksi | Hasil |
|---|---|
| Seret atau tombol panah | Memutar kamera |
| Gulir, cubit, atau `+` / `-` | Mendekat dan menjauh |
| `Shift` + seret, atau klik kanan + seret | Menggeser posisi di layar |
| Klik ganda | Kembali ke tengah |
| `Spasi` | Jeda atau lanjut |
| Arahkan kursor | Menampilkan besaran fisika di titik itu |

Panel di kanan mengatur kamera, kecepatan waktu, disk, efek relativistik, langit, dan resolusi.

**Terasa berat?** Resolusi turun otomatis bila GPU kewalahan, dan bisa juga diatur di panel. Di laptop Windows dengan dua GPU, browser sering memakai GPU bawaan. Untuk menggantinya, buka *Settings > System > Display > Graphics*, pilih browser, lalu *High performance*.

## Yang terlihat di gambar

| Bagian | Penjelasan |
|---|---|
| Bayangan hitam | Arah pandang yang sinarnya jatuh ke horizon. Tepinya ditentukan oleh impact parameter kritis, 3√3 m ≈ 5,196 m. |
| Lengkungan di atas bayangan | Sisi belakang disk. Cahayanya dibelokkan melewati atas black hole. |
| Busur di bawah bayangan | Citra kedua: permukaan bawah disk yang cahayanya melewati bawah black hole. |
| Garis tipis di tepi bayangan | Photon ring, dari cahaya yang mengitari black hole sebelum sampai ke kamera. |
| Satu sisi lebih terang | Doppler beaming. Gas di sisi itu bergerak mendekati kamera. |

## Fisika

Satuan yang dipakai: G = c = M = 1, sehingga panjang dan waktu dinyatakan dalam m = GM/c².

| Radius | Nilai |
|---|---|
| Horizon | 2 m |
| Photon sphere | 3 m |
| ISCO (tepi dalam disk) | 6 m |

**Lintasan cahaya**, dengan u = 1/r:

$$u'' + u = 3u^2$$

**Rotasi disk:**

$$\Omega(r) = r^{-3/2}$$

**Pergeseran frekuensi**, gabungan Doppler dan redshift gravitasi:

$$g = \frac{\sqrt{1 - 3/r}}{1 - \Omega L_z/E} \cdot \frac{1}{\sqrt{1 - 2/r_0}}$$

dengan r₀ jarak kamera dari pusat black hole. Nilai g > 1 berarti cahaya bergeser ke biru, g < 1 ke merah.

Penurunan, metode numerik, dan pilihan artistik dijelaskan di [PHYSICS_DOCUMENTATION.md](documentation/PHYSICS_DOCUMENTATION.md).

## Validasi

Semua 55 pemeriksaan otomatis lulus. Beberapa hasilnya:

| Pemeriksaan | Terukur | Acuan |
|---|---|---|
| Impact parameter kritis, solver Python | 5,1961524228 | 5,1961524227 |
| Impact parameter kritis, dari piksel render Blender | 5,19643 | 5,19615 |
| Orde konvergensi RK4 | 4,13 | 4 |
| Piksel render yang salah klasifikasi (ditangkap atau lolos) | 0 | 0 |

Versi browser diuji terpisah di lima posisi kamera, masing-masing 43.200 sinar. Tidak ada sinar yang salah klasifikasi, dan galat sudut keluar terbesar 1,5×10⁻⁵ rad. Ulangi sendiri lewat tombol **Uji solver** di panel.

Untuk menjalankan tes fisika, yang juga menulis ulang laporannya:

```bash
pip install numpy
python physics/physics_validation.py
```

Hasil lengkap ada di [VALIDATION_REPORT.md](documentation/VALIDATION_REPORT.md).

## Render dengan Blender

Dibuat dan diuji dengan **Blender 5.2.6 LTS** dan GPU NVIDIA RTX (OptiX). Skripnya tidak berjalan di Blender 4.x. File `.blend` tidak disertakan di repo, jadi bangun dulu dengan perintah pertama.

```bash
# 1. Bangun scene
blender -b --factory-startup -P blender/build_scene.py

# 2. Render satu frame
blender -b blender/black_hole_scene.blend -P rendering/render_animation.py -- --still 300

# 3. Render seluruh animasi (bisa dilanjutkan bila terputus)
blender -b blender/black_hole_scene.blend -P rendering/render_animation.py

# 4. Buka scene di antarmuka Blender
blender blender/black_hole_scene.blend -P blender/open_scene.py
```

Ganti `blender` dengan jalur lengkap ke programnya bila tidak ada di PATH. Persyaratan, opsi render, dan dua mode tampilan dijelaskan di [panduan Blender](documentation/README.md).

## Konfigurasi

Parameter awal ada di [config.json](config.json) dan dipakai oleh versi web maupun Blender.

| Kunci | Arti |
|---|---|
| `black_hole.mass_solar` | Massa. Hanya mengubah skala satuan, bukan bentuk gambar. |
| `disk.r_inner`, `disk.r_outer` | Radius disk dalam m (`r_inner` minimal 6) |
| `disk.emission_gain` | Kecerahan disk |
| `disk.turbulence_strength` | Kekuatan pola plasma |
| `time.time_scale_m_per_second` | Kecepatan waktu simulasi |
| `effects.doppler`, `effects.gravitational_redshift` | 0 = mati, 1 = sesuai fisika |
| `animation.camera_keys` | Gerakan kamera untuk film |

Setelah mengubahnya, muat ulang halaman localhost. Untuk Blender, jalankan lagi `build_scene.py`.

## Struktur proyek

```
├── config.json        parameter simulasi
├── web/               versi interaktif: shader WebGL, antarmuka, server
├── deploy/            satu file HTML siap unggah
├── physics/           rumus analitik, solver geodesik, model disk, tes
├── blender/           pembuat scene dan shader OSL
├── rendering/         skrip render, validasi shader, contoh gambar
├── output/            film dan gambar pratinjau
└── documentation/     fisika, laporan validasi, panduan Blender
```

## Deploy

Halaman demo hanya terdiri dari satu file statis. Setelah mengubah `web/` atau `config.json`, buat ulang filenya:

```bash
python web/build_standalone.py
```

Salin `output/blackhole_interaktif.html` ke `deploy/index.html`, lalu unggah folder `deploy` ke hosting statis seperti Netlify, Cloudflare Pages, atau GitHub Pages. Kalau repo dihubungkan ke Netlify, isi *Publish directory* dengan `deploy` dan kosongkan *Build command*.

## Batasan

- Black hole tidak berputar (Schwarzschild). Solver Kerr tersedia di Python dan sudah diuji, tetapi belum dipakai untuk gambar.
- Turbulensi disk adalah pola noise yang mengikuti orbit Kepler, bukan simulasi MHD.
- Warna dan kecerahan disesuaikan untuk tampilan. Disk sungguhan pada massa ini jauh lebih panas dan akan tampak biru-putih.
- Selisih waktu tempuh cahaya antarbagian disk diabaikan.
- Pola plasma dan bintang di versi web tidak identik dengan versi Blender. Persamaan lensing dan pergeseran frekuensinya sama.
- Versi web belum diuji di ponsel.

## Referensi

Repositori berikut dipelajari sebagai acuan. Tidak ada kode yang disalin; yang diadopsi dari masing-masing tercatat di [dokumentasi fisika](documentation/PHYSICS_DOCUMENTATION.md#9-yang-dipelajari-dari-repositori-acuan).

- [MdKasif0/black-hole-blender](https://github.com/MdKasif0/black-hole-blender)
- [QwFRx/blackhole-sim](https://github.com/QwFRx/blackhole-sim)
- [talporat/black-hole-simulator](https://github.com/talporat/black-hole-simulator)
- [0xydev/blackhole](https://github.com/0xydev/blackhole)
- [crane206265/BHRayTracing](https://github.com/crane206265/BHRayTracing)
- [dachengx/geodesic-raytracer](https://github.com/dachengx/geodesic-raytracer)
