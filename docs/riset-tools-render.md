# Riset tools: pipeline paling simpel (nggak usah hardcore) untuk feeads

Tanggal: 29 Desember 2026. Sumber: dokumentasi resmi + forum/issue tracker
(Blender, Three.js Discourse/GitHub, Khronos ecosystem) — bukan blog vendor.

## Kesimpulan satu kalimat

**Blender hanya untuk menyiapkan aset (crop kaki dari VRM → GLB). Preview/render
dan optimasi GLB dikerjakan tool web ringan (Three.js headless + gltf-transform)
di GitHub Actions — hasilnya justru lebih relevan karena yang dilihat user
iklan memang Three.js, bukan Cycles.**

Render Cycles “beauty” di CI hanya disimpan sebagai opsi manual sesekali.

---

## 1. Logika tampilan akhir kita = Three.js, jadi preview harus Three.js

Image-based lighting di Three.js cukup satu assignment:
`scene.environment` dari PMREM. Ada *add-on* bawaan `RoomEnvironment` —
studio light-box prosedural yang di-prefilter PMREM, **tanpa file HDRI sama
sekali**, dan semua material PBR langsung memantulkannya. Tiga baris:

```js
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
const pmrem = new THREE.PMREMGenerator(renderer)
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture
```

Sumber: https://dev.to/gronskideveloper/light-a-product-configurator-with-an-environment-map-not-point-lights-dc9
dan https://roughworks.ca/blog/threejs-product-configurator/

Resep tampilan produksi yang direkomendasikan forum/komunitas Three.js:

- `RoomEnvironment` via PMREM (atau HDRI kecil 512–1024 px kalau mau nuansa brand)
- 1 *directional light* sebagai key + shadow (tetap ≤1–2 shadow light di HP)
- Tone mapping `ACESFilmic` (atau `NeutralToneMapping` bila warna brand harus persis)
- Output sRGB adalah default — jangan diubah-ubah
- `pixelRatio` dibatasi 2 (HP modern melapor 3+, mahal tanpa manfaat visual)

Artinya: “sofa + lighting seperti video” di versi iklan cukup berupa
primitive sederhana + environment di atas. Tidak perlu scene Blender
fotoreal untuk preview; yang di-render CI harus scene Three.js yang sama
dengan yang akan tayang sebagai iklan.

## 2. Render headless di GitHub Actions: pilihannya, dengan bukti forum

Runner GH Actions standar **tidak punya GPU**. Ada tiga jalur yang masuk akal:

### A. Playwright + headless Chromium + Three.js (REKOMENDASI)

Pola terbukti di komunitas: buat halaman Three.js biasa, expose satu fungsi
`renderConfiguration({width,height,...})` yang me-render lalu langsung
`canvas.toDataURL()` di task yang sama (jadi tidak perlu
`preserveDrawingBuffer`), lalu panggil dari Node lewat
`page.evaluate()` per konfigurasi kamera. Contoh lengkap:
https://bakery3.com/articles/three-js-server-side-rendering/

Bukti jalan di CI persis seperti kita: issue tracker
`Hojou/joust-kidding#15` melaporkan Playwright meng-drive klien Three.js+Vite
di `ubuntu-latest` **tanpa flag tambahan**, WebGL2 via SwiftShader, dan
job CI selesai 66–98 detik (gratis di repo public). Peringatan jujurnya:
SwiftShader di CI cuma 10–19 fps pada 1280×720 — jadi pakai viewport kecil
untuk screenshot/QA, jangan ukur performa dari situ.
https://github.com/Hojou/joust-kidding/issues/15

Panduan anti-jebakan SwiftShader (flag `--use-angle=swiftshader
--enable-unsafe-swiftshader`, cara membaca nama renderer dari
`WEBGL_debug_renderer_info`, apa yang boleh/tidak boleh dipercaya dari
software renderer):
https://paprika3d.com/docs/guides/run-threejs-headless-chrome-without-gpu

**Tool jadi paling simpel untuk screenshot GLB saja:**
`@gmetrixr/screenshot-glb` — CLI berbasis `<model-viewer>` + Puppeteer:
`screenshot-glb -i model.glb -o out.png --width 720 --height 1280`.
https://github.com/gmetrixr/screenshot-glb
Cukup kalau hanya butuh thumbnail/turntable datar. Kalau butuh komposisi
ruangan/sofa sendiri, halaman Three.js kustom (pola Bakery3 di atas) tetap
lebih lentur dan kodenya pendek.

### B. Blender headless di runner (yang kita pakai sekarang) — simpan untuk hal khusus

Konsensus forum: di mesin tanpa GPU, **EEVEE praktis tidak usable**
(butuh konteks OpenGL/EGL; fallback software Mesa/llvmpipe sangat lambat),
**Cycles CPU selalu jalan**, Workbench paling cepat tapi jelek.
Benchmark terukur di container 4-core tanpa GPU: EEVEE software ≈ **40×
lebih lambat** dari Cycles CPU pada scene yang sama.
https://github.com/xolopup/factorio-avatar-baker/issues/93

Pipeline 5-script yang didokumentasikan praktisi headless-Blender juga
menyimpulkan hal yang sama: coba EEVEE, fallback ke Cycles CPU/Workbench,
dan selalu render stills QC sebagai bukti visual.
https://dev.to/onlytalk/rendering-a-rigged-character-headless-in-blender-the-5-script-pipeline-and-the-4-things-that-op4

Benchmark khusus runner publik GitHub (2 vCPU, tanpa GPU) untuk menjawab
“berapa lama satu frame”: https://github.com/nabd-build/blender-bench

Kesimpulan untuk kita: Cycles CPU di Actions itu **sah dan terbukti**
(workflow kita sudah jalan), tapi ia menyelesaikan masalah yang salah —
hasilnya bukan tampilan akhir iklan. Pakai hanya untuk *beauty still*
sesekali (manual trigger), bukan jalur utama.

Opsi berbayar yang ada (tidak direkomendasikan untuk sekarang):
*render farm* GPU via Action `JasmyLab-JANCTION/render-action` — perlu
API key/secret dan kredit berbayar setelah jatah gratis habis.
https://github.com/JasmyLab-JANCTION/render-action

### C. pyrender/trimesh — skip

Bisa offscreen render GLB, tapi headless-nya butuh EGL atau OSMesa yang
dirakit sendiri + env `PYOPENGL_PLATFORM` sebelum import. Dokumentasinya
sendiri menunjukkan setup Mesa dari source untuk kasus OSMesa.
https://pyrender.readthedocs.io/en/latest/examples/offscreen.html
Untuk kebutuhan kita tidak ada untungnya dibanding jalur A.

## 3. Optimasi GLB: satu perintah, jangan manual

Rekomendasi ekosistem Khronos/Three.js konsisten: pakai
**`@gltf-transform/cli`** (Don McCurdy, MIT). Satu perintah menjalankan
seluruh rantai — dedup, weld, join, prune, resize tekstur, kompres
tekstur WebP/KTX2, kompres geometri Meshopt:

```bash
npx @gltf-transform/cli optimize in.glb out.glb \
  --compress meshopt --texture-compress webp --texture-size 2048 --simplify false
```

- **Meshopt** > Draco untuk kita: decode jauh lebih cepat di HP, decoder
  kecil, ikut mengompresi animasi & morph. Draco hanya menang ~10–20%
  ukuran dengan decode lebih lambat dan decoder besar.
- Untuk rigged/beranimasi jangan simplify/join sembarangan
  (`--no-join --no-flatten` bila perlu).
- Sumber: https://app.cinevva.com/guides/optimize-glb-for-web dan
  https://terryl.in/en/blog/gltf-compression-threejs

Alternatif `gltfpack` (oleh penulis meshoptimizer) tercepat, tapi build
npm-nya tidak mendukung kompres tekstur — gltf-transform lebih pas
sebagai alat tunggal.

## 4. Rigging (kalau nanti perlu animasi kaki melangkah)

Urut rekomendasi kemudahan dari riset forum:

| Tool | Cara pakai | Catatan untuk kita |
|---|---|---|
| **Bones VRM bawaan model** | Sudah ada di AvatarSample_B (humanoid) — crop script tinggal mempertahankan tulang kaki | **Jalur kita sekarang; nol kerumitan tambahan** |
| **Mixamo** (Adobe, browser) | Upload FBX T/A-pose, pasang marker, dapat rig + library klip gratis komersial | Tercepat untuk prototipe; humanoid saja; hanya simpan karakter terakhir di server, unduh lokal |
| **AccuRIG** (Reallusion, Windows) | Desktop gratis, marker bisa digeser manual | Rig bersih untuk humanoid; tidak menganimasikan |
| **Mesh2Motion** (open-source, browser) | Rig + >170 animasi CC0, ekspor GLB/FBX | Paling “gratis total”, polish di bawah Mixamo |
| **Rigify** (di Blender) | Fit metarig manual lalu Generate | Gratis & fleksibel, tapi kerja manual paling banyak |

Sumber perbandingan: https://voyager.so/blog/mixamo-alternative dan
https://prlshell.com/blog/free-humanoid-3d-animation-tools/

Untuk playable ad 15–30 detik, rig penuh kemungkinan **tidak perlu**:
dua mesh kaki terpisah di Three.js sudah bisa digoyang prosedural
(geser berat badan, tap, recoil). Naik ke rig bawaan VRM hanya bila
animasi lutut yang meyakinkan dituntut.

## 5. Stack yang direkomendasikan untuk repo ini (ringkas)

```
[sekali di Blender GUI / script crop yang sudah ada]
  AvatarSample_B.vrm ──► legs.glb (kulit + shell stoking, UV baru di Blender)
        │
[GitHub Actions — tiap push PR/manual]
  1. gltf-transform optimize  → legs.opt.glb (meshopt + webp ≤2048)
  2. Playwright + halaman three.js preview (RoomEnvironment + 1 shadow light)
       ──► preview_front.png / hero / side (720×1280)  [SwiftShader, ~1–2 menit]
  3. (opsional, manual) Blender Cycles 1 beauty-still untuk cek sculpt/material
        │
[Playable ad]
  Vite + three.js, GLTFLoader (+MeshoptDecoder), mask canvas untuk garukan,
  packaging single-file/ZIP sesuai spek jaringan iklan
```

Estimasi biaya CI: repo public = Actions gratis; jalur A terukur
66–98 detik per run pada proyek sejenis. Blender Cycles tetap tersedia
sebagai tombol manual, bukan gerbang wajib.

## Status implementasi

Rekomendasi di atas sudah diterapkan pada pipeline repo:

- `blender/process_legs.py` sekarang hanya menyiapkan aset di Blender
  (crop kaki, shell stoking, material dasar, dan trim prosedural bila
  `INCLUDE_TRIM=1`). Render Cycles dihapus dari jalur utama.
- `.github/workflows/render-preview.yml` menjalankan gltf-transform
  (`--compress meshopt --texture-compress webp --simplify false`, tanpa
  join/flatten/instance/palette agar struktur mesh/material tetap aman),
  lalu Playwright + Three.js headless untuk screenshot 720×1280.
- Scene preview (`preview/index.html`) memakai `RoomEnvironment` via
  PMREM tanpa file HDRI, satu directional shadow light, ACES tone mapping,
  serta set ruangan sederhana (karpet, dinding, sofa) sesuai referensi.
- Artifact CI menyertakan `render_info.json` dan `SHA256SUMS.txt`
  sebagai provenance hasil runner.
