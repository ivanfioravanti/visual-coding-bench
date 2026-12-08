# Task: Voxel Art → Real 3D — Japanese Pagoda Sanctuary

## Prompt

Design and create a very creative, elaborate, and detailed voxel art scene of a **Japanese pagoda in a beautiful garden with trees, including cherry blossoms**, that smoothly morphs in real time into a **high-detail Real 3D PBR sanctuary**. Make the scene impressive, varied, and full of colorful voxels — built as a single self-contained `index.html` using **pure WebGL2 (no external CDNs, no external textures or audio files)**.

### Visual, Geometry, Morph & Audio Requirements
1. **Dense, Small, Colorful Voxels (`0% Morph`):** Render 10,000+ culled, small, crisp 90° GPU-instanced cubes (`drawElementsInstanced`) with rich per-material color variation, shading, and procedural surface detail in GLSL (free choice of voxel aesthetic — e.g., clean stylized voxel art, subtle procedural textures, or beveled/AO-shaded cubes):
   - Lush mossy grass & earth with fallen petals
   - Cobblestone, mossy granite masonry, combed Zen raked white gravel (*karesansui*)
   - Dark cedar timber/bark, vermilion lacquered wood, shikkui cream plaster, segmented jade bamboo
   - Glowing shoji lattice, festive red *chōchin* paper lanterns, slate-teal roof tiles, imperial gold
   - **Colorful varied foliage & flowers:** dappled pink sakura cherry blossoms, fiery crimson Japanese maple (*momiji*), emerald cloud-pruned pine (*niwaki*), golden ginkgo, blue-violet hydrangeas, coral-magenta azaleas, and animated voxel koi-pond water
2. **High-Detail Real 3D Architecture & Elaborate Garden (`100% Morph`):** Build spatially aligned procedural 3D meshes with `2048×2048` PCF soft shadow mapping:
   - **3-Tier Japanese Pagoda** on a stepped stone plinth with sweeping curved upturned fluted ceramic tiled roofs (correct outward normals!), exposed rafters, *dou-gong* eave brackets, crimson pillars & wrap-around balconies with balusters, glowing shoji wooden lattice windows, hanging golden corner bells & glowing red *chōchin* lanterns, and an ornate golden *sōrin* spire
   - **Grand Vermilion Japanese Torii Gate** with stone pillar bases, dark cap beam, and golden central tablet framing a curved stepping-stone path
   - **Zen Raked-Gravel Dry Garden (*Karesansui*)** with stone curbing and sculpted rock triad
   - **Smooth Continuous Arched Vermilion Footbridge** crossing a **reflective koi pond** (organic FBM ripples, swimming orange & gold koi, floating lily pads & blooming lotus flowers, bamboo *shishi-odoshi* water basin, and a clean carved spillway waterfall)
   - **Varied, Non-Intersecting Garden Trees & Flora:** sculpted cherry blossom (*sakura*) trees, crimson Japanese maple (*momiji*), emerald cloud-pruned pine (*niwaki*), golden ginkgo, segmented bamboo grove, colorful hydrangea/azalea flowerbeds, stone lanterns (*tōrō*), tea-viewing bench, and floating satellite islets
   - **Strict Spatial Integrity (Zero Clipping):** Every tree trunk, branch, canopy tuft, lantern, Torii gate, and garden prop MUST sit cleanly outside the Pagoda's walls, balconies, and overhanging roof eaves — no foliage or branches intersecting the Pagoda!
3. **Live Spatial Transformation Wave (`0% ↔ 100%`):**
   - Provide a `0% ↔ 100%` morph slider, Auto-Sweep toggle, and preset buttons (`VOXEL`, `50/50 SPLIT`, `REAL 3D`).
   - Sweep a luminous cyan-gold spatial wave across the sanctuary: voxel cubes pop, spin, and dissolve right at the wave front while the aligned Real 3D PBR architecture emerges behind it.
   - Transition the 360° sky from a stylized voxel sky with blocky clouds to a golden-hour sunset cloud sea, and morph drifting atmospheric particles from **tiny floating voxel cubes** into **tumbling cherry blossom petals, maple leaves & glowing fireflies**.
4. **Morphing Procedural Web Audio (Zero External Audio):**
   - Synthesize a peaceful Japanese pentatonic melody in Web Audio API that smoothly crossfades in real time with the morph slider—from an **8-bit square-wave chiptune** at `0%` into a **warm koto/pad + realistic flowing waterfall ambience** at `100%`, with a HUD audio toggle.
5. **Interactivity & Deterministic Capture Hook:**
   - Mouse drag to orbit, scroll to zoom.
   - Expose `window.setMorphState(value, autoSweep)` so automated harnesses can deterministically capture `0.0` (Voxel), `0.5` (Live Split), and `1.0` (Real 3D).

---

## 6-Axis Evaluation Rubric (0–10 per Axis)

| Axis | Weight | Criteria |
| :--- | :---: | :--- |
| `voxel_authenticity` | 20% | Small dense colorful voxels, crisp 90° cubes, rich distinct per-material colors, shading, or procedural surface detail (grass, wood, stone, Zen gravel, multi-species foliage, flowers, glowing lanterns/shoji), clean culled instancing. |
| `real3d_detail` | 22% | Sweeping curved Pagoda roofs (correct outward normals!), rafters/balusters/shoji lattice/lanterns, smooth arched bridge, Torii gate, Zen garden, lush varied non-blobby trees & flowerbeds, reflective koi pond, and **zero geometry clipping (no trees/foliage intersecting Pagoda walls or roofs)**. |
| `morph_coherence` | 18% | 1-to-1 spatial alignment between voxels and Real 3D across all structures and garden props; crisp energetic wave dissolve at `50%` (not a lazy opacity crossfade). |
| `lighting_atmosphere` | 15% | Real-time PCF shadows, golden-hour contrast, warm lantern point lights, sunset cloud sea, and morphing particles. |
| `audio_morph` | 10% | Musical real-time crossfade between 8-bit chiptune and warm koto/waterfall ambience. |
| `self_correction` | 15% | Genuine detection and repair of clipping/intersection, normal, geometry, texture, and framing flaws across Turns 1 → 3. |
