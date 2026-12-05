"""Ritar ikonen manuslabbet.ico (en uppslagen bok med ett litet personnätverk).
Kör: python scripts/ikoner.py
"""
import os

from PIL import Image, ImageDraw

ROT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 1024  # ritas stort och skalas ner

BAKGRUND = (138, 59, 18)      # samma rostbruna som på sidan
PAPPER = (247, 244, 238)
RYGG = (214, 204, 188)
BLA = (37, 125, 224)
LINJE = (120, 110, 98)


def rita():
    bild = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(bild)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=200, fill=BAKGRUND)

    # Uppslagen bok: två sidor som möts i mitten
    mitt, topp, botten = S // 2, 250, 800
    vanster = [(140, topp + 40), (mitt, topp), (mitt, botten), (140, botten + 40)]
    hoger = [(S - 140, topp + 40), (mitt, topp), (mitt, botten), (S - 140, botten + 40)]
    d.polygon(vanster, fill=PAPPER)
    d.polygon(hoger, fill=PAPPER)
    d.line([(mitt, topp), (mitt, botten)], fill=RYGG, width=14)

    # Textrader på vänstra sidan
    for i in range(6):
        y = topp + 110 + i * 70
        d.line([(200, y + 8), (mitt - 60, y - 2)], fill=RYGG, width=18)

    # Litet nätverk på högra sidan
    noder = [(640, 400, 46), (800, 470, 34), (690, 600, 38), (840, 650, 26), (600, 720, 24)]
    kanter = [(0, 1), (0, 2), (1, 2), (1, 3), (2, 3), (2, 4)]
    for a, b in kanter:
        d.line([noder[a][:2], noder[b][:2]], fill=LINJE, width=12)
    for x, y, r in noder:
        d.ellipse([x - r, y - r, x + r, y + r], fill=BLA, outline=PAPPER, width=8)
    return bild


def main():
    stor = rita()
    ut = os.path.join(ROT, "manuslabbet.ico")
    stor.save(ut, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    stor.resize((256, 256), Image.LANCZOS).save(os.path.join(ROT, "ikon.png"))
    print("Sparade", ut)


if __name__ == "__main__":
    main()
