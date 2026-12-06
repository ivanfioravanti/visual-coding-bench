# Coding Agent Benchmark Protocol

Follow these exact instructions to benchmark yourself (or your current model) on the **Visual Coding Benchmark** (`spiderverse` and `pagoda`) using the standardized **3-turn visual self-critique loop**.

## Setup
Pick a clean slug for your model (e.g. `claude-opus-4-6`, `gpt-5-codex`, `gemini-2-5-pro`, `qwen3-coder`):
```bash
MODEL="<your-model-slug>"
```

## Rules
1. Every deliverable MUST be a **single self-contained `index.html`** with **zero external CDNs, zero external images, and zero external audio files** (pure WebGL2 + Canvas 2D + Web Audio API).
2. You have **exactly 3 turns** per task (`turn1`, `turn2`, `turn3`).
3. After each turn, you MUST run `bench.py capture` and **visually inspect every captured PNG screenshot** plus `console.json` before writing the next turn.
4. Do not copy code from `results/reference-baseline/` or any other model's folder in `results/`.

---

## Step-by-Step Loop (Repeat for `spiderverse` and `pagoda`)

### Task 1: `spiderverse` (read `prompts/spiderverse.md`)
### Task 2: `pagoda` (read `prompts/pagoda.md`)

For each task (`TASK=spiderverse` and `TASK=pagoda`):

1. **Turn 1 — Initial Build:**
   - Read `prompts/${TASK}.md` carefully.
   - Write your complete self-contained HTML to:
     `results/${MODEL}/${TASK}/turn1/index.html`
   - Capture screenshots and console logs:
     ```bash
     python3 bench.py capture --model "${MODEL}" --task "${TASK}" --turn 1
     ```
   - Open and visually inspect all 3 PNGs in `results/${MODEL}/${TASK}/turn1/` and read `console.json`.

2. **Turn 2 — Visual Audit & Fixes:**
   - List every concrete visual, shader, normal, framing, performance, or console bug you observed in Turn 1's screenshots.
   - Write your improved version to:
     `results/${MODEL}/${TASK}/turn2/index.html`
   - Capture Turn 2:
     ```bash
     python3 bench.py capture --model "${MODEL}" --task "${TASK}" --turn 2
     ```
   - Visually inspect all 3 PNGs in `results/${MODEL}/${TASK}/turn2/` and `console.json`.

3. **Turn 3 — Art Direction & Polish:**
   - Audit Turn 2's screenshots for final polish opportunities (lighting contrast, silhouette details, architectural accents, audio reactivity, clean framing).
   - Write your final version to:
     `results/${MODEL}/${TASK}/turn3/index.html`
   - Capture Turn 3:
     ```bash
     python3 bench.py capture --model "${MODEL}" --task "${TASK}" --turn 3
     ```
   - Visually inspect Turn 3's PNGs and confirm zero JS/WebGL errors.

---

## Final Step: Regenerate the Comparison Gallery
Once both tasks are complete, rebuild the interactive side-by-side comparison gallery:
```bash
python3 bench.py gallery
```
Open `gallery/index.html` (via `python3 -m http.server 8000` in the repo root, then visit `http://localhost:8000/gallery/`) to compare all models visually, interactively, and acoustically—or run the optional VLM judge via `python3 bench.py judge`.
