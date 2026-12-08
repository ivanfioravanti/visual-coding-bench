#!/usr/bin/env python3
"""
Visual Coding Benchmark CLI
Supports:
  - capture : Headless Chromium WebGL2 screenshot + console error capture (used by coding agents & API runner)
  - run     : Automated 3-turn self-critique loop against any OpenAI-compatible /chat/completions endpoint
  - judge   : Optional blinded 6-axis VLM judge via any OpenAI-compatible vision endpoint
  - gallery : Builds an interactive static HTML comparison gallery (relative paths or --standalone single-file)
"""

import argparse
import base64
import datetime
import json
import math
import os
import re
import shutil
import struct
import sys
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
PROMPTS_DIR = ROOT / "prompts"
RESULTS_DIR = ROOT / "results"
GALLERY_DIR = ROOT / "gallery"
PROTOCOL_VERSION = "v2"

TASKS = {
    "spiderverse": {
        "title": "Spider-Verse: Multiverse Collider",
        "short": "Spider-Verse",
        "prompt_file": PROMPTS_DIR / "spiderverse.md",
        "frames": ["t0.png", "t1.png", "impact.png"],
        "frame_labels": ["Establishing (t0)", "Mid-Motion (t1)", "Comic Impact"],
        "hero_frame": "impact.png",
        "axes": [
            ("shader_npr", "Shader & NPR", 0.20),
            ("spatial_craft", "Spatial Craft", 0.18),
            ("motion_twos", "Motion & On-Twos", 0.17),
            ("art_direction", "Art Direction", 0.15),
            ("audio_reactivity", "Audio & FFT", 0.15),
            ("self_correction", "Self-Correction", 0.15),
        ],
    },
    "pagoda": {
        "title": "Voxel Art -> Real 3D: Pagoda Sanctuary",
        "short": "Voxel -> 3D Pagoda",
        "prompt_file": PROMPTS_DIR / "pagoda.md",
        "frames": ["voxel.png", "split.png", "real.png"],
        "frame_labels": ["0% Voxel Art", "50% Live Split Wave", "100% Real 3D PBR"],
        "hero_frame": "split.png",
        "axes": [
            ("voxel_authenticity", "Voxel Craft", 0.20),
            ("real3d_detail", "Real 3D Detail", 0.22),
            ("morph_coherence", "Morph Coherence", 0.18),
            ("lighting_atmosphere", "Lighting & Mood", 0.15),
            ("audio_morph", "Morphing Audio", 0.10),
            ("self_correction", "Self-Correction", 0.15),
        ],
    },
    "orrery": {
        "title": "Brass Clockwork Orrery & Celestial Observatory",
        "short": "Clockwork Orrery",
        "prompt_file": PROMPTS_DIR / "orrery.md",
        "frames": ["overview.png", "closeup.png", "eclipse.png"],
        "frame_labels": ["Observatory Overview", "Gear-Mesh Macro Close-Up", "Solar Eclipse Syzygy"],
        "hero_frame": "overview.png",
        "axes": [
            ("gear_kinematics", "Gear Kinematics", 0.22),
            ("celestial_craft", "Celestial Craft", 0.20),
            ("pbr_lighting", "PBR & Atmosphere", 0.18),
            ("eclipse_drama", "Eclipse Drama", 0.15),
            ("mechanical_audio", "Clockwork Audio", 0.10),
            ("self_correction", "Self-Correction", 0.15),
        ],
    },
}


def slugify(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", text.strip()).strip("-").lower() or "model"


def find_chrome() -> Optional[str]:
    candidates = [
        os.environ.get("CHROME_PATH"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return None


def encode_image_b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _decode_png_rgb_grid(path: Path, step: int = 8) -> Optional[List[Tuple[int, int, int]]]:
    """Zero-dependency pure-Python PNG decoder returning downsampled RGB pixels (8-bit non-interlaced RGB/RGBA)."""
    try:
        data = path.read_bytes()
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            return None
        pos = 8
        width = height = bit_depth = color_type = interlace = 0
        idat_chunks: List[bytes] = []
        while pos + 8 <= len(data):
            length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
            chunk = data[pos + 8 : pos + 8 + length]
            pos += 12 + length
            if ctype == b"IHDR":
                width, height, bit_depth, color_type, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            elif ctype == b"IDAT":
                idat_chunks.append(chunk)
            elif ctype == b"IEND":
                break
        if bit_depth != 8 or interlace != 0 or color_type not in (2, 6) or width <= 0 or height <= 0:
            return None

        bpp = 3 if color_type == 2 else 4
        stride = width * bpp
        raw = zlib.decompress(b"".join(idat_chunks))
        prev = bytearray(stride)
        pixels: List[Tuple[int, int, int]] = []
        offset = 0
        for y in range(height):
            flt = raw[offset]
            offset += 1
            row = bytearray(raw[offset : offset + stride])
            offset += stride
            if flt == 1:  # Sub
                for i in range(bpp, stride):
                    row[i] = (row[i] + row[i - bpp]) & 0xFF
            elif flt == 2:  # Up
                for i in range(stride):
                    row[i] = (row[i] + prev[i]) & 0xFF
            elif flt == 3:  # Average
                for i in range(stride):
                    a = row[i - bpp] if i >= bpp else 0
                    row[i] = (row[i] + ((a + prev[i]) >> 1)) & 0xFF
            elif flt == 4:  # Paeth
                for i in range(stride):
                    a = row[i - bpp] if i >= bpp else 0
                    b = prev[i]
                    c = prev[i - bpp] if i >= bpp else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    row[i] = (row[i] + pr) & 0xFF
            if y % step == 0:
                for x in range(0, width, step):
                    idx = x * bpp
                    pixels.append((row[idx], row[idx + 1], row[idx + 2]))
            prev = row
        return pixels
    except Exception:
        return None


def _frame_diff_pct(a: Optional[List[Tuple[int, int, int]]], b: Optional[List[Tuple[int, int, int]]]) -> Optional[float]:
    if not a or not b or len(a) != len(b):
        return None
    changed = 0
    for (r1, g1, b1), (r2, g2, b2) in zip(a, b):
        if abs(r1 - r2) + abs(g1 - g2) + abs(b1 - b2) > 18:
            changed += 1
    return round(100.0 * changed / len(a), 2)


def analyze_turn_frames(task: str, turn_dir: Path, turn: int) -> Dict[str, Any]:
    """Compute lightweight deterministic visual sanity metrics and anomaly warnings."""
    cfg = TASKS[task]
    grids: Dict[str, Optional[List[Tuple[int, int, int]]]] = {}
    frame_stats: Dict[str, Any] = {}
    warnings: List[str] = []

    for fname in cfg["frames"]:
        fp = turn_dir / fname
        if not fp.exists():
            warnings.append(f"Missing expected screenshot: {fname}")
            continue
        pix = _decode_png_rgb_grid(fp, step=8)
        grids[fname] = pix
        if not pix:
            continue
        lumas = [0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in pix]
        mean_l = sum(lumas) / len(lumas)
        var_l = sum((v - mean_l) ** 2 for v in lumas) / len(lumas)
        std_l = math.sqrt(var_l)
        qcolors = len({(r >> 4, g >> 4, b >> 4) for r, g, b in pix})
        frame_stats[fname] = {
            "mean_luma": round(mean_l, 1),
            "luma_std": round(std_l, 1),
            "unique_quant_colors": qcolors,
        }
        if mean_l < 8.0 or std_l < 6.0:
            warnings.append(f"{fname} appears nearly blank or uniform (mean_luma={mean_l:.1f}, std={std_l:.1f}).")
        elif mean_l > 245.0:
            warnings.append(f"{fname} appears blown out / mostly white (mean_luma={mean_l:.1f}).")
        if task == "pagoda" and fname == "voxel.png" and qcolors < 200:
            warnings.append(
                f"voxel.png has very low color diversity (unique_quant_colors={qcolors}); verify per-block material IDs and textures."
            )

    diffs: Dict[str, Optional[float]] = {}
    if task == "spiderverse":
        d_motion = _frame_diff_pct(grids.get("t0.png"), grids.get("t1.png"))
        d_impact = _frame_diff_pct(grids.get("t1.png"), grids.get("impact.png"))
        diffs["t0_vs_t1_diff_pct"] = d_motion
        diffs["t1_vs_impact_diff_pct"] = d_impact
        if d_motion is not None and d_motion < 1.0:
            warnings.append(f"t0.png vs t1.png changed by only {d_motion}% — animation or 12 FPS motion may be frozen.")
        if d_impact is not None and d_impact < 2.0:
            warnings.append(f"t1.png vs impact.png changed by only {d_impact}% — click impact burst may not have triggered.")
    elif task == "pagoda":
        d_vr = _frame_diff_pct(grids.get("voxel.png"), grids.get("real.png"))
        d_sr = _frame_diff_pct(grids.get("split.png"), grids.get("real.png"))
        diffs["voxel_vs_real_diff_pct"] = d_vr
        diffs["split_vs_real_diff_pct"] = d_sr
        if d_vr is not None and d_vr < 3.0:
            warnings.append(
                f"voxel.png vs real.png changed by only {d_vr}% — check window.setMorphState(val, false) and morph transition."
            )
    elif task == "orrery":
        d_oc = _frame_diff_pct(grids.get("overview.png"), grids.get("closeup.png"))
        d_oe = _frame_diff_pct(grids.get("overview.png"), grids.get("eclipse.png"))
        diffs["overview_vs_closeup_diff_pct"] = d_oc
        diffs["overview_vs_eclipse_diff_pct"] = d_oe
        if d_oc is not None and d_oc < 5.0:
            warnings.append(
                f"overview.png vs closeup.png changed by only {d_oc}% — verify window.setOrreryState('closeup') zooms onto meshing gear teeth."
            )
        if d_oe is not None and d_oe < 3.0:
            warnings.append(
                f"overview.png vs eclipse.png changed by only {d_oe}% — verify window.setOrreryState('eclipse') triggers syzygy alignment & corona."
            )

    # Compare against previous turn hero frame to flag stagnant no-op turns
    if turn > 1:
        hero = cfg["hero_frame"]
        prev_hero = turn_dir.parent / f"turn{turn - 1}" / hero
        if prev_hero.exists() and grids.get(hero):
            prev_grid = _decode_png_rgb_grid(prev_hero, step=8)
            d_prev = _frame_diff_pct(prev_grid, grids.get(hero))
            diffs["vs_prev_turn_hero_diff_pct"] = d_prev
            if d_prev is not None and d_prev < 1.5:
                warnings.append(
                    f"Turn {turn} {hero} changed by only {d_prev}% vs Turn {turn - 1} — verify your edits actually took effect visually."
                )

    return {"frames": frame_stats, "diffs": diffs, "warnings": warnings}


def openai_chat(
    base_url: str,
    api_key: str,
    model: str,
    messages: List[Dict[str, Any]],
    temperature: float = 0.4,
    max_tokens: int = 16384,
    timeout: int = 3600,
) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key or 'sk-local'}",
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} from {url}: {body[:800]}") from e


def extract_html(text: str) -> str:
    # Prefer explicit ```html ... ``` fenced block
    m = re.search(r"```html\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1).strip()
    # Any fenced block containing <!DOCTYPE html> or <html
    for block in re.findall(r"```\w*\s*(.*?)```", text, flags=re.DOTALL):
        if "<html" in block.lower() or "<!doctype html" in block.lower():
            return block.strip()
    # Raw HTML fallback
    idx = text.lower().find("<!doctype html")
    if idx == -1:
        idx = text.lower().find("<html")
    if idx != -1:
        end = text.lower().rfind("</html>")
        return text[idx : end + 7].strip() if end != -1 else text[idx:].strip()
    return text.strip()


def update_meta(model_dir: Path, patch: Dict[str, Any]) -> None:
    meta_path = model_dir / "meta.json"
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    meta.update(patch)
    meta["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")


# =============================================================================
# SUBCOMMAND 1: CAPTURE
# =============================================================================
def capture_turn(model_slug: str, task: str, turn: int, html_override: Optional[str] = None) -> Dict[str, Any]:
    if task not in TASKS:
        raise ValueError(f"Unknown task '{task}'. Choose from: {', '.join(TASKS.keys())}")

    from playwright.sync_api import sync_playwright

    turn_dir = RESULTS_DIR / model_slug / task / f"turn{turn}"
    turn_dir.mkdir(parents=True, exist_ok=True)
    html_path = Path(html_override).resolve() if html_override else (turn_dir / "index.html")
    if not html_path.exists():
        raise FileNotFoundError(f"Missing HTML file: {html_path}")
    if html_override and html_path != (turn_dir / "index.html"):
        shutil.copy2(html_path, turn_dir / "index.html")

    logs: List[str] = []
    errors: List[str] = []
    t0 = time.time()

    chrome = find_chrome()
    launch_kwargs: Dict[str, Any] = {
        "headless": True,
        "args": [
            "--enable-webgl",
            "--ignore-gpu-blocklist",
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--no-sandbox",
        ],
    }
    if chrome:
        launch_kwargs["executable_path"] = chrome

    file_url = f"file://{html_path}"
    screenshots: List[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.on("console", lambda msg: logs.append(f"[{msg.type}] {msg.text}"))
        page.on("pageerror", lambda err: errors.append(str(err)))

        try:
            page.goto(file_url, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_timeout(700)

            if task == "spiderverse":
                p0 = turn_dir / "t0.png"
                page.screenshot(path=str(p0), timeout=30000)
                screenshots.append(str(p0))

                page.mouse.move(920, 260)
                page.wait_for_timeout(1000)
                p1 = turn_dir / "t1.png"
                page.screenshot(path=str(p1), timeout=30000)
                screenshots.append(str(p1))

                page.mouse.click(640, 340)
                page.wait_for_timeout(120)
                p2 = turn_dir / "impact.png"
                page.screenshot(path=str(p2), timeout=30000)
                screenshots.append(str(p2))
            elif task == "pagoda":
                # Deterministic 3-state capture
                for fname, val in [("split.png", 0.50), ("voxel.png", 0.0), ("real.png", 1.0)]:
                    page.evaluate(f"window.setMorphState && window.setMorphState({val}, false)")
                    page.wait_for_timeout(350)
                    pf = turn_dir / fname
                    page.screenshot(path=str(pf), timeout=30000)
                    screenshots.append(str(pf))
            elif task == "orrery":
                # Deterministic 3-state capture: overview, gear-mesh macro closeup, and solar eclipse syzygy
                for fname, mode in [("overview.png", "overview"), ("closeup.png", "closeup"), ("eclipse.png", "eclipse")]:
                    page.evaluate(f"window.setOrreryState && window.setOrreryState('{mode}')")
                    page.wait_for_timeout(450)
                    pf = turn_dir / fname
                    page.screenshot(path=str(pf), timeout=30000)
                    screenshots.append(str(pf))
        except Exception as e:
            errors.append(f"CaptureError: {e}")
        finally:
            browser.close()

    elapsed = round(time.time() - t0, 2)
    telemetry = analyze_turn_frames(task, turn_dir, turn)
    report = {
        "model": model_slug,
        "task": task,
        "turn": turn,
        "elapsed_sec": elapsed,
        "screenshots": screenshots,
        "console_logs": logs,
        "page_errors": errors,
        "error_count": len(errors) + sum(1 for l in logs if l.startswith("[error]")),
        "visual_telemetry": telemetry,
    }
    (turn_dir / "console.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    update_meta(RESULTS_DIR / model_slug, {"slug": model_slug})
    return report


def cmd_capture(args: argparse.Namespace) -> None:
    report = capture_turn(slugify(args.model), args.task, args.turn, args.html)
    print(json.dumps(report, indent=2))


# =============================================================================
# SUBCOMMAND 2: RUN (OpenAI-Compatible Automated 3-Turn Loop)
# =============================================================================
def cmd_run(args: argparse.Namespace) -> None:
    slug = slugify(args.slug or args.model)
    tasks = [t.strip() for t in args.tasks.split(",") if t.strip()]
    for t in tasks:
        if t not in TASKS:
            raise SystemExit(f"Unknown task: {t}. Valid tasks: {', '.join(TASKS.keys())}")

    model_dir = RESULTS_DIR / slug
    model_dir.mkdir(parents=True, exist_ok=True)
    update_meta(
        model_dir,
        {
            "slug": slug,
            "model_name": args.model,
            "mode": "api",
            "protocol_version": PROTOCOL_VERSION,
            "base_url": args.base_url,
            "vision_feedback": not args.no_vision,
        },
    )

    system_prompt = (
        "You are an expert graphics, WebGL2/GLSL, and Web Audio engineer participating in a 3-turn visual coding benchmark. "
        "Output a complete, self-contained single HTML file inside a ```html ... ``` fenced code block. "
        "Never use external CDNs, external images, or external audio files."
    )

    for task in tasks:
        print(f"\n=== Running [{slug}] on task [{task}] ({args.turns} turns) ===")
        task_prompt = TASKS[task]["prompt_file"].read_text(encoding="utf-8")
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": task_prompt + "\n\nRespond with the complete self-contained index.html inside a ```html fenced block."},
        ]

        for turn in range(1, args.turns + 1):
            print(f"  -> Turn {turn}/{args.turns}: requesting completion from {args.model}...")
            t0 = time.time()
            resp = openai_chat(
                base_url=args.base_url,
                api_key=args.api_key,
                model=args.model,
                messages=messages,
                temperature=args.temperature,
                max_tokens=args.max_tokens,
            )
            dt = round(time.time() - t0, 2)
            content = resp["choices"][0]["message"]["content"]
            html = extract_html(content)

            turn_dir = model_dir / task / f"turn{turn}"
            turn_dir.mkdir(parents=True, exist_ok=True)
            (turn_dir / "index.html").write_text(html, encoding="utf-8")
            (turn_dir / "raw_response.txt").write_text(content, encoding="utf-8")
            print(f"  -> Turn {turn} generated ({len(html)} bytes in {dt}s). Capturing screenshots...")

            cap = capture_turn(slug, task, turn)
            print(f"  -> Captured {len(cap['screenshots'])} frames, errors={cap['error_count']} ({cap['elapsed_sec']}s)")

            # Save assistant response in history (trimmed to latest HTML to keep context compact)
            messages.append({"role": "assistant", "content": f"```html\n{html}\n```"})

            if turn < args.turns:
                err_summary = (
                    f"Page errors: {json.dumps(cap['page_errors'])}\n"
                    f"Console logs: {json.dumps(cap['console_logs'][:20])}\n"
                    f"Visual telemetry: {json.dumps(cap.get('visual_telemetry', {}))}"
                )
                task_checklists = {
                    "spiderverse": (
                        "- Is the wooden NYC water tower structurally intact (staves, iron hoops, conical roof, braced legs)?\n"
                        "- Are billboards crisp graphic pop-art signage (NOT solid black slabs, buried/clipped in walls, or plain stripes)?\n"
                        "- Is the multi-ring hexagonal Collider unobstructed and readable in t0, t1, and impact.png?\n"
                        "- Are Ben-Day halftones, diagonal cross-hatching, Sobel ink outlines, and CMYK misregistration clearly visible without muddiness?\n"
                        "- Does the scene clearly animate between t0 and t1 (12 FPS hero vs 60 FPS rain/camera), and does impact.png show a readable comic burst + shockwave + radial EQ?\n"
                        "- Does Web Audio synthesize a real 100–110 BPM groove + 4 distinct per-word SFX + live AnalyserNode FFT wired cleanly (and audible on impact/unmute)?"
                    ),
                    "pagoda": (
                        "- Are 0% voxels small, dense, colorful 90-degree cubes with rich, distinct per-material colors, shading, or procedural surface detail (NOT uniform/single-material or noisy mounds)?\n"
                        "- Are 100% Real 3D Pagoda roofs curved, upturned, and outward-lit (NO dark/inverted undersides, hollow caps, or protruding comb-like rafters)?\n"
                        "- STRICT ZERO CLIPPING: Do ANY trees, branches, lanterns, curbs, or Torii beams intersect the Pagoda walls, balconies, or eaves (or jut off the island)?\n"
                        "- Are trees sculpted and multi-species (sakura, maple, cloud-pruned pine, ginkgo, bamboo) rather than smooth blobby spheres on sticks?\n"
                        "- Does 50% split show tight 1-to-1 spatial alignment and an energetic luminous wave (plus clean koi pond, waterfall, Zen garden, and acne-free shadows)?\n"
                        "- Does Web Audio smoothly crossfade a real Japanese pentatonic melody from 8-bit chiptune (0%) to warm koto/pad + waterfall (100%) across slider & auto-sweep?"
                    ),
                    "orrery": (
                        "- Inspect closeup.png closely: Do meshing brass gears have genuine extruded teeth with exact spacing & tooth phase (ZERO overlapping/clipping teeth, NO plain smooth cylinders, visible escapement & shafts)?\n"
                        "- Are all 5+ planets mounted on curved brass cantilever arms physically attached to concentric drive sleeves (including Earth+Moon sub-arm and tilted translucent Saturn rings with Cassini gap)?\n"
                        "- Are the engraved mahogany/brass zodiac degree dial, armillary meridian rings, and observatory dome slit crisp and legible?\n"
                        "- Do PBR materials (brushed brass, blued steel, mahogany, glass Fresnel), 2048x2048 PCF shadows, and volumetric god-rays/dust motes render cleanly without shadow acne or dark inverted normals?\n"
                        "- Does eclipse.png show a dramatic, unmistakable solar eclipse syzygy (blazing corona & diamond-ring flare, umbra shadow, indigo-amber lighting shift vs overview.png)?\n"
                        "- Does Web Audio synthesize speed-coupled escapement tick-tock, velocity-modulated gear whir, metallic meridian chimes + eclipse gong, with clean suspend/resume lifecycle?"
                    ),
                }
                task_checklist = task_checklists.get(task, "")
                next_turn = turn + 1
                if next_turn == 2:
                    stage_guidance = (
                        f"## Turn 2 — Mandatory Visual Audit & Patch-vs-Rebuild Triage\n"
                        f"Before writing code, briefly write:\n"
                        f"1. **Literal Visual Audit**: Describe what is ACTUALLY rendered in each labeled screenshot (do not assume your code worked), checking:\n"
                        f"{task_checklist}\n"
                        f"2. **Defect List**: List 3–5 concrete defects ranked Severe -> Moderate -> Polish with exact code root causes.\n"
                        f"3. **Triage Decision — CHOOSE ONE**:\n"
                        f"   - **CLEAN-SLATE REBUILD**: Choose this if Turn 1 has ANY structural failure (exploded/corrupted/inverted geometry, missing core landmarks, broken shader/material IDs, severe morph misalignment, blank/washed-out render, or fatal crash/timeout). Do NOT cling to Turn 1's broken code — discard it and rebuild cleanly with verified math/buffers.\n"
                        f"   - **SURGICAL FIXES**: Choose this if Turn 1's core geometry & shaders work cleanly, and fix every Severe/Moderate defect without breaking working elements.\n"
                    )
                else:
                    stage_guidance = (
                        f"## Turn {next_turn} — Regression Check & Art Direction Polish\n"
                        f"Before writing code, briefly write:\n"
                        f"1. **Fix Verification & Regression Audit**: Inspect each labeled screenshot from Turn {turn}. Verify every previous fix actually landed visually, and check for ANY regressions (new clipping, darker/muddier shading, HUD overlap, or telemetry warnings):\n"
                        f"{task_checklist}\n"
                        f"2. **Decision**: If Turn {turn} is still structurally broken, do a **CLEAN-SLATE REBUILD** now. Otherwise, execute high-impact art direction & audio polish (lighting contrast, silhouette detail, crisp signage/HUD contrast, full Web Audio lifecycle & reactivity, zero clipping, zero errors) WITHOUT regressing what already works.\n"
                    )

                critique_instr = (
                    f"Turn {turn} has been rendered in headless Chromium.\n{err_summary}\n\n"
                    + stage_guidance
                    + f"\nThen output the complete, upgraded, self-contained `index.html` for Turn {next_turn} inside a ```html fenced block."
                )
                if not args.no_vision and cap["screenshots"]:
                    parts: List[Dict[str, Any]] = [{"type": "text", "text": critique_instr}]
                    cfg = TASKS[task]
                    label_map = dict(zip(cfg["frames"], cfg["frame_labels"]))
                    for sp in cap["screenshots"]:
                        p_obj = Path(sp)
                        if p_obj.exists():
                            flabel = label_map.get(p_obj.name, p_obj.name)
                            parts.append({"type": "text", "text": f"[Turn {turn} Screenshot — {flabel} ({p_obj.name})]"})
                            parts.append(
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:image/png;base64,{encode_image_b64(p_obj)}"},
                                }
                            )
                    messages.append({"role": "user", "content": parts})
                else:
                    messages.append({"role": "user", "content": critique_instr})

    print("\nDone! Run `python3 bench.py gallery` to update the comparison gallery.")


# =============================================================================
# SUBCOMMAND 3: JUDGE (Optional Blinded VLM Judge)
# =============================================================================
def cmd_judge(args: argparse.Namespace) -> None:
    if not RESULTS_DIR.exists():
        raise SystemExit("No results/ directory found.")

    target_models = [slugify(m) for m in args.models.split(",") if m.strip()] if args.models else sorted(
        d.name for d in RESULTS_DIR.iterdir() if d.is_dir()
    )
    target_tasks = [t.strip() for t in args.tasks.split(",") if t.strip()]

    for slug in target_models:
        model_dir = RESULTS_DIR / slug
        if not model_dir.is_dir():
            continue
        scores_path = model_dir / "scores.json"
        scores = json.loads(scores_path.read_text(encoding="utf-8")) if scores_path.exists() else {"judge_model": args.judge_model, "tasks": {}}

        for task in target_tasks:
            task_dir = model_dir / task
            if not task_dir.is_dir():
                continue
            cfg = TASKS[task]
            turn1_dir = task_dir / "turn1"
            turn3_dir = task_dir / "turn3"
            if not turn3_dir.exists():
                # Fallback to highest available turn
                turns = sorted(d for d in task_dir.iterdir() if d.is_dir() and d.name.startswith("turn"))
                if not turns:
                    continue
                turn3_dir = turns[-1]

            console_t3 = {}
            if (turn3_dir / "console.json").exists():
                console_t3 = json.loads((turn3_dir / "console.json").read_text(encoding="utf-8"))

            rubric_text = "\n".join(f"- {k} ({int(w*100)}%): {label}" for k, label, w in cfg["axes"])
            prompt_md = cfg["prompt_file"].read_text(encoding="utf-8")

            judge_instr = (
                "You are an impartial, strict graphics & visual-design benchmark judge evaluating an ANONYMOUS model submission.\n"
                f"Task: {cfg['title']}\n\n"
                "Below is the task prompt & rubric:\n"
                f"{prompt_md}\n\n"
                f"Final turn runtime errors: {console_t3.get('error_count', 'unknown')} "
                f"(page_errors={console_t3.get('page_errors', [])})\n\n"
                "You are shown Turn 1's hero screenshot first (for self-correction delta), followed by the Final Turn's 3 screenshots.\n"
                "Score each axis strictly from 0.0 to 10.0 (where 5.0 = passable basic demo, 7.5 = strong polished work, 9.0+ = exceptional craft).\n"
                "Note: For the audio axis, judge only observable visual/UI audio-reactivity indicators (or assign 5.0 if unobservable in static frames and mention it in notes).\n\n"
                "Return ONLY valid JSON matching this schema:\n"
                "{\n"
                '  "axes": { "<axis_key>": <number 0-10>, ... },\n'
                '  "strengths": ["...", "..."],\n'
                '  "weaknesses": ["...", "..."],\n'
                '  "self_correction_notes": "Brief comparison of Turn 1 vs Final Turn"\n'
                "}\n"
                f"Required axis keys:\n{rubric_text}"
            )

            parts: List[Dict[str, Any]] = [{"type": "text", "text": judge_instr}]
            t1_hero = turn1_dir / cfg["hero_frame"]
            if t1_hero.exists():
                parts.append({"type": "text", "text": f"[Turn 1 Hero Frame: {cfg['hero_frame']}]"})
                parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encode_image_b64(t1_hero)}"}})

            for fname, flabel in zip(cfg["frames"], cfg["frame_labels"]):
                fp = turn3_dir / fname
                if fp.exists():
                    parts.append({"type": "text", "text": f"[Final Turn Frame: {flabel}]"})
                    parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encode_image_b64(fp)}"}})

            print(f"Judging [{slug}] / [{task}] with {args.judge_model}...")
            resp = openai_chat(
                base_url=args.base_url,
                api_key=args.api_key,
                model=args.judge_model,
                messages=[{"role": "user", "content": parts}],
                temperature=0.1,
                max_tokens=1500,
            )
            raw = resp["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
            parsed = json.loads(m.group(0) if m else raw)

            axes_scores = parsed.get("axes", {})
            weighted = 0.0
            for k, _, w in cfg["axes"]:
                weighted += float(axes_scores.get(k, 0.0)) * w
            parsed["weighted_score"] = round(weighted, 2)
            parsed["judged_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            scores["judge_model"] = args.judge_model
            scores["tasks"][task] = parsed
            scores_path.write_text(json.dumps(scores, indent=2), encoding="utf-8")
            print(f"  -> Weighted Score: {parsed['weighted_score']}/10")

    print("\nJudging complete! Run `python3 bench.py gallery` to view updated leaderboard.")


# =============================================================================
# SUBCOMMAND 4: GALLERY (Static Side-by-Side Comparison App + Blind Arena)
# =============================================================================
EXCLUDED_GALLERY_SLUGS = {"reference-baseline"}


def collect_gallery_data(standalone: bool = False) -> Dict[str, Any]:
    models_data = []
    if not RESULTS_DIR.exists():
        return {"tasks": {}, "models": []}

    for mdir in sorted(d for d in RESULTS_DIR.iterdir() if d.is_dir()):
        if mdir.name in EXCLUDED_GALLERY_SLUGS or mdir.name.startswith("tmp-"):
            continue
        meta = {}
        if (mdir / "meta.json").exists():
            meta = json.loads((mdir / "meta.json").read_text(encoding="utf-8"))
        scores = {}
        if (mdir / "scores.json").exists():
            scores = json.loads((mdir / "scores.json").read_text(encoding="utf-8"))

        entry: Dict[str, Any] = {
            "slug": mdir.name,
            "name": meta.get("model_name", mdir.name),
            "mode": meta.get("mode", "agent"),
            "scores": scores,
            "tasks": {},
        }

        for task_key, cfg in TASKS.items():
            tdir = mdir / task_key
            if not tdir.is_dir():
                continue
            turns_obj = {}
            for tn in [1, 2, 3]:
                td = tdir / f"turn{tn}"
                if not td.is_dir():
                    continue
                console = {}
                if (td / "console.json").exists():
                    console = json.loads((td / "console.json").read_text(encoding="utf-8"))
                frames = {}
                for fname in cfg["frames"]:
                    fp = td / fname
                    if fp.exists():
                        if standalone:
                            frames[fname] = f"data:image/png;base64,{encode_image_b64(fp)}"
                        else:
                            frames[fname] = f"../results/{mdir.name}/{task_key}/turn{tn}/{fname}"
                html_ref = None
                html_inline = None
                if (td / "index.html").exists():
                    if standalone:
                        # Embed only final turn HTML inline in standalone mode to keep single file lightweight
                        if tn == 3 or not (tdir / "turn3" / "index.html").exists():
                            html_inline = (td / "index.html").read_text(encoding="utf-8")
                    else:
                        html_ref = f"../results/{mdir.name}/{task_key}/turn{tn}/index.html"
                if not frames and not html_ref and not html_inline:
                    continue
                turns_obj[str(tn)] = {
                    "frames": frames,
                    "html_ref": html_ref,
                    "html_inline": html_inline,
                    "error_count": console.get("error_count", 0),
                    "page_errors": console.get("page_errors", []),
                }
            if turns_obj:
                entry["tasks"][task_key] = turns_obj

        if entry["tasks"]:
            models_data.append(entry)

    def _model_sort_key(m: Dict[str, Any]):
        task_scores = [
            float(m["scores"]["tasks"][k]["weighted_score"])
            for k in TASKS
            if m.get("scores", {}).get("tasks", {}).get(k, {}).get("weighted_score") is not None
        ]
        avg = sum(task_scores) / len(task_scores) if task_scores else -1.0
        return (len(task_scores) > 0, avg, len(task_scores), m["name"].lower())

    models_data.sort(key=lambda m: (_model_sort_key(m)[0], _model_sort_key(m)[1], _model_sort_key(m)[2]), reverse=True)

    task_meta = {
        k: {
            "title": v["title"],
            "short": v["short"],
            "frames": v["frames"],
            "frame_labels": v["frame_labels"],
            "hero_frame": v["hero_frame"],
            "axes": [{"key": a[0], "label": a[1], "weight": a[2]} for a in v["axes"]],
        }
        for k, v in TASKS.items()
    }
    return {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "standalone": standalone,
        "tasks": task_meta,
        "models": models_data,
    }


GALLERY_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Visual Coding Benchmark — Comparison Gallery</title>
<style>
  :root {
    --bg: #0b0d14;
    --surface: #131724;
    --surface2: #1b2133;
    --border: rgba(255,255,255,0.10);
    --text: #eef2ff;
    --muted: #9aa5c4;
    --accent: #00e5ff;
    --accent2: #ff2a78;
    --gold: #ffd166;
    --ok: #34d399;
    --err: #fb7185;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: 'Inter', system-ui, -apple-system, sans-serif;
    line-height: 1.45;
    min-height: 100vh;
  }
  header {
    position: sticky; top: 0; z-index: 30;
    background: rgba(11, 13, 20, 0.88);
    backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--border);
    padding: 14px 24px;
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 14px;
  }
  .brand h1 { font-size: 16px; font-weight: 800; letter-spacing: 0.4px; }
  .brand p { font-size: 12px; color: var(--muted); font-family: ui-monospace, monospace; }
  .tabs { display: flex; gap: 8px; flex-wrap: wrap; }
  .tab {
    cursor: pointer;
    background: var(--surface);
    color: var(--muted);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 7px 14px;
    font-size: 12px; font-weight: 600;
  }
  .tab:hover { color: var(--text); border-color: rgba(255,255,255,0.25); }
  .tab.active { background: var(--accent); color: #071018; border-color: var(--accent); }
  .tab.arena.active { background: var(--accent2); color: #fff; border-color: var(--accent2); }

  main { max-width: 1440px; margin: 0 auto; padding: 22px 24px 60px; }

  .toolbar {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
    margin-bottom: 18px;
  }
  .pill-group { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  .pill {
    cursor: pointer;
    background: var(--surface);
    color: var(--muted);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 5px 12px;
    font-size: 11.5px; font-weight: 600;
  }
  .pill.active { background: var(--surface2); color: var(--gold); border-color: var(--gold); }

  /* Leaderboard Table */
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    overflow: hidden;
    margin-bottom: 22px;
  }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 12px 16px; border-bottom: 1px solid var(--border); }
  th { font-size: 11px; text-transform: uppercase; letter-spacing: 0.7px; color: var(--muted); background: rgba(255,255,255,0.02); }
  tr:last-child td { border-bottom: none; }
  .badge {
    display: inline-block; padding: 2px 8px; border-radius: 999px;
    font-size: 11px; font-family: ui-monospace, monospace; font-weight: 600;
  }
  .b-ok { background: rgba(52,211,153,0.14); color: var(--ok); border: 1px solid rgba(52,211,153,0.35); }
  .b-err { background: rgba(251,113,133,0.14); color: var(--err); border: 1px solid rgba(251,113,133,0.35); }
  .b-mode { background: rgba(0,229,255,0.12); color: var(--accent); border: 1px solid rgba(0,229,255,0.3); }
  .b-rank { background: rgba(255,209,102,0.16); color: var(--gold); border: 1px solid rgba(255,209,102,0.45); font-weight: 800; }
  .score-num { font-family: ui-monospace, monospace; font-weight: 700; color: var(--gold); }

  /* Model Comparison Cards */
  .model-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 16px;
    margin-bottom: 20px;
  }
  .model-head {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
    margin-bottom: 14px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--border);
  }
  .model-title { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .model-title h2 { font-size: 16px; font-weight: 700; }

  .frames-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
  }
  @media (max-width: 820px) { .frames-grid { grid-template-columns: 1fr; } }
  .frame-box {
    background: #080a10;
    border: 1px solid var(--border);
    border-radius: 10px;
    overflow: hidden;
    cursor: pointer;
    transition: transform 0.12s ease, border-color 0.12s ease;
  }
  .frame-box:hover { transform: translateY(-2px); border-color: var(--accent); }
  .frame-box img { width: 100%; aspect-ratio: 16 / 9; object-fit: cover; display: block; }
  .frame-cap {
    padding: 7px 10px;
    font-size: 11px;
    color: var(--muted);
    display: flex; justify-content: space-between; align-items: center;
    font-family: ui-monospace, monospace;
  }

  .btn {
    cursor: pointer;
    background: var(--surface2);
    color: var(--text);
    border: 1px solid rgba(255,255,255,0.18);
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 11.5px; font-weight: 600;
  }
  .btn:hover { background: #262e47; }
  .btn-primary { background: var(--accent); color: #071018; border-color: var(--accent); }
  .btn-primary:hover { background: #4df0ff; }

  /* Live Split-Screen Comparator */
  .split-bar {
    display: flex; flex-wrap: wrap; gap: 10px 14px; align-items: center;
    background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 12px 16px; margin-bottom: 14px;
  }
  .split-slot {
    display: flex; align-items: center; gap: 7px;
  }
  .split-slot label {
    font-size: 11.5px; color: var(--muted); font-weight: 600; white-space: nowrap;
  }
  select {
    background: var(--surface2); color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 6px 10px; font-size: 12px; max-width: 280px;
  }
  .split-frames {
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px;
  }
  @media (max-width: 960px) { .split-frames { grid-template-columns: 1fr; } }
  .live-pane {
    background: #05070c; border: 1px solid var(--border); border-radius: 12px; overflow: hidden;
  }
  .live-pane-head {
    padding: 8px 12px; background: var(--surface); border-bottom: 1px solid var(--border);
    font-size: 12px; font-weight: 600; display: flex; justify-content: space-between; align-items: center; gap: 8px;
  }
  .live-pane-head-actions {
    display: flex; align-items: center; gap: 8px; flex-shrink: 0;
  }
  .split-fallback {
    font-size: 10.5px; font-weight: 600; color: var(--gold);
    background: rgba(255,209,102,0.12); border: 1px solid rgba(255,209,102,0.32);
    border-radius: 999px; padding: 1px 7px; font-family: ui-monospace, monospace;
  }
  .btn-icon {
    cursor: pointer; background: transparent; color: var(--muted);
    border: 1px solid var(--border); border-radius: 6px;
    padding: 2px 7px; font-size: 11px; font-weight: 700; line-height: 1.3;
  }
  .btn-icon:hover { color: var(--text); border-color: rgba(255,255,255,0.3); background: var(--surface2); }
  .live-pane iframe { width: 100%; height: 480px; border: 0; display: block; background: #000; }
  .split-frames.quad .live-pane iframe { height: 400px; }

  /* Lightbox / Live Modal */
  .modal {
    position: fixed; inset: 0; z-index: 100;
    background: rgba(5, 7, 12, 0.90);
    backdrop-filter: blur(8px);
    display: none; align-items: center; justify-content: center; padding: 20px;
  }
  .modal.open { display: flex; }
  .modal-inner {
    width: min(1200px, 96vw); max-height: 92vh;
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    overflow: hidden; display: flex; flex-direction: column;
  }
  .modal-top {
    padding: 10px 16px; display: flex; justify-content: space-between; align-items: center;
    border-bottom: 1px solid var(--border); font-size: 13px; font-weight: 700;
  }
  .modal-body { flex: 1; background: #000; display: flex; align-items: center; justify-content: center; overflow: hidden; }
  .modal-body img { max-width: 100%; max-height: 82vh; object-fit: contain; }
  .modal-body iframe { width: 100%; height: 80vh; border: 0; }

  .rubric-bar {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px;
    margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border);
  }
  .axis-chip {
    background: var(--surface2); border-radius: 8px; padding: 7px 10px; font-size: 11.5px;
    display: flex; justify-content: space-between; align-items: center;
  }
  .empty { padding: 48px; text-align: center; color: var(--muted); }
</style>
</head>
<body>
<header>
  <div class="brand">
    <h1>Visual Coding Benchmark // Gallery</h1>
    <p id="metaInfo">3-Turn Self-Critique &bull; Pure WebGL2 + Procedural Web Audio</p>
  </div>
  <div class="tabs" id="mainTabs">
    <button class="tab active" data-view="matrix">Visual Matrix</button>
    <button class="tab" data-view="split">Live Split-Screen</button>
    <button class="tab" data-view="leaderboard">Leaderboard</button>
    <button class="tab arena" data-view="arena">Blind A/B Vote</button>
  </div>
</header>

<main id="app"></main>

<div class="modal" id="modal">
  <div class="modal-inner">
    <div class="modal-top">
      <span id="modalTitle">Preview</span>
      <button class="btn" id="modalClose">Close [ESC]</button>
    </div>
    <div class="modal-body" id="modalBody"></div>
  </div>
</div>

<script>
const DATA = __BENCHMARK_DATA__;

let currentView = 'matrix';
let currentTask = Object.keys(DATA.tasks)[0] || 'spiderverse';
let selectedTurn = '3'; // '1', '2', '3', or 'progression'
let splitCount = 2; // 2 to 4 panes
let splitSlots = []; // preferred model slugs per pane (persists across tasks)
let arenaPair = null;

const app = document.getElementById('app');
const modal = document.getElementById('modal');
const modalTitle = document.getElementById('modalTitle');
const modalBody = document.getElementById('modalBody');

document.getElementById('metaInfo').textContent =
  `${DATA.models.length} model(s) • ${Object.keys(DATA.tasks).length} tasks • Generated ${DATA.generated_at.slice(0, 10)}`;

document.querySelectorAll('#mainTabs .tab').forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll('#mainTabs .tab').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    currentView = btn.dataset.view;
    render();
  };
});

document.getElementById('modalClose').onclick = closeModal;
modal.onclick = (e) => { if (e.target === modal) closeModal(); };
window.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeModal(); });

function closeModal() {
  modal.classList.remove('open');
  modalBody.innerHTML = '';
}
function openImageModal(src, title) {
  modalTitle.textContent = title;
  modalBody.innerHTML = `<img src="${src}" alt="${title}" />`;
  modal.classList.add('open');
}
function openLiveModal(turnObj, title) {
  modalTitle.textContent = title + ' — Live Interactive (Click canvas for audio/impact)';
  const iframe = document.createElement('iframe');
  iframe.setAttribute('sandbox', 'allow-scripts allow-same-origin');
  if (turnObj.html_inline) iframe.srcdoc = turnObj.html_inline;
  else if (turnObj.html_ref) iframe.src = turnObj.html_ref;
  modalBody.innerHTML = '';
  modalBody.appendChild(iframe);
  modal.classList.add('open');
}

function getLatestTurnKey(taskObj) {
  if (!taskObj) return null;
  const ks = Object.keys(taskObj).sort();
  return ks[ks.length - 1] || null;
}

function getTaskScore(model, taskKey) {
  return model.scores?.tasks?.[taskKey]?.weighted_score ?? null;
}

function getOverallScore(model) {
  const vals = Object.keys(DATA.tasks).map(k => getTaskScore(model, k)).filter(v => v !== null);
  return vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
}

function renderTaskPills() {
  return `<div class="pill-group">` + Object.entries(DATA.tasks).map(([k, t]) =>
    `<button class="pill ${currentTask === k ? 'active' : ''}" data-task="${k}">${t.short}</button>`
  ).join('') + `</div>`;
}

function bindTaskPills() {
  app.querySelectorAll('[data-task]').forEach(el => {
    el.onclick = () => { currentTask = el.dataset.task; arenaPair = null; render(); };
  });
}

function renderMatrix() {
  const cfg = DATA.tasks[currentTask];
  const turnPills = ['1', '2', '3', 'progression'].map(tv => {
    const label = tv === 'progression' ? 'Turn 1 -> 2 -> 3 Strip' : `Turn ${tv}`;
    return `<button class="pill ${selectedTurn === tv ? 'active' : ''}" data-turn="${tv}">${label}</button>`;
  }).join('');

  let html = `<div class="toolbar">${renderTaskPills()}<div class="pill-group">${turnPills}</div></div>`;

  const modelsWithTask = DATA.models
    .filter(m => m.tasks[currentTask])
    .sort((a, b) => {
      const sa = getTaskScore(a, currentTask);
      const sb = getTaskScore(b, currentTask);
      if ((sb ?? -1) !== (sa ?? -1)) return (sb ?? -1) - (sa ?? -1);
      const oa = getOverallScore(a);
      const ob = getOverallScore(b);
      if ((ob ?? -1) !== (oa ?? -1)) return (ob ?? -1) - (oa ?? -1);
      return a.name.localeCompare(b.name);
    });
  if (!modelsWithTask.length) {
    html += `<div class="card empty">No runs found for <strong>${cfg.title}</strong>. Run <code>bench.py run</code> or <code>bench.py capture</code> first.</div>`;
    app.innerHTML = html;
    bindTaskPills();
    return;
  }

  modelsWithTask.forEach((m, mi) => {
    const tObj = m.tasks[currentTask];
    const latestK = getLatestTurnKey(tObj);
    const activeTurnKey = selectedTurn === 'progression' ? latestK : (tObj[selectedTurn] ? selectedTurn : latestK);
    const activeTurn = tObj[activeTurnKey];
    const score = getTaskScore(m, currentTask);
    const errs = activeTurn?.error_count ?? 0;

    let framesHtml = '';
    if (selectedTurn === 'progression') {
      framesHtml = ['1', '2', '3'].map(tk => {
        const td = tObj[tk];
        const src = td?.frames?.[cfg.hero_frame];
        if (!src) return `<div class="frame-box"><div class="empty">No Turn ${tk}</div></div>`;
        return `<div class="frame-box" data-zoom="${src}" data-title="${m.name} — ${cfg.short} (Turn ${tk})">
          <img src="${src}" loading="lazy" />
          <div class="frame-cap"><span>Turn ${tk} (${cfg.hero_frame})</span><span>${td.error_count} err</span></div>
        </div>`;
      }).join('');
    } else {
      framesHtml = cfg.frames.map((fn, fi) => {
        const src = activeTurn?.frames?.[fn];
        if (!src) return `<div class="frame-box"><div class="empty">Missing ${fn}</div></div>`;
        return `<div class="frame-box" data-zoom="${src}" data-title="${m.name} — Turn ${activeTurnKey}: ${cfg.frame_labels[fi]}">
          <img src="${src}" loading="lazy" />
          <div class="frame-cap"><span>${cfg.frame_labels[fi]}</span><span>Turn ${activeTurnKey}</span></div>
        </div>`;
      }).join('');
    }

    const canLive = !!(activeTurn?.html_ref || activeTurn?.html_inline);
    let rubricHtml = '';
    const taskScoreObj = m.scores?.tasks?.[currentTask];
    if (taskScoreObj?.axes) {
      rubricHtml = `<div class="rubric-bar">` + cfg.axes.map(ax =>
        `<div class="axis-chip"><span>${ax.label}</span><span class="score-num">${Number(taskScoreObj.axes[ax.key] ?? 0).toFixed(1)}</span></div>`
      ).join('') + `</div>`;
    }

    html += `<div class="model-card">
      <div class="model-head">
        <div class="model-title">
          ${score !== null ? `<span class="badge b-rank">#${mi + 1}</span>` : ''}
          <h2>${m.name}</h2>
          <span class="badge b-mode">${m.mode}</span>
          <span class="badge ${errs === 0 ? 'b-ok' : 'b-err'}">${errs === 0 ? '0 JS/WebGL errors' : errs + ' error(s)'}</span>
          ${score !== null ? `<span class="score-num">VLM: ${score.toFixed(2)} / 10</span>` : `<span style="font-size:12px;color:var(--muted)">Unjudged</span>`}
        </div>
        <div>
          ${canLive ? `<button class="btn btn-primary" data-live="${mi}" data-tk="${activeTurnKey}">Launch Live Scene</button>` : ''}
        </div>
      </div>
      <div class="frames-grid">${framesHtml}</div>
      ${rubricHtml}
    </div>`;
  });

  app.innerHTML = html;
  bindTaskPills();
  app.querySelectorAll('[data-turn]').forEach(el => {
    el.onclick = () => { selectedTurn = el.dataset.turn; render(); };
  });
  app.querySelectorAll('[data-zoom]').forEach(el => {
    el.onclick = () => openImageModal(el.dataset.zoom, el.dataset.title);
  });
  app.querySelectorAll('[data-live]').forEach(el => {
    el.onclick = () => {
      const m = modelsWithTask[Number(el.dataset.live)];
      const tk = el.dataset.tk;
      openLiveModal(m.tasks[currentTask][tk], `${m.name} (${cfg.short} • Turn ${tk})`);
    };
  });
}

function escHtml(str) {
  return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function renderSplit() {
  const cfg = DATA.tasks[currentTask];
  const rankedModels = DATA.models
    .filter(m => m.tasks[currentTask])
    .sort((a, b) => {
      const sa = getTaskScore(a, currentTask);
      const sb = getTaskScore(b, currentTask);
      if ((sb ?? -1) !== (sa ?? -1)) return (sb ?? -1) - (sa ?? -1);
      const oa = getOverallScore(a);
      const ob = getOverallScore(b);
      if ((ob ?? -1) !== (oa ?? -1)) return (ob ?? -1) - (oa ?? -1);
      return a.name.localeCompare(b.name);
    });

  const options = [];
  rankedModels.forEach((m, idx) => {
    const tObj = m.tasks[currentTask];
    const latestK = getLatestTurnKey(tObj);
    const turnObj = latestK ? tObj[latestK] : null;
    if (!turnObj || !(turnObj.html_ref || turnObj.html_inline)) return;
    const sc = getTaskScore(m, currentTask);
    const scTag = sc !== null ? ` [${sc.toFixed(2)}]` : '';
    options.push({
      slug: m.slug,
      name: m.name,
      label: `#${idx + 1} ${m.name} (Turn ${latestK})${scTag}`,
      turnObj,
    });
  });

  const countPills = [2, 3, 4].map(n =>
    `<button class="pill ${splitCount === n ? 'active' : ''}" data-split-count="${n}">${n} Panes</button>`
  ).join('');

  if (!options.length) {
    app.innerHTML = `<div class="toolbar">${renderTaskPills()}<div class="pill-group">${countPills}</div></div><div class="card empty">No live HTML builds available for <strong>${cfg.title}</strong>.</div>`;
    bindTaskPills();
    app.querySelectorAll('[data-split-count]').forEach(el => {
      el.onclick = () => {
        splitCount = Number(el.dataset.splitCount);
        if (splitSlots.length > splitCount) splitSlots = splitSlots.slice(0, splitCount);
        renderSplit();
      };
    });
    return;
  }

  // Pass 1: preserve any previously selected models that are available in this task.
  const resolved = new Array(splitCount).fill(null);
  const usedSlugs = new Set();
  for (let i = 0; i < splitCount; i++) {
    const pref = splitSlots[i];
    if (pref) {
      const match = options.find(o => o.slug === pref);
      if (match) {
        resolved[i] = match;
        usedSlugs.add(match.slug);
      }
    }
  }
  // Pass 2: fill uninitialized or unavailable slots with top unused models for this task.
  for (let i = 0; i < splitCount; i++) {
    if (!resolved[i]) {
      const fallback = options.find(o => !usedSlugs.has(o.slug)) || options[i % options.length];
      resolved[i] = fallback;
      usedSlugs.add(fallback.slug);
      if (!splitSlots[i]) splitSlots[i] = fallback.slug;
    }
  }

  const slotName = (i) => splitCount === 2 ? (i === 0 ? 'Left' : 'Right') : `Pane ${i + 1}`;
  const optHtml = (selSlug) => options.map(o =>
    `<option value="${escHtml(o.slug)}" ${o.slug === selSlug ? 'selected' : ''}>${escHtml(o.label)}</option>`
  ).join('');

  const selectorsHtml = resolved.map((opt, i) => `
    <div class="split-slot">
      <label for="splitSel-${i}">${slotName(i)}:</label>
      <select id="splitSel-${i}" data-slot="${i}">${optHtml(opt.slug)}</select>
    </div>`).join('');

  const addBtnHtml = splitCount < 4
    ? `<button class="btn" id="btnAddPane">+ Add Pane</button>`
    : '';

  const panesHtml = resolved.map((opt, i) => {
    const isFallback = splitSlots[i] && splitSlots[i] !== opt.slug;
    const missingModel = isFallback ? (DATA.models.find(m => m.slug === splitSlots[i])?.name || splitSlots[i]) : '';
    const fallbackBadge = isFallback
      ? `<span class="split-fallback" id="paneFallback-${i}" title="${escHtml(missingModel)} is not available for ${escHtml(cfg.short)}; showing fallback">fallback</span>`
      : '';
    const removeBtn = splitCount > 2
      ? `<button class="btn-icon" data-remove-slot="${i}" title="Remove pane">&times;</button>`
      : '';
    return `
      <div class="live-pane">
        <div class="live-pane-head">
          <span id="paneTitle-${i}">${escHtml(opt.label)}</span>
          <div class="live-pane-head-actions">${fallbackBadge}${removeBtn}</div>
        </div>
        <div id="mount-${i}"></div>
      </div>`;
  }).join('');

  app.innerHTML = `
    <div class="toolbar">${renderTaskPills()}<div class="pill-group">${countPills}</div></div>
    <div class="split-bar">${selectorsHtml}${addBtnHtml}</div>
    <div class="split-frames ${splitCount > 2 ? 'quad' : ''}">${panesHtml}</div>`;

  bindTaskPills();

  const mountPane = (idx, opt) => {
    const container = document.getElementById(`mount-${idx}`);
    if (!container) return;
    container.innerHTML = '';
    const f = document.createElement('iframe');
    f.setAttribute('sandbox', 'allow-scripts allow-same-origin');
    if (opt.turnObj.html_inline) f.srcdoc = opt.turnObj.html_inline;
    else f.src = opt.turnObj.html_ref;
    container.appendChild(f);
  };

  resolved.forEach((opt, i) => mountPane(i, opt));

  app.querySelectorAll('[data-split-count]').forEach(el => {
    el.onclick = () => {
      splitCount = Number(el.dataset.splitCount);
      if (splitSlots.length > splitCount) splitSlots = splitSlots.slice(0, splitCount);
      renderSplit();
    };
  });

  const btnAdd = document.getElementById('btnAddPane');
  if (btnAdd) {
    btnAdd.onclick = () => {
      if (splitCount < 4) {
        splitCount += 1;
        renderSplit();
      }
    };
  }

  app.querySelectorAll('[data-remove-slot]').forEach(el => {
    el.onclick = () => {
      const idx = Number(el.dataset.removeSlot);
      if (splitCount > 2) {
        splitSlots.splice(idx, 1);
        splitCount -= 1;
        renderSplit();
      }
    };
  });

  app.querySelectorAll('select[data-slot]').forEach(sel => {
    sel.onchange = (e) => {
      const idx = Number(sel.dataset.slot);
      const nextSlug = e.target.value;
      splitSlots[idx] = nextSlug;
      const opt = options.find(o => o.slug === nextSlug);
      if (opt) {
        const titleEl = document.getElementById(`paneTitle-${idx}`);
        if (titleEl) titleEl.textContent = opt.label;
        const fbEl = document.getElementById(`paneFallback-${idx}`);
        if (fbEl) fbEl.remove();
        mountPane(idx, opt);
      }
    };
  });
}

function renderLeaderboard() {
  const taskKeys = Object.keys(DATA.tasks);
  const rows = DATA.models.map(m => {
    const scores = taskKeys.map(k => getTaskScore(m, k));
    const vals = scores.filter(v => v !== null);
    const avg = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
    const errs = taskKeys.map(k => m.tasks[k]?.[getLatestTurnKey(m.tasks[k])]?.error_count ?? '-');
    return { m, scores, avg, errs };
  }).sort((a, b) => (b.avg ?? -1) - (a.avg ?? -1));

  const taskHeaders = taskKeys.map(k => `<th>${DATA.tasks[k].short}</th>`).join('');
  const errHeader = `Final Turn Errors (${taskKeys.map(k => k.slice(0, 3).toUpperCase()).join(' / ')})`;

  app.innerHTML = `<div class="card"><table>
    <thead><tr>
      <th>#</th><th>Model</th><th>Mode</th>
      ${taskHeaders}<th>Overall</th>
      <th>${errHeader}</th>
    </tr></thead>
    <tbody>${rows.map((r, i) => `<tr>
      <td>${i + 1}</td>
      <td><strong>${r.m.name}</strong></td>
      <td><span class="badge b-mode">${r.m.mode}</span></td>
      ${r.scores.map(s => `<td class="score-num">${s !== null ? s.toFixed(2) : '—'}</td>`).join('')}
      <td class="score-num">${r.avg !== null ? r.avg.toFixed(2) + ' / 10' : 'Unjudged'}</td>
      <td>${r.errs.join(' / ')}</td>
    </tr>`).join('')}</tbody>
  </table></div>`;
}

function renderArena() {
  const cfg = DATA.tasks[currentTask];
  const eligible = DATA.models.filter(m => m.tasks[currentTask]);
  const votes = JSON.parse(localStorage.getItem('vcb_votes') || '[]');

  let html = `<div class="toolbar">${renderTaskPills()}<div class="pill-group">
    <span style="font-size:12px;color:var(--muted)">Local Blind Votes: ${votes.length}</span>
    <button class="btn" id="btnExportVotes">Export Votes JSON</button>
  </div></div>`;

  if (eligible.length < 2) {
    html += `<div class="card empty">Add at least <strong>2 models</strong> in <code>results/</code> for <strong>${cfg.short}</strong> to use Blind Human A/B Voting.<br/><br/>Currently found: <strong>${eligible.length}</strong> (${eligible.map(m => m.name).join(', ') || 'none'}).</div>`;
    app.innerHTML = html;
    bindTaskPills();
    return;
  }

  if (!arenaPair) {
    const shuffled = [...eligible].sort(() => Math.random() - 0.5);
    arenaPair = [shuffled[0], shuffled[1]];
  }
  const [mA, mB] = arenaPair;
  const tA = mA.tasks[currentTask][getLatestTurnKey(mA.tasks[currentTask])];
  const tB = mB.tasks[currentTask][getLatestTurnKey(mB.tasks[currentTask])];

  html += `<div class="split-frames">
    <div class="model-card">
      <div class="model-head"><h2>Candidate A (Blinded)</h2><button class="btn btn-primary" id="voteA">Vote A Wins</button></div>
      <div class="frame-box"><img src="${tA.frames[cfg.hero_frame]}" /></div>
    </div>
    <div class="model-card">
      <div class="model-head"><h2>Candidate B (Blinded)</h2><button class="btn btn-primary" id="voteB">Vote B Wins</button></div>
      <div class="frame-box"><img src="${tB.frames[cfg.hero_frame]}" /></div>
    </div>
  </div>`;

  app.innerHTML = html;
  bindTaskPills();
  const record = (winner, loser) => {
    votes.push({ task: currentTask, winner: winner.slug, loser: loser.slug, ts: new Date().toISOString() });
    localStorage.setItem('vcb_votes', JSON.stringify(votes));
    arenaPair = null;
    renderArena();
  };
  document.getElementById('voteA').onclick = () => record(mA, mB);
  document.getElementById('voteB').onclick = () => record(mB, mA);
  document.getElementById('btnExportVotes').onclick = () => {
    const blob = new Blob([JSON.stringify(votes, null, 2)], { type: 'application/json' });
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'blind_votes.json'; a.click();
  };
}

function render() {
  if (currentView === 'matrix') renderMatrix();
  else if (currentView === 'split') renderSplit();
  else if (currentView === 'leaderboard') renderLeaderboard();
  else if (currentView === 'arena') renderArena();
}
render();
</script>
</body>
</html>
"""


def cmd_gallery(args: argparse.Namespace) -> None:
    standalone = bool(args.standalone)
    data = collect_gallery_data(standalone=standalone)
    out_path = Path(args.out).resolve() if args.out else (GALLERY_DIR / "index.html")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Safe JSON embedding inside <script> (escape </script>)
    json_str = json.dumps(data).replace("</script>", "<\\/script>")
    html = GALLERY_HTML_TEMPLATE.replace("__BENCHMARK_DATA__", json_str)
    out_path.write_text(html, encoding="utf-8")
    print(f"Generated gallery ({len(data['models'])} models, standalone={standalone}) -> {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Visual Coding Benchmark CLI (3-Turn Self-Critique Suite)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cap = sub.add_parser("capture", help="Render & capture screenshots + console logs for a turn")
    p_cap.add_argument("--model", required=True, help="Model slug (e.g., claude-opus-4-6)")
    p_cap.add_argument("--task", required=True, choices=list(TASKS.keys()))
    p_cap.add_argument("--turn", required=True, type=int, choices=[1, 2, 3])
    p_cap.add_argument("--html", help="Optional path to index.html (copied into turn folder)")
    p_cap.set_defaults(func=cmd_capture)

    p_run = sub.add_parser("run", help="Run automated 3-turn benchmark via any OpenAI-compatible API")
    p_run.add_argument("--base-url", required=True, help="OpenAI-compatible base URL (e.g. https://openrouter.ai/api/v1)")
    p_run.add_argument("--api-key", default=os.environ.get("OPENAI_API_KEY", ""), help="API key (or OPENAI_API_KEY env)")
    p_run.add_argument("--model", required=True, help="Model ID for API request")
    p_run.add_argument("--slug", help="Optional folder slug under results/")
    p_run.add_argument("--tasks", default="spiderverse,pagoda,orrery", help="Comma-separated tasks (default: spiderverse,pagoda,orrery)")
    p_run.add_argument("--turns", type=int, default=3, help="Number of turns (default: 3)")
    p_run.add_argument("--temperature", type=float, default=0.4)
    p_run.add_argument("--max-tokens", type=int, default=16384)
    p_run.add_argument("--no-vision", action="store_true", help="Disable screenshot vision feedback (for text-only models)")
    p_run.set_defaults(func=cmd_run)

    p_judge = sub.add_parser("judge", help="Score models using an optional blinded OpenAI-compatible VLM judge")
    p_judge.add_argument("--base-url", required=True, help="OpenAI-compatible vision API base URL")
    p_judge.add_argument("--api-key", default=os.environ.get("OPENAI_API_KEY", ""), help="API key")
    p_judge.add_argument("--judge-model", required=True, help="Vision model ID to act as judge")
    p_judge.add_argument("--models", default="", help="Optional comma-separated model slugs (default: all in results/)")
    p_judge.add_argument("--tasks", default="spiderverse,pagoda,orrery", help="Comma-separated tasks")
    p_judge.set_defaults(func=cmd_judge)

    p_gal = sub.add_parser("gallery", help="Generate static interactive comparison gallery HTML")
    p_gal.add_argument("--out", help="Output HTML path (default: gallery/index.html)")
    p_gal.add_argument("--standalone", action="store_true", help="Embed images & final-turn HTML inline into a single portable file")
    p_gal.set_defaults(func=cmd_gallery)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
