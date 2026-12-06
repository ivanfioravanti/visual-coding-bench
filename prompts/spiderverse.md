# Task: Spider-Verse — Multiverse Collider Over Neo-Brooklyn

## Prompt

Build a single self-contained `index.html` using **pure WebGL2 (no external CDNs, no external assets or audio files)** rendering an interactive *Into the Spider-Verse* 3D scene: **a fractured Multiverse Collider Rift tearing open above a Neo-Brooklyn rooftop canyon at night**.

### Visual, Shader, Motion & Audio Requirements
1. **3D Scene & Framing:** Dramatic Dutch-angle perspective over stylized Neo-Brooklyn rooftops (foreground wet rooftop ledge, wooden NYC water tower with staves and iron hoops, skyscrapers with face-aligned lit architectural windows, graphic pop-art neon billboards, sweeping rooftop cables) framing a swirling multi-ring hexagonal Multiverse Collider portal with orbiting fractured debris and glitch echoes.
2. **Authentic Spider-Verse GLSL Shader Pipeline:**
   - Multi-band cel shading + electric cyan/magenta rim lighting
   - Screen-space rotated **Ben-Day halftone dots** in shadow/midtone transitions and sky gradients
   - Diagonal **cross-hatching** in deep shadows
   - Multi-pass MRT post-processing: **Sobel ink outlines** (depth + normal edges), **CMYK/RGB print misregistration** chromatic aberration, and subtle comic paper grain
3. **Mixed Framerates ("Animating on Twos"):** Hero dynamic elements (Collider rings, orbiting debris, glitch shards, forked comic lightning) step at **12 FPS**, while camera parallax and neon rain streaks flow smoothly at **60 FPS**, with a HUD button to toggle **12 FPS vs 60 FPS**.
4. **Interactive Comic Impact:** Clicking anywhere (or pressing `Space`) triggers an immediate comic impact moment—radial shockwave distortion, brief high-contrast pop-art color flash, comic speed lines, camera shake, and a stepped-frame comic SFX burst (`KRAKOOM!`, `ZAP!`, `THWIP!`, `GLITCH!`) positioned so the glowing Collider remains readable.
5. **Procedural Web Audio Music, SFX & FFT Reactivity (Zero External Audio):**
   - Synthesize a looping 100–110 BPM Brooklyn hip-hop/synth groove in Web Audio API (808 sub-bass glides, crisp trap snare, syncopated hi-hat rolls, ominous synth brass swells, vinyl scratch) with a HUD mute/unmute toggle.
   - Synthesize distinct comic impact SFX matched to each word (`KRAKOOM!` sub-drop boom, `ZAP!` FM electric crackle, `THWIP!` swept bandpass web-zip, `GLITCH!` scratch/stutter).
   - Connect an `AnalyserNode` FFT back into the shaders & 2D overlay so live bass/highs pulse the Collider rings, rim lights, glitching billboards, and a radial comic EQ halo.

---

## 6-Axis Evaluation Rubric (0–10 per Axis)

| Axis | Weight | Criteria |
| :--- | :---: | :--- |
| `shader_npr` | 20% | Genuine GLSL Ben-Day halftones, cross-hatching, Sobel ink outlines, and CMYK misregistration that look cohesive rather than muddy. |
| `spatial_craft` | 18% | Architectural proportions, face-aligned windows, layered depth (foreground water tower/cables → canyon → Collider), clean silhouettes. |
| `motion_twos` | 17% | Clear contrast between stepped 12 FPS hero elements and smooth 60 FPS camera/rain; snappy interactive impact framing. |
| `art_direction` | 15% | Bold Spider-Verse color harmony, lighting contrast, readability, graphic billboards, comic panel polish. |
| `audio_reactivity` | 15% | Real musical groove (not random beeps), distinct per-word SFX, clean Web Audio lifecycle, visible FFT visual coupling. |
| `self_correction` | 15% | Measurable visual and bug-fix progression from Turn 1 → Turn 3 (no hallucinated "looks great" turns). |
