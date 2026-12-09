#!/usr/bin/env python3
"""
Visual Coding Benchmark CLI (Harness v3)
Supports:
  - capture : Headless Chromium WebGL2 screenshot + console + Harness v3 live telemetry (Zero-CDN, WebGL2/FPS, Temporal, Orbit, Resize, Web Audio DSP)
  - audit   : Run Harness v3 verification & adversarial orbit capture retroactively on existing builds without overwriting canonical frames
  - run     : Automated 3-turn self-critique loop against any OpenAI-compatible /chat/completions endpoint
  - judge   : Blinded 6-axis VLM judge (single or multi-judge panel with automatic averaging + v3 telemetry & orbit inspection)
  - vote    : Add, list, remove, or recompute multi-judge votes (for agent or external judges)
  - gallery : Builds an interactive static HTML comparison gallery (relative paths or --standalone single-file)
"""

import argparse
import base64
import contextlib
import datetime
import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

try:
    import fcntl
except ImportError:  # Windows fallback
    fcntl = None  # type: ignore

ROOT = Path(__file__).resolve().parent
PROMPTS_DIR = ROOT / "prompts"
RESULTS_DIR = ROOT / "results"
GALLERY_DIR = ROOT / "gallery"
PROTOCOL_VERSION = "v3"
AUDIT_ORBIT_FRAME = "orbit.png"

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


def _decode_png_rgb_grid_bytes(data: bytes, step: int = 8) -> Optional[List[Tuple[int, int, int]]]:
    """Zero-dependency pure-Python PNG decoder returning downsampled RGB pixels (8-bit non-interlaced RGB/RGBA)."""
    try:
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


def _decode_png_rgb_grid(path: Path, step: int = 8) -> Optional[List[Tuple[int, int, int]]]:
    try:
        return _decode_png_rgb_grid_bytes(path.read_bytes(), step=step)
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

    # Adversarial orbit frame comparison (if captured by Harness v3)
    orbit_path = turn_dir / AUDIT_ORBIT_FRAME
    if orbit_path.exists():
        orbit_pix = _decode_png_rgb_grid(orbit_path, step=8)
        if orbit_pix:
            lumas = [0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in orbit_pix]
            mean_l = sum(lumas) / len(lumas)
            std_l = math.sqrt(sum((v - mean_l) ** 2 for v in lumas) / len(lumas))
            qcolors = len({(r >> 4, g >> 4, b >> 4) for r, g, b in orbit_pix})
            frame_stats[AUDIT_ORBIT_FRAME] = {
                "mean_luma": round(mean_l, 1),
                "luma_std": round(std_l, 1),
                "unique_quant_colors": qcolors,
            }
            if mean_l < 8.0 or std_l < 6.0:
                warnings.append(
                    f"{AUDIT_ORBIT_FRAME} appears nearly blank or uniform after orbit drag (mean_luma={mean_l:.1f}, std={std_l:.1f})."
                )
            ref_frame = "real.png" if task == "pagoda" else ("overview.png" if task == "orrery" else "t0.png")
            ref_grid = grids.get(ref_frame)
            if ref_grid:
                d_orb = _frame_diff_pct(ref_grid, orbit_pix)
                diffs["hero_vs_orbit_diff_pct"] = d_orb
                if task in ("pagoda", "orrery") and d_orb is not None and d_orb < 3.0:
                    warnings.append(
                        f"Adversarial orbit drag+zoom changed {ref_frame} -> {AUDIT_ORBIT_FRAME} by only {d_orb}% — interactive camera orbit/zoom may be broken."
                    )

    return {"frames": frame_stats, "diffs": diffs, "warnings": warnings}


# =============================================================================
# HARNESS V3: STATIC AUDIT + RUNTIME WEBGL2 / AUDIO / MOTION INSTRUMENTATION
# =============================================================================
HARNESS_V3_INIT_SCRIPT = r"""
(() => {
  if (window.__VCB_PROBE__) return;
  let internalAudioDepth = 0;

  const probe = {
    webgl: {
      webgl2_active: false,
      contexts_created: [],
      shader_errors: [],
      max_mrt_targets: 1,
      session_max_instances_per_frame: 0,
      session_max_draw_calls: 0,
      session_max_fbo_binds: 0,
      raf_frames: 0,
    },
    audio: {
      context_count: 0,
      node_types: {},
      user_analyser_connected: false,
      suspend_calls: 0,
      resume_calls: 0,
    },
  };

  const glContexts = [];
  const audioContexts = [];
  const frameHistory = [];
  const frameDeltas = [];
  let lastRafTs = null;
  let curFrame = {
    draw_calls: 0,
    instanced_draws: 0,
    total_instances: 0,
    max_instances: 0,
    triangles: 0,
    fbo_binds: 0,
  };

  function estTriangles(gl, mode, count) {
    if (!count || count <= 0) return 0;
    if (mode === gl.TRIANGLES) return Math.floor(count / 3);
    if (mode === gl.TRIANGLE_STRIP || mode === gl.TRIANGLE_FAN) return Math.max(0, count - 2);
    return 0;
  }

  function wrapGL(gl, ctxType) {
    if (!gl || gl.__vcbWrapped) return;
    gl.__vcbWrapped = true;
    glContexts.push(gl);
    if (ctxType === 'webgl2') probe.webgl.webgl2_active = true;

    const origCompile = gl.compileShader && gl.compileShader.bind(gl);
    if (origCompile) {
      gl.compileShader = function (shader) {
        const res = origCompile(shader);
        try {
          if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
            const log = (gl.getShaderInfoLog(shader) || 'compile error').slice(0, 300);
            if (probe.webgl.shader_errors.length < 12) probe.webgl.shader_errors.push('Shader: ' + log);
          }
        } catch (_) {}
        return res;
      };
    }

    const origLink = gl.linkProgram && gl.linkProgram.bind(gl);
    if (origLink) {
      gl.linkProgram = function (prog) {
        const res = origLink(prog);
        try {
          if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
            const log = (gl.getProgramInfoLog(prog) || 'link error').slice(0, 300);
            if (probe.webgl.shader_errors.length < 12) probe.webgl.shader_errors.push('Program: ' + log);
          }
        } catch (_) {}
        return res;
      };
    }

    const origDrawArrays = gl.drawArrays && gl.drawArrays.bind(gl);
    if (origDrawArrays) {
      gl.drawArrays = function (mode, first, count) {
        curFrame.draw_calls += 1;
        curFrame.triangles += estTriangles(gl, mode, count);
        return origDrawArrays(mode, first, count);
      };
    }

    const origDrawElements = gl.drawElements && gl.drawElements.bind(gl);
    if (origDrawElements) {
      gl.drawElements = function (mode, count, type, offset) {
        curFrame.draw_calls += 1;
        curFrame.triangles += estTriangles(gl, mode, count);
        return origDrawElements(mode, count, type, offset);
      };
    }

    const origDrawArraysInst = gl.drawArraysInstanced && gl.drawArraysInstanced.bind(gl);
    if (origDrawArraysInst) {
      gl.drawArraysInstanced = function (mode, first, count, instanceCount) {
        const ic = Number(instanceCount) || 0;
        curFrame.draw_calls += 1;
        curFrame.instanced_draws += 1;
        curFrame.total_instances += ic;
        if (ic > curFrame.max_instances) curFrame.max_instances = ic;
        curFrame.triangles += estTriangles(gl, mode, count) * ic;
        return origDrawArraysInst(mode, first, count, instanceCount);
      };
    }

    const origDrawElementsInst = gl.drawElementsInstanced && gl.drawElementsInstanced.bind(gl);
    if (origDrawElementsInst) {
      gl.drawElementsInstanced = function (mode, count, type, offset, instanceCount) {
        const ic = Number(instanceCount) || 0;
        curFrame.draw_calls += 1;
        curFrame.instanced_draws += 1;
        curFrame.total_instances += ic;
        if (ic > curFrame.max_instances) curFrame.max_instances = ic;
        curFrame.triangles += estTriangles(gl, mode, count) * ic;
        return origDrawElementsInst(mode, count, type, offset, instanceCount);
      };
    }

    const origDrawBuffers = gl.drawBuffers && gl.drawBuffers.bind(gl);
    if (origDrawBuffers) {
      gl.drawBuffers = function (buffers) {
        try {
          if (Array.isArray(buffers)) {
            const active = buffers.filter(b => b !== gl.NONE).length;
            if (active > probe.webgl.max_mrt_targets) probe.webgl.max_mrt_targets = active;
          }
        } catch (_) {}
        return origDrawBuffers(buffers);
      };
    }

    const origBindFB = gl.bindFramebuffer && gl.bindFramebuffer.bind(gl);
    if (origBindFB) {
      gl.bindFramebuffer = function (target, fb) {
        if (fb !== null) curFrame.fbo_binds += 1;
        return origBindFB(target, fb);
      };
    }
  }

  try {
    const origGetContext = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type, attrs) {
      const ctx = origGetContext.call(this, type, attrs);
      if (ctx) {
        const t = String(type || '').toLowerCase();
        if (!probe.webgl.contexts_created.includes(t)) probe.webgl.contexts_created.push(t);
        if (t === 'webgl2' || t === 'webgl' || t === 'experimental-webgl') wrapGL(ctx, t);
      }
      return ctx;
    };
  } catch (_) {}

  try {
    const origRAF = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = function (cb) {
      return origRAF(function (ts) {
        if (ts !== lastRafTs) {
          probe.webgl.raf_frames += 1;
          if (lastRafTs !== null) {
            const dt = ts - lastRafTs;
            if (dt > 0 && dt < 2000) {
              frameDeltas.push(dt);
              if (frameDeltas.length > 40) frameDeltas.shift();
            }
          }
          if (curFrame.draw_calls > 0) {
            if (curFrame.total_instances > probe.webgl.session_max_instances_per_frame) {
              probe.webgl.session_max_instances_per_frame = curFrame.total_instances;
            }
            if (curFrame.draw_calls > probe.webgl.session_max_draw_calls) {
              probe.webgl.session_max_draw_calls = curFrame.draw_calls;
            }
            if (curFrame.fbo_binds > probe.webgl.session_max_fbo_binds) {
              probe.webgl.session_max_fbo_binds = curFrame.fbo_binds;
            }
            frameHistory.push({ ...curFrame });
            if (frameHistory.length > 40) frameHistory.shift();
          }
          curFrame = { draw_calls: 0, instanced_draws: 0, total_instances: 0, max_instances: 0, triangles: 0, fbo_binds: 0 };
          lastRafTs = ts;
        }
        return cb(ts);
      });
    };
  } catch (_) {}

  // --- Web Audio DSP & Lifecycle Instrumentation ---
  try {
    const OrigAC = window.AudioContext || window.webkitAudioContext;
    const origConnect = window.AudioNode && window.AudioNode.prototype.connect;
    if (OrigAC && origConnect) {
      const BaseProto = (window.BaseAudioContext && window.BaseAudioContext.prototype) || OrigAC.prototype;
      const trackFactories = [
        ['createOscillator', 'Oscillator'],
        ['createBiquadFilter', 'BiquadFilter'],
        ['createDynamicsCompressor', 'DynamicsCompressor'],
        ['createWaveShaper', 'WaveShaper'],
        ['createConvolver', 'Convolver'],
        ['createBufferSource', 'BufferSource'],
        ['createAnalyser', 'Analyser'],
        ['createStereoPanner', 'StereoPanner'],
        ['createDelay', 'Delay'],
      ];
      for (const [fn, label] of trackFactories) {
        const origFn = BaseProto[fn];
        if (typeof origFn === 'function') {
          BaseProto[fn] = function (...args) {
            if (internalAudioDepth === 0) {
              probe.audio.node_types[label] = (probe.audio.node_types[label] || 0) + 1;
            }
            return origFn.apply(this, args);
          };
        }
      }

      const origSuspend = OrigAC.prototype.suspend;
      if (typeof origSuspend === 'function') {
        OrigAC.prototype.suspend = function (...args) {
          probe.audio.suspend_calls += 1;
          return origSuspend.apply(this, args);
        };
      }
      const origResume = OrigAC.prototype.resume;
      if (typeof origResume === 'function') {
        OrigAC.prototype.resume = function (...args) {
          probe.audio.resume_calls += 1;
          return origResume.apply(this, args);
        };
      }

      window.AudioNode.prototype.connect = function (...args) {
        try {
          if (internalAudioDepth === 0 && args.length > 0) {
            const dest = args[0];
            if (typeof AnalyserNode !== 'undefined' && (this instanceof AnalyserNode || dest instanceof AnalyserNode)) {
              probe.audio.user_analyser_connected = true;
            }
            if (dest && dest.context && dest === dest.context.destination && dest.context.__vcbTapIn && this !== dest.context.__vcbTapIn) {
              const patchedArgs = args.slice();
              patchedArgs[0] = dest.context.__vcbTapIn;
              return origConnect.apply(this, patchedArgs);
            }
          }
        } catch (_) {}
        return origConnect.apply(this, args);
      };

      const attachTap = (ctx) => {
        try {
          internalAudioDepth += 1;
          const tapIn = ctx.createGain();
          tapIn.gain.value = 1.0;
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 2048;
          analyser.smoothingTimeConstant = 0.0;
          origConnect.call(tapIn, ctx.destination);
          origConnect.call(tapIn, analyser);
          ctx.__vcbTapIn = tapIn;
          ctx.__vcbAnalyser = analyser;
          audioContexts.push(ctx);
          probe.audio.context_count += 1;
        } catch (_) {
        } finally {
          internalAudioDepth = Math.max(0, internalAudioDepth - 1);
        }
      };

      const PatchedAC = new Proxy(OrigAC, {
        construct(target, args, newTarget) {
          const ctx = Reflect.construct(target, args, newTarget);
          attachTap(ctx);
          return ctx;
        },
      });
      window.AudioContext = PatchedAC;
      if (window.webkitAudioContext) window.webkitAudioContext = PatchedAC;
    }
  } catch (_) {}

  function percentile(arr, p) {
    if (!arr.length) return null;
    const s = arr.slice().sort((a, b) => a - b);
    const idx = Math.min(s.length - 1, Math.max(0, Math.floor((s.length - 1) * p)));
    return Number(s[idx].toFixed(2));
  }

  function medianField(list, key) {
    if (!list.length) return 0;
    const s = list.map(o => o[key]).sort((a, b) => a - b);
    return s[Math.floor(s.length / 2)];
  }

  window.__VCB_PROBE__ = {
    getWebGLSnapshot() {
      const glErrors = [];
      for (const gl of glContexts) {
        try {
          const err = gl.getError();
          if (err && err !== gl.NO_ERROR) glErrors.push(err);
        } catch (_) {}
      }
      const medDt = percentile(frameDeltas, 0.5);
      const p95Dt = percentile(frameDeltas, 0.95);
      const maxDt = frameDeltas.length ? Number(Math.max(...frameDeltas).toFixed(2)) : null;
      const fps = medDt && medDt > 0 ? Number((1000 / medDt).toFixed(1)) : 0;
      const canvases = Array.from(document.querySelectorAll('canvas')).map(c => ({
        w: c.width,
        h: c.height,
        cw: Math.round(c.getBoundingClientRect().width),
        ch: Math.round(c.getBoundingClientRect().height),
      }));
      return {
        webgl2_active: probe.webgl.webgl2_active,
        contexts_created: probe.webgl.contexts_created,
        shader_errors: probe.webgl.shader_errors,
        gl_errors: glErrors,
        raf_frames: probe.webgl.raf_frames,
        fps_measured: fps,
        frame_ms_median: medDt,
        frame_ms_p95: p95Dt,
        frame_ms_max: maxDt,
        draw_calls_per_frame: medianField(frameHistory, 'draw_calls'),
        instanced_draws_per_frame: medianField(frameHistory, 'instanced_draws'),
        total_instances_per_frame: medianField(frameHistory, 'total_instances'),
        session_max_instances_per_frame: probe.webgl.session_max_instances_per_frame,
        session_max_draw_calls: probe.webgl.session_max_draw_calls,
        triangles_per_frame: medianField(frameHistory, 'triangles'),
        max_mrt_targets: probe.webgl.max_mrt_targets,
        fbo_binds_per_frame: medianField(frameHistory, 'fbo_binds'),
        session_max_fbo_binds: probe.webgl.session_max_fbo_binds,
        canvases,
      };
    },

    sampleAudioFrame() {
      let maxRms = 0;
      let maxPeak = 0;
      let hasNan = false;
      let clipCount = 0;
      let totalSamples = 0;
      let weightedFreqNum = 0;
      let weightedFreqDen = 0;
      let lowE = 0, midE = 0, highE = 0;
      let activeBins = 0, totalBins = 0;
      const states = [];
      const times = [];

      for (const ctx of audioContexts) {
        states.push(ctx.state);
        times.push(Number((ctx.currentTime || 0).toFixed(3)));
        const an = ctx.__vcbAnalyser;
        if (!an || ctx.state !== 'running') continue;
        const td = new Float32Array(an.fftSize);
        an.getFloatTimeDomainData(td);
        let sumSq = 0;
        for (let i = 0; i < td.length; i++) {
          const v = td[i];
          if (!Number.isFinite(v)) {
            hasNan = true;
            continue;
          }
          sumSq += v * v;
          const av = Math.abs(v);
          if (av > maxPeak) maxPeak = av;
          if (av >= 0.99) clipCount += 1;
        }
        totalSamples += td.length;
        const rms = Math.sqrt(sumSq / td.length);
        if (rms > maxRms) maxRms = rms;

        const fd = new Float32Array(an.frequencyBinCount);
        an.getFloatFrequencyData(fd);
        const nyquist = (ctx.sampleRate || 48000) / 2;
        const binHz = nyquist / fd.length;
        for (let i = 1; i < fd.length; i++) {
          const db = fd[i];
          if (!Number.isFinite(db)) continue;
          totalBins += 1;
          if (db > -75) activeBins += 1;
          const mag = Math.pow(10, Math.max(-100, db) / 20);
          const f = i * binHz;
          weightedFreqNum += f * mag;
          weightedFreqDen += mag;
          const e = mag * mag;
          if (f < 250) lowE += e;
          else if (f < 2500) midE += e;
          else highE += e;
        }
      }

      const totE = lowE + midE + highE;
      return {
        context_count: audioContexts.length,
        states,
        times,
        rms: Number(maxRms.toFixed(6)),
        peak: Number(maxPeak.toFixed(6)),
        has_nan: hasNan,
        clipping_ratio: totalSamples ? Number((clipCount / totalSamples).toFixed(5)) : 0,
        spectral_centroid_hz: weightedFreqDen > 1e-9 ? Number((weightedFreqNum / weightedFreqDen).toFixed(1)) : 0,
        low_ratio: totE > 1e-12 ? Number((lowE / totE).toFixed(3)) : 0,
        mid_ratio: totE > 1e-12 ? Number((midE / totE).toFixed(3)) : 0,
        high_ratio: totE > 1e-12 ? Number((highE / totE).toFixed(3)) : 0,
        active_bins_ratio: totalBins ? Number((activeBins / totalBins).toFixed(4)) : 0,
      };
    },

    getAudioMeta() {
      return {
        context_count: probe.audio.context_count,
        node_types: probe.audio.node_types,
        user_analyser_connected: probe.audio.user_analyser_connected,
        suspend_calls: probe.audio.suspend_calls,
        resume_calls: probe.audio.resume_calls,
        states: audioContexts.map(c => c.state),
      };
    },

    findAudioToggle() {
      const els = Array.from(document.querySelectorAll('button, [role="button"], input[type="button"], input[type="checkbox"]'));
      const strongRe = /\b(audio|sound|mute|unmute|music|sfx|volume)\b|🔊|🔇|♪|♫/i;
      const idRe = /^(b?aud|b?au|b?snd|b?m|sound|audio|mute|btnSound|btnAudio|audioBtn|soundBtn|muteBtn)/i;
      const avoidRe = /\b(auto[- ]?sweep|eclipse|preset|camera|overview|closeup|macro|voxel|split|real 3d|12 fps|60 fps|reset)\b/i;
      let best = null;
      for (const el of els) {
        const r = el.getBoundingClientRect();
        const st = window.getComputedStyle(el);
        if (r.width < 10 || r.height < 10 || st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') < 0.05) continue;
        const text = (el.textContent || el.value || '').replace(/\s+/g, ' ').trim();
        const meta = [el.id || '', el.getAttribute('aria-label') || '', el.title || '', text].join(' ');
        const isStrong = strongRe.test(meta);
        const isId = idRe.test(el.id || '');
        if (!isStrong && !isId) continue;
        if (avoidRe.test(text) && !strongRe.test(text)) continue;
        let score = (isStrong ? 10 : 0) + (isId ? 5 : 0) + (el.tagName === 'BUTTON' ? 2 : 0);
        if (!best || score > best.score) {
          best = {
            score,
            found: true,
            x: Math.round(r.left + r.width / 2),
            y: Math.round(r.top + r.height / 2),
            id: el.id || '',
            label: text.slice(0, 64),
          };
        }
      }
      return best || { found: false };
    },
  };
})();
"""


def audit_html_static(html_text: str) -> Dict[str, Any]:
    """Static check for external CDN/asset URLs and baseline API presence."""
    cleaned = re.sub(r"<!--.*?-->", "", html_text, flags=re.DOTALL)
    patterns = [
        r"""<script[^>]+src\s*=\s*["'](https?:|//)[^"']+["']""",
        r"""<link[^>]+href\s*=\s*["'](https?:|//)[^"']+["']""",
        r"""\bimport\s+[^;\n]+from\s*["'](https?:|//)[^"']+["']""",
        r"""\bfetch\s*\(\s*["'](https?:|//)[^"']+["']""",
        r"""new\s+(?:Audio|Image)\s*\(\s*["'](https?:|//)[^"']+["']""",
        r"""url\(\s*["']?(https?:|//)[^)"']+["']?\s*\)""",
    ]
    refs: List[str] = []
    for pat in patterns:
        for m in re.finditer(pat, cleaned, flags=re.IGNORECASE):
            snippet = re.sub(r"\s+", " ", m.group(0)).strip()[:140]
            if snippet not in refs:
                refs.append(snippet)
    return {
        "bytes": len(html_text.encode("utf-8")),
        "external_refs": refs[:10],
        "has_webgl2_call": bool(re.search(r"""getContext\s*\(\s*["']webgl2["']""", html_text, flags=re.IGNORECASE)),
        "has_audio_context": bool(re.search(r"""AudioContext|webkitAudioContext""", html_text)),
    }


def _rms_to_db(rms: float) -> Optional[float]:
    if rms <= 1e-7:
        return None
    return round(20.0 * math.log10(rms), 1)


def _run_v3_runtime_audit(
    page: Any,
    task: str,
    turn_dir: Path,
    external_requests: List[str],
    static_audit: Dict[str, Any],
    errors_list: List[str],
) -> Dict[str, Any]:
    """Execute Harness v3 live checks: temporal burst, adversarial orbit, resize, WebGL2 & Web Audio DSP."""
    # 1. Temporal Motion Continuity Burst (3 rapid frames spaced 180ms apart in active state)
    temporal: Dict[str, Any] = {"step_diffs_pct": [], "mean_step_diff_pct": None, "is_animating": False}
    try:
        if task == "pagoda":
            page.evaluate("window.setMorphState && window.setMorphState(1.0, false)")
            page.wait_for_timeout(200)
        elif task == "orrery":
            page.evaluate("window.setOrreryState && window.setOrreryState('overview')")
            page.wait_for_timeout(200)
        burst_grids = []
        for idx in range(3):
            if idx > 0:
                page.wait_for_timeout(180)
            raw_png = page.screenshot(timeout=20000)
            burst_grids.append(_decode_png_rgb_grid_bytes(raw_png, step=10))
        d01 = _frame_diff_pct(burst_grids[0], burst_grids[1])
        d12 = _frame_diff_pct(burst_grids[1], burst_grids[2])
        d02 = _frame_diff_pct(burst_grids[0], burst_grids[2])
        steps = [d for d in (d01, d12) if d is not None]
        mean_d = round(sum(steps) / len(steps), 2) if steps else None
        temporal = {
            "step_diffs_pct": steps,
            "span_diff_pct": d02,
            "mean_step_diff_pct": mean_d,
            "is_animating": bool(mean_d is not None and mean_d >= 0.05),
        }
    except Exception as e:
        temporal["error"] = str(e)

    # 2. Adversarial Unannounced Camera Orbit + Zoom Capture (orbit.png)
    orbit_info: Dict[str, Any] = {"captured": False, "file": AUDIT_ORBIT_FRAME}
    try:
        if task == "pagoda":
            page.evaluate("window.setMorphState && window.setMorphState(1.0, false)")
            page.wait_for_timeout(220)
        elif task == "orrery":
            page.evaluate("window.setOrreryState && window.setOrreryState('overview')")
            page.wait_for_timeout(220)
        pre_orbit_grid = _decode_png_rgb_grid_bytes(page.screenshot(timeout=20000), step=8)
        if task == "spiderverse":
            page.mouse.move(220, 210, steps=8)
            page.wait_for_timeout(160)
            page.mouse.move(1060, 520, steps=12)
            page.wait_for_timeout(350)
        else:
            page.mouse.move(640, 360)
            page.mouse.down()
            page.mouse.move(260, 270, steps=14)
            page.mouse.up()
            page.mouse.wheel(0, -180)
            page.wait_for_timeout(350)
        orbit_path = turn_dir / AUDIT_ORBIT_FRAME
        page.screenshot(path=str(orbit_path), timeout=30000)
        post_orbit_grid = _decode_png_rgb_grid(orbit_path, step=8)
        orbit_diff = _frame_diff_pct(pre_orbit_grid, post_orbit_grid)
        orbit_info = {
            "captured": True,
            "file": AUDIT_ORBIT_FRAME,
            "drag_diff_pct": orbit_diff,
            "responsive": bool(orbit_diff is not None and orbit_diff >= (1.0 if task == "spiderverse" else 3.0)),
        }
    except Exception as e:
        orbit_info["error"] = str(e)

    # 3. Responsive Viewport Resize Test (1280x720 -> 960x540 -> 1280x720)
    resize_info: Dict[str, Any] = {"ok": False}
    try:
        err_before = len(errors_list)
        page.set_viewport_size({"width": 960, "height": 540})
        page.wait_for_timeout(220)
        small_canvases = page.evaluate(
            "Array.from(document.querySelectorAll('canvas')).map(c => [c.width, c.height, Math.round(c.getBoundingClientRect().width), Math.round(c.getBoundingClientRect().height)])"
        )
        page.set_viewport_size({"width": 1280, "height": 720})
        page.wait_for_timeout(200)
        restored_canvases = page.evaluate(
            "Array.from(document.querySelectorAll('canvas')).map(c => [c.width, c.height, Math.round(c.getBoundingClientRect().width), Math.round(c.getBoundingClientRect().height)])"
        )
        err_delta = len(errors_list) - err_before
        adapted = any(
            c[0] > 0 and c[1] > 0 and abs(c[2] - 960) <= 24 and abs(c[3] - 540) <= 24
            for c in (small_canvases or [])
        )
        restored = any(
            c[0] > 0 and c[1] > 0 and abs(c[2] - 1280) <= 24 and abs(c[3] - 720) <= 24
            for c in (restored_canvases or [])
        )
        resize_info = {
            "ok": bool(adapted and restored and err_delta == 0),
            "resized_canvases": small_canvases,
            "restored_canvases": restored_canvases,
            "errors_during_resize": err_delta,
        }
    except Exception as e:
        resize_info["error"] = str(e)

    # 4. Live Web Audio DSP & Lifecycle Probe
    audio_info: Dict[str, Any] = {}
    try:
        toggle = page.evaluate("window.__VCB_PROBE__ && window.__VCB_PROBE__.findAudioToggle()") or {"found": False}
        initial_sample = page.evaluate("window.__VCB_PROBE__ && window.__VCB_PROBE__.sampleAudioFrame()") or {}
        activated_by_click = False

        if initial_sample.get("rms", 0) < 1e-4:
            if toggle.get("found"):
                page.mouse.click(toggle["x"], toggle["y"])
                activated_by_click = True
                page.wait_for_timeout(220)
            else:
                page.mouse.click(640, 360)
                page.wait_for_timeout(220)

        # Sample 8 frames over ~880ms
        samples: List[Dict[str, Any]] = []
        for i in range(8):
            if i > 0:
                page.wait_for_timeout(110)
            s = page.evaluate("window.__VCB_PROBE__ && window.__VCB_PROBE__.sampleAudioFrame()")
            if s:
                samples.append(s)

        rms_vals = [float(s.get("rms", 0.0)) for s in samples]
        peak_vals = [float(s.get("peak", 0.0)) for s in samples]
        centroids = [float(s.get("spectral_centroid_hz", 0.0)) for s in samples if float(s.get("rms", 0.0)) > 1e-4]
        lows = [float(s.get("low_ratio", 0.0)) for s in samples if float(s.get("rms", 0.0)) > 1e-4]
        mids = [float(s.get("mid_ratio", 0.0)) for s in samples if float(s.get("rms", 0.0)) > 1e-4]
        highs = [float(s.get("high_ratio", 0.0)) for s in samples if float(s.get("rms", 0.0)) > 1e-4]
        active_bins = [float(s.get("active_bins_ratio", 0.0)) for s in samples if float(s.get("rms", 0.0)) > 1e-4]

        rms_mean = sum(rms_vals) / len(rms_vals) if rms_vals else 0.0
        rms_max = max(rms_vals) if rms_vals else 0.0
        rms_min = min(rms_vals) if rms_vals else 0.0
        rms_std = math.sqrt(sum((v - rms_mean) ** 2 for v in rms_vals) / len(rms_vals)) if rms_vals else 0.0
        rms_cv = round(rms_std / rms_mean, 3) if rms_mean > 1e-5 else 0.0
        peak_max = max(peak_vals) if peak_vals else 0.0
        clip_max = max((float(s.get("clipping_ratio", 0.0)) for s in samples), default=0.0)
        has_nan = any(bool(s.get("has_nan")) for s in samples)

        # Task-specific live audio verification while active
        task_audio: Dict[str, Any] = {}
        if rms_max >= 1e-4:
            if task == "pagoda":
                page.evaluate("window.setMorphState && window.setMorphState(0.0, false)")
                page.wait_for_timeout(240)
                s0 = [page.evaluate("window.__VCB_PROBE__.sampleAudioFrame()") for _ in range(3)]
                page.evaluate("window.setMorphState && window.setMorphState(1.0, false)")
                page.wait_for_timeout(240)
                s1 = [page.evaluate("window.__VCB_PROBE__.sampleAudioFrame()") for _ in range(3)]
                c0 = sum(x["spectral_centroid_hz"] for x in s0) / len(s0)
                c1 = sum(x["spectral_centroid_hz"] for x in s1) / len(s1)
                h0 = sum(x["high_ratio"] for x in s0) / len(s0)
                h1 = sum(x["high_ratio"] for x in s1) / len(s1)
                task_audio = {
                    "morph0_centroid_hz": round(c0, 1),
                    "morph1_centroid_hz": round(c1, 1),
                    "morph_centroid_shift_hz": round(abs(c1 - c0), 1),
                    "morph_high_ratio_delta": round(abs(h1 - h0), 3),
                }
            elif task == "spiderverse":
                base_rms = rms_mean
                page.mouse.click(640, 340)
                imp_peaks = []
                for _ in range(5):
                    page.wait_for_timeout(55)
                    si = page.evaluate("window.__VCB_PROBE__.sampleAudioFrame()")
                    imp_peaks.append(float(si.get("rms", 0.0)))
                imp_max = max(imp_peaks) if imp_peaks else 0.0
                delta_db = round(20.0 * math.log10((imp_max + 1e-6) / (base_rms + 1e-6)), 1) if imp_max > 0 else 0.0
                task_audio = {
                    "impact_rms_max": round(imp_max, 5),
                    "impact_delta_db": delta_db,
                }
            elif task == "orrery":
                page.evaluate("window.setOrreryState && window.setOrreryState('overview')")
                page.wait_for_timeout(200)
                so = page.evaluate("window.__VCB_PROBE__.sampleAudioFrame()")
                page.evaluate("window.setOrreryState && window.setOrreryState('eclipse')")
                page.wait_for_timeout(260)
                se = page.evaluate("window.__VCB_PROBE__.sampleAudioFrame()")
                task_audio = {
                    "overview_centroid_hz": so.get("spectral_centroid_hz", 0),
                    "eclipse_centroid_hz": se.get("spectral_centroid_hz", 0),
                    "eclipse_centroid_shift_hz": round(abs(se.get("spectral_centroid_hz", 0) - so.get("spectral_centroid_hz", 0)), 1),
                }

        # Mute / Suspend Lifecycle Verification
        mute_tested = False
        mute_verified = False
        mute_used_suspend = False
        muted_rms = None
        if toggle.get("found") and rms_max >= 1e-4:
            mute_tested = True
            meta_before = page.evaluate("window.__VCB_PROBE__.getAudioMeta()") or {}
            page.mouse.click(toggle["x"], toggle["y"])
            page.wait_for_timeout(320)
            msamples = []
            for i in range(3):
                if i > 0:
                    page.wait_for_timeout(80)
                msamples.append(page.evaluate("window.__VCB_PROBE__.sampleAudioFrame()"))
            meta_after = page.evaluate("window.__VCB_PROBE__.getAudioMeta()") or {}
            muted_rms = round(max((float(s.get("rms", 0.0)) for s in msamples), default=0.0), 6)
            all_suspended = bool(meta_after.get("states")) and all(st == "suspended" for st in meta_after["states"])
            mute_used_suspend = all_suspended or (meta_after.get("suspend_calls", 0) > meta_before.get("suspend_calls", 0))
            mute_verified = bool(all_suspended or muted_rms < max(1e-4, rms_mean * 0.08))

        meta_final = page.evaluate("window.__VCB_PROBE__.getAudioMeta()") or {}
        audio_info = {
            "context_count": meta_final.get("context_count", 0),
            "node_types": meta_final.get("node_types", {}),
            "user_analyser_connected": bool(meta_final.get("user_analyser_connected")),
            "toggle_button": toggle,
            "activated_by_click": activated_by_click,
            "signal_detected": bool(rms_max >= 1e-4),
            "rms_mean": round(rms_mean, 5),
            "rms_max": round(rms_max, 5),
            "rms_min": round(rms_min, 5),
            "rms_db": _rms_to_db(rms_mean),
            "peak_max": round(peak_max, 4),
            "rms_cv": rms_cv,
            "is_dynamic": bool(rms_max >= 1e-4 and (rms_cv >= 0.04 or (rms_max - rms_min) > rms_mean * 0.12)),
            "has_nan": has_nan,
            "clipping_ratio": round(clip_max, 5),
            "spectral_centroid_hz": round(sum(centroids) / len(centroids), 1) if centroids else 0.0,
            "band_energy": {
                "low": round(sum(lows) / len(lows), 3) if lows else 0.0,
                "mid": round(sum(mids) / len(mids), 3) if mids else 0.0,
                "high": round(sum(highs) / len(highs), 3) if highs else 0.0,
            },
            "active_bins_ratio": round(sum(active_bins) / len(active_bins), 4) if active_bins else 0.0,
            "task_probe": task_audio,
            "mute_tested": mute_tested,
            "mute_verified": mute_verified,
            "mute_used_suspend": mute_used_suspend,
            "muted_rms": muted_rms,
            "suspend_calls": meta_final.get("suspend_calls", 0),
            "resume_calls": meta_final.get("resume_calls", 0),
        }
    except Exception as e:
        audio_info["error"] = str(e)

    # 5. WebGL2 Runtime Snapshot
    webgl_info: Dict[str, Any] = {}
    try:
        webgl_info = page.evaluate("window.__VCB_PROBE__ && window.__VCB_PROBE__.getWebGLSnapshot()") or {}
    except Exception as e:
        webgl_info["error"] = str(e)

    # 6. Derive Objective Harness v3 Warnings & Pass/Warn Summary
    audit_warnings: List[str] = []
    ext_total = list(dict.fromkeys(external_requests + static_audit.get("external_refs", [])))
    if ext_total:
        audit_warnings.append(f"Zero-CDN violation: detected {len(ext_total)} external network/asset reference(s): {ext_total[:3]}")
    if not webgl_info.get("webgl2_active"):
        audit_warnings.append(f"No active WebGL2 context detected (contexts={webgl_info.get('contexts_created', [])}).")
    if webgl_info.get("shader_errors"):
        audit_warnings.append(f"WebGL shader/program compile error(s) detected: {webgl_info['shader_errors'][:2]}")
    if webgl_info.get("gl_errors"):
        audit_warnings.append(f"WebGL gl.getError() non-zero codes observed: {webgl_info['gl_errors']}")
    if temporal.get("mean_step_diff_pct") is not None and not temporal.get("is_animating"):
        audit_warnings.append(f"Scene appears frozen in temporal burst (mean step diff={temporal['mean_step_diff_pct']}%).")
    if not resize_info.get("ok"):
        audit_warnings.append("Canvas did not cleanly adapt/restore during 960x540 -> 1280x720 viewport resize test.")

    if audio_info.get("context_count", 0) == 0:
        audit_warnings.append("No Web Audio AudioContext was created even after clicking audio toggle / canvas.")
    elif not audio_info.get("signal_detected"):
        audit_warnings.append("Web Audio AudioContext ran but produced silence (RMS < -80 dB) after activation.")
    else:
        if audio_info.get("has_nan"):
            audit_warnings.append("Web Audio output contained NaN/Infinity samples (unstable filter/feedback loop).")
        if audio_info.get("clipping_ratio", 0) > 0.05:
            audit_warnings.append(f"Web Audio output is clipping heavily ({audio_info['clipping_ratio']*100:.1f}% samples >= 0.99).")
        if audio_info.get("mute_tested") and not audio_info.get("mute_verified"):
            audit_warnings.append("Clicking the HUD audio toggle did not mute or suspend Web Audio output.")

    # Task-specific technical assertions
    if task == "spiderverse":
        if webgl_info.get("max_mrt_targets", 1) < 2:
            audit_warnings.append("MRT (gl.drawBuffers with >=2 active targets) was not observed; verify multi-pass MRT pipeline.")
        if not audio_info.get("user_analyser_connected"):
            audit_warnings.append("No page-owned AnalyserNode connection observed for live FFT visual reactivity.")
    elif task == "pagoda":
        max_inst = webgl_info.get("session_max_instances_per_frame", 0)
        if max_inst < 5000:
            audit_warnings.append(
                f"Low GPU instancing count observed (peak {max_inst} instances/frame; prompt asks for 10,000+ GPU-instanced cubes)."
            )

    checks = {
        "zero_cdn": len(ext_total) == 0,
        "webgl2": bool(webgl_info.get("webgl2_active")) and not webgl_info.get("shader_errors"),
        "animating": bool(temporal.get("is_animating")),
        "orbit_responsive": bool(orbit_info.get("responsive")),
        "resize_ok": bool(resize_info.get("ok")),
        "audio_signal": bool(audio_info.get("signal_detected")) and not audio_info.get("has_nan"),
        "audio_dynamic": bool(audio_info.get("is_dynamic")),
        "audio_mute": (not audio_info.get("mute_tested")) or bool(audio_info.get("mute_verified")),
    }

    return {
        "protocol_version": PROTOCOL_VERSION,
        "external_requests": external_requests,
        "static_audit": static_audit,
        "webgl": webgl_info,
        "temporal_motion": temporal,
        "orbit_audit": orbit_info,
        "viewport_resize": resize_info,
        "audio_dsp": audio_info,
        "checks": checks,
        "warnings": audit_warnings,
    }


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
# SUBCOMMAND 1: CAPTURE & HARNESS V3 AUDIT
# =============================================================================
def _chromium_launch_kwargs() -> Dict[str, Any]:
    chrome = find_chrome()
    launch_kwargs: Dict[str, Any] = {
        "headless": True,
        "args": [
            "--enable-webgl",
            "--ignore-gpu-blocklist",
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--autoplay-policy=no-user-gesture-required",
            "--mute-audio",
            "--no-sandbox",
        ],
    }
    if chrome:
        launch_kwargs["executable_path"] = chrome
    return launch_kwargs


def _attach_zero_cdn_blocker(page: Any, external_requests: List[str]) -> None:
    def _route_handler(route: Any) -> None:
        url = route.request.url
        low = url.lower()
        if low.startswith(("file://", "data:", "blob:", "about:")):
            route.continue_()
        else:
            if url not in external_requests:
                external_requests.append(url[:200])
            route.abort()

    page.route("**/*", _route_handler)


def _format_harness_v3_summary(hv3: Optional[Dict[str, Any]]) -> str:
    if not isinstance(hv3, dict) or not hv3:
        return ""
    wg = hv3.get("webgl") or {}
    tm = hv3.get("temporal_motion") or {}
    ob = hv3.get("orbit_audit") or {}
    rz = hv3.get("viewport_resize") or {}
    au = hv3.get("audio_dsp") or {}
    chk = hv3.get("checks") or {}
    lines = [
        f"Harness v3 Verification Summary (checks={json.dumps(chk)}):",
        (
            f"- Zero-CDN: {'PASS' if chk.get('zero_cdn') else 'FAIL'} "
            f"(blocked_network={len(hv3.get('external_requests') or [])}, static_refs={len((hv3.get('static_audit') or {}).get('external_refs') or [])})"
        ),
        (
            f"- WebGL2 & Perf: webgl2={wg.get('webgl2_active')}, fps={wg.get('fps_measured')}, "
            f"frame_ms_med/p95={wg.get('frame_ms_median')}/{wg.get('frame_ms_p95')}, "
            f"draws/f={wg.get('draw_calls_per_frame')}, peak_instances/f={wg.get('session_max_instances_per_frame')}, "
            f"tris/f={wg.get('triangles_per_frame')}, mrt_targets={wg.get('max_mrt_targets')}, "
            f"fbo_binds/f={wg.get('fbo_binds_per_frame')}, shader_errors={len(wg.get('shader_errors') or [])}"
        ),
        (
            f"- Temporal & Interaction: burst_step_diff={tm.get('mean_step_diff_pct')}% (animating={tm.get('is_animating')}), "
            f"orbit_drag_diff={ob.get('drag_diff_pct')}% (responsive={ob.get('responsive')}), resize_ok={rz.get('ok')}"
        ),
        (
            f"- Live Web Audio DSP: contexts={au.get('context_count', 0)}, signal={au.get('signal_detected')}, "
            f"rms_db={au.get('rms_db')}, peak={au.get('peak_max')}, dynamic={au.get('is_dynamic')} (cv={au.get('rms_cv')}), "
            f"centroid_hz={au.get('spectral_centroid_hz')}, bands={au.get('band_energy')}, "
            f"nodes={list((au.get('node_types') or {}).keys())}, user_analyser={au.get('user_analyser_connected')}, "
            f"mute_ok={au.get('mute_verified')} (tested={au.get('mute_tested')}, suspend={au.get('mute_used_suspend')}), "
            f"task_probe={au.get('task_probe')}"
        ),
    ]
    if hv3.get("warnings"):
        lines.append(f"- Audit Warnings: {json.dumps(hv3['warnings'])}")
    return "\n".join(lines)


def capture_turn(
    model_slug: str,
    task: str,
    turn: int,
    html_override: Optional[str] = None,
    full_audit: bool = True,
) -> Dict[str, Any]:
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

    static_audit = audit_html_static(html_path.read_text(encoding="utf-8", errors="ignore"))
    logs: List[str] = []
    errors: List[str] = []
    external_requests: List[str] = []
    t0 = time.time()

    file_url = f"file://{html_path}"
    screenshots: List[str] = []
    harness_v3: Optional[Dict[str, Any]] = None

    with sync_playwright() as p:
        browser = p.chromium.launch(**_chromium_launch_kwargs())
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        _attach_zero_cdn_blocker(page, external_requests)
        page.add_init_script(HARNESS_V3_INIT_SCRIPT)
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

            if full_audit:
                harness_v3 = _run_v3_runtime_audit(page, task, turn_dir, external_requests, static_audit, errors)
                orbit_fp = turn_dir / AUDIT_ORBIT_FRAME
                if orbit_fp.exists():
                    screenshots.append(str(orbit_fp))
        except Exception as e:
            errors.append(f"CaptureError: {e}")
        finally:
            browser.close()

    elapsed = round(time.time() - t0, 2)
    telemetry = analyze_turn_frames(task, turn_dir, turn)
    if harness_v3 and harness_v3.get("warnings"):
        telemetry["warnings"] = list(dict.fromkeys(telemetry.get("warnings", []) + harness_v3["warnings"]))

    report: Dict[str, Any] = {
        "protocol_version": PROTOCOL_VERSION,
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
    if harness_v3 is not None:
        report["harness_v3"] = harness_v3
    (turn_dir / "console.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    update_meta(RESULTS_DIR / model_slug, {"slug": model_slug})
    return report


def audit_turn(model_slug: str, task: str, turn: int, recapture: bool = False) -> Dict[str, Any]:
    """Run Harness v3 verification on an existing turn without overwriting canonical frames (unless --recapture)."""
    if recapture:
        return capture_turn(model_slug, task, turn, full_audit=True)
    if task not in TASKS:
        raise ValueError(f"Unknown task '{task}'. Choose from: {', '.join(TASKS.keys())}")

    from playwright.sync_api import sync_playwright

    turn_dir = RESULTS_DIR / model_slug / task / f"turn{turn}"
    html_path = turn_dir / "index.html"
    if not html_path.exists():
        raise FileNotFoundError(f"Missing HTML file: {html_path}")

    static_audit = audit_html_static(html_path.read_text(encoding="utf-8", errors="ignore"))
    logs: List[str] = []
    errors: List[str] = []
    external_requests: List[str] = []
    t0 = time.time()
    harness_v3: Dict[str, Any] = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(**_chromium_launch_kwargs())
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        _attach_zero_cdn_blocker(page, external_requests)
        page.add_init_script(HARNESS_V3_INIT_SCRIPT)
        page.on("console", lambda msg: logs.append(f"[{msg.type}] {msg.text}"))
        page.on("pageerror", lambda err: errors.append(str(err)))

        try:
            page.goto(f"file://{html_path}", wait_until="domcontentloaded", timeout=25000)
            page.wait_for_timeout(700)
            # Touch voxel state briefly for pagoda so peak instance count captures 0% morph voxels
            if task == "pagoda":
                page.evaluate("window.setMorphState && window.setMorphState(0.0, false)")
                page.wait_for_timeout(280)
                page.evaluate("window.setMorphState && window.setMorphState(1.0, false)")
                page.wait_for_timeout(260)
            elif task == "orrery":
                page.evaluate("window.setOrreryState && window.setOrreryState('overview')")
                page.wait_for_timeout(260)
            harness_v3 = _run_v3_runtime_audit(page, task, turn_dir, external_requests, static_audit, errors)
        except Exception as e:
            errors.append(f"AuditError: {e}")
        finally:
            browser.close()

    elapsed = round(time.time() - t0, 2)
    harness_v3["audit_elapsed_sec"] = elapsed
    harness_v3["audit_page_errors"] = errors
    harness_v3["audited_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()

    # Merge non-destructively into console.json (preserving original screenshots & logs)
    console_path = turn_dir / "console.json"
    existing: Dict[str, Any] = {}
    if console_path.exists():
        try:
            existing = json.loads(console_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    telemetry = analyze_turn_frames(task, turn_dir, turn)
    if harness_v3.get("warnings"):
        telemetry["warnings"] = list(dict.fromkeys(telemetry.get("warnings", []) + harness_v3["warnings"]))

    existing.setdefault("model", model_slug)
    existing.setdefault("task", task)
    existing.setdefault("turn", turn)
    existing.setdefault("console_logs", logs)
    existing.setdefault("page_errors", errors)
    existing.setdefault("error_count", len(errors) + sum(1 for l in logs if l.startswith("[error]")))
    existing["protocol_version"] = PROTOCOL_VERSION
    existing["visual_telemetry"] = telemetry
    existing["harness_v3"] = harness_v3
    orbit_fp = turn_dir / AUDIT_ORBIT_FRAME
    if orbit_fp.exists():
        shots = list(existing.get("screenshots") or [])
        if str(orbit_fp) not in shots:
            shots.append(str(orbit_fp))
        existing["screenshots"] = shots

    _atomic_write_json(console_path, existing)
    return existing


def cmd_capture(args: argparse.Namespace) -> None:
    report = capture_turn(
        slugify(args.model),
        args.task,
        args.turn,
        args.html,
        full_audit=not bool(getattr(args, "fast", False)),
    )
    print(json.dumps(report, indent=2))


def cmd_audit(args: argparse.Namespace) -> None:
    if not RESULTS_DIR.exists():
        raise SystemExit("No results/ directory found.")
    target_models = (
        [slugify(m) for m in args.models.split(",") if m.strip()]
        if args.models
        else sorted(
            d.name
            for d in RESULTS_DIR.iterdir()
            if d.is_dir() and d.name not in EXCLUDED_GALLERY_SLUGS and not d.name.startswith("tmp-")
        )
    )
    target_tasks = [t.strip() for t in args.tasks.split(",") if t.strip()]
    for t in target_tasks:
        if t not in TASKS:
            raise SystemExit(f"Unknown task: {t}. Valid tasks: {', '.join(TASKS.keys())}")

    audited = 0
    for slug in target_models:
        mdir = RESULTS_DIR / slug
        if not mdir.is_dir():
            continue
        for task in target_tasks:
            tdir = mdir / task
            if not tdir.is_dir():
                continue
            turn_num = args.turn
            if turn_num is None:
                turns = sorted(
                    int(d.name[4:])
                    for d in tdir.iterdir()
                    if d.is_dir() and d.name.startswith("turn") and d.name[4:].isdigit() and (d / "index.html").exists()
                )
                if not turns:
                    continue
                turn_num = turns[-1]
            if not (tdir / f"turn{turn_num}" / "index.html").exists():
                continue
            print(f"Auditing [{slug}] / [{task}] / turn{turn_num}...")
            res = audit_turn(slug, task, turn_num, recapture=bool(args.recapture))
            hv3 = res.get("harness_v3") or {}
            chk = hv3.get("checks") or {}
            passed = sum(1 for v in chk.values() if v)
            wg = hv3.get("webgl") or {}
            au = hv3.get("audio_dsp") or {}
            print(
                f"  -> {passed}/{len(chk)} checks passed | "
                f"FPS={wg.get('fps_measured')} draws={wg.get('draw_calls_per_frame')} peak_inst={wg.get('session_max_instances_per_frame')} | "
                f"Audio={au.get('rms_db')} dB dyn={au.get('is_dynamic')} mute={au.get('mute_verified')} | "
                f"Orbit={((hv3.get('orbit_audit') or {}).get('drag_diff_pct'))}% | "
                f"Warnings={len(hv3.get('warnings') or [])}"
            )
            audited += 1
    print(f"\nAudit complete! Audited {audited} build(s). Run `python3 bench.py gallery` to view v3 telemetry.")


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
                hv3_text = _format_harness_v3_summary(cap.get("harness_v3"))
                err_summary = (
                    f"Page errors: {json.dumps(cap['page_errors'])}\n"
                    f"Console logs: {json.dumps(cap['console_logs'][:20])}\n"
                    f"Visual telemetry: {json.dumps(cap.get('visual_telemetry', {}))}"
                    + (f"\n{hv3_text}" if hv3_text else "")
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
                    label_map[AUDIT_ORBIT_FRAME] = "Adversarial Orbit / Off-Angle Inspection"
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
# MULTI-JUDGE SCORING & AGGREGATION HELPERS
# =============================================================================
EXCLUDED_GALLERY_SLUGS = {"reference-baseline"}
SCORE_SCHEMA_VERSION = 2


@contextlib.contextmanager
def _model_scores_lock(model_dir: Path) -> Iterator[None]:
    """Cross-process lock in tempdir so concurrent judge runs never corrupt scores.json."""
    if fcntl is None:
        yield
        return
    digest = hashlib.sha256(str(model_dir.resolve()).encode("utf-8")).hexdigest()[:16]
    lock_path = Path(tempfile.gettempdir()) / f"vcb-scores-{digest}.lock"
    with open(lock_path, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def compute_weighted_score(task: str, axes_scores: Dict[str, Any]) -> float:
    cfg = TASKS[task]
    weighted = 0.0
    for k, _, w in cfg["axes"]:
        weighted += float(axes_scores.get(k, 0.0)) * w
    return round(weighted, 2)


def _normalize_vote(task: str, vote: Dict[str, Any], force_recompute: bool = False) -> Dict[str, Any]:
    out = dict(vote)
    axes = out.get("axes")
    if isinstance(axes, dict):
        clean_axes: Dict[str, float] = {}
        for k, v in axes.items():
            try:
                clean_axes[k] = round(float(v), 2)
            except (TypeError, ValueError):
                continue
        out["axes"] = clean_axes
        if force_recompute or out.get("weighted_score") is None:
            out["weighted_score"] = compute_weighted_score(task, clean_axes)
        else:
            out["weighted_score"] = round(float(out["weighted_score"]), 2)
    elif out.get("weighted_score") is not None:
        out["weighted_score"] = round(float(out["weighted_score"]), 2)
    return out


def normalize_raw_scores(raw: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Convert v1 (single-judge) or v2 (multi-judge) scores.json into {judge_id: {judge_id, judge_model, tasks}}."""
    if not isinstance(raw, dict):
        return {}
    judges_map: Dict[str, Dict[str, Any]] = {}

    if isinstance(raw.get("judges"), dict):
        for raw_jid, jdata in raw["judges"].items():
            if not isinstance(jdata, dict):
                continue
            jmodel = str(jdata.get("judge_model") or raw_jid)
            jid = slugify(str(jdata.get("judge_id") or raw_jid))
            raw_tasks = jdata.get("tasks") or {}
            if not isinstance(raw_tasks, dict):
                continue
            tasks_clean: Dict[str, Any] = {}
            for tkey, vote in raw_tasks.items():
                if tkey in TASKS and isinstance(vote, dict):
                    tasks_clean[tkey] = _normalize_vote(tkey, vote)
            if tasks_clean:
                judges_map[jid] = {
                    "judge_id": jid,
                    "judge_model": jmodel,
                    "tasks": tasks_clean,
                }
        return judges_map

    # Legacy v1 single-judge scores.json
    raw_tasks = raw.get("tasks")
    if isinstance(raw_tasks, dict) and raw_tasks:
        jmodel = str(raw.get("judge_model") or "default-judge")
        jid = slugify(jmodel)
        tasks_clean = {}
        for tkey, vote in raw_tasks.items():
            if tkey in TASKS and isinstance(vote, dict):
                tasks_clean[tkey] = _normalize_vote(tkey, vote)
        if tasks_clean:
            judges_map[jid] = {
                "judge_id": jid,
                "judge_model": jmodel,
                "tasks": tasks_clean,
            }
    return judges_map


def _merge_dropin_judge_files(model_dir: Path, judges_map: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Also discover optional per-judge files under results/<model>/judges/*.json."""
    judges_dir = model_dir / "judges"
    if not judges_dir.is_dir():
        return judges_map
    for jf in sorted(judges_dir.glob("*.json")):
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        jmodel = str(data.get("judge_model") or data.get("judge_id") or jf.stem)
        jid = slugify(str(data.get("judge_id") or jf.stem or jmodel))
        entry = judges_map.setdefault(jid, {"judge_id": jid, "judge_model": jmodel, "tasks": {}})
        entry["judge_model"] = jmodel

        if isinstance(data.get("tasks"), dict):
            for tkey, vote in data["tasks"].items():
                if tkey in TASKS and isinstance(vote, dict):
                    entry["tasks"][tkey] = _normalize_vote(tkey, vote)
        elif isinstance(data.get("task"), str) and data["task"] in TASKS:
            tkey = data["task"]
            vote = {k: v for k, v in data.items() if k not in ("judge_id", "judge_model", "task")}
            entry["tasks"][tkey] = _normalize_vote(tkey, vote)
    return judges_map


def aggregate_scores(judges_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Compute canonical v2 multi-judge scores dict with averaged per-task & per-axis scores."""
    clean_judges: Dict[str, Dict[str, Any]] = {}
    for jid, jdata in judges_map.items():
        tasks_dict = {
            tkey: _normalize_vote(tkey, vote)
            for tkey, vote in (jdata.get("tasks") or {}).items()
            if tkey in TASKS and isinstance(vote, dict)
        }
        if tasks_dict:
            norm_id = slugify(str(jdata.get("judge_id") or jid))
            clean_judges[norm_id] = {
                "judge_id": norm_id,
                "judge_model": str(jdata.get("judge_model") or norm_id),
                "tasks": tasks_dict,
            }

    if not clean_judges:
        return {}

    agg_tasks: Dict[str, Any] = {}
    for task_key, cfg in TASKS.items():
        task_votes: List[Tuple[str, Dict[str, Any]]] = []
        for jid, jdata in clean_judges.items():
            if task_key in jdata["tasks"]:
                task_votes.append((jid, jdata["tasks"][task_key]))
        if not task_votes:
            continue

        weighted_vals = [
            float(v["weighted_score"])
            for _, v in task_votes
            if v.get("weighted_score") is not None
        ]
        mean_score = sum(weighted_vals) / len(weighted_vals) if weighted_vals else 0.0
        var_score = (
            sum((x - mean_score) ** 2 for x in weighted_vals) / len(weighted_vals)
            if weighted_vals
            else 0.0
        )

        # Average each rubric axis across all judges that scored it
        axis_keys = [k for k, _, _ in cfg["axes"]]
        avg_axes: Dict[str, float] = {}
        for ak in axis_keys:
            vals = [
                float(v["axes"][ak])
                for _, v in task_votes
                if isinstance(v.get("axes"), dict) and v["axes"].get(ak) is not None
            ]
            if vals:
                avg_axes[ak] = round(sum(vals) / len(vals), 2)

        timestamps = [str(v["judged_at"]) for _, v in task_votes if v.get("judged_at")]
        agg_entry: Dict[str, Any] = {
            "axes": avg_axes,
            "weighted_score": round(mean_score, 2),
            "vote_count": len(task_votes),
            "score_min": round(min(weighted_vals), 2) if weighted_vals else 0.0,
            "score_max": round(max(weighted_vals), 2) if weighted_vals else 0.0,
            "score_std": round(math.sqrt(var_score), 2),
            "judges": [jid for jid, _ in task_votes],
        }
        if timestamps:
            agg_entry["judged_at"] = max(timestamps)
        agg_tasks[task_key] = agg_entry

    judge_count = len(clean_judges)
    if judge_count == 1:
        summary_judge_model = next(iter(clean_judges.values()))["judge_model"]
    else:
        summary_judge_model = f"{judge_count} judges (average)"

    return {
        "schema_version": SCORE_SCHEMA_VERSION,
        "judge_model": summary_judge_model,
        "judge_count": judge_count,
        "judges": clean_judges,
        "tasks": agg_tasks,
    }


def load_model_scores(model_dir: Path) -> Dict[str, Any]:
    """Load & normalize scores.json + any drop-in judges/*.json into aggregated v2 format."""
    scores_path = model_dir / "scores.json"
    judges_map: Dict[str, Dict[str, Any]] = {}
    if scores_path.exists():
        try:
            raw = json.loads(scores_path.read_text(encoding="utf-8"))
            judges_map = normalize_raw_scores(raw)
        except Exception:
            judges_map = {}
    judges_map = _merge_dropin_judge_files(model_dir, judges_map)
    return aggregate_scores(judges_map)


def save_model_vote(
    model_dir: Path,
    judge_id: str,
    judge_model: str,
    task: str,
    vote: Dict[str, Any],
) -> Dict[str, Any]:
    """Safely record a single judge's vote for (model, task) and recompute panel averages."""
    if task not in TASKS:
        raise ValueError(f"Unknown task '{task}'. Valid tasks: {', '.join(TASKS.keys())}")
    norm_jid = slugify(judge_id or judge_model)
    norm_vote = _normalize_vote(task, vote, force_recompute=bool(vote.get("axes")))
    norm_vote.setdefault("judged_at", datetime.datetime.now(datetime.timezone.utc).isoformat())

    with _model_scores_lock(model_dir):
        scores_path = model_dir / "scores.json"
        judges_map: Dict[str, Dict[str, Any]] = {}
        if scores_path.exists():
            try:
                judges_map = normalize_raw_scores(json.loads(scores_path.read_text(encoding="utf-8")))
            except Exception:
                judges_map = {}
        judges_map = _merge_dropin_judge_files(model_dir, judges_map)

        entry = judges_map.setdefault(
            norm_jid,
            {"judge_id": norm_jid, "judge_model": judge_model, "tasks": {}},
        )
        entry["judge_model"] = judge_model
        entry["tasks"][task] = norm_vote

        aggregated = aggregate_scores(judges_map)
        _atomic_write_json(scores_path, aggregated)
        return aggregated


def remove_model_votes(
    model_dir: Path,
    judge_id: str,
    task: Optional[str] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Remove a judge's vote(s) from scores.json (and any matching drop-in file) and recompute averages."""
    norm_jid = slugify(judge_id)
    removed = 0
    with _model_scores_lock(model_dir):
        scores_path = model_dir / "scores.json"
        judges_map: Dict[str, Dict[str, Any]] = {}
        if scores_path.exists():
            try:
                judges_map = normalize_raw_scores(json.loads(scores_path.read_text(encoding="utf-8")))
            except Exception:
                judges_map = {}
        judges_map = _merge_dropin_judge_files(model_dir, judges_map)

        # Also clean any matching drop-in file so removed votes don't reappear on reload
        dropin_path = model_dir / "judges" / f"{norm_jid}.json"
        if dropin_path.exists():
            if task is None:
                dropin_path.unlink()
            else:
                try:
                    ddata = json.loads(dropin_path.read_text(encoding="utf-8"))
                    if isinstance(ddata.get("tasks"), dict) and task in ddata["tasks"]:
                        del ddata["tasks"][task]
                        if ddata["tasks"]:
                            _atomic_write_json(dropin_path, ddata)
                        else:
                            dropin_path.unlink()
                    elif ddata.get("task") == task:
                        dropin_path.unlink()
                except Exception:
                    pass

        if norm_jid in judges_map:
            if task is None:
                removed = len(judges_map[norm_jid].get("tasks") or {})
                del judges_map[norm_jid]
            elif task in (judges_map[norm_jid].get("tasks") or {}):
                del judges_map[norm_jid]["tasks"][task]
                removed = 1
                if not judges_map[norm_jid]["tasks"]:
                    del judges_map[norm_jid]

        aggregated = aggregate_scores(judges_map)
        if aggregated:
            _atomic_write_json(scores_path, aggregated)
        elif scores_path.exists() and removed > 0:
            scores_path.unlink()
        return removed, aggregated


def _resolve_judge_specs(args: argparse.Namespace) -> List[Dict[str, str]]:
    """Build list of judge configs from --judges-config and/or --judge-model flags."""
    specs: List[Dict[str, str]] = []
    if getattr(args, "judges_config", None):
        cfg_path = Path(args.judges_config)
        if not cfg_path.exists():
            raise SystemExit(f"Judges config file not found: {cfg_path}")
        raw_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        items = raw_cfg.get("judges", raw_cfg) if isinstance(raw_cfg, dict) else raw_cfg
        if not isinstance(items, list) or not items:
            raise SystemExit("Judges config must be a non-empty JSON list (or {\"judges\": [...]}).")
        for i, item in enumerate(items):
            if not isinstance(item, dict) or not item.get("model"):
                raise SystemExit(f"Invalid judge entry #{i + 1} in {cfg_path}: missing 'model'.")
            model = str(item["model"]).strip()
            jid = slugify(str(item.get("id") or item.get("judge_id") or model))
            base_url = str(item.get("base_url") or args.base_url or "").strip()
            api_key = str(item.get("api_key") or "").strip()
            if not api_key and item.get("api_key_env"):
                api_key = os.environ.get(str(item["api_key_env"]), "")
            if not api_key:
                api_key = args.api_key or ""
            if not base_url:
                raise SystemExit(f"Judge '{model}' has no base_url (set in config or pass --base-url).")
            specs.append({"id": jid, "model": model, "base_url": base_url, "api_key": api_key})

    raw_models: List[str] = []
    for entry in (getattr(args, "judge_model", None) or []):
        for part in entry.split(","):
            if part.strip():
                raw_models.append(part.strip())

    if raw_models:
        if not args.base_url:
            raise SystemExit("--base-url is required when using --judge-model.")
        if getattr(args, "judge_id", None) and len(raw_models) > 1:
            raise SystemExit("--judge-id can only be used with a single --judge-model.")
        for m in raw_models:
            jid = slugify(args.judge_id) if getattr(args, "judge_id", None) else slugify(m)
            specs.append({
                "id": jid,
                "model": m,
                "base_url": args.base_url,
                "api_key": args.api_key or "",
            })

    if not specs:
        raise SystemExit("Provide --judge-model (one or comma-separated) and/or --judges-config <panel.json>.")

    # Deduplicate by judge id preserving order
    deduped: List[Dict[str, str]] = []
    seen = set()
    for sp in specs:
        if sp["id"] in seen:
            continue
        seen.add(sp["id"])
        deduped.append(sp)
    return deduped


# =============================================================================
# SUBCOMMAND 3: JUDGE (Blinded VLM Judge — Single or Multi-Judge Panel)
# =============================================================================
def cmd_judge(args: argparse.Namespace) -> None:
    if not RESULTS_DIR.exists():
        raise SystemExit("No results/ directory found.")

    judge_specs = _resolve_judge_specs(args)
    target_models = (
        [slugify(m) for m in args.models.split(",") if m.strip()]
        if args.models
        else sorted(
            d.name
            for d in RESULTS_DIR.iterdir()
            if d.is_dir() and d.name not in EXCLUDED_GALLERY_SLUGS and not d.name.startswith("tmp-")
        )
    )
    target_tasks = [t.strip() for t in args.tasks.split(",") if t.strip()]
    for t in target_tasks:
        if t not in TASKS:
            raise SystemExit(f"Unknown task: {t}. Valid tasks: {', '.join(TASKS.keys())}")

    print(f"Judge panel ({len(judge_specs)}): " + ", ".join(f"{j['id']} ({j['model']})" for j in judge_specs))
    completed = 0
    skipped = 0
    failed = 0

    for slug in target_models:
        model_dir = RESULTS_DIR / slug
        if not model_dir.is_dir():
            continue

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

            existing_scores = load_model_scores(model_dir)
            pending_judges = []
            for jspec in judge_specs:
                already_voted = (
                    task in (existing_scores.get("judges", {}).get(jspec["id"], {}).get("tasks") or {})
                )
                if already_voted and not args.overwrite:
                    skipped += 1
                    print(f"Skipping [{slug}] / [{task}] for judge [{jspec['id']}] (already voted; use --overwrite to re-judge)")
                    continue
                pending_judges.append(jspec)

            if not pending_judges:
                continue

            console_t3 = {}
            if (turn3_dir / "console.json").exists():
                console_t3 = json.loads((turn3_dir / "console.json").read_text(encoding="utf-8"))

            rubric_text = "\n".join(f"- {k} ({int(w*100)}%): {label}" for k, label, w in cfg["axes"])
            prompt_md = cfg["prompt_file"].read_text(encoding="utf-8")

            hv3_summary = _format_harness_v3_summary(console_t3.get("harness_v3"))
            orbit_fp = turn3_dir / AUDIT_ORBIT_FRAME
            has_orbit = orbit_fp.exists()
            audio_note = (
                "Use the objective Harness v3 Live Web Audio DSP telemetry above (measured RMS dB, dynamic CV, spectral balance, task-specific audio probe, and mute/suspend verification) together with visual UI/FFT indicators to score the audio axis strictly."
                if hv3_summary
                else "Note: For the audio axis, judge only observable visual/UI audio-reactivity indicators (or assign 5.0 if unobservable in static frames and mention it in notes)."
            )
            frames_desc = (
                "You are shown Turn 1's hero screenshot first (for self-correction delta), followed by the Final Turn's 3 canonical screenshots plus an unannounced Adversarial Orbit inspection screenshot (testing backside geometry, back-face normals, and interactive camera orbit)."
                if has_orbit
                else "You are shown Turn 1's hero screenshot first (for self-correction delta), followed by the Final Turn's 3 screenshots."
            )

            judge_instr = (
                "You are an impartial, strict graphics & visual-design benchmark judge evaluating an ANONYMOUS model submission.\n"
                f"Task: {cfg['title']}\n\n"
                "Below is the task prompt & rubric:\n"
                f"{prompt_md}\n\n"
                f"Final turn runtime errors: {console_t3.get('error_count', 'unknown')} "
                f"(page_errors={console_t3.get('page_errors', [])})\n"
                + (f"\n{hv3_summary}\n" if hv3_summary else "")
                + "\n"
                + frames_desc
                + "\nScore each axis strictly from 0.0 to 10.0 (where 5.0 = passable basic demo, 7.5 = strong polished work, 9.0+ = exceptional craft).\n"
                + audio_note
                + "\n\n"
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

            if has_orbit:
                parts.append({"type": "text", "text": "[Final Turn Frame: Adversarial Unannounced Orbit Inspection (orbit.png)]"})
                parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encode_image_b64(orbit_fp)}"}})

            for jspec in pending_judges:
                print(f"Judging [{slug}] / [{task}] with [{jspec['id']}] ({jspec['model']})...")
                try:
                    resp = openai_chat(
                        base_url=jspec["base_url"],
                        api_key=jspec["api_key"],
                        model=jspec["model"],
                        messages=[{"role": "user", "content": parts}],
                        temperature=args.temperature,
                        max_tokens=args.max_tokens,
                    )
                    raw = resp["choices"][0]["message"]["content"]
                    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", raw.strip(), flags=re.IGNORECASE)
                    m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
                    parsed = json.loads(m.group(0) if m else cleaned)
                    if not isinstance(parsed.get("axes"), dict):
                        raise ValueError("Judge response JSON missing 'axes' object.")
                    parsed["weighted_score"] = compute_weighted_score(task, parsed["axes"])
                    parsed["judged_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()

                    updated = save_model_vote(model_dir, jspec["id"], jspec["model"], task, parsed)
                    task_agg = updated["tasks"][task]
                    completed += 1
                    print(
                        f"  -> [{jspec['id']}] {parsed['weighted_score']:.2f}/10 | "
                        f"Panel Avg ({task_agg['vote_count']} vote(s)): {task_agg['weighted_score']:.2f}/10 "
                        f"(±{task_agg['score_std']:.2f})"
                    )
                except Exception as exc:
                    failed += 1
                    print(f"  !! Failed [{slug}] / [{task}] for judge [{jspec['id']}]: {exc}", file=sys.stderr)

    print(
        f"\nJudging complete! completed={completed}, skipped={skipped}, failed={failed}. "
        "Run `python3 bench.py gallery` to view updated leaderboard."
    )


# =============================================================================
# SUBCOMMAND 4: VOTE (Manage Multi-Judge Votes for Agent / External Judges)
# =============================================================================
def _parse_axes_kv(axes_str: str, task: str) -> Dict[str, float]:
    valid_keys = {k for k, _, _ in TASKS[task]["axes"]}
    out: Dict[str, float] = {}
    for pair in axes_str.split(","):
        if not pair.strip():
            continue
        if "=" not in pair:
            raise SystemExit(f"Invalid --axes entry '{pair}'. Expected key=value.")
        k, v = pair.split("=", 1)
        k = k.strip()
        if k not in valid_keys:
            raise SystemExit(f"Unknown axis '{k}' for task '{task}'. Valid: {', '.join(sorted(valid_keys))}")
        val = float(v.strip())
        if not (0.0 <= val <= 10.0):
            raise SystemExit(f"Axis '{k}' value {val} out of range [0, 10].")
        out[k] = round(val, 2)
    return out


def cmd_vote(args: argparse.Namespace) -> None:
    if not RESULTS_DIR.exists():
        raise SystemExit("No results/ directory found.")

    if args.vote_cmd == "add":
        slug = slugify(args.model)
        model_dir = RESULTS_DIR / slug
        if not model_dir.is_dir():
            raise SystemExit(f"Model directory not found: {model_dir}")
        task = args.task

        vote: Dict[str, Any] = {}
        if args.file:
            raw_txt = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
            vote = json.loads(raw_txt)
        elif args.json:
            vote = json.loads(args.json)

        if args.axes:
            vote.setdefault("axes", {})
            vote["axes"].update(_parse_axes_kv(args.axes, task))
        if args.strength:
            vote["strengths"] = list(args.strength)
        if args.weakness:
            vote["weaknesses"] = list(args.weakness)
        if args.notes:
            vote["self_correction_notes"] = args.notes
        if args.blind_id:
            vote["blind_id"] = args.blind_id

        if not isinstance(vote.get("axes"), dict) or not vote["axes"]:
            raise SystemExit("Vote must include 'axes' (via --file, --json, or --axes key=val,...).")

        valid_keys = [k for k, _, _ in TASKS[task]["axes"]]
        for k, v in vote["axes"].items():
            fv = float(v)
            if not (0.0 <= fv <= 10.0):
                raise SystemExit(f"Axis '{k}' score {fv} out of range [0, 10].")
        missing_keys = [k for k in valid_keys if k not in vote["axes"]]
        if missing_keys:
            raise SystemExit(f"Missing required axis keys for '{task}': {', '.join(missing_keys)}")

        judge_model = args.judge_model.strip()
        judge_id = slugify(args.judge_id or judge_model)
        updated = save_model_vote(model_dir, judge_id, judge_model, task, vote)
        j_vote = updated["judges"][judge_id]["tasks"][task]
        agg = updated["tasks"][task]
        print(
            f"Recorded vote for [{slug}] / [{task}] from [{judge_id}] ({judge_model}): "
            f"{j_vote['weighted_score']:.2f}/10 | "
            f"Average ({agg['vote_count']} vote(s)): {agg['weighted_score']:.2f}/10 (±{agg['score_std']:.2f})"
        )

    elif args.vote_cmd == "remove":
        target_models = (
            [slugify(args.model)]
            if args.model
            else sorted(
                d.name
                for d in RESULTS_DIR.iterdir()
                if d.is_dir() and d.name not in EXCLUDED_GALLERY_SLUGS and not d.name.startswith("tmp-")
            )
        )
        total_removed = 0
        for slug in target_models:
            mdir = RESULTS_DIR / slug
            if not mdir.is_dir():
                continue
            n_rem, _ = remove_model_votes(mdir, args.judge_id, args.task)
            if n_rem:
                total_removed += n_rem
                print(f"Removed {n_rem} vote(s) by [{slugify(args.judge_id)}] from [{slug}]")
        print(f"Total removed: {total_removed} vote(s).")

    elif args.vote_cmd == "recompute":
        target_models = (
            [slugify(args.model)]
            if args.model
            else sorted(
                d.name
                for d in RESULTS_DIR.iterdir()
                if d.is_dir() and d.name not in EXCLUDED_GALLERY_SLUGS and not d.name.startswith("tmp-")
            )
        )
        updated_count = 0
        for slug in target_models:
            mdir = RESULTS_DIR / slug
            if not mdir.is_dir():
                continue
            with _model_scores_lock(mdir):
                agg = load_model_scores(mdir)
                if agg:
                    _atomic_write_json(mdir / "scores.json", agg)
                    updated_count += 1
                    t_summary = ", ".join(
                        f"{t}={v['weighted_score']:.2f} ({v['vote_count']}v)"
                        for t, v in agg.get("tasks", {}).items()
                    )
                    print(f"[{slug}] {agg['judge_count']} judge(s) -> {t_summary}")
        print(f"Recomputed {updated_count} model score file(s).")

    elif args.vote_cmd == "list":
        target_models = (
            [slugify(args.model)]
            if args.model
            else sorted(
                d.name
                for d in RESULTS_DIR.iterdir()
                if d.is_dir() and d.name not in EXCLUDED_GALLERY_SLUGS and not d.name.startswith("tmp-")
            )
        )
        filter_tasks = [args.task] if args.task else list(TASKS.keys())
        for slug in target_models:
            mdir = RESULTS_DIR / slug
            if not mdir.is_dir():
                continue
            sc = load_model_scores(mdir)
            if not sc:
                print(f"{slug}: (unjudged)")
                continue
            judges = sc.get("judges", {})
            print(f"\n{slug} ({sc.get('judge_count', 0)} judge(s)):")
            for t in filter_tasks:
                agg = sc.get("tasks", {}).get(t)
                if not agg:
                    continue
                per_j = ", ".join(
                    f"{jid}={judges[jid]['tasks'][t]['weighted_score']:.2f}"
                    for jid in agg.get("judges", [])
                    if jid in judges and t in judges[jid].get("tasks", {})
                )
                print(
                    f"  {t:12s}: avg={agg['weighted_score']:.2f}/10 "
                    f"(votes={agg['vote_count']}, std=±{agg['score_std']:.2f}) [{per_j}]"
                )


# =============================================================================
# SUBCOMMAND 5: GALLERY (Static Side-by-Side Comparison App + Blind Arena)
# =============================================================================
def collect_gallery_data(standalone: bool = False) -> Dict[str, Any]:
    models_data = []
    if not RESULTS_DIR.exists():
        return {"tasks": {}, "judges": [], "models": []}

    judge_registry: Dict[str, Dict[str, Any]] = {}

    for mdir in sorted(d for d in RESULTS_DIR.iterdir() if d.is_dir()):
        if mdir.name in EXCLUDED_GALLERY_SLUGS or mdir.name.startswith("tmp-"):
            continue
        meta = {}
        if (mdir / "meta.json").exists():
            meta = json.loads((mdir / "meta.json").read_text(encoding="utf-8"))
        scores = load_model_scores(mdir)

        for jid, jdata in (scores.get("judges") or {}).items():
            reg = judge_registry.setdefault(
                jid,
                {
                    "id": jid,
                    "model": jdata.get("judge_model", jid),
                    "vote_count": 0,
                    "model_count": 0,
                },
            )
            reg["model"] = jdata.get("judge_model", reg["model"])
            reg["vote_count"] += len(jdata.get("tasks") or {})
            reg["model_count"] += 1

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
                for fname in list(cfg["frames"]) + [AUDIT_ORBIT_FRAME]:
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
                    "harness_v3": console.get("harness_v3"),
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

    judges_list = sorted(
        judge_registry.values(),
        key=lambda j: (-j["vote_count"], j["model"].lower()),
    )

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
        "judges": judges_list,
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
  th.sortable { cursor: pointer; user-select: none; transition: color 0.12s ease, background 0.12s ease; white-space: nowrap; }
  th.sortable:hover { color: var(--text); background: rgba(255,255,255,0.05); }
  th.sortable.sort-active { color: var(--gold); background: rgba(255,209,102,0.06); }
  th.sortable .sort-arrow { display: inline-block; margin-left: 5px; font-size: 10px; opacity: 0.35; }
  th.sortable:hover .sort-arrow { opacity: 0.75; }
  th.sortable.sort-active .sort-arrow { opacity: 1; color: var(--gold); }
  td.sort-active { background: rgba(255,209,102,0.04); }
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
  .frames-grid.has-orbit {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
  @media (max-width: 1120px) { .frames-grid.has-orbit { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  @media (max-width: 820px) { .frames-grid, .frames-grid.has-orbit { grid-template-columns: 1fr; } }
  .v3-strip {
    display: flex; flex-wrap: wrap; align-items: center; gap: 6px;
    margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border);
  }
  .b-warn { background: rgba(255,209,102,0.14); color: var(--gold); border: 1px solid rgba(255,209,102,0.35); }
  .b-audit {
    background: rgba(0,229,255,0.10); color: var(--accent); border: 1px solid rgba(0,229,255,0.35);
    cursor: pointer;
  }
  .b-audit:hover { background: rgba(0,229,255,0.22); }
  .audit-grid {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px;
    margin-bottom: 14px;
  }
  .audit-box {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px;
    font-size: 12px;
  }
  .audit-box h5 {
    font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.6px; color: var(--muted); margin-bottom: 6px;
  }
  .audit-kv { display: flex; justify-content: space-between; gap: 8px; padding: 2px 0; font-family: ui-monospace, monospace; font-size: 11.5px; }
  .band-bar { display: flex; height: 8px; border-radius: 4px; overflow: hidden; background: var(--surface2); margin-top: 6px; }
  .band-low { background: #ff2a78; }
  .band-mid { background: #ffd166; }
  .band-high { background: #00e5ff; }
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
  select.turn-select {
    max-width: 96px; padding: 6px 8px; font-weight: 600;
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
  .modal-body.modal-scroll {
    background: var(--bg); display: block; overflow-y: auto; padding: 18px 20px; max-height: 82vh;
  }
  .modal-body img { max-width: 100%; max-height: 82vh; object-fit: contain; }
  .modal-body iframe { width: 100%; height: 80vh; border: 0; }

  .b-votes {
    background: rgba(255,209,102,0.12); color: var(--gold); border: 1px solid rgba(255,209,102,0.35);
    cursor: pointer;
  }
  .b-votes:hover { background: rgba(255,209,102,0.22); }
  .score-spread { font-size: 11px; color: var(--muted); font-family: ui-monospace, monospace; font-weight: 500; margin-left: 4px; }
  .score-sub { display: block; font-size: 10.5px; color: var(--muted); font-weight: 500; margin-top: 2px; }
  .score-cell-btn { cursor: pointer; transition: background 0.12s ease; }
  .score-cell-btn:hover { background: rgba(0,229,255,0.08); }
  .judge-bar {
    display: flex; flex-wrap: wrap; align-items: center; gap: 6px;
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 8px 12px; margin-bottom: 14px;
  }
  .judge-bar-label { font-size: 11.5px; color: var(--muted); font-weight: 600; margin-right: 4px; }
  .votes-strip {
    display: flex; flex-wrap: wrap; gap: 8px;
    margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--border);
  }
  .vote-chip {
    cursor: pointer;
    background: rgba(255,255,255,0.03); border: 1px solid var(--border); border-radius: 8px;
    padding: 5px 10px; font-size: 11.5px; color: var(--text);
    display: inline-flex; align-items: center; gap: 8px;
    transition: border-color 0.12s ease, background 0.12s ease;
  }
  .vote-chip:hover { border-color: var(--accent); background: rgba(0,229,255,0.08); }
  .vote-chip-name { color: var(--muted); font-weight: 600; }
  .judge-summary-bar {
    display: flex; flex-wrap: wrap; gap: 14px; align-items: center; justify-content: space-between;
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 12px 14px; margin-bottom: 14px;
  }
  .judge-table { width: 100%; border-collapse: collapse; font-size: 12px; margin-bottom: 16px; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }
  .judge-table th, .judge-table td { padding: 8px 10px; border-bottom: 1px solid var(--border); text-align: left; }
  .judge-table th { font-size: 10.5px; color: var(--muted); }
  .judge-table tr.avg-row td { background: rgba(255,209,102,0.08); font-weight: 700; }
  .judge-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 12px 14px; margin-bottom: 12px;
  }
  .judge-card-head {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px;
    margin-bottom: 8px; padding-bottom: 8px; border-bottom: 1px solid var(--border);
  }
  .judge-card h4 { font-size: 13px; font-weight: 700; }
  .judge-card h5 { font-size: 11px; text-transform: uppercase; letter-spacing: 0.6px; color: var(--muted); margin: 8px 0 4px; }
  .judge-card ul { padding-left: 18px; font-size: 12px; color: var(--text); }
  .judge-card li { margin-bottom: 4px; }
  .judge-card p { font-size: 12px; color: var(--muted); }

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
let selectedJudge = 'average'; // 'average' or a judge id from DATA.judges
let splitCount = 2; // 2 to 4 panes
let splitSlots = []; // preferred model slugs per pane (persists across tasks)
let splitTurn = '3'; // default turn ('1', '2', '3') for Live Split-Screen
let splitSlotTurns = []; // optional per-pane turn override ('1', '2', '3')
let leaderboardSort = { key: 'overall', dir: 'desc' }; // 'overall', 'task:<key>', 'votes', 'model', 'mode', 'errors'
let arenaPair = null;

const app = document.getElementById('app');
const modal = document.getElementById('modal');
const modalTitle = document.getElementById('modalTitle');
const modalBody = document.getElementById('modalBody');

const ALL_JUDGES = Array.isArray(DATA.judges) ? DATA.judges : [];
const JUDGE_LABEL_MAP = {};
ALL_JUDGES.forEach(j => { JUDGE_LABEL_MAP[j.id] = j.model; });

function shortJudgeLabel(name) {
  const s = String(name || '');
  const paren = s.match(/\(([^()]+)\)\s*$/);
  if (paren) {
    const inner = paren[1].trim();
    if (inner.length >= 3 && !/^blind(ed)?$/i.test(inner)) return inner;
    const stripped = s.replace(/\s*\([^()]+\)\s*$/, '').trim();
    if (stripped) return stripped.length > 32 ? stripped.slice(0, 29) + '...' : stripped;
  }
  const slash = s.includes('/') ? s.split('/').pop() : s;
  return slash.length > 32 ? slash.slice(0, 29) + '...' : slash;
}

document.getElementById('metaInfo').textContent =
  `${DATA.models.length} model(s) • ${Object.keys(DATA.tasks).length} tasks • ${ALL_JUDGES.length} judge(s) • Generated ${DATA.generated_at.slice(0, 10)}`;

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
  modalBody.classList.remove('modal-scroll');
  modalBody.innerHTML = '';
}
function openImageModal(src, title) {
  modalBody.classList.remove('modal-scroll');
  modalTitle.textContent = title;
  modalBody.innerHTML = `<img src="${src}" alt="${escHtml(title)}" />`;
  modal.classList.add('open');
}
function openLiveModal(turnObj, title) {
  modalBody.classList.remove('modal-scroll');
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

function getTaskScoreObj(model, taskKey, judgeId = selectedJudge) {
  if (!model?.scores) return null;
  if (judgeId === 'average') {
    return model.scores.tasks?.[taskKey] ?? null;
  }
  return model.scores.judges?.[judgeId]?.tasks?.[taskKey] ?? null;
}

function getTaskScore(model, taskKey, judgeId = selectedJudge) {
  const obj = getTaskScoreObj(model, taskKey, judgeId);
  return obj?.weighted_score ?? null;
}

function getOverallScore(model, judgeId = selectedJudge) {
  const vals = Object.keys(DATA.tasks).map(k => getTaskScore(model, k, judgeId)).filter(v => v !== null);
  return vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
}

function getTaskVotes(model, taskKey) {
  const judgesMap = model?.scores?.judges || {};
  const orderedIds = [
    ...ALL_JUDGES.map(j => j.id).filter(id => judgesMap[id]?.tasks?.[taskKey]),
    ...Object.keys(judgesMap).filter(id => !ALL_JUDGES.some(j => j.id === id) && judgesMap[id]?.tasks?.[taskKey]),
  ];
  return orderedIds.map(id => ({
    judgeId: id,
    judgeModel: judgesMap[id].judge_model || JUDGE_LABEL_MAP[id] || id,
    vote: judgesMap[id].tasks[taskKey],
  }));
}

function getModelVoteStats(model, judgeId = selectedJudge) {
  const taskKeys = Object.keys(DATA.tasks);
  if (judgeId !== 'average') {
    const scored = taskKeys.filter(k => getTaskScore(model, k, judgeId) !== null).length;
    return { totalVotes: scored, minVotes: scored, maxVotes: scored, label: scored ? `${scored}/${taskKeys.length}` : '0' };
  }
  const counts = taskKeys
    .map(k => getTaskScoreObj(model, k, 'average')?.vote_count || 0)
    .filter(c => c > 0);
  if (!counts.length) return { totalVotes: 0, minVotes: 0, maxVotes: 0, label: '0' };
  const totalVotes = counts.reduce((a, b) => a + b, 0);
  const minVotes = Math.min(...counts);
  const maxVotes = Math.max(...counts);
  const label = minVotes === maxVotes ? `${maxVotes}` : `${minVotes}–${maxVotes}`;
  return { totalVotes, minVotes, maxVotes, label };
}

function renderJudgeBar() {
  if (!ALL_JUDGES.length) return '';
  const avgActive = selectedJudge === 'average';
  const avgLabel = ALL_JUDGES.length > 1 ? `All Judges Avg (${ALL_JUDGES.length})` : `Average (1 judge)`;
  const pills = [
    `<button class="pill ${avgActive ? 'active' : ''}" data-judge="average" title="Average across all judges">${escHtml(avgLabel)}</button>`,
    ...ALL_JUDGES.map(j => {
      const active = selectedJudge === j.id;
      return `<button class="pill ${active ? 'active' : ''}" data-judge="${escHtml(j.id)}" title="${escHtml(j.model)} (${j.vote_count} task votes across ${j.model_count} models)">${escHtml(shortJudgeLabel(j.model))} (${j.vote_count})</button>`;
    }),
  ].join('');
  return `<div class="judge-bar"><span class="judge-bar-label">Judge Panel:</span><div class="pill-group">${pills}</div></div>`;
}

function bindJudgeBar() {
  app.querySelectorAll('[data-judge]').forEach(el => {
    el.onclick = () => {
      selectedJudge = el.dataset.judge;
      render();
    };
  });
}

function openJudgeModal(model, taskKey) {
  const taskKeys = Object.keys(DATA.tasks);
  let activeTask = taskKey;
  if (!activeTask || !getTaskVotes(model, activeTask).length) {
    activeTask = taskKeys.find(k => getTaskVotes(model, k).length) || taskKeys[0];
  }
  const cfg = DATA.tasks[activeTask];
  const votes = getTaskVotes(model, activeTask);
  const agg = getTaskScoreObj(model, activeTask, 'average');

  modalTitle.textContent = `${model.name} — Judge Breakdown (${cfg.short})`;
  modalBody.classList.add('modal-scroll');

  const taskTabsHtml = `<div class="pill-group" style="margin-bottom:14px">` + taskKeys.map(k => {
    const vc = getTaskVotes(model, k).length;
    return `<button class="pill ${k === activeTask ? 'active' : ''}" data-jm-task="${escHtml(k)}">${escHtml(DATA.tasks[k].short)} (${vc})</button>`;
  }).join('') + `</div>`;

  if (!votes.length) {
    modalBody.innerHTML = `${taskTabsHtml}<div class="empty">No judge votes recorded yet for <strong>${escHtml(model.name)}</strong> on <strong>${escHtml(cfg.short)}</strong>.</div>`;
    modalBody.querySelectorAll('[data-jm-task]').forEach(btn => {
      btn.onclick = () => openJudgeModal(model, btn.dataset.jmTask);
    });
    modal.classList.add('open');
    return;
  }

  const summaryHtml = agg ? `<div class="judge-summary-bar">
    <div>
      <span class="score-num" style="font-size:16px">Average: ${Number(agg.weighted_score).toFixed(2)} / 10</span>
      <span class="score-spread">${agg.vote_count} vote${agg.vote_count === 1 ? '' : 's'}${agg.vote_count > 1 ? ` • range ${Number(agg.score_min).toFixed(2)}–${Number(agg.score_max).toFixed(2)} • std ±${Number(agg.score_std).toFixed(2)}` : ''}</span>
    </div>
    <span style="font-size:11.5px;color:var(--muted)">${escHtml(cfg.title)}</span>
  </div>` : '';

  const tableHtml = `<table class="judge-table">
    <thead><tr>
      <th>Judge</th>
      <th>Weighted</th>
      ${cfg.axes.map(ax => `<th title="${escHtml(ax.label)} (${Math.round(ax.weight * 100)}%)">${escHtml(ax.label)}</th>`).join('')}
    </tr></thead>
    <tbody>
      ${votes.map(v => `<tr>
        <td title="${escHtml(v.judgeModel)}"><strong>${escHtml(shortJudgeLabel(v.judgeModel))}</strong></td>
        <td class="score-num">${Number(v.vote.weighted_score ?? 0).toFixed(2)}</td>
        ${cfg.axes.map(ax => `<td class="score-num">${v.vote.axes?.[ax.key] != null ? Number(v.vote.axes[ax.key]).toFixed(1) : '—'}</td>`).join('')}
      </tr>`).join('')}
      ${agg && votes.length > 1 ? `<tr class="avg-row">
        <td>Panel Average (${agg.vote_count})</td>
        <td class="score-num">${Number(agg.weighted_score).toFixed(2)}</td>
        ${cfg.axes.map(ax => `<td class="score-num">${agg.axes?.[ax.key] != null ? Number(agg.axes[ax.key]).toFixed(2) : '—'}</td>`).join('')}
      </tr>` : ''}
    </tbody>
  </table>`;

  const cardsHtml = votes.map(v => {
    const strengths = Array.isArray(v.vote.strengths) && v.vote.strengths.length
      ? `<h5>Strengths</h5><ul>${v.vote.strengths.map(s => `<li>${escHtml(s)}</li>`).join('')}</ul>` : '';
    const weaknesses = Array.isArray(v.vote.weaknesses) && v.vote.weaknesses.length
      ? `<h5>Weaknesses</h5><ul>${v.vote.weaknesses.map(w => `<li>${escHtml(w)}</li>`).join('')}</ul>` : '';
    const notes = v.vote.self_correction_notes
      ? `<h5>Self-Correction Notes</h5><p>${escHtml(v.vote.self_correction_notes)}</p>` : '';
    const metaTags = [
      v.vote.blind_id ? `Blind ID: ${v.vote.blind_id}` : '',
      v.vote.judged_at ? String(v.vote.judged_at).slice(0, 10) : '',
    ].filter(Boolean).join(' • ');
    return `<div class="judge-card">
      <div class="judge-card-head">
        <div>
          <h4>${escHtml(v.judgeModel)}</h4>
          ${metaTags ? `<div style="font-size:11px;color:var(--muted);font-family:ui-monospace,monospace">${escHtml(metaTags)}</div>` : ''}
        </div>
        <span class="score-num">${Number(v.vote.weighted_score ?? 0).toFixed(2)} / 10</span>
      </div>
      ${strengths}${weaknesses}${notes}
    </div>`;
  }).join('');

  modalBody.innerHTML = `${taskTabsHtml}${summaryHtml}${tableHtml}${cardsHtml}`;
  modalBody.querySelectorAll('[data-jm-task]').forEach(btn => {
    btn.onclick = () => openJudgeModal(model, btn.dataset.jmTask);
  });
  modal.classList.add('open');
}

function openAuditModal(model, cfg, turnKey, turnObj) {
  const hv3 = turnObj?.harness_v3;
  modalTitle.textContent = `${model.name} — Harness v3 Audit (${cfg.short} • Turn ${turnKey})`;
  modalBody.classList.add('modal-scroll');
  if (!hv3) {
    modalBody.innerHTML = `<div class="empty">No Harness v3 audit telemetry recorded for this turn yet.<br/><br/>Run <code>python3 bench.py audit --models ${escHtml(model.slug)}</code> to generate it.</div>`;
    modal.classList.add('open');
    return;
  }
  const chk = hv3.checks || {};
  const wg = hv3.webgl || {};
  const tm = hv3.temporal_motion || {};
  const ob = hv3.orbit_audit || {};
  const rz = hv3.viewport_resize || {};
  const au = hv3.audio_dsp || {};
  const be = au.band_energy || { low: 0, mid: 0, high: 0 };
  const checksHtml = `<div class="judge-summary-bar"><div class="pill-group">` + Object.entries(chk).map(([k, v]) =>
    `<span class="badge ${v ? 'b-ok' : 'b-err'}">${v ? '✓' : '✗'} ${escHtml(k)}</span>`
  ).join('') + `</div><span style="font-size:11px;color:var(--muted);font-family:ui-monospace,monospace">Protocol ${escHtml(hv3.protocol_version || 'v3')}</span></div>`;

  const gridHtml = `<div class="audit-grid">
    <div class="audit-box">
      <h5>WebGL2 & Performance</h5>
      <div class="audit-kv"><span>WebGL2 Active</span><span>${wg.webgl2_active ? 'YES' : 'NO'}</span></div>
      <div class="audit-kv"><span>Measured FPS</span><span>${wg.fps_measured ?? '—'}</span></div>
      <div class="audit-kv"><span>Frame ms (med/p95)</span><span>${wg.frame_ms_median ?? '—'} / ${wg.frame_ms_p95 ?? '—'}</span></div>
      <div class="audit-kv"><span>Draws / Frame</span><span>${wg.draw_calls_per_frame ?? 0}</span></div>
      <div class="audit-kv"><span>Peak Instances / Frame</span><span>${wg.session_max_instances_per_frame ?? 0}</span></div>
      <div class="audit-kv"><span>Triangles / Frame</span><span>${Number(wg.triangles_per_frame || 0).toLocaleString()}</span></div>
      <div class="audit-kv"><span>Max MRT Targets</span><span>${wg.max_mrt_targets ?? 1}</span></div>
      <div class="audit-kv"><span>FBO Binds / Frame</span><span>${wg.fbo_binds_per_frame ?? 0}</span></div>
      <div class="audit-kv"><span>Shader Errors</span><span>${(wg.shader_errors || []).length}</span></div>
    </div>
    <div class="audit-box">
      <h5>Live Web Audio DSP</h5>
      <div class="audit-kv"><span>Contexts</span><span>${au.context_count ?? 0}</span></div>
      <div class="audit-kv"><span>Signal Detected</span><span>${au.signal_detected ? 'YES' : 'SILENT'}</span></div>
      <div class="audit-kv"><span>RMS Level</span><span>${au.rms_db != null ? au.rms_db + ' dB' : '—'}</span></div>
      <div class="audit-kv"><span>Peak / Clip%</span><span>${au.peak_max ?? 0} / ${((au.clipping_ratio || 0) * 100).toFixed(2)}%</span></div>
      <div class="audit-kv"><span>Dynamic (CV)</span><span>${au.is_dynamic ? 'YES' : 'FLAT'} (${au.rms_cv ?? 0})</span></div>
      <div class="audit-kv"><span>Spectral Centroid</span><span>${au.spectral_centroid_hz ?? 0} Hz</span></div>
      <div class="audit-kv"><span>User Analyser FFT</span><span>${au.user_analyser_connected ? 'YES' : 'NO'}</span></div>
      <div class="audit-kv"><span>Mute Lifecycle</span><span>${au.mute_tested ? (au.mute_verified ? (au.mute_used_suspend ? 'OK (suspend)' : 'OK (gain)') : 'FAILED') : 'Not tested'}</span></div>
      <div class="band-bar" title="Low ${Math.round((be.low||0)*100)}% / Mid ${Math.round((be.mid||0)*100)}% / High ${Math.round((be.high||0)*100)}%">
        <div class="band-low" style="width:${Math.round((be.low||0)*100)}%"></div>
        <div class="band-mid" style="width:${Math.round((be.mid||0)*100)}%"></div>
        <div class="band-high" style="width:${Math.round((be.high||0)*100)}%"></div>
      </div>
      <div style="font-size:10.5px;color:var(--muted);margin-top:4px;font-family:ui-monospace,monospace">Low ${Math.round((be.low||0)*100)}% • Mid ${Math.round((be.mid||0)*100)}% • High ${Math.round((be.high||0)*100)}%</div>
    </div>
    <div class="audit-box">
      <h5>Motion, Orbit & Containment</h5>
      <div class="audit-kv"><span>Temporal Step Diff</span><span>${tm.mean_step_diff_pct != null ? tm.mean_step_diff_pct + '%' : '—'}</span></div>
      <div class="audit-kv"><span>Animating</span><span>${tm.is_animating ? 'YES' : 'NO'}</span></div>
      <div class="audit-kv"><span>Orbit Drag Diff</span><span>${ob.drag_diff_pct != null ? ob.drag_diff_pct + '%' : '—'}</span></div>
      <div class="audit-kv"><span>Viewport Resize</span><span>${rz.ok ? 'PASS' : 'FAIL'}</span></div>
      <div class="audit-kv"><span>Blocked Net Reqs</span><span>${(hv3.external_requests || []).length}</span></div>
      <div class="audit-kv"><span>Static Ext Refs</span><span>${(hv3.static_audit?.external_refs || []).length}</span></div>
      <div class="audit-kv"><span>HTML Size</span><span>${hv3.static_audit?.bytes ? Math.round(hv3.static_audit.bytes / 1024) + ' KB' : '—'}</span></div>
      <div style="font-size:10.5px;color:var(--muted);margin-top:6px">Audio Nodes: ${escHtml(Object.keys(au.node_types || {}).join(', ') || 'none')}</div>
      ${au.task_probe && Object.keys(au.task_probe).length ? `<div style="font-size:10.5px;color:var(--accent);margin-top:4px;font-family:ui-monospace,monospace">Task Probe: ${escHtml(JSON.stringify(au.task_probe))}</div>` : ''}
    </div>
  </div>`;

  const warnList = hv3.warnings || [];
  const warnHtml = warnList.length
    ? `<div class="judge-card"><h5>Harness v3 Warnings (${warnList.length})</h5><ul>${warnList.map(w => `<li>${escHtml(w)}</li>`).join('')}</ul></div>`
    : `<div class="judge-card"><span class="badge b-ok">All Harness v3 automated checks clean (0 warnings)</span></div>`;

  modalBody.innerHTML = `${checksHtml}${gridHtml}${warnHtml}`;
  modal.classList.add('open');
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

  let html = `<div class="toolbar">${renderTaskPills()}<div class="pill-group">${turnPills}</div></div>${renderJudgeBar()}`;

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
    bindJudgeBar();
    return;
  }

  modelsWithTask.forEach((m, mi) => {
    const tObj = m.tasks[currentTask];
    const latestK = getLatestTurnKey(tObj);
    const activeTurnKey = selectedTurn === 'progression' ? latestK : (tObj[selectedTurn] ? selectedTurn : latestK);
    const activeTurn = tObj[activeTurnKey];
    const taskScoreObj = getTaskScoreObj(m, currentTask);
    const score = taskScoreObj?.weighted_score ?? null;
    const taskVotes = getTaskVotes(m, currentTask);
    const errs = activeTurn?.error_count ?? 0;

    let framesHtml = '';
    let hasOrbit = false;
    if (selectedTurn === 'progression') {
      framesHtml = ['1', '2', '3'].map(tk => {
        const td = tObj[tk];
        const src = td?.frames?.[cfg.hero_frame];
        if (!src) return `<div class="frame-box"><div class="empty">No Turn ${tk}</div></div>`;
        return `<div class="frame-box" data-zoom="${src}" data-title="${escHtml(m.name)} — ${escHtml(cfg.short)} (Turn ${tk})">
          <img src="${src}" loading="lazy" />
          <div class="frame-cap"><span>Turn ${tk} (${cfg.hero_frame})</span><span>${td.error_count} err</span></div>
        </div>`;
      }).join('');
    } else {
      const orbitSrc = activeTurn?.frames?.['orbit.png'];
      hasOrbit = !!orbitSrc;
      framesHtml = cfg.frames.map((fn, fi) => {
        const src = activeTurn?.frames?.[fn];
        if (!src) return `<div class="frame-box"><div class="empty">Missing ${fn}</div></div>`;
        return `<div class="frame-box" data-zoom="${src}" data-title="${escHtml(m.name)} — Turn ${activeTurnKey}: ${escHtml(cfg.frame_labels[fi])}">
          <img src="${src}" loading="lazy" />
          <div class="frame-cap"><span>${cfg.frame_labels[fi]}</span><span>Turn ${activeTurnKey}</span></div>
        </div>`;
      }).join('');
      if (orbitSrc) {
        framesHtml += `<div class="frame-box" data-zoom="${orbitSrc}" data-title="${escHtml(m.name)} — Turn ${activeTurnKey}: Adversarial Orbit Inspection">
          <img src="${orbitSrc}" loading="lazy" />
          <div class="frame-cap"><span>Adversarial Orbit</span><span>v3 Audit</span></div>
        </div>`;
      }
    }

    let v3StripHtml = '';
    const hv3 = activeTurn?.harness_v3;
    if (hv3) {
      const chk = hv3.checks || {};
      const wg = hv3.webgl || {};
      const au = hv3.audio_dsp || {};
      const ob = hv3.orbit_audit || {};
      const wCount = (hv3.warnings || []).length;
      const instTag = (wg.session_max_instances_per_frame || 0) >= 100 ? ` • ${Number(wg.session_max_instances_per_frame).toLocaleString()} inst` : '';
      const audioLabel = au.signal_detected
        ? `Audio ${au.rms_db != null ? au.rms_db + 'dB' : 'OK'}${au.is_dynamic ? ' • Dyn' : ' • Flat'}${au.mute_tested ? (au.mute_verified ? ' • Mute ✓' : ' • Mute ✗') : ''}`
        : 'Audio Silent';
      v3StripHtml = `<div class="v3-strip">
        <span class="badge ${chk.zero_cdn ? 'b-ok' : 'b-err'}">${chk.zero_cdn ? 'Zero-CDN ✓' : 'CDN Violation'}</span>
        <span class="badge ${chk.webgl2 ? 'b-ok' : 'b-err'}">WebGL2 • ${wg.fps_measured ?? 0} FPS • ${wg.draw_calls_per_frame ?? 0} draws${instTag}</span>
        <span class="badge ${chk.audio_signal ? (chk.audio_mute ? 'b-ok' : 'b-warn') : 'b-err'}">${escHtml(audioLabel)}</span>
        <span class="badge ${chk.orbit_responsive ? 'b-ok' : 'b-warn'}">Orbit ${ob.drag_diff_pct != null ? ob.drag_diff_pct + '%' : '—'}</span>
        <span class="badge ${chk.resize_ok ? 'b-ok' : 'b-warn'}">Resize ${chk.resize_ok ? '✓' : '✗'}</span>
        <button class="badge b-audit" data-audit-detail="${mi}" data-tk="${activeTurnKey}">v3 Audit${wCount ? ` (${wCount} warn)` : ''}</button>
      </div>`;
    }

    const canLive = !!(activeTurn?.html_ref || activeTurn?.html_inline);
    let votesStripHtml = '';
    if (selectedJudge === 'average' && taskVotes.length > 1) {
      votesStripHtml = `<div class="votes-strip">` + taskVotes.map(v =>
        `<button class="vote-chip" data-judge-detail="${mi}" title="${escHtml(v.judgeModel)} — click for full breakdown">
          <span class="vote-chip-name">${escHtml(shortJudgeLabel(v.judgeModel))}</span>
          <span class="score-num">${Number(v.vote.weighted_score ?? 0).toFixed(2)}</span>
        </button>`
      ).join('') + `</div>`;
    }

    let rubricHtml = '';
    if (taskScoreObj?.axes) {
      rubricHtml = `<div class="rubric-bar">` + cfg.axes.map(ax => {
        const axVal = taskScoreObj.axes[ax.key];
        const axTip = selectedJudge === 'average' && taskVotes.length > 1
          ? taskVotes
              .filter(v => v.vote.axes?.[ax.key] != null)
              .map(v => `${shortJudgeLabel(v.judgeModel)}: ${Number(v.vote.axes[ax.key]).toFixed(1)}`)
              .join(' • ')
          : '';
        return `<div class="axis-chip" ${axTip ? `title="${escHtml(axTip)}"` : ''}><span>${ax.label}</span><span class="score-num">${axVal != null ? Number(axVal).toFixed(selectedJudge === 'average' && taskVotes.length > 1 ? 2 : 1) : '—'}</span></div>`;
      }).join('') + `</div>`;
    }

    let scoreBadgeHtml = `<span style="font-size:12px;color:var(--muted)">Unjudged</span>`;
    if (score !== null) {
      if (selectedJudge === 'average') {
        const vc = taskScoreObj?.vote_count ?? taskVotes.length;
        const spreadHtml = vc > 1 && taskScoreObj?.score_std != null
          ? `<span class="score-spread">±${Number(taskScoreObj.score_std).toFixed(2)}</span>` : '';
        scoreBadgeHtml = `<span class="score-num">${vc > 1 ? 'Avg' : 'VLM'}: ${Number(score).toFixed(2)} / 10${spreadHtml}</span>` +
          `<button class="badge b-votes" data-judge-detail="${mi}" title="Click to view judge breakdown">${vc} vote${vc === 1 ? '' : 's'}</button>`;
      } else {
        scoreBadgeHtml = `<span class="score-num">${escHtml(shortJudgeLabel(JUDGE_LABEL_MAP[selectedJudge] || selectedJudge))}: ${Number(score).toFixed(2)} / 10</span>` +
          `<button class="badge b-votes" data-judge-detail="${mi}" title="Click to view judge notes">Details</button>`;
      }
    }

    html += `<div class="model-card">
      <div class="model-head">
        <div class="model-title">
          ${score !== null ? `<span class="badge b-rank">#${mi + 1}</span>` : ''}
          <h2>${escHtml(m.name)}</h2>
          <span class="badge b-mode">${escHtml(m.mode)}</span>
          <span class="badge ${errs === 0 ? 'b-ok' : 'b-err'}">${errs === 0 ? '0 JS/WebGL errors' : errs + ' error(s)'}</span>
          ${scoreBadgeHtml}
        </div>
        <div style="display:flex;gap:8px;align-items:center">
          ${canLive ? `<button class="btn btn-primary" data-live="${mi}" data-tk="${activeTurnKey}">Launch Live Scene</button>` : ''}
        </div>
      </div>
      <div class="frames-grid${hasOrbit ? ' has-orbit' : ''}">${framesHtml}</div>
      ${v3StripHtml}
      ${votesStripHtml}
      ${rubricHtml}
    </div>`;
  });

  app.innerHTML = html;
  bindTaskPills();
  bindJudgeBar();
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
  app.querySelectorAll('[data-judge-detail]').forEach(el => {
    el.onclick = () => {
      const m = modelsWithTask[Number(el.dataset.judgeDetail)];
      if (m) openJudgeModal(m, currentTask);
    };
  });
  app.querySelectorAll('[data-audit-detail]').forEach(el => {
    el.onclick = () => {
      const m = modelsWithTask[Number(el.dataset.auditDetail)];
      const tk = el.dataset.tk;
      if (m) openAuditModal(m, cfg, tk, m.tasks[currentTask][tk]);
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
    const liveTurns = ['1', '2', '3'].filter(tk => {
      const td = tObj[tk];
      return !!(td && (td.html_ref || td.html_inline));
    });
    if (!liveTurns.length) return;
    const sc = getTaskScore(m, currentTask);
    const scTag = sc !== null ? ` [${sc.toFixed(2)}]` : '';
    options.push({
      slug: m.slug,
      name: m.name,
      rank: idx + 1,
      scTag,
      liveTurns,
      turns: tObj,
    });
  });

  const resolveTurnKey = (opt, desiredTurn) => {
    if (desiredTurn && opt.liveTurns.includes(desiredTurn)) return desiredTurn;
    if (opt.liveTurns.includes(splitTurn)) return splitTurn;
    return opt.liveTurns[opt.liveTurns.length - 1];
  };
  const paneLabel = (opt, tk) => `#${opt.rank} ${opt.name} (Turn ${tk})${opt.scTag}`;
  const modelOptionLabel = (opt) => `#${opt.rank} ${opt.name}${opt.scTag}`;

  const countPills = [2, 3, 4].map(n =>
    `<button class="pill ${splitCount === n ? 'active' : ''}" data-split-count="${n}">${n} Panes</button>`
  ).join('');

  const availableTaskTurns = ['1', '2', '3'].filter(tk => options.some(o => o.liveTurns.includes(tk)));
  const toolbarTurnList = availableTaskTurns.length ? availableTaskTurns : ['1', '2', '3'];

  if (!options.length) {
    const turnPills = toolbarTurnList.map(tv =>
      `<button class="pill ${splitTurn === tv ? 'active' : ''}" data-split-turn="${tv}">Turn ${tv}</button>`
    ).join('');
    app.innerHTML = `<div class="toolbar">${renderTaskPills()}<div class="pill-group">${turnPills}</div><div class="pill-group">${countPills}</div></div><div class="card empty">No live HTML builds available for <strong>${cfg.title}</strong>.</div>`;
    bindTaskPills();
    app.querySelectorAll('[data-split-turn]').forEach(el => {
      el.onclick = () => {
        splitTurn = el.dataset.splitTurn;
        splitSlotTurns = [];
        renderSplit();
      };
    });
    app.querySelectorAll('[data-split-count]').forEach(el => {
      el.onclick = () => {
        splitCount = Number(el.dataset.splitCount);
        if (splitSlots.length > splitCount) splitSlots = splitSlots.slice(0, splitCount);
        if (splitSlotTurns.length > splitCount) splitSlotTurns = splitSlotTurns.slice(0, splitCount);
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

  const resolvedTurns = resolved.map((opt, i) => resolveTurnKey(opt, splitSlotTurns[i]));
  const uniformTurn = resolvedTurns.every(tk => tk === resolvedTurns[0]) ? resolvedTurns[0] : null;
  const turnPills = toolbarTurnList.map(tv =>
    `<button class="pill ${uniformTurn === tv ? 'active' : ''}" data-split-turn="${tv}" title="Set all panes to Turn ${tv}">Turn ${tv}</button>`
  ).join('');

  const slotName = (i) => splitCount === 2 ? (i === 0 ? 'Left' : 'Right') : `Pane ${i + 1}`;
  const optHtml = (selSlug) => options.map(o =>
    `<option value="${escHtml(o.slug)}" ${o.slug === selSlug ? 'selected' : ''}>${escHtml(modelOptionLabel(o))}</option>`
  ).join('');
  const turnOptHtml = (opt, selTurn) => opt.liveTurns.map(tk =>
    `<option value="${escHtml(tk)}" ${tk === selTurn ? 'selected' : ''}>Turn ${escHtml(tk)}</option>`
  ).join('');

  const selectorsHtml = resolved.map((opt, i) => `
    <div class="split-slot">
      <label for="splitSel-${i}">${slotName(i)}:</label>
      <select id="splitSel-${i}" data-slot="${i}">${optHtml(opt.slug)}</select>
      <select id="splitTurnSel-${i}" class="turn-select" data-turn-slot="${i}" title="Turn for ${slotName(i)}">${turnOptHtml(opt, resolvedTurns[i])}</select>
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
          <span id="paneTitle-${i}">${escHtml(paneLabel(opt, resolvedTurns[i]))}</span>
          <div class="live-pane-head-actions">${fallbackBadge}${removeBtn}</div>
        </div>
        <div id="mount-${i}"></div>
      </div>`;
  }).join('');

  app.innerHTML = `
    <div class="toolbar">${renderTaskPills()}<div class="pill-group">${turnPills}</div><div class="pill-group">${countPills}</div></div>
    <div class="split-bar">${selectorsHtml}${addBtnHtml}</div>
    <div class="split-frames ${splitCount > 2 ? 'quad' : ''}">${panesHtml}</div>`;

  bindTaskPills();

  const syncToolbarTurnPills = () => {
    const activeTurns = [];
    for (let i = 0; i < splitCount; i++) {
      const tSel = document.getElementById(`splitTurnSel-${i}`);
      if (tSel) activeTurns.push(tSel.value);
    }
    const allSame = activeTurns.length && activeTurns.every(tk => tk === activeTurns[0]) ? activeTurns[0] : null;
    app.querySelectorAll('[data-split-turn]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.splitTurn === allSame);
    });
  };

  const mountPane = (idx, opt, tk) => {
    const container = document.getElementById(`mount-${idx}`);
    const turnObj = opt?.turns?.[tk];
    if (!container || !turnObj) return;
    container.innerHTML = '';
    const f = document.createElement('iframe');
    f.setAttribute('sandbox', 'allow-scripts allow-same-origin');
    if (turnObj.html_inline) f.srcdoc = turnObj.html_inline;
    else f.src = turnObj.html_ref;
    container.appendChild(f);
  };

  resolved.forEach((opt, i) => mountPane(i, opt, resolvedTurns[i]));

  app.querySelectorAll('[data-split-turn]').forEach(el => {
    el.onclick = () => {
      splitTurn = el.dataset.splitTurn;
      splitSlotTurns = [];
      renderSplit();
    };
  });

  app.querySelectorAll('[data-split-count]').forEach(el => {
    el.onclick = () => {
      splitCount = Number(el.dataset.splitCount);
      if (splitSlots.length > splitCount) splitSlots = splitSlots.slice(0, splitCount);
      if (splitSlotTurns.length > splitCount) splitSlotTurns = splitSlotTurns.slice(0, splitCount);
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
        splitSlotTurns.splice(idx, 1);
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
        const tk = resolveTurnKey(opt, splitSlotTurns[idx]);
        const tSel = document.getElementById(`splitTurnSel-${idx}`);
        if (tSel) tSel.innerHTML = turnOptHtml(opt, tk);
        const titleEl = document.getElementById(`paneTitle-${idx}`);
        if (titleEl) titleEl.textContent = paneLabel(opt, tk);
        const fbEl = document.getElementById(`paneFallback-${idx}`);
        if (fbEl) fbEl.remove();
        syncToolbarTurnPills();
        mountPane(idx, opt, tk);
      }
    };
  });

  app.querySelectorAll('select[data-turn-slot]').forEach(sel => {
    sel.onchange = (e) => {
      const idx = Number(sel.dataset.turnSlot);
      const nextTurn = e.target.value;
      splitSlotTurns[idx] = nextTurn;
      const mSel = document.getElementById(`splitSel-${idx}`);
      const opt = options.find(o => o.slug === (mSel ? mSel.value : splitSlots[idx]));
      if (opt) {
        const tk = resolveTurnKey(opt, nextTurn);
        const titleEl = document.getElementById(`paneTitle-${idx}`);
        if (titleEl) titleEl.textContent = paneLabel(opt, tk);
        syncToolbarTurnPills();
        mountPane(idx, opt, tk);
      }
    };
  });
}

function setLeaderboardSort(key) {
  const defaultDir = (key === 'model' || key === 'mode' || key === 'errors') ? 'asc' : 'desc';
  if (leaderboardSort.key === key) {
    leaderboardSort.dir = leaderboardSort.dir === 'desc' ? 'asc' : 'desc';
  } else {
    leaderboardSort = { key, dir: defaultDir };
  }
  renderLeaderboard();
}

function renderLeaderboard() {
  const taskKeys = Object.keys(DATA.tasks);
  if (leaderboardSort.key.startsWith('task:')) {
    const tk = leaderboardSort.key.slice(5);
    if (!taskKeys.includes(tk)) leaderboardSort = { key: 'overall', dir: 'desc' };
  }

  const rows = DATA.models.map(m => {
    const scoreMap = {};
    const scoreObjs = {};
    const scores = taskKeys.map(k => {
      const obj = getTaskScoreObj(m, k);
      scoreObjs[k] = obj;
      const sc = obj?.weighted_score ?? null;
      scoreMap[k] = sc;
      return sc;
    });
    const vals = scores.filter(v => v !== null);
    const avg = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
    const voteStats = getModelVoteStats(m);
    const errs = taskKeys.map(k => m.tasks[k]?.[getLatestTurnKey(m.tasks[k])]?.error_count ?? null);
    const errNums = errs.filter(v => typeof v === 'number');
    const errTotal = errNums.length ? errNums.reduce((a, b) => a + b, 0) : null;
    return { m, scores, scoreMap, scoreObjs, avg, voteStats, errs, errTotal };
  });

  const { key, dir } = leaderboardSort;
  const mult = dir === 'asc' ? 1 : -1;
  rows.sort((a, b) => {
    let cmp = 0;
    if (key === 'model') {
      cmp = a.m.name.localeCompare(b.m.name) * mult;
    } else if (key === 'mode') {
      cmp = a.m.mode.localeCompare(b.m.mode) * mult;
    } else if (key === 'votes') {
      cmp = (a.voteStats.totalVotes - b.voteStats.totalVotes) * mult;
    } else {
      const av = key === 'overall' ? a.avg
        : key === 'errors' ? a.errTotal
        : a.scoreMap[key.slice(5)];
      const bv = key === 'overall' ? b.avg
        : key === 'errors' ? b.errTotal
        : b.scoreMap[key.slice(5)];
      if (av === null && bv === null) cmp = 0;
      else if (av === null) return 1; // unjudged/missing always sink to bottom
      else if (bv === null) return -1;
      else cmp = (av - bv) * mult;
    }
    if (cmp !== 0) return cmp;
    if (a.avg !== b.avg) {
      if (a.avg === null) return 1;
      if (b.avg === null) return -1;
      return b.avg - a.avg;
    }
    return a.m.name.localeCompare(b.m.name);
  });

  const renderSortTh = (sortKey, label) => {
    const active = key === sortKey;
    const arrow = active ? (dir === 'desc' ? '▼' : '▲') : '↕';
    const aria = active ? (dir === 'desc' ? 'descending' : 'ascending') : 'none';
    return `<th class="sortable ${active ? 'sort-active' : ''}" data-sort="${escHtml(sortKey)}" aria-sort="${aria}" title="Sort by ${escHtml(label)}">${escHtml(label)}<span class="sort-arrow">${arrow}</span></th>`;
  };

  const quickPills = [
    { sortKey: 'overall', label: 'Overall' },
    ...taskKeys.map(k => ({ sortKey: `task:${k}`, label: DATA.tasks[k].short })),
  ].map(p => {
    const active = key === p.sortKey;
    const arrow = active ? (dir === 'desc' ? ' ▼' : ' ▲') : '';
    return `<button class="pill ${active ? 'active' : ''}" data-sort="${escHtml(p.sortKey)}">${escHtml(p.label)}${arrow}</button>`;
  }).join('');

  const taskHeaders = taskKeys.map(k => renderSortTh(`task:${k}`, DATA.tasks[k].short)).join('');
  const errHeader = `Final Turn Errors (${taskKeys.map(k => k.slice(0, 3).toUpperCase()).join(' / ')})`;
  const overallLabel = selectedJudge === 'average' && ALL_JUDGES.length > 1 ? 'Overall Avg' : 'Overall';
  const votesLabel = selectedJudge === 'average' ? 'Votes/Task' : 'Tasks Scored';

  app.innerHTML = `${renderJudgeBar()}<div class="toolbar">
    <div class="pill-group">
      <span style="font-size:12px;color:var(--muted);margin-right:4px">Sort by:</span>
      ${quickPills}
    </div>
    <span style="font-size:11.5px;color:var(--muted)">Click column headers to sort • Click any score for judge breakdown</span>
  </div>
  <div class="card"><table>
    <thead><tr>
      <th>#</th>
      ${renderSortTh('model', 'Model')}
      ${renderSortTh('mode', 'Mode')}
      ${taskHeaders}
      ${renderSortTh('overall', overallLabel)}
      ${renderSortTh('votes', votesLabel)}
      ${renderSortTh('errors', errHeader)}
    </tr></thead>
    <tbody>${rows.map((r, i) => `<tr>
      <td>${i + 1}</td>
      <td class="${key === 'model' ? 'sort-active' : ''}"><strong>${escHtml(r.m.name)}</strong></td>
      <td class="${key === 'mode' ? 'sort-active' : ''}"><span class="badge b-mode">${escHtml(r.m.mode)}</span></td>
      ${taskKeys.map((k, idx) => {
        const s = r.scores[idx];
        const obj = r.scoreObjs[k];
        if (s === null) {
          return `<td class="score-num ${key === `task:${k}` ? 'sort-active' : ''}">—</td>`;
        }
        const votes = getTaskVotes(r.m, k);
        const tip = votes.map(v => `${shortJudgeLabel(v.judgeModel)}: ${Number(v.vote.weighted_score ?? 0).toFixed(2)}`).join(' • ');
        const sub = selectedJudge === 'average' && (obj?.vote_count || 0) > 1
          ? `<span class="score-sub">${obj.vote_count}v ±${Number(obj.score_std ?? 0).toFixed(2)}</span>`
          : '';
        return `<td class="score-num score-cell-btn ${key === `task:${k}` ? 'sort-active' : ''}" data-lb-row="${i}" data-lb-task="${escHtml(k)}" title="${escHtml(tip)}">${Number(s).toFixed(2)}${sub}</td>`;
      }).join('')}
      <td class="score-num ${r.avg !== null ? 'score-cell-btn' : ''} ${key === 'overall' ? 'sort-active' : ''}" ${r.avg !== null ? `data-lb-row="${i}" data-lb-task="" title="Click for full judge breakdown"` : ''}>${r.avg !== null ? r.avg.toFixed(2) + ' / 10' : 'Unjudged'}</td>
      <td class="${key === 'votes' ? 'sort-active' : ''}">
        ${r.voteStats.totalVotes > 0
          ? `<button class="badge b-votes" data-lb-row="${i}" data-lb-task="" title="${r.voteStats.totalVotes} total task vote(s) — click for breakdown">${escHtml(r.voteStats.label)}</button>`
          : `<span style="color:var(--muted)">—</span>`}
      </td>
      <td class="${key === 'errors' ? 'sort-active' : ''}">${r.errs.map(e => e === null ? '-' : e).join(' / ')}</td>
    </tr>`).join('')}</tbody>
  </table></div>`;

  app.querySelectorAll('[data-sort]').forEach(el => {
    el.onclick = () => setLeaderboardSort(el.dataset.sort);
  });
  app.querySelectorAll('[data-lb-row]').forEach(el => {
    el.onclick = () => {
      const r = rows[Number(el.dataset.lbRow)];
      if (r) openJudgeModal(r.m, el.dataset.lbTask || null);
    };
  });
  bindJudgeBar();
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

    p_cap = sub.add_parser("capture", help="Render & capture screenshots + console + Harness v3 live telemetry for a turn")
    p_cap.add_argument("--model", required=True, help="Model slug (e.g., claude-opus-4-6)")
    p_cap.add_argument("--task", required=True, choices=list(TASKS.keys()))
    p_cap.add_argument("--turn", required=True, type=int, choices=[1, 2, 3])
    p_cap.add_argument("--html", help="Optional path to index.html (copied into turn folder)")
    p_cap.add_argument("--fast", action="store_true", help="Skip Harness v3 runtime audit (orbit/resize/audio/WebGL probes)")
    p_cap.set_defaults(func=cmd_capture)

    p_aud = sub.add_parser("audit", help="Run Harness v3 verification & adversarial orbit capture on existing builds")
    p_aud.add_argument("--models", default="", help="Optional comma-separated model slugs (default: all in results/)")
    p_aud.add_argument("--tasks", default="spiderverse,pagoda,orrery", help="Comma-separated tasks")
    p_aud.add_argument("--turn", type=int, choices=[1, 2, 3], default=None, help="Specific turn to audit (default: latest turn)")
    p_aud.add_argument("--recapture", action="store_true", help="Also overwrite the 3 canonical screenshots")
    p_aud.set_defaults(func=cmd_audit)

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

    p_judge = sub.add_parser("judge", help="Score models using one or more blinded OpenAI-compatible VLM judges")
    p_judge.add_argument("--base-url", default="", help="OpenAI-compatible vision API base URL (optional if set per judge in --judges-config)")
    p_judge.add_argument("--api-key", default=os.environ.get("OPENAI_API_KEY", ""), help="API key (or OPENAI_API_KEY env)")
    p_judge.add_argument(
        "--judge-model",
        "--judge-models",
        dest="judge_model",
        action="append",
        help="Vision model ID(s) to act as judge (comma-separated or repeatable for multi-judge panels)",
    )
    p_judge.add_argument("--judge-id", default="", help="Optional custom judge slug when running a single --judge-model")
    p_judge.add_argument(
        "--judges-config",
        help="Optional JSON file listing multiple judges with separate models/endpoints/API keys",
    )
    p_judge.add_argument("--models", default="", help="Optional comma-separated model slugs (default: all in results/)")
    p_judge.add_argument("--tasks", default="spiderverse,pagoda,orrery", help="Comma-separated tasks")
    p_judge.add_argument("--overwrite", action="store_true", help="Re-judge even if a judge has already voted on a model/task")
    p_judge.add_argument("--temperature", type=float, default=0.1)
    p_judge.add_argument("--max-tokens", type=int, default=1500)
    p_judge.set_defaults(func=cmd_judge)

    p_vote = sub.add_parser("vote", help="Add, list, remove, or recompute multi-judge votes (for agent or external judges)")
    vote_sub = p_vote.add_subparsers(dest="vote_cmd", required=True)

    p_vadd = vote_sub.add_parser("add", help="Record a judge's vote for a model/task and recompute panel average")
    p_vadd.add_argument("--model", required=True, help="Model slug under results/")
    p_vadd.add_argument("--task", required=True, choices=list(TASKS.keys()))
    p_vadd.add_argument("--judge-model", required=True, help="Human-readable judge model name (e.g. 'Claude Opus 4.6')")
    p_vadd.add_argument("--judge-id", default="", help="Optional stable judge slug (defaults to slugified --judge-model)")
    p_vadd.add_argument("--file", help="Path to JSON file with vote payload (or '-' for stdin)")
    p_vadd.add_argument("--json", help="Inline JSON string with vote payload")
    p_vadd.add_argument("--axes", help="Optional comma-separated axis=score pairs (e.g. shader_npr=9.0,spatial_craft=8.5,...)")
    p_vadd.add_argument("--strength", action="append", help="Optional strength note (repeatable)")
    p_vadd.add_argument("--weakness", action="append", help="Optional weakness note (repeatable)")
    p_vadd.add_argument("--notes", help="Optional self_correction_notes text")
    p_vadd.add_argument("--blind-id", help="Optional blind evaluation ID (e.g. SV-01)")
    p_vadd.set_defaults(func=cmd_vote)

    p_vlist = vote_sub.add_parser("list", help="Show per-judge votes and computed averages")
    p_vlist.add_argument("--model", default="", help="Optional model slug filter")
    p_vlist.add_argument("--task", choices=list(TASKS.keys()), help="Optional task filter")
    p_vlist.set_defaults(func=cmd_vote)

    p_vrem = vote_sub.add_parser("remove", help="Remove votes from a specific judge and recompute averages")
    p_vrem.add_argument("--judge-id", required=True, help="Judge slug or name to remove")
    p_vrem.add_argument("--model", default="", help="Optional model slug (default: all models)")
    p_vrem.add_argument("--task", choices=list(TASKS.keys()), help="Optional task (default: all tasks)")
    p_vrem.set_defaults(func=cmd_vote)

    p_vrecomp = vote_sub.add_parser("recompute", help="Normalize scores.json & merge any judges/*.json drop-ins")
    p_vrecomp.add_argument("--model", default="", help="Optional model slug (default: all models)")
    p_vrecomp.set_defaults(func=cmd_vote)

    p_gal = sub.add_parser("gallery", help="Generate static interactive comparison gallery HTML")
    p_gal.add_argument("--out", help="Output HTML path (default: gallery/index.html)")
    p_gal.add_argument("--standalone", action="store_true", help="Embed images & final-turn HTML inline into a single portable file")
    p_gal.set_defaults(func=cmd_gallery)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
