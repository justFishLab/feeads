# feeads — Playable Ad: Simulasi Robek Stoking (Three.js)

Repo ini berisi pipeline aset untuk iklan interaktif (playable ad) yang meniru
gameplay video referensi: pemain menggosok/menggaruk stoking hingga kain aus,
muncul lubang dan *ladder run*, lalu kulit di bawahnya terlihat.

Fase saat ini: **model kaki + render preview via GitHub Actions + Blender**.
Game Three.js-nya dibangun di atas aset yang dihasilkan pipeline ini.

## Pipeline

```
assets/source/AvatarSample_B.vrm      (model sumber, VRoid sample resmi pixiv)
        │
        ▼  .github/workflows/render-preview.yml  (Blender 4.2 headless + VRM addon, CPU)
blender/process_legs.py
        ├── output/legs.glb           mesh kulit + shell stoking (statis)
        ├── output/legs_processed.blend   untuk dirapikan manual di Blender
        └── output/preview_front.png / preview_side.png   render Cycles
```

- Skrip Blender mengimpor VRM (addon VRM format), **crop mesh Body menjadi
  dua kaki** pada `CUT_Z` (default 0,78 m — lebih dulu dari tulang pinggul),
  membuang wajah/rambut/pakaian, menggabungkan fragmen per kaki, menambal
  loop potongan atas, lalu membuat **shell stoking** (duplikat mesh digeser
  2,5 mm sepanjang normal) berpasangan dengan mesh kulit.
- Render preview memakai **Cycles CPU** (runner Actions tidak punya GPU),
  540×960, sampel rendah + denoise. Video penuh tidak dirender di CI.

### Menjalankan

- **GitHub Actions:** tab *Actions* → *Blender render preview (legs)* →
  *Run workflow* (bisa mengatur sampel, tinggi potong, dan sudut kamera).
  Artifact `legs-preview` berisi PNG preview, `legs.glb`, dan `.blend` hasil proses.
- **Lokal:** butuh Blender 4.2+ dan addon *VRM format*, lalu:

  ```
  blender -b --factory-startup --python blender/process_legs.py
  ```

  Variabel lingkungan: `INPUT_VRM`, `OUTPUT_DIR`, `CUT_Z`,
  `PREVIEW_SAMPLES`, `RENDER_VIEWS` (front/side/back).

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
- [x] Preview front/side ter-render — lihat `docs/preview_front.png` & `docs/preview_side.png`

TODO sebelum produksi:

- [ ] **Tambal punggung kaki** — face sepatu bawaan model dihapus, jadi ada
      celah/tambalan kasar di punggung kaki; perbaiki manual di Blender
      (bridge loop mata kaki → punggung kaki), atau pakai kandidat kaki lain.
- [ ] **UV khusus per kaki** — saat ini UV atlas bawaan VRM; untuk canvas
      mask garukan di Three.js perlu unwrap silinder per kaki (seam belakang betis).
- [ ] **Rig kaki** — ekspor saat ini statis. Tambahkan tulang paha–lutut–
      pergelangan–jari (atau pertahankan tulang humanoid VRM) + rapikan bobot lutut.
- [ ] Trim atas stoking (band bulu), pita, dan lonceng seperti video referensi.
- [ ] Bahan kulit & kain versi Three.js (`MeshPhysicalMaterial` + sheen).
- [ ] Waktu di Actions: unduhan Blender (±350 MB) dicache; run pertama ±1 menit
      render lokal-setara per sudut. Token PAT yang dipakai untuk push repo
      ini **sudah terekspos di chat dan harus di-revoke/rotate setelah selesai**;
      jangan pernah commit token/secret ke repo.

## Struktur

```
assets/source/AvatarSample_B.vrm   model sumber (jangan diedit manual)
assets/legs.glb                    hasil ekspor terakhir (kulit + stoking)
blender/process_legs.py            skrip proses & render
docs/preview_front.png             preview terakhir (dari Actions/lokal)
docs/preview_side.png
LICENSES/AvatarSample_B.txt        ringkasan syarat lisensi model sumber
```
