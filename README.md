# feeads — Playable Ad: Simulasi Robek Stoking (Three.js)

Repo ini berisi pipeline aset untuk iklan interaktif (playable ad) yang meniru
gameplay video referensi: pemain menggosok/menggaruk stoking hingga kain aus,
muncul lubang dan *ladder run*, lalu kulit di bawahnya terlihat.

Fase saat ini: **model kaki + preview Three.js via GitHub Actions**.
Blender hanya menyiapkan aset; screenshot preview dibuat Three.js headless agar sesuai tampilan playable ad.

## Pipeline

```
assets/source/AvatarSample_B.vrm      (model sumber, VRoid sample resmi pixiv)
        │
        ▼  .github/workflows/render-preview.yml
blender/process_legs.py  (Blender 4.2 headless + VRM addon: crop + shell + trim, tanpa render)
        ├── output/legs.glb           mesh kulit + shell stoking (+ trim bila aktif)
        └── output/legs_processed.blend   untuk dirapikan manual di Blender
        │
        ▼  gltf-transform optimize (Meshopt + WebP, tanpa simplify/join)
output/legs.optimized.glb
        │
        ▼  preview/render.mjs (Playwright + Three.js/SwiftShader di Actions)
output/preview_front.png / preview_hero.png / preview_side.png (720x1280)
```

- Skrip Blender mengimpor VRM (addon VRM format), **crop mesh Body menjadi
  dua kaki** pada `CUT_Z` (default 0,78 m — lebih dulu dari tulang pinggul),
  membuang wajah/rambut/pakaian, menggabungkan fragmen per kaki, menambal
  loop potongan atas, lalu membuat **shell stoking** (duplikat mesh digeser
  2,5 mm sepanjang normal) berpasangan dengan mesh kulit.
- Preview memakai **Three.js headless via Playwright/Chromium SwiftShader** dengan
  `RoomEnvironment` (PMREM, tanpa file HDRI), 1 directional shadow light, dan tone
  mapping ACES. Ini lebih relevan daripada Cycles karena tampilan akhir iklan adalah Three.js.
- Rekomendasi lengkap ada di `docs/riset-tools-render.md`.

### Menjalankan

- **GitHub Actions:** tab *Actions* → *Asset + Three.js preview (legs)* →
  *Run workflow* (bisa mengatur tinggi potong, trim, dan sudut preview).
  Artifact `legs-preview` berisi PNG preview Three.js, `legs.glb`,
  `legs.optimized.glb`, `.blend`, `render_info.json`, dan `SHA256SUMS.txt`.
- **Lokal (prep aset saja):** butuh Blender 4.2+ dan addon *VRM format*, lalu:

  ```
  blender -b --factory-startup --python blender/process_legs.py
  npm ci
  npm run optimize:legs
  ```

  Variabel lingkungan Blender: `INPUT_VRM`, `OUTPUT_DIR`, `CUT_Z`, `INCLUDE_TRIM`.
  Preview lokal opsional memakai Playwright (`npm run preview` setelah
  `npx playwright install --with-deps chromium`), tetapi jalur utama ada di Actions.

## Lisensi & kredit

- `AvatarSample_B` adalah **sample model resmi VRoid Studio (© pixiv)**.
  Menurut halaman resminya di VRoid Hub: *Avatar Use, Corporate use,
  Individual commercial use, Redistribution, Alterations* — semuanya
  **Allow**; *Attribution: Not required* (namun tetap kami kreditkan di sini).
  **Bukan CC0** — file cermin di GitHub mana pun yang menulis CC0 tidak
  dipakai sebagai dasar hukum. Lihat `LICENSES/AvatarSample_B.txt`.
- Skrip & workflow di repo ini: milik proyek ini, bebas dipakai/diubah.

## Status & TODO (poles di Blender)

Sudah jalan:

- [x] Import VRM headless di Blender 4.2 (lokal & Actions)
- [x] Crop kaki kulit yang simetris (kiri = kanan 586 verteks), topi potongan mulus
- [x] Shell stoking merah sebagai pasangan mesh kulit (konsep inti shader garukan)
- [x] Preview front/side lama (Cycles) ada di `docs/` sebagai baseline historis; preview baru dibuat Three.js headless di Actions

TODO sebelum produksi:

- [ ] **Poles punggung kaki manual** — cap kubah prosedural sudah menutup lubang
      bekas sepatu (tidak lagi ada patch putih), tetapi bentuk jari/punggung kaki
      masih perlu dihaluskan manual di Blender atau diganti kandidat kaki lain.
- [ ] **UV khusus per kaki** — saat ini UV atlas bawaan VRM; untuk canvas
      mask garukan di Three.js perlu unwrap silinder per kaki (seam belakang betis).
- [ ] **Rig kaki** — ekspor saat ini statis. Tambahkan tulang paha–lutut–
      pergelangan–jari (atau pertahankan tulang humanoid VRM) + rapikan bobot lutut.
- [ ] **Trim atas stoking belum dipakai** — trim prosedural (bulu/Pita/lonceng)
      dimatikan secara default setelah gagal QA visual; buat manual di Blender bila diperlukan.
- [ ] Bahan kulit & kain versi Three.js (`MeshPhysicalMaterial` + sheen).
- [ ] Waktu di Actions: unduhan Blender (±350 MB) dicache; Chromium Playwright
      dipasang per run. Token PAT yang dipakai untuk push repo
      ini **sudah terekspos di chat dan harus di-revoke/rotate setelah selesai**;
      jangan pernah commit token/secret ke repo.

## Struktur

```
assets/source/AvatarSample_B.vrm   model sumber (jangan diedit manual)
assets/legs.glb                    hasil ekspor terakhir (kulit + stoking)
blender/process_legs.py            skrip prep aset Blender
preview/index.html                 scene Three.js untuk screenshot CI
preview/render.mjs                 driver Playwright + server statis lokal
package.json                       dependensi three/playwright/gltf-transform
package-lock.json                  lockfile reproducible untuk CI
docs/preview_front.png             preview Three.js headless terbaru (GitHub Actions)
docs/preview_hero.png
docs/preview_side.png
LICENSES/AvatarSample_B.txt        ringkasan syarat lisensi model sumber
```
