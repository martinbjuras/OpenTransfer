"""Generate OpenTransfer PNG, macOS .icns, and Windows .ico assets matching packaging/icon.svg."""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SVG_PATH = ROOT / "packaging" / "icon.svg"


def _vertical_gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    grad = Image.new("RGBA", (size, size))
    px = grad.load()
    for y in range(size):
        t = y / max(size - 1, 1)
        r = int(top[0] + (bottom[0] - top[0]) * t)
        g = int(top[1] + (bottom[1] - top[1]) * t)
        b = int(top[2] + (bottom[2] - top[2]) * t)
        for x in range(size):
            px[x, y] = (r, g, b, 255)
    return grad


def render_master_png_1024(out_png: Path) -> None:
    """Render a crisp 2x-supersampled 1024x1024 RGBA icon matching packaging/icon.svg."""
    S = 2048  # 2x supersampling for razor-sharp edges
    k = 2  # scale factor from 1024 coordinate space

    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # 1. Squircle background with subtle dark-slate gradient
    bg_grad = _vertical_gradient(S, (26, 36, 56), (15, 23, 42))
    bg_mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(bg_mask).rounded_rectangle(
        [32 * k, 32 * k, 992 * k, 992 * k], radius=224 * k, fill=255
    )
    canvas.paste(bg_grad, (0, 0), bg_mask)

    # 2. Subtle tilted back card (Live Photo pair cue)
    back_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(back_layer).rounded_rectangle(
        [216 * k, 180 * k, 736 * k, 620 * k],
        radius=56 * k,
        fill=(255, 255, 255, 42),
    )
    back_layer = back_layer.rotate(5, resample=Image.Resampling.BICUBIC, center=(476 * k, 400 * k))
    canvas.alpha_composite(back_layer)

    # 3. Main white photo card
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rounded_rectangle(
        [196 * k, 216 * k, 756 * k, 688 * k],
        radius=56 * k,
        fill=(255, 255, 255, 255),
    )

    # Inner photo sky gradient + mountains clipped cleanly to inner rounded rect
    inner_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sky_grad = _vertical_gradient(S, (239, 246, 255), (219, 234, 254))
    inner_mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(inner_mask).rounded_rectangle(
        [236 * k, 256 * k, 716 * k, 648 * k], radius=34 * k, fill=255
    )
    inner_layer.paste(sky_grad, (0, 0), inner_mask)

    # Sun + mountains drawn onto inner_art then clipped by inner_mask
    art = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ad = ImageDraw.Draw(art, "RGBA")
    # Sun
    ad.ellipse([310 * k, 322 * k, 394 * k, 406 * k], fill=(96, 165, 250, 255))
    # Back peak (brighter cobalt)
    ad.polygon(
        [
            (460 * k, 648 * k),
            (612 * k, 466 * k),
            (736 * k, 600 * k),
            (736 * k, 656 * k),
        ],
        fill=(37, 99, 235, 255),
    )
    # Front peak (deep cobalt)
    ad.polygon(
        [
            (226 * k, 600 * k),
            (406 * k, 424 * k),
            (598 * k, 648 * k),
            (226 * k, 648 * k),
        ],
        fill=(29, 78, 216, 255),
    )
    inner_layer.paste(art, (0, 0), inner_mask)
    canvas.alpha_composite(inner_layer)

    # 4. Transfer badge circle (bottom-right)
    draw = ImageDraw.Draw(canvas, "RGBA")
    cx, cy = 724 * k, 708 * k
    r_outer = 168 * k
    r_inner = 144 * k
    draw.ellipse([cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer], fill=(15, 23, 42, 255))

    badge_grad = _vertical_gradient(S, (59, 130, 246), (29, 78, 216))
    badge_mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(badge_mask).ellipse(
        [cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner], fill=255
    )
    canvas.paste(badge_grad, (0, 0), badge_mask)

    # 5. Crisp rounded-cap transfer arrow
    draw = ImageDraw.Draw(canvas, "RGBA")
    stroke = 34 * k
    half = stroke // 2

    def rounded_segment(p1: tuple[int, int], p2: tuple[int, int]) -> None:
        draw.line([p1, p2], fill=(255, 255, 255, 255), width=stroke)
        for px_, py_ in (p1, p2):
            draw.ellipse([px_ - half, py_ - half, px_ + half, py_ + half], fill=(255, 255, 255, 255))

    rounded_segment((664 * k, 708 * k), (780 * k, 708 * k))
    rounded_segment((734 * k, 656 * k), (786 * k, 708 * k))
    rounded_segment((786 * k, 708 * k), (734 * k, 760 * k))

    # Downscale 2x -> 1024x1024 with Lanczos for smooth anti-aliasing
    final = canvas.resize((1024, 1024), Image.Resampling.LANCZOS)
    final.save(out_png, format="PNG")


def build_all_icons() -> None:
    master_png = ROOT / "packaging" / "icon-1024.png"
    render_master_png_1024(master_png)

    with Image.open(master_png) as img:
        img = img.convert("RGBA")

        # 1. Windows .ico (multi-size)
        ico_path = ROOT / "packaging" / "icon.ico"
        img.save(
            ico_path,
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )

        # 2. Website & Web App favicons / touch icons
        docs_dir = ROOT / "docs"
        frontend_public = ROOT / "frontend" / "public"
        frontend_public.mkdir(parents=True, exist_ok=True)

        shutil.copy2(SVG_PATH, docs_dir / "favicon.svg")
        shutil.copy2(SVG_PATH, frontend_public / "favicon.svg")

        img.resize((64, 64), Image.Resampling.LANCZOS).save(docs_dir / "favicon.png")
        img.resize((180, 180), Image.Resampling.LANCZOS).save(docs_dir / "apple-touch-icon.png")
        img.resize((192, 192), Image.Resampling.LANCZOS).save(frontend_public / "icon-192.png")

        # 3. macOS .icns (native Pillow ICNS writer — works cross-platform)
        icns_path = ROOT / "packaging" / "icon.icns"
        img.save(icns_path, format="ICNS")

    print("Generated icons successfully:")
    for p in [
        ROOT / "packaging" / "icon.icns",
        ROOT / "packaging" / "icon.ico",
        ROOT / "packaging" / "icon-1024.png",
        ROOT / "docs" / "favicon.svg",
        ROOT / "docs" / "favicon.png",
        ROOT / "docs" / "apple-touch-icon.png",
        ROOT / "frontend" / "public" / "favicon.svg",
        ROOT / "frontend" / "public" / "icon-192.png",
    ]:
        print(f"  {p.relative_to(ROOT)} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    build_all_icons()
