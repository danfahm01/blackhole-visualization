# BLACK HOLE: Relativistic Accretion & Gravitational Lensing Simulation

Simulasi black hole Schwarzschild di Blender. Setiap sampel kamera adalah satu null geodesic yang diintegrasikan dengan RK4 di dalam Cycles, di GPU, lewat shader OSL. Citra disk di atas dan di bawah bayangan, photon ring, dan distorsi bintang berasal dari integrasi tersebut. Tidak ada yang digambar manual.

## Persyaratan

| | |
|---|---|
| Blender | Dibuat dan diuji dengan **5.2.6 LTS**. Skrip memakai API 5.x dan tidak berjalan di 4.x. |
| GPU | NVIDIA RTX dengan driver OptiX. Diuji di RTX 4050 Laptop 6 GB. |
| Tanpa OptiX | Skrip otomatis memakai CPU. Hasilnya seharusnya sama, tetapi jauh lebih lambat (belum diuji). Cycles menjalankan OSL di GPU hanya lewat OptiX, tidak lewat CUDA, HIP, atau Metal. |
| Python + NumPy | Hanya untuk `physics_validation.py` di luar Blender. |
| Disk | Sekitar 1 GB untuk 300 frame PNG. |

Render OSL pertama menunggu kompilasi kernel OptiX (sekitar 3 menit di mesin uji). Setelah itu kernel tersimpan di cache.

## Menjalankan

Jalankan dari folder `BLACK_HOLE_PROJECT`. Ganti `blender` dengan jalur lengkap `blender.exe` bila tidak ada di PATH.

```powershell
blender -b --factory-startup -P blender/build_scene.py
```
```powershell
blender -b blender/black_hole_scene.blend -P rendering/render_animation.py -- --still 300
```
```powershell
blender -b blender/black_hole_scene.blend -P rendering/render_animation.py
```
```powershell
blender -b blender/black_hole_scene.blend -P rendering/render_animation.py -- --encode-only
```

Berturut-turut: membangun ulang `.blend`, merender satu still, merender animasi, dan membuat MP4. Animasi yang terputus dapat dilanjutkan dengan perintah yang sama, karena frame yang sudah ada dilewati. **Hapus isi `output/frames` setelah mengubah scene**, supaya frame lama tidak ikut terpakai.

Opsi lain: `--mode PREVIEW`, `--quality preview`, `--frames 61-150`, `--scale 50`, `--samples 32`.

Untuk membukanya di antarmuka Blender dengan GPU, tampilan kamera, dan viewport *Rendered* langsung aktif:

```powershell
blender blender/black_hole_scene.blend -P blender/open_scene.py
```

Tekan Spasi untuk memutar. Kamera dan parameter bisa diubah langsung, dan lensing ikut diperbarui. Jika membuka `.blend` tanpa skrip ini, pilih OptiX di *Preferences > System* dan *GPU Compute* di *Render Properties*.

## Versi interaktif (localhost)

```powershell
python web/server.py
```

Browser terbuka di http://localhost:8137. Tidak perlu Blender atau NumPy. Server hanya bisa diakses dari komputer ini, dan berhenti dengan Ctrl+C.

| Aksi | Hasil |
|---|---|
| Seret, atau tombol panah | Memutar kamera |
| Gulir, cubit, atau + dan - | Mendekat dan menjauh |
| Shift atau klik kanan + seret | Menggeser posisi di layar (klik ganda: kembali ke tengah) |
| Spasi | Jeda. Gambar diam dihaluskan sampai 96 sampel |
| Arahkan kursor | Radius, pergeseran frekuensi g, dan kecepatan lokal di titik itu |

`web/blackhole.frag` memakai persamaan, langkah RK4, dan rumus g yang sama dengan shader Blender, dan nilai awalnya dari `config.json`. Perbedaannya: pola noise dan bintang tidak identik, turbulensi memakai lebih sedikit oktaf, disk memakai satu sampel ketebalan saat bergerak, dan AgX berupa aproksimasi. Tombol **Uji solver** membandingkan hasil GPU dengan solver presisi ganda.

Resolusi turun otomatis bila GPU kewalahan. Di laptop dengan dua GPU, browser sering memakai GPU Intel. Untuk memakai NVIDIA: *Settings > System > Display > Graphics*, pilih browser, *High performance*, lalu mulai ulang browser.

## Dua mode (view layer)

| View layer | Isi | Lensing |
|---|---|---|
| **SCIENTIFIC** | Kubah `Gravitational_Lensing` dengan shader geodesik | Dihitung numerik |
| **PREVIEW** | Mesh, Geometry Nodes, 30.000 partikel instanced | **Tidak ada**, ruang datar |

Cycles hanya merambatkan sinar lurus, sehingga mesh biasa tidak bisa ikut melengkung. Karena itu disk pada mode SCIENTIFIC dihitung di dalam shader, dan partikel Geometry Nodes hanya tampil di PREVIEW. Padanan partikel di shader adalah "plasma knots", yang memakai hukum orbit yang sama.

## Mengatur simulasi

Ubah `config.json`, lalu jalankan `build_scene.py` lagi. Beberapa nilai juga bisa diubah langsung sebagai *Custom Property* di Blender.

| Yang diatur | `config.json` | Di Blender |
|---|---|---|
| Kecepatan animasi | `time.time_scale_m_per_second` | `BH_Controller["time_scale"]` |
| Massa | `black_hole.mass_solar` | - |
| Radius disk | `disk.r_inner` (minimal 6), `disk.r_outer` | - |
| Kecerahan disk | `disk.emission_gain` | `Disk_Emission["gain"]` |
| Warna | `disk.display_*` | node `Geodesic_Lensing` |
| Turbulensi | `disk.turbulence_strength`, `seed` | node `Geodesic_Lensing` |
| Doppler dan redshift (0 = mati, 1 = fisis) | `effects.*` | `Doppler_Emission`, `Gravitational_Redshift` |
| Bintang dan nebula | `effects.*_intensity` | `Starfield`, `Nebula` |
| Bloom | `render.glare_strength` | `Atmospheric_Glow["strength"]` |
| Kamera | `animation.camera_keys` | keyframe `distance`, `elevation_deg`, `azimuth_deg`, `roll_deg` pada `Main_Camera` |

**Tentang massa.** Seluruh geometri dihitung dalam satuan m = GM/c², jadi bentuk gambar tidak bergantung pada massa. Massa hanya menentukan arti satu satuan. Untuk 10⁸ massa Matahari, 1 m = 1,48×10⁸ km dan satu detik film setara 1,5 jam. Untuk membuat black hole lebih besar di layar, dekatkan kamera.

## Validasi

```powershell
blender -b blender/black_hole_scene.blend -P rendering/validate_shader.py
```
```powershell
python physics/physics_validation.py
```
```powershell
blender -b --factory-startup -P rendering/check_motion.py
```

Perintah pertama mengukur shader dari frame EXR. Perintah kedua menjalankan semua tes fisika dan menulis `VALIDATION_REPORT.md`. Perintah ketiga memeriksa kedipan dan lompatan pada frame final.

## Struktur

```
config.json                    semua parameter
blender/build_scene.py         membangun .blend
blender/geodesic_lensing.osl   ray tracer geodesik (disalin ke dalam .blend)
physics/                       rumus analitik, solver, model disk, validasi
rendering/                     render, compositor, validasi shader, cek gerakan
web/                           versi interaktif di browser
output/                        preview, frame, MP4
documentation/                 dokumen ini, fisika, laporan validasi
```

Penjelasan matematika dan fisika ada di `PHYSICS_DOCUMENTATION.md`.
