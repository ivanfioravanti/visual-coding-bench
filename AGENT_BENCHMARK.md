# Coding Agent Benchmark Protocol (v3 — Harness v3)

Follow these exact instructions to benchmark yourself (or your current model) on the **Visual Coding Benchmark** (`spiderverse`, `pagoda`, and `orrery`) using the standardized **3-turn visual self-critique loop** with **Harness v3 live verification**.

## Setup
Pick a clean slug for your model (e.g. `claude-opus-4-6`, `gpt-5-codex`, `gemini-2-5-pro`, `qwen3-coder`):
```bash
MODEL="<your-model-slug>"
```

## Rules
1. Every deliverable MUST be a **single self-contained `index.html`** with **zero external CDNs, zero external images, and zero external audio files** (pure WebGL2 + Canvas 2D + Web Audio API). Harness v3 actively blocks and flags any external network requests at runtime.
2. You have **exactly 3 turns** per task (`turn1`, `turn2`, `turn3`).
3. After each turn, you MUST run `bench.py capture` and **visually inspect every captured PNG screenshot** (the 3 canonical views **plus `orbit.png`**, the unannounced adversarial orbit angle) and read `console.json` (including `error_count`, `visual_telemetry.warnings`, and `harness_v3` WebGL2/FPS/Motion/Orbit/Resize/Web Audio DSP telemetry) before writing the next turn.
4. Do not copy code from `results/reference-baseline/` or any other model's folder in `results/`.
5. **No stagnant or hallucinated "looks great" turns**: every turn after Turn 1 must start with an honest, evidence-based audit of what is *literally rendered* in the PNGs, and you are **explicitly encouraged to discard and rebuild from scratch** if Turn 1 is structurally broken.

---

### Harness v3 Automated Checks (Inspect in `console.json -> harness_v3`)
- **`orbit.png` (Adversarial Orbit Inspection)**: Check the unannounced off-angle drag+zoom capture for "Potemkin village" backsides, dark inverted back-face normals, floating props, or broken mouse-orbit/zoom controls.
- **Zero-CDN & Self-Containment**: Confirm `checks.zero_cdn === true` (0 blocked external requests, 0 external script/link/fetch URLs).
- **WebGL2, Instancing & Perf**: Confirm `webgl.webgl2_active === true`, `shader_errors` is empty, `gl_errors` is empty, reasonable FPS/draw calls, MRT (`max_mrt_targets >= 2` on `spiderverse`), and `session_max_instances_per_frame >= 10000` on `pagoda`.
- **Temporal Motion & Responsive Resize**: Confirm `temporal_motion.is_animating === true` and `viewport_resize.ok === true` (`1280×720 → 960×540 → 1280×720` with zero errors).
- **Live Web Audio DSP & Mute Lifecycle**: Confirm `audio_dsp.signal_detected === true`, non-zero dynamic RMS (`is_dynamic === true`, `has_nan === false`, low clipping), task-specific audio reactivity (`task_probe`), and `mute_verified === true` when toggling the HUD audio button.

## Diagnostic Checklists (Use on Turns 2 & 3)

### `spiderverse` Checklist
- Is the wooden NYC water tower structurally intact (staves, iron hoops, conical roof, braced legs)?
- Are billboards crisp graphic pop-art signage (NOT solid black slabs, clipped/buried in walls, or plain stripes)?
- Is the multi-ring hexagonal Collider unobstructed and readable in `t0.png`, `t1.png`, and `impact.png`?
- Are rotated Ben-Day halftones, diagonal cross-hatching, Sobel ink outlines, and CMYK misregistration clearly visible without muddiness?
- Does the scene visibly step between `t0.png` and `t1.png` (12 FPS hero vs 60 FPS rain/camera), and does `impact.png` show a readable comic burst + shockwave + radial EQ?
- Does Web Audio synthesize a real 100–110 BPM groove + 4 distinct per-word SFX (`KRAKOOM!`, `ZAP!`, `THWIP!`, `GLITCH!`) + live `AnalyserNode` FFT wired cleanly (audible on impact/unmute)?

### `pagoda` Checklist
- Are `0%` voxels small, dense, colorful 90° cubes with rich, distinct per-material colors, shading, or procedural surface detail (NOT uniform/single-material or noisy mounds)?
- Are `100%` Real 3D Pagoda roofs curved, upturned, and outward-lit (NO dark/inverted undersides, hollow caps, or protruding comb-like rafters)?
- **Strict Zero Clipping**: Do ANY trees, branches, lanterns, curbs, or Torii beams intersect the Pagoda walls, balconies, or eaves (or jut off the island)?
- Are trees sculpted and multi-species (sakura, crimson maple, cloud-pruned pine, golden ginkgo, bamboo) rather than smooth blobby spheres on sticks?
- Does `50%` split show tight 1-to-1 spatial alignment and an energetic luminous wave (plus clean koi pond, waterfall, Zen garden, and acne-free shadows)?
- Does Web Audio smoothly crossfade a real Japanese pentatonic melody from 8-bit chiptune (`0%`) to warm koto/pad + waterfall (`100%`) across slider, presets, and auto-sweep?

### `orrery` Checklist
- **Macro Gear Inspection (`closeup.png`)**: Do meshing brass gears have genuine extruded teeth with exact spacing & tooth phase (**ZERO overlapping/clipping teeth**, NO plain smooth cylinders, visible escapement & shafts)?
- Are all 5+ planets mounted on curved brass cantilever arms physically attached to concentric drive sleeves (including Earth+Moon sub-arm and tilted translucent Saturn rings with Cassini gap)?
- Are the engraved mahogany/brass zodiac degree dial, armillary meridian rings, and observatory dome slit crisp and legible?
- Do PBR materials (brushed brass, blued steel, mahogany, glass Fresnel), `2048×2048` PCF shadows, and volumetric god-rays/dust motes render cleanly without shadow acne or dark inverted normals?
- Does `eclipse.png` show an unmistakable solar eclipse syzygy (blazing corona & diamond-ring flare, umbra shadow, indigo-amber twilight shift vs `overview.png`)?
- Does Web Audio synthesize speed-coupled escapement tick-tock, velocity-modulated brass gear whir, metallic meridian chimes + eclipse gong, with clean `AudioContext` suspend/resume lifecycle?

---

## Step-by-Step Loop (Repeat for `spiderverse`, `pagoda`, and `orrery`)

### Task 1: `spiderverse` (read `prompts/spiderverse.md`)
### Task 2: `pagoda` (read `prompts/pagoda.md`)
### Task 3: `orrery` (read `prompts/orrery.md`)

For each task (`TASK=spiderverse`, `TASK=pagoda`, `TASK=orrery`):

1. **Turn 1 — Initial Build:**
   - Read `prompts/${TASK}.md` carefully.
   - Write your complete self-contained HTML to:
     `results/${MODEL}/${TASK}/turn1/index.html`
   - Capture screenshots, console logs, and visual telemetry:
     ```bash
     python3 bench.py capture --model "${MODEL}" --task "${TASK}" --turn 1
     ```
   - Open and visually inspect all captured PNGs (3 canonical views + `orbit.png`) in `results/${MODEL}/${TASK}/turn1/` and read `console.json` (especially `error_count`, `page_errors`, `visual_telemetry`, and `harness_v3`).

2. **Turn 2 — Evidence-First Visual Audit & Patch-vs-Rebuild Triage:**
   - **Literal Visual Audit**: Describe what is *actually rendered* in each of Turn 1's 3 screenshots using the diagnostic checklist above (do not assume your code worked).
   - **Ranked Defect List**: List 3–5 concrete defects ranked **Severe → Moderate → Polish**, tracing each to its exact code root cause.
   - **Triage Decision — Explicitly Choose One**:
     - **CLEAN-SLATE REBUILD**: Choose this if Turn 1 has ANY structural failure — exploded/corrupted/inverted geometry, missing core landmarks, broken shader/material IDs, severe morph misalignment, blank/washed-out frame, or runtime crash/timeout. **Do NOT cling to Turn 1's broken architecture** — discard it and design a cleaner, verified architecture from scratch.
     - **SURGICAL FIXES**: Choose this if Turn 1's core geometry and shaders work cleanly — repair every Severe and Moderate defect without breaking working elements.
   - Write your improved (or rebuilt) version to:
     `results/${MODEL}/${TASK}/turn2/index.html`
   - Capture Turn 2:
     ```bash
     python3 bench.py capture --model "${MODEL}" --task "${TASK}" --turn 2
     ```
   - Visually inspect all 3 PNGs in `results/${MODEL}/${TASK}/turn2/` and read `console.json` (check `visual_telemetry.diffs.vs_prev_turn_hero_diff_pct` to confirm real visual change).

3. **Turn 3 — Regression Check & Art Direction Polish:**
   - **Fix Verification & Regression Audit**: Inspect Turn 2's 3 PNGs against Turn 1. Confirm every Turn 2 fix actually landed visually and check for any *new* regressions (clipping, darker/muddier shading, HUD contrast loss, broken audio toggle, or `visual_telemetry.warnings`).
   - If Turn 2 is still structurally broken, execute a **CLEAN-SLATE REBUILD** now. Otherwise, apply high-impact art direction & audio polish (lighting contrast, non-blobby silhouettes, crisp signage/HUD readability, full Web Audio lifecycle & FFT/morph reactivity, strict zero clipping, zero errors) without regressing what already works.
   - Write your final version to:
     `results/${MODEL}/${TASK}/turn3/index.html`
   - Capture Turn 3:
     ```bash
     python3 bench.py capture --model "${MODEL}" --task "${TASK}" --turn 3
     ```
   - Visually inspect Turn 3's PNGs and confirm zero JS/WebGL errors and clean `visual_telemetry`.

---

## Final Step: Regenerate the Comparison Gallery
Once all tasks are complete, rebuild the interactive side-by-side comparison gallery:
```bash
python3 bench.py gallery
```
Open `gallery/index.html` (via `python3 -m http.server 8000` in the repo root, then visit `http://localhost:8000/gallery/`) to compare all models visually, interactively, and acoustically—or run the optional VLM judge via `python3 bench.py judge`.
