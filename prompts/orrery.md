# Task: Brass Clockwork Orrery & Celestial Observatory

## Prompt

Build a single self-contained `index.html` using **pure WebGL2 (no external CDNs, no external textures or audio files)** rendering an interactive **Antique Brass Clockwork Orrery inside a twilight Celestial Observatory Dome**: a precision mechanical solar system with **mathematically meshing toothed brass gear trains, orbiting planets on articulated cantilever arms, refractive glass/armillary rings, volumetric sunbeams, an interactive Solar Eclipse syzygy mode, and synchronized mechanical clockwork Web Audio**.

### Visual, Kinematics, Lighting & Audio Requirements

1. **Precision Meshing Brass Gear Train & Clockwork Base (Zero Tooth Clipping):**
   - Build an ornate circular/octagonal **dark varnished mahogany & inlaid-brass pedestal** with a crisp procedural **celestial zodiac & degree dial ring** (Roman numerals, degree ticks, constellation/zodiac glyph segments, brass bevels, and blued-steel rivets) resting inside a **ribbed copper-and-iron Observatory Dome** with an open sky slit revealing a deep starry twilight sky.
   - Construct **at least 10 interlocking 3D extruded toothed gears** forming a visible, mechanically coherent drive train (central concentric drive sleeves, primary drive wheel, compound idler gears, planetary transfer pinions, plus a visible **escapement wheel with an oscillating anchor pallet fork & ticking balance wheel/pendulum**).
   - **Strict Meshing Kinematics:** Every meshing gear pair MUST use real extruded trapezoidal/involute teeth (`pitchRadius = module * teeth / 2`), exact center-to-center spacing (`d = R1 + R2`), exact opposite gear-ratio angular velocities (`ω2 = -ω1 * (T1 / T2)`), and exact tooth-phase offset so teeth cleanly interlock inside opposing gaps—**no plain cylinders, no floating unattached gears, and zero overlapping/clipping teeth!** Add spoked gear cutouts, chamfered rims, hubs, vertical brass shafts, and bearing bridges.

2. **Articulated Planetary Arms, Celestial Bodies & Armillary Cage:**
   - **Central Incandescent Solar Sphere:** Animated procedural GLSL solar granulation/plasma surface, layered glowing corona halo, and a real primary point/shadow light illuminating the surrounding gear train and planets.
   - **At least 5 Distinct Orbiting Planets** mounted on **curved, stepped brass cantilever arms** physically anchored to the central concentric drive sleeves (no floating disconnected planets!):
     - **Mercury** (cratered dark silicate), **Venus** (golden-ivory swirling cloud bands), **Earth + orbiting Moon** (procedural oceans, continents, clouds, specular glint, with the Moon carried by its own miniature sub-gear cantilever arm around Earth), **Mars** (rusty ochre terrain & polar cap), and **Saturn** with an **axial tilt and translucent multi-band procedural ring system** (visible Cassini division + ring shadow on the planet; optional **Jupiter** with Great Red Spot).
   - **Armillary Meridian Rings & Glass Accents:** Surrounding graduated brass **armillary/meridian rings** with engraved degree marks, plus subtle **refractive/Fresnel glass lens or dome-glass reflections**.

3. **Physically-Based Materials, Shadows & Volumetric Atmosphere:**
   - Distinct procedural PBR materials in GLSL: **anisotropic brushed brass**, **aged verdigris bronze**, **blued steel** screws/escapement, **varnished mahogany woodgrain**, **engraved parchment/ivory dial**, and **planetary atmosphere Fresnel rims**.
   - Real-time **`2048×2048` PCF soft shadows** cast cleanly across the pedestal, zodiac dial, and interlocking gears (no shadow acne, no inverted/black face normals!).
   - **Volumetric Observatory God-Rays & Illuminated Dust Motes:** Soft twilight sunbeam/starlight shafts streaming through the open observatory dome slit with gently drifting dust motes catching the warm central solar glow.

4. **Interactive Solar Eclipse / Syzygy Alignment Mode:**
   - Provide an **ECLIPSE** toggle/trigger button (and `E` / `Space` shortcut) plus a **Speed Slider** (`0.25x` – `4.0x` + Pause) and **Camera Presets** (`OVERVIEW`, `GEAR MACRO`, `ECLIPSE`).
   - Entering **Eclipse** smoothly aligns the planets into dramatic **syzygy** (Moon/inner body occluding the solar disc along the hero sightline), transforming the bright solar sphere into a **blazing diamond-ring & feathery solar corona**, casting a moody indigo-amber twilight lighting shift across the brass observatory, and projecting a visible eclipse umbra shadow across Earth.

5. **Synchronized Procedural Clockwork Web Audio & Celestial Chimes (Zero External Audio):**
   - **Mechanical Escapement Tick-Tock:** Crisp dual-transient tick-tock pulses (metallic high-frequency impulse + woody mahogany cabinet resonance) whose cadence tracks the active **Speed Slider** in real time (and pauses when paused).
   - **Velocity-Coupled Brass Gear Whir:** Subtle bandpass-filtered mechanical whir/hum modulated dynamically by current gear train angular speed (surging cleanly during rapid alignment sweeps).
   - **Inharmonic Bronze Meridian Chimes & Eclipse Gong:** Procedurally synthesized metallic FM/additive bell chimes triggered when planets cross the meridian, plus a rich shimmering harmonic chord + deep bronze gong swell when entering Eclipse mode, routed cleanly through a compressor/reverb with a HUD **AUDIO** toggle and clean `AudioContext` suspend/resume lifecycle.

6. **Interactivity & Deterministic 3-State Capture Hook:**
   - Mouse drag to orbit, scroll to zoom.
   - Expose **`window.setOrreryState(mode)`** so automated harnesses can deterministically switch state and camera immediately (no waiting for slow transitions):
     - `'overview'`: Hero 3/4 establishing view framing the entire brass orrery, observatory dome slit, volumetric light shafts, engraved zodiac pedestal, gear train, and all orbiting planets (`overview.png`).
     - `'closeup'`: Tight **macro inspection view** zoomed directly onto the primary meshing brass gear teeth & escapement mechanism so tooth geometry, phase alignment, metallic PBR, and zero-clipping contact are unmistakably clear (`closeup.png`).
     - `'eclipse'`: Dramatic **syzygy / solar eclipse view** with aligned planets, blazing solar corona + diamond-ring flare, umbra shadow, and moody indigo-amber lighting (`eclipse.png`).

---

## 6-Axis Evaluation Rubric (0–10 per Axis)

| Axis | Weight | Criteria |
| :--- | :---: | :--- |
| `gear_kinematics` | 22% | Genuine extruded 3D gear teeth, exact center distances & tooth phase (zero tooth clipping!), spoked webs, shafts, visible escapement mechanism, and clean meshing contact under macro inspection (`closeup.png`). |
| `celestial_craft` | 20% | Curved brass cantilever arms properly attached to drive sleeves, legible engraved zodiac dial & armillary rings, distinct procedural planets (Earth+Moon sub-arm, tilted translucent Saturn rings with Cassini gap, incandescent Sun), and ornate observatory dome/pedestal. |
| `pbr_lighting` | 18% | Authentic brushed brass, blued steel, mahogany woodgrain, and glass Fresnel PBR; acne-free `2048×2048` PCF shadows; volumetric dome god-rays & illuminated dust motes; zero dark/inverted normals. |
| `eclipse_drama` | 15% | Unmistakable, awe-inspiring `'eclipse'` state (`eclipse.png`) with true planetary syzygy alignment, blazing corona/diamond-ring glare, umbra shadow, and dramatic lighting shift vs `overview.png`. |
| `mechanical_audio` | 10% | Speed-coupled escapement tick-tock, velocity-modulated brass gear whir, metallic inharmonic meridian chimes + eclipse gong, compressor/reverb, and clean Web Audio suspend/resume lifecycle. |
| `self_correction` | 15% | Measurable Turn 1 → Turn 3 detection and repair of gear-tooth clipping, macro framing, arm attachment gaps, normal/shadow artifacts, and eclipse visual drama. |
