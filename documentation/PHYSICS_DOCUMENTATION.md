# Dokumentasi fisika

Satuan: G = c = M = 1, sehingga m = GM/c² = 1. Panjang dan waktu dinyatakan dalam m.

## 1. Ruang-waktu

Metrik Schwarzschild. Horizon rs = 2, photon sphere 3, ISCO 6, impact parameter kritis b_c = 3√3 ≈ 5,196.

## 2. Lintasan cahaya

Persamaan geodesik d²x^μ/dλ² + Γ^μ_αβ (dx^α/dλ)(dx^β/dλ) = 0, dengan kekekalan E dan L pada metrik ini, tereduksi menjadi

    u'' + u = 3u²,  u = 1/r        invarian: u'² + u² - 2u³ = 1/b²

**Sinar kamera.** Untuk pengamat statis di r0 dan sinar bersudut ψ dari arah radial:

    b = r0 sin ψ / √(1 - 2/r0)      u'(0) = -cos ψ / sin ψ · u0 √(1 - 2u0)

Setiap sinar berada pada satu bidang yang memuat black hole, e_r cos φ + e_2 sin φ.

**Integrasi.** RK4 dengan langkah adaptif h = min(0,10 ; 0,02/|u'|). Solver acuan di Python memakai step doubling dengan kontrol galat per sinar.

**Perpotongan disk.** Bidang sinar memotong ekuator tepat pada φ_n = atan2(-e_r,z ; e_2,z) + nπ. Langkah RK4 dipotong agar mendarat persis di sana, sehingga radius tabrakan tidak perlu diinterpolasi. n = 0 adalah citra utama, n = 1 citra kedua, dan n ≥ 2 membentuk photon ring. Sampai empat perpotongan diikuti.

**Akhir sinar.** u ≥ 1/2: ditangkap. u ≤ 0: lolos ke tak hingga, dan arah asimtotiknya dipakai untuk mengambil warna langit.

## 3. Disk akresi

- Orbit: θ = θ0 + Ω(r)t dengan Ω = r^(-3/2), eksak dalam waktu koordinat Schwarzschild.
- Kecepatan menurut pengamat statis lokal: β = √(1/(r-2)). Di ISCO nilainya 0,5, bukan 0,408 seperti rumus Newton √(1/r).
- Temperatur: T ∝ r^(-3/4)(1 - √(r_in/r))^(1/4), nol di r_in dan memuncak di (49/36) r_in ≈ 1,361 r_in.
- Opasitas: α = 1 - exp(-τ/μ), dengan μ kosinus sudut terhadap normal disk dalam kerangka gas. Tiga sampel di sepanjang sinar memberi kesan tebal.

## 4. Efek relativistik

    g = ν_obs/ν_em = √(1-2/r) / [γ(1 - β cos α)] / √(1-2/r0)
      = √(1-3/r) / (1 - Ω L_z/E) / √(1-2/r0)

Kedua bentuk identik, dan ini diuji. Shader memakai bentuk kedua. Faktor r0 memperhitungkan bahwa kamera berada pada jarak hingga.

- Intensitas spesifik: I_ν,obs = g³ I_ν,em. Akibatnya spektrum Planck bersuhu T tampak sebagai Planck bersuhu gT. Warna diambil dari gT.
- Intensitas bolometrik: I_obs = g⁴ I_em. Kecerahan memakai (gT)⁴.

Kedua hubungan ini setara dan tidak dikalikan dua kali.

## 5. Bagian yang artistik, bukan fisis

| Pilihan | Alasan |
|---|---|
| Warna memakai T_tampil = 5400 K · (gT/T_puncak)^1,75 | Disk di sekitar 10⁸ massa Matahari bersuhu sekitar 10⁵ K dan akan tampak biru-putih merata. Pemetaan ini menggesernya ke cahaya tampak. |
| Kecerahan dipangkatkan 0,8, yaitu (gT)^3,2 | Mengompresi rentang dinamis layar. Kontras Doppler di video **lebih lemah** daripada g⁴. |
| Filamen lebih terang dan lebih padat | Model fenomenologis. |
| Tepi luar memudar mulai 0,3 r_out | Mencegah tepi terpotong tajam. |
| Bloom, AgX, bintang, dan nebula | Sinematografi. |

Untuk kecerahan bolometrik murni, set `display_intensity_exponent` ke 1.

**Skala waktu.** 11 m per detik film. Periode orbit di ISCO adalah 92 m, atau 8,4 detik film. Parameter ini terpisah dari persamaan orbit.

## 6. Turbulensi

Noise prosedural dengan seed tetap, dievaluasi pada sudut awal θ0 = θ - Ω(r)t, sehingga setiap elemen mengikuti orbit Kepler. Karena geseran terus menggulung pola, dua generasi pola dengan umur 150 m dicampur bergantian. Ini **bukan** simulasi MHD.

## 7. Kerr (lanjutan)

`geodesic_solver.py` memuat solver Hamiltonian dalam koordinat Kerr-Schild: H = ½ g^μν p_μ p_ν, diintegrasikan dengan RK4. ISCO prograde dan retrograde, horizon, orbit foton, dan frame dragging tersedia dan diuji terhadap rumus analitik. Solver ini **belum disambungkan ke shader**, sehingga film sepenuhnya Schwarzschild dan `build_scene.py` menolak spin ≠ 0.

## 8. Batasan

- Kamera dianggap diam di setiap frame. Aberasi akibat gerakannya diabaikan.
- Aproksimasi "fast light": selisih waktu tempuh cahaya antarbagian disk diabaikan.
- Disk tipis di bidang ekuator, tanpa hamburan, tanpa pemanasan balik oleh cahaya disk sendiri, dan tanpa emisi di dalam ISCO.
- Shader memakai presisi tunggal. Galat terukur ada di `VALIDATION_REPORT.md`.
- Jika sebuah bintang hampir tepat di belakang black hole, muncul busur atau lingkaran tipis (cincin Einstein). Itu hasil fisis, bukan artefak.

## 9. Yang dipelajari dari repositori acuan

Keenam repositori dibaca kodenya. Tidak ada kode yang disalin.

| Repositori | Isi | Yang diadopsi |
|---|---|---|
| MdKasif0/black-hole-blender | Scene Blender prosedural. Lensing memakai Refraction BSDF (IOR 1,38), photon ring berupa mesh. | Susunan koleksi dan atribut partikel. Pendekatan lensing-nya **tidak** dipakai karena bukan geodesik. |
| QwFRx/blackhole-sim | Ray tracer Python/Numba, bentuk Kartesius, langkah adaptif. | Gagasan mengumpulkan emisi di setiap perpotongan ekuator dan langit dengan seed tetap. |
| talporat/black-hole-simulator | GLSL, Hamiltonian Kerr-Schild. | Cross-fade dua fase pola agar geseran tidak menggulung tanpa batas, dan koordinat yang regular di horizon. |
| 0xydev/blackhole | WebGL, Binet dan Kerr, dengan tes otomatis. | Gagasan menguji replika solver terhadap acuan presisi tinggi, dan bentuk g memakai L_z. |
| crane206265/BHRayTracing | Python, RK4 batch, tetrad, Schwarzschild dan Kerr. | Integrasi batch dengan mask sinar aktif. Catatan: `np.sqrt(M/(r_m**3/2))` di `AccretionDisk.py` menghasilkan √(2M/r³), bukan √(M/r³). |
| dachengx/geodesic-raytracer | CUDA, RK4 dalam parameter afin. | Reduksi setiap piksel ke satu bidang orbit 2D. |
