from PIL import Image, ImageDraw
import os

BASE = 512
img = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))

# 渐变背景（橙）
grad = Image.new("RGBA", (BASE, BASE))
gd = ImageDraw.Draw(grad)
top = (255, 146, 46, 255)
bot = (238, 92, 0, 255)
for y in range(BASE):
    t = y / (BASE - 1)
    c = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)) + (255,)
    gd.line([(0, y), (BASE, y)], fill=c)

mask = Image.new("L", (BASE, BASE), 0)
ImageDraw.Draw(mask).rounded_rectangle([0, 0, BASE, BASE], radius=118, fill=255)
img.paste(grad, (0, 0), mask)

d = ImageDraw.Draw(img)
# 地面阴影
d.rounded_rectangle([128, 412, 384, 430], radius=9, fill=(180, 70, 0, 90))
# 纸箱主体
d.rounded_rectangle([128, 236, 384, 404], radius=14, fill=(255, 255, 255, 255))
# 纸箱顶盖
d.rounded_rectangle([110, 178, 402, 244], radius=16, fill=(255, 255, 255, 255))
# 箱盖下沿阴影线
d.rectangle([128, 244, 384, 250], fill=(232, 234, 240, 255))
# 胶带
d.rectangle([234, 178, 278, 404], fill=(255, 106, 0, 255))
# 胶带高光
d.rectangle([234, 178, 242, 404], fill=(255, 138, 51, 255))
# 贴纸（右上角圆点）
d.ellipse([318, 300, 362, 344], fill=(255, 106, 0, 255))
d.ellipse([330, 312, 350, 332], fill=(255, 255, 255, 255))

sizes = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
res = r"<PROJECT_DIR>/android-app/app/src/main/res"
for name, sz in sizes.items():
    out = img.resize((sz, sz), Image.LANCZOS)
    p = os.path.join(res, "mipmap-" + name, "ic_launcher.png")
    out.save(p, "PNG")
    print("wrote", p, sz)

# 512 预览图放工程根，便于查看
img.save(r"<PROJECT_DIR>/android-app/icon-preview.png", "PNG")
print("done")
