"""Generate OpenTransfer PNG, macOS .icns, and Windows .ico assets matching packaging/icon.svg."""

from __future__ import annotations

import shutil
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SVG_PATH = ROOT / "packaging" / "icon.svg"


def _vertical_gradient(
    size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]
) -> Image.Image:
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


def _horizontal_gradient(
    size: int, left: tuple[int, int, int], right: tuple[int, int, int]
) -> Image.Image:
    grad = Image.new("RGBA", (size, size))
    px = grad.load()
    for x in range(size):
        t = x / max(size - 1, 1)
        r = int(left[0] + (right[0] - left[0]) * t)
        g = int(left[1] + (right[1] - left[1]) * t)
        b = int(left[2] + (right[2] - left[2]) * t)
        for y in range(size):
            px[x, y] = (r, g, b, 255)
    return grad


def render_master_png_1024(out_png: Path) -> None:
    """Render a crisp 2x-supersampled transparent 1024x1024 RGBA icon matching packaging/icon.svg."""
    S = 2048  # 2x supersampling
    k = 2

    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # 1. Subtle tilted back card (Live Photo pair cue)
    back_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(back_layer, "RGBA").rounded_rectangle(
        [148 * k, 64 * k, 876 * k, 624 * k],
        radius=68 * k,
        fill=(203, 213, 225, 255),
        outline=(100, 116, 139, 255),
        width=18 * k,
    )
    back_layer = back_layer.rotate(4, resample=Image.Resampling.BICUBIC, center=(512 * k, 344 * k))
    canvas.alpha_composite(back_layer)

    # 2. Main white image placeholder frame with crisp dark-slate border
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rounded_rectangle(
        [112 * k, 92 * k, 912 * k, 700 * k],
        radius=72 * k,
        fill=(255, 255, 255, 255),
        outline=(30, 41, 59, 255),
        width=28 * k,
    )

    # 3. Inner photo sky + sun + mountains clipped to inner rounded rect
    inner_layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sky_grad = _vertical_gradient(S, (239, 246, 255), (219, 234, 254))
    inner_mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(inner_mask).rounded_rectangle(
        [156 * k, 136 * k, 868 * k, 656 * k], radius=44 * k, fill=255
    )
    inner_layer.paste(sky_grad, (0, 0), inner_mask)

    art = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ad = ImageDraw.Draw(art, "RGBA")
    # Sun
    ad.ellipse([272 * k, 220 * k, 384 * k, 332 * k], fill=(96, 165, 250, 255))
    # Back peak
    ad.polygon(
        [
            (510 * k, 656 * k),
            (688 * k, 432 * k),
            (880 * k, 620 * k),
            (880 * k, 666 * k),
        ],
        fill=(37, 99, 235, 255),
    )
    # Front peak
    ad.polygon(
        [
            (146 * k, 600 * k),
            (408 * k, 364 * k),
            (668 * k, 656 * k),
            (146 * k, 656 * k),
        ],
        fill=(29, 78, 216, 255),
    )
    inner_layer.paste(art, (0, 0), inner_mask)
    canvas.alpha_composite(inner_layer)

    # 4. Bold blue transfer arrow directly under the image placeholder
    arrow_mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(arrow_mask)
    stroke = 68 * k
    half = stroke // 2

    def rounded_segment(p1: tuple[int, int], p2: tuple[int, int]) -> None:
        md.line([p1, p2], fill=255, width=stroke)
        for px_, py_ in (p1, p2):
            md.ellipse([px_ - half, py_ - half, px_ + half, py_ + half], fill=255)

    rounded_segment((236 * k, 856 * k), (764 * k, 856 * k))
    rounded_segment((644 * k, 752 * k), (776 * k, 856 * k))
    rounded_segment((776 * k, 856 * k), (644 * k, 960 * k))

    arrow_grad = _horizontal_gradient(S, (59, 130, 246), (29, 78, 216))
    canvas.paste(arrow_grad, (0, 0), arrow_mask)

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
