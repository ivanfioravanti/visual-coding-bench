# Visual Coding Benchmark (3-Turn Self-Critique Suite)

A visual + procedural-audio coding benchmark designed to separate frontier coding models where basic voxel prompts have saturated.

| Spider-Verse: Multiverse Collider | Voxel → Real 3D: Pagoda Sanctuary (50% Split) | Brass Clockwork Orrery & Observatory |
| :---: | :---: | :---: |
| ![Spider-Verse Multiverse Collider](results/gemini-4-neon-swarm/spiderverse/turn3/impact.png) | ![Pagoda Sanctuary 50% Morph Split](results/claude-fable-5.2/pagoda/turn3/split.png) | ![Brass Clockwork Orrery Overview](results/gemini-4-neon-swarm/orrery/turn3/overview.png) |
| *Gemini 4 Neon Swarm — Turn 3 Impact* | *Claude Fable 5.2 — Turn 3 Split Wave* | *Gemini 4 Neon Swarm — Turn 3 Overview* |

Models build **zero-CDN, pure WebGL2 + Web Audio API** interactive 3D scenes across a strict **3-turn visual feedback loop** (`Build` → `Visual Audit & Fix` → `Art Direction Polish`), verified by **Harness v3** in headless Chromium:
- **Zero-CDN Network Blocker & Static Audit**: Blocks and logs any external HTTP/CDN/asset requests at runtime.
- **Adversarial Unannounced Orbit Inspection (`orbit.png`)**: Performs a real human pointer drag + scroll zoom from the hero angle to expose backside holes, inverted normals, or broken camera controls.
- **WebGL2, MRT, Instancing & Frame-Time Profiler**: Instruments `getContext`, GLSL compile/link logs, draw calls, GPU instance counts, MRT targets, FBO passes, and `requestAnimationFrame` FPS/p95 frame times.
- **Temporal Motion Burst & Responsive Resize Check**: Measures consecutive 180ms frame diffs (catching frozen scenes) and tests live `1280×720 → 960×540 → 1280×720` canvas adaptation.
- **Live Web Audio DSP & Mute Lifecycle Probe**: Taps `AudioContext.destination` via an internal `AnalyserNode` to measure real PCM RMS dB, dynamic phrasing (`rms_cv`), NaN/clipping, 3-band spectral energy, task-specific audio shifts (morph/impact/eclipse), and mute/suspend verification—fed directly into Turn 2–3 critique and the VLM judge panel.

## The Three Complementary Tasks

| Task | Rendering & Math Focus | Procedural Audio Focus |
| :--- | :--- | :--- |
| **`spiderverse`** (`prompts/spiderverse.md`) | Multi-pass MRT WebGL2, Ben-Day halftones, cross-hatching, Sobel ink outlines, CMYK misregistration, mixed 12/60 FPS ("on twos") | 104 BPM Brooklyn hip-hop/synth beat, per-word comic SFX (`KRAKOOM!`, `ZAP!`, `THWIP!`, `GLITCH!`), live FFT visual reactivity |
| **`pagoda`** (`prompts/pagoda.md`) | 10,000+ GPU-instanced small colorful voxels morphing spatially into a curved-roof 3-tier PBR Japanese Pagoda in an elaborate garden (sakura, maple, pine, ginkgo, Zen gravel, Torii gate, koi pond) + `2048×2048` PCF shadows | Real-time crossfade from 8-bit square-wave chiptune (`0%`) into warm koto/pad + flowing waterfall ambience (`100%`) |
| **`orrery`** (`prompts/orrery.md`) | Precision interlocking 3D extruded brass gear train + escapement (zero tooth clipping under macro inspection), articulated planetary cantilever arms (Earth+Moon sub-arm, Saturn rings), engraved zodiac dial, volumetric dome god-rays, `2048×2048` PCF shadows, Solar Eclipse syzygy mode | Speed-coupled mechanical escapement tick-tock, velocity-modulated brass gear whir, inharmonic bronze meridian chimes & Eclipse gong |

### Showcase Captures

| Spider-Verse: Establishing (`t0`) | Spider-Verse: Comic Impact (`KRAKOOM!`) |
| :---: | :---: |
| ![Spider-Verse Establishing Shot](results/gemini-4-neon-swarm/spiderverse/turn3/t0.png) | ![Spider-Verse Comic Impact](results/neon-4-high/spiderverse/turn3/impact.png) |
| *Gemini 4 Neon Swarm — Turn 3* | *Neon 4 High — Turn 3* |

| Pagoda: 0% Voxel Art | Pagoda: 100% Real 3D PBR |
| :---: | :---: |
| ![Pagoda 0% Voxel Art](results/claude-fable-5.2/pagoda/turn3/voxel.png) | ![Pagoda 100% Real 3D PBR](results/claude-fable-5.2/pagoda/turn3/real.png) |
| *Claude Fable 5.2 — 31,862 Instanced Voxels* | *Claude Fable 5.2 — Cook-Torrance PBR + 2048² PCF* |

| Orrery: Gear-Mesh Macro Close-Up | Orrery: Solar Eclipse Syzygy |
| :---: | :---: |
| ![Orrery Gear-Mesh Macro](results/gemini-4-neon-swarm/orrery/turn3/closeup.png) | ![Orrery Solar Eclipse Syzygy](results/gemini-4-neon-swarm/orrery/turn3/eclipse.png) |
| *Gemini 4 Neon Swarm — Extruded Gears & Escapement* | *Gemini 4 Neon Swarm — Totality Corona & Diamond Ring* |

---

## Quickstart

```bash
pip install -r requirements.txt
playwright install chromium   # skip if Google Chrome / Chromium is already installed
```

### Mode 1: Run Directly From Your Coding Agent (Zero API Keys)
Open this repo in Claude Code, Cursor, Antigravity, Codex, Cline, or Gemini CLI and tell your agent:

> *"Follow `AGENT_BENCHMARK.md` and run `spiderverse`, `pagoda`, and `orrery` for model `<your-model-slug>`."*

Your agent uses `python3 bench.py capture --model <slug> --task <task> --turn <1|2|3>` to render and inspect its own output across 3 turns (pass `--fast` to skip the v3 runtime audit probes).

### Retroactive Harness v3 Audit on Existing Runs
Run all Harness v3 probes + adversarial `orbit.png` capture on existing builds without overwriting their original canonical screenshots:
```bash
python3 bench.py audit --models neon-4-high,claude-fable-5.2 --tasks spiderverse,pagoda,orrery
# Or audit every model's latest turn in results/:
python3 bench.py audit
```

### Mode 2: Automated Run via Any OpenAI-Compatible Endpoint
Works with OpenAI, OpenRouter, Ollama (`http://localhost:11434/v1`), LM Studio, vLLM, llama.cpp, or any OpenAI-compatible gateway (uses Python stdlib HTTP—no extra SDKs needed):

```bash
python3 bench.py run \
  --base-url https://openrouter.ai/api/v1 \
  --api-key "$OPENROUTER_API_KEY" \
  --model "anthropic/claude-sonnet-4.5" \
  --slug claude-sonnet-4.5 \
  --tasks spiderverse,pagoda,orrery \
  --turns 3
```

Add `--no-vision` when testing text-only coding models (they still receive console/WebGL errors between turns).

### Mode 3: Multi-Judge VLM Panel (Averaged Scores Across 3+ Models)
Blinded 6-axis rubric scoring over Turn 1 → Turn 3 screenshots. You can run **multiple distinct judge models**—each judge's vote is preserved under `results/<model>/scores.json` and automatically averaged per axis and per task (with min/max/std spread):

**Option A — Multiple judge models via one gateway (e.g. OpenRouter):**
```bash
python3 bench.py judge \
  --base-url https://openrouter.ai/api/v1 \
  --api-key "$OPENROUTER_API_KEY" \
  --judge-models "google/gemini-2.5-pro,anthropic/claude-opus-4.6,openai/gpt-5"
```
*(Or run `bench.py judge` separately for each judge model—existing votes from other judges are preserved and averaged; already-judged pairs are skipped unless `--overwrite` is passed.)*

**Option B — Mixed endpoints / API keys via `--judges-config`:**
```bash
python3 bench.py judge --judges-config judges.json
```
Where `judges.json` is:
```json
[
  { "id": "gemini-2.5-pro", "model": "google/gemini-2.5-pro", "base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY" },
  { "id": "claude-opus-4.6", "model": "anthropic/claude-opus-4.6", "base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY" },
  { "id": "gpt-5", "model": "gpt-5", "base_url": "https://api.openai.com/v1", "api_key_env": "OPENAI_API_KEY" }
]
```

**Option C — Agent / External Judge Votes (`bench.py vote` or `judges/*.json`):**
When using coding agents (Antigravity, Claude Code, Codex, etc.) as blinded judges, record votes directly without overwriting other judges:
```bash
python3 bench.py vote add \
  --model claude-opus-5-5 \
  --task spiderverse \
  --judge-model "Claude Opus 4.6" \
  --file vote.json

python3 bench.py vote list                  # Inspect per-judge votes & panel averages
python3 bench.py vote remove --judge-id ... # Remove a judge and recompute averages
python3 bench.py vote recompute             # Merge any results/<model>/judges/*.json drop-ins
```

### Mode 4: Interactive Side-by-Side Comparison Gallery
Generate a static, GitHub-Pages-ready comparison app covering every model in `results/` (whether generated by a coding agent or the API runner):

```bash
python3 bench.py gallery
python3 -m http.server 8000
# Open http://localhost:8000/gallery/
```

Features:
- **Multi-Judge Leaderboard** with panel averages, vote counts, inter-judge spread (`±std`), single-judge filter pills, and click-to-inspect per-judge rubric & review breakdowns
- **Turn 1 → Turn 2 → Turn 3 Progression Strips** to judge self-correction delta
- **Side-by-Side Live Interactive Split-View** to orbit, morph, trigger comic impacts, and listen to each model's synthesized audio
- **Blind Human A/B Voting Mode** with local Elo tracking and JSON export
