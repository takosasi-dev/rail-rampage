# tools/art/render.py が描き出した PNG を assets/art/ に置く(README の見出しは docs/hero.png、アイコンは assets/art/icon.png)。
# 使い方: python tools/art/pack.py <render.py の出力フォルダ> [--hero <blendkit の hero.py>]
#   trolley-<車両>-<塗装>・標的・rail → そのまま(ゲームの 2 倍の大きさ)
#   panel → 面の明るさを奥の壁の元の色(Palette.WALL_STOPS の真ん中)にそろえる(窓・方眼・印の見え方を変えないため)
#   --hero を付けると、promo-hero.png / promo-icon.png から hero.py で見出しとアイコンを組む(字体は hero.py の側にある)
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "assets" / "art"
IDS = ("standard", "heavy", "light", "blast", "prototype")
TARGETS = ("crate", "barrel", "dummy", "drum", "wall", "brick_piece")
WALL_MID = "#D2CCC0"  # Palette.WALL_STOPS[1]
HAZARD = "#F2C230"  # Palette.HAZARD


def lum(im):
    px = [p for p in im.convert("RGBA").getdata() if p[3] > 200]
    return sum(0.2126 * p[0] + 0.7152 * p[1] + 0.0722 * p[2] for p in px) / max(len(px), 1)


def hexlum(h):
    r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def save(im, name):
    p = OUT / f"{name}.png"
    im.save(p, optimize=True)
    print(name, im.size, p.stat().st_size, "lum", round(lum(im), 1))


def main():
    src = Path(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    names = [f"trolley-{i}-{k}" for i in IDS for k in range(5)] + list(TARGETS) + ["rail"]
    for n in names:
        save(Image.open(src / f"{n}.png").convert("RGBA"), n)
    panel = Image.open(src / "panel.png").convert("RGB")
    k = hexlum(WALL_MID) / lum(panel)
    save(panel.point(lambda v: min(255, round(v * k))), "panel")
    if "--hero" in sys.argv:
        hero = sys.argv[sys.argv.index("--hero") + 1]
        py = sys.executable
        subprocess.run([py, hero, "hero", str(src / "promo-hero.png"), str(ROOT / "docs" / "hero.png"), "--title", "Rail",
                        "--title2", "Rampage", "--tag", "分岐を切り替えて、壊して、突き破る",
                        "--sub", "ブラウザで遊べる 1 ボタンの破壊ゲーム", "--accent", HAZARD, "--bg", "#3a3833,#121110"], check=True)
        subprocess.run([py, hero, "icon", str(src / "promo-icon.png"), str(OUT / "icon.png"), "--accent", HAZARD,
                        "--bg", "#3a3833,#121110", "--size", "256"], check=True)
        print("hero", (ROOT / "docs" / "hero.png").stat().st_size, "icon", (OUT / "icon.png").stat().st_size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
