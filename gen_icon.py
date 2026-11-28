"""生成应用图标 assets/app.ico"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).with_name("assets")
OUT.mkdir(exist_ok=True)

S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# 渐变底
top = (240, 188, 106)
bot = (196, 120, 34)
for y in range(S):
    t = y / (S - 1)
    c = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
    d.line([(0, y), (S, y)], fill=c + (255,))

# 圆角遮罩
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.22), fill=255)
img.putalpha(mask)

# 深色文件夹图形
ink = (26, 18, 6, 255)
left, right = int(S * 0.185), int(S * 0.815)
top_y = int(S * 0.315)
body_bottom = int(S * 0.735)
tab_h = int(S * 0.095)

d.rounded_rectangle([left, top_y - tab_h + int(S * 0.02), left + int(S * 0.34), top_y + int(S * 0.03)],
                    radius=int(S * 0.035), fill=ink)
d.rounded_rectangle([left, top_y, right, body_bottom], radius=int(S * 0.055), fill=ink)

# 内部向下的箭头（琥珀色，表示接收数据）
cx = S // 2
aw = int(S * 0.075)
ay0, ay1 = int(S * 0.40), int(S * 0.60)
d.rounded_rectangle([cx - aw // 2, ay0, cx + aw // 2, ay1 - aw], radius=int(S * 0.012), fill=top + (255,))
d.polygon([(cx - aw, ay1 - int(S * 0.075)), (cx + aw, ay1 - int(S * 0.075)), (cx, ay1)], fill=top + (255,))

sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
img.save(OUT / "app.ico", format="ICO", sizes=sizes)
img.resize((256, 256), Image.LANCZOS).save(OUT / "app.png")
print("icon written:", OUT / "app.ico")
