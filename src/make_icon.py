# -*- coding: utf-8 -*-
"""生成应用图标：app.ico / static/logo.ico / static/logo.png"""
import os
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
S = 1024


def make_icon():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # 渐变背景
    grad = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    c1 = (64, 136, 248)
    c2 = (23, 68, 180)
    for y in range(S):
        for_x = y / (S - 1)
        r = int(c1[0] + (c2[0] - c1[0]) * for_x)
        g = int(c1[1] + (c2[1] - c1[1]) * for_x)
        b = int(c1[2] + (c2[2] - c1[2]) * for_x)
        gd.line([(0, y), (S, y)], fill=(r, g, b, 255))
    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    # 圆角方形（超椭圆近似：用大圆角）
    md.rounded_rectangle([40, 40, S - 40, S - 40], radius=232, fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    # 高光
    hl = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hl)
    hd.ellipse([-260, -520, 760, 420], fill=(255, 255, 255, 28))
    img = Image.alpha_composite(img, Image.composite(hl, Image.new("RGBA", (S, S), (0, 0, 0, 0)), mask))
    d = ImageDraw.Draw(img)
    # 剪贴板阴影
    d.rounded_rectangle([298, 250, 766, 894], radius=70, fill=(10, 30, 90, 70))
    # 剪贴板主体
    d.rounded_rectangle([274, 226, 750, 876], radius=72, fill=(255, 255, 255, 255))
    # 顶部夹子底座
    d.rounded_rectangle([392, 164, 632, 290], radius=52, fill=(255, 255, 255, 255))
    # 夹子内部凹槽
    d.rounded_rectangle([430, 202, 594, 250], radius=24, fill=(36, 91, 214, 255))
    # 对勾
    pts = [(360, 552), (478, 672), (676, 438)]
    w = 78
    for i in range(len(pts) - 1):
        d.line([pts[i], pts[i + 1]], fill=(36, 91, 214, 255), width=w)
    for p in pts:
        d.ellipse([p[0] - w // 2, p[1] - w // 2, p[0] + w // 2, p[1] + w // 2], fill=(36, 91, 214, 255))
    return img


def main():
    big = make_icon()
    os.makedirs(os.path.join(HERE, "static"), exist_ok=True)
    big.resize((256, 256), Image.LANCZOS).save(os.path.join(HERE, "static", "logo.png"))
    big.save(os.path.join(HERE, "static", "logo.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    big.save(os.path.join(HERE, "app.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("icons saved")


if __name__ == "__main__":
    main()
