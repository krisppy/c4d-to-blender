# C4D to Blender (`v1.0.1`)

![C4D to Blender Banner](assets/c4d-to-blender-banner.jpg)

A lightweight, zero-dependency **Two-Way Cinema 4D ↔ Blender Bridge** over localhost TCP (`127.0.0.1:19895` / `19896`), featuring the **Cinema Slate** floating viewport card UI in Blender, in-place Alembic reload, and automatic Blender material preservation.

> **Support Development ($3+ on Gumroad):** C4D to Blender is open-source (GPL-3.0). If it saves you time in your pipeline, please consider picking it up for **$3+ on [Gumroad](https://pkrisppy.gumroad.com/l/tmsntd)** — every purchase directly helps support ongoing maintenance and new free 3D tools.

> **Blender is Home Base:** Model, UV, shade, light, and render in Blender (Cycles / EEVEE) — push hero meshes to Cinema 4D for MoGraph, Cloners, Fields, Voronoi Fracture, or Volume Builder, and pull animated results straight back into your Blender scene.

---

<p align="center">
  <img src="assets/c4d-to-blender-n-panel.png" alt="C4D to Blender Cinema Slate N-Panel" width="340" />
  <img src="assets/c4d-to-blender-c4d-panel.png" alt="C4D to Blender Panel in Cinema 4D" width="340" />
</p>

## Features

- **Two-Way Localhost TCP Round-Trip:**
  - **Blender → C4D (`Push to C4D`):** Sends selected meshes (`.abc` or `.usdc`) with UVs, material slot names, and timeline FPS / frame range (`m → cm` auto-scaled).
  - **C4D → Blender (`Send to Blender`):** Exports animated Alembic (`.abc`) or USD (`.usdc`) back to Blender (`cm → m` auto-scaled) with **in-place `CacheFile` reload** and **automatic Blender material re-matching**.
- **Cinema Slate Floating Viewport UI:** Modern dark slate card rendered in Blender's 3D Viewport with 1-click switching to the classic N-Panel (`C4D` tab).
- **Manifest-Backed Update Checker:** Checks GitHub Releases (respecting Blender's Online Access preference).
- **Zero External Dependencies:** Pure Python + native Blender / Cinema 4D APIs.

---

## Installation

### 1. Blender Extension (`c4d-to-blender_BLENDER-addon-v1.0.1.zip`)
1. Download `c4d-to-blender_BLENDER-addon-v1.0.1.zip`.
2. In **Blender** (4.2 LTS – 5.3+), go to **Edit → Preferences → Add-ons → Install from Disk...** and select `c4d-to-blender_BLENDER-addon-v1.0.1.zip`.
3. Enable **C4D to Blender**.

> [!IMPORTANT]
> **Restart Blender once after installing or upgrading** so the **Cinema Slate** floating viewport card initializes cleanly.

### 2. Cinema 4D Plugin (`c4d-to-blender_C4D-plugin-v1.0.0.zip`)
1. Download and extract `c4d-to-blender_C4D-plugin-v1.0.0.zip`.
2. In **Cinema 4D** (2024–2027), go to **Edit → Preferences → Plugins → Search Paths → Add Folder...** and select the extracted `c4d_bridge_c4d` folder.
3. Restart Cinema 4D and open **Extensions → C4D to Blender**.

---

## Quick Usage
1. In **Blender**, open the 3D Viewport sidebar (`N`) → **C4D** tab and click **Start** to listen on `:19895`.
2. In **Cinema 4D**, open **Extensions → C4D to Blender** and click **Listen (:19896)** if you want to push meshes from Blender.
3. Select a hero object in Blender and click **Push to C4D** → build your MoGraph / Fracture setup in C4D → click **Send to Blender** to reload the animated result in-place with your Blender materials preserved.

---

## Companion AI Tool
Want AI assistance for building MoGraph setups and Python scripts inside Cinema 4D? Pair this bridge with **[CinePal](https://github.com/krisppy/CinePal)**!

> [!NOTE]
> **Upgrading from an older CinePal (`v0.1.0`–`v0.2.0`)?** Please **uninstall the legacy `CinePal Bridge` extension in Blender** (to avoid a port `19895` conflict) and **update CinePal to `v0.3.0+`** in Cinema 4D so both tools run cleanly side-by-side.

## Support, Feedback & Discussions
- **Bug Reports & Feature Requests:** Open an issue in **[Issues](https://github.com/krisppy/c4d-to-blender/issues/new/choose)**.
- **Questions, Workflows & Ideas:** Join **[Discussions](https://github.com/krisppy/c4d-to-blender/discussions)**.

## License
GNU General Public License v3.0 or later (`GPL-3.0-or-later`). See [LICENSE](LICENSE) for details.
