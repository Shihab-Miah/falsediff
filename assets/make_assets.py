"""Generate human-crafted solid-color FalseDiff brand assets & animated terminal SVG."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)

HOME = Path("/data/user/0/ai.antigem/files/home")
F_INTER = HOME / ".gemini/config/skills/faceless-shorts/styles/deep-dive/example/fonts/Inter-Black.otf"
F_MONO = Path("/data/user/0/ai.antigem/files/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf")

# Flat solid spot-color editorial screenprint palette (zero neon gradients)
CREAM = (245, 241, 232)     # #F5F1E8
INK = (22, 24, 27)          # #16181B
CRIMSON = (214, 58, 46)     # #D63A2E (caught silent failure)
EMERALD = (31, 122, 92)     # #1F7A5C (fake green bar!)
SLATE = (52, 60, 70)        # #343C46


def build_logo() -> None:
    """512x512 solid-color Swiss screenprint icon: green diff bar sliced open by crimson slash."""
    S = 2048  # 4x supersample for razor-sharp edges
    img = Image.new("RGB", (S, S), CREAM)
    d = ImageDraw.Draw(img)

    # Outer generous margin (artwork sits cleanly inside center ~66% for Agensi 20px rounded-square crop)
    pad = 310
    card = (pad, pad, S - pad, S - pad)
    d.rounded_rectangle(card, radius=210, fill=INK)

    # Diff window header dots (minimal geometric)
    for i, col in enumerate([CRIMSON, (226, 168, 52), EMERALD]):
        cx = pad + 135 + i * 86
        cy = pad + 128
        d.ellipse((cx - 24, cy - 24, cx + 24, cy + 24), fill=col)

    # Divider line
    d.rectangle((pad + 96, pad + 210, S - pad - 96, pad + 228), fill=SLATE)

    # Three bold "passing green" diff bars on the left/top
    bar_x = pad + 120
    bar_r = 34
    bars = [
        (pad + 330, 860, EMERALD),
        (pad + 510, 1140, EMERALD),
        (pad + 690, 990, (44, 152, 114)),
        (pad + 870, 680, EMERALD),
        (pad + 1050, 1080, CRIMSON),
    ]
    for by, bw, col in bars:
        d.rounded_rectangle((bar_x, by, bar_x + bw, by + 98), radius=bar_r, fill=col)

    # Bold angled crimson inspection lens/slash revealing the hidden false-green bug
    slash_pts = [
        (1340, 560),
        (1505, 620),
        (1090, 1545),
        (925, 1485),
    ]
    # Cream cutout stroke around slash for authentic silkscreen knock-out separation
    d.polygon([(x - 28, y) for x, y in slash_pts[:1]] + [(x + 28, y) for x, y in slash_pts[1:2]] + [(x + 28, y) for x, y in slash_pts[2:3]] + [(x - 28, y) for x, y in slash_pts[3:]], fill=INK)
    d.polygon(slash_pts, fill=CRIMSON)

    # Crisp exclamation dot & stem mark on the lower-right green-mask trap
    d.ellipse((1340, 1290, 1495, 1445), fill=CREAM)
    d.ellipse((1374, 1324, 1461, 1411), fill=CRIMSON)

    logo_512 = img.resize((512, 512), Image.LANCZOS)
    logo_512.save(ASSETS / "logo.png", optimize=True)

    # Build Agensi rounded-square + circle crop verification preview
    prev = Image.new("RGB", (1160, 580), (232, 228, 220))
    pd = ImageDraw.Draw(prev)
    # 1. Square
    prev.paste(logo_512.resize((320, 320), Image.LANCZOS), (45, 140))
    # 2. Rounded square (20px scaled -> ~50px on 320)
    mask_rr = Image.new("L", (320, 320), 0)
    ImageDraw.Draw(mask_rr).rounded_rectangle((0, 0, 319, 319), radius=48, fill=255)
    prev.paste(logo_512.resize((320, 320), Image.LANCZOS), (420, 140), mask_rr)
    # 3. Circle avatar
    mask_c = Image.new("L", (320, 320), 0)
    ImageDraw.Draw(mask_c).ellipse((0, 0, 319, 319), fill=255)
    prev.paste(logo_512.resize((320, 320), Image.LANCZOS), (795, 140), mask_c)
    fm = ImageFont.truetype(str(F_MONO), 20)
    pd.text((132, 490), "Square 1:1", font=fm, fill=INK)
    pd.text((462, 490), "Agensi Rounded", font=fm, fill=INK)
    pd.text((878, 490), "Circle Crop", font=fm, fill=INK)
    prev.save(ASSETS / "crop_check_preview.png", optimize=True)


def build_hero_banner() -> None:
    """1280x360 editorial README header banner."""
    W, H = 1280, 360
    img = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(img)

    # Subtle architectural grid dots
    for gx in range(40, W, 48):
        for gy in range(36, H, 48):
            d.ellipse((gx - 1, gy - 1, gx + 1, gy + 1), fill=(42, 49, 60))

    # Left crimson accent bar
    d.rectangle((0, 0, 18, H), fill=CRIMSON)

    # Right decorative minimal diff-bar motif
    motifs = [
        (880, 74, 300, EMERALD),
        (880, 128, 220, EMERALD),
        (880, 182, 340, CRIMSON),
        (880, 236, 190, SLATE),
        (880, 290, 260, EMERALD),
    ]
    for x, y, w, col in motifs:
        d.rounded_rectangle((x, y, x + w, y + 32), radius=8, fill=col)
    # Angled slice across fake green lines
    d.polygon([(1120, 42), (1152, 54), (1035, 326), (1003, 314)], fill=CREAM)

    f_tag = ImageFont.truetype(str(F_MONO), 18)
    f_title = ImageFont.truetype(str(F_INTER), 88)
    f_sub = ImageFont.truetype(str(F_MONO), 22)

    d.rounded_rectangle((72, 58, 434, 96), radius=19, fill=(36, 44, 52), outline=EMERALD, width=2)
    d.text((92, 67), "ZERO-DEP PYTHON · MCP · SARIF", font=f_tag, fill=(88, 214, 168))

    d.text((68, 120), "FalseDiff", font=f_title, fill=CREAM)
    d.text((74, 228), "Catch silent AI failures before commit.", font=f_sub, fill=(214, 220, 228))
    d.text((74, 268), "Swallowed errors · Deleted guards · Fake mock tests · Scope drift", font=f_tag, fill=(145, 158, 174))

    img.save(ASSETS / "hero_banner.png", optimize=True)


def build_demo_svg() -> None:
    """Crisp animated SVG terminal demo using real verified FalseDiff v1.0.0 output."""
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="960" height="510" viewBox="0 0 960 510">
  <defs>
    <style>
      .bg { fill: #10141A; }
      .bar { fill: #1A2029; }
      .mono { font-family: 'JetBrains Mono', 'DejaVu Sans Mono', ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 14.5px; }
      .cmd { fill: #F5F1E8; font-weight: 700; }
      .dim { fill: #7D8B9D; }
      .crit { fill: #FF6B5E; font-weight: 700; }
      .high { fill: #F5A524; font-weight: 700; }
      .med { fill: #58C4FF; font-weight: 700; }
      .ok { fill: #34D399; font-weight: 700; }
      .rule { fill: #F5F1E8; font-weight: 700; }
      @keyframes reveal1 { 0%,8% { opacity: 0; } 12%,94% { opacity: 1; } 100% { opacity: 0; } }
      @keyframes reveal2 { 0%,18% { opacity: 0; } 22%,94% { opacity: 1; } 100% { opacity: 0; } }
      @keyframes reveal3 { 0%,30% { opacity: 0; } 34%,94% { opacity: 1; } 100% { opacity: 0; } }
      @keyframes reveal4 { 0%,42% { opacity: 0; } 46%,94% { opacity: 1; } 100% { opacity: 0; } }
      @keyframes reveal5 { 0%,54% { opacity: 0; } 58%,94% { opacity: 1; } 100% { opacity: 0; } }
      @keyframes reveal6 { 0%,66% { opacity: 0; } 70%,94% { opacity: 1; } 100% { opacity: 0; } }
      .l1 { animation: reveal1 9s infinite; }
      .l2 { animation: reveal2 9s infinite; }
      .l3 { animation: reveal3 9s infinite; }
      .l4 { animation: reveal4 9s infinite; }
      .l5 { animation: reveal5 9s infinite; }
      .l6 { animation: reveal6 9s infinite; }
    </style>
  </defs>
  <rect class="bg" x="0" y="0" width="960" height="510" rx="16" stroke="#2B3442" stroke-width="2"/>
  <rect class="bar" x="1" y="1" width="958" height="44" rx="15"/>
  <rect class="bar" x="1" y="24" width="958" height="21"/>
  <line x1="0" y1="45" x2="960" y2="45" stroke="#2B3442" stroke-width="1"/>
  <circle cx="28" cy="23" r="6.5" fill="#D63A2E"/>
  <circle cx="50" cy="23" r="6.5" fill="#E2A834"/>
  <circle cx="72" cy="23" r="6.5" fill="#1F7A5C"/>
  <text x="480" y="28" text-anchor="middle" class="mono dim">falsediff — pre-commit silent-failure audit</text>

  <text x="30" y="84" class="mono">
    <tspan class="ok">$</tspan>
    <tspan class="cmd"> falsediff scan --diff sample_pr.diff --allow "api/**"</tspan>
  </text>

  <g class="l1">
    <text x="30" y="118" class="mono rule">FalseDiff v1.0.0 — 9 silent-failure signal(s) found in 32.3 ms</text>
  </g>

  <g class="l2">
    <rect x="30" y="140" width="84" height="22" rx="4" fill="#D63A2E"/>
    <text x="72" y="156" text-anchor="middle" class="mono" style="fill:#FFFFFF;font-size:12px;font-weight:700;">CRITICAL</text>
    <text x="126" y="156" class="mono"><tspan class="rule">FD004</tspan><tspan class="cmd">  Auth guard removed without replacement</tspan></text>
    <text x="30" y="180" class="mono dim">  api/billing.py:17 (CWE-862)   |  - if not user: raise HTTPException(401)</text>
  </g>

  <g class="l3">
    <rect x="30" y="204" width="84" height="22" rx="4" fill="#D63A2E"/>
    <text x="72" y="220" text-anchor="middle" class="mono" style="fill:#FFFFFF;font-size:12px;font-weight:700;">CRITICAL</text>
    <text x="126" y="220" class="mono"><tspan class="rule">FD007</tspan><tspan class="cmd">  Broad exception swallowed around mutating I/O</tspan></text>
    <text x="30" y="244" class="mono dim">  api/billing.py:17 (CWE-755)   |  except Exception: return {"ok": True}</text>
  </g>

  <g class="l4">
    <rect x="30" y="268" width="84" height="22" rx="4" fill="#D63A2E"/>
    <text x="72" y="284" text-anchor="middle" class="mono" style="fill:#FFFFFF;font-size:12px;font-weight:700;">CRITICAL</text>
    <text x="126" y="284" class="mono"><tspan class="rule">FD003</tspan><tspan class="cmd">  Test assertions dropped (1 removed, 0 added)</tspan></text>
    <text x="30" y="308" class="mono dim">  tests/test_billing.py:2       |  - assert charge_customer(...) == 401   + assert True</text>
  </g>

  <g class="l5">
    <rect x="30" y="332" width="84" height="22" rx="4" fill="#4A320C" stroke="#F5A524" stroke-width="1"/>
    <text x="72" y="348" text-anchor="middle" class="mono high" style="font-size:12px;">HIGH</text>
    <text x="126" y="348" class="mono"><tspan class="rule">FD011</tspan><tspan class="cmd">  Shell/CI error masked with '|| true'</tspan></text>
    <text x="30" y="372" class="mono dim">  scripts/ci.sh:1 (CWE-252)     |  pytest -q || true</text>
    <rect x="30" y="388" width="84" height="22" rx="4" fill="#4A320C" stroke="#F5A524" stroke-width="1"/>
    <text x="72" y="404" text-anchor="middle" class="mono high" style="font-size:12px;">HIGH</text>
    <text x="126" y="404" class="mono"><tspan class="rule">FD012</tspan><tspan class="cmd">  Out-of-scope edits (3 files outside api/**)</tspan></text>
    <text x="30" y="428" class="mono dim">  scripts/ci.sh · src/sync.ts · tests/test_billing.py</text>
  </g>

  <g class="l6">
    <line x1="30" y1="450" x2="930" y2="450" stroke="#2B3442" stroke-width="1"/>
    <text x="30" y="480" class="mono">
      <tspan class="rule">Summary: </tspan>
      <tspan class="crit">3 critical</tspan><tspan class="dim">, </tspan>
      <tspan class="high">5 high</tspan><tspan class="dim">, </tspan>
      <tspan class="med">1 medium</tspan>
      <tspan class="dim">   ·   exit code </tspan><tspan class="crit">1</tspan>
      <tspan class="dim"> (commit blocked before PR)</tspan>
    </text>
  </g>
</svg>
"""
    (ASSETS / "demo.svg").write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    build_logo()
    build_hero_banner()
    build_demo_svg()
    for f in sorted(ASSETS.glob("*")):
        if f.suffix in {".png", ".svg"}:
            print(f"{f.name}: {f.stat().st_size:,} bytes")
