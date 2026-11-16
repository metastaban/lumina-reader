import os
from PIL import Image

os.makedirs("assets/icons", exist_ok=True)
img = Image.open("logo.png").convert("RGBA")

# Kare değilse şeffaf tuval üzerinde ortalayarak kareye tamamlar
side = max(img.size)
square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
square.paste(img, ((side - img.width) // 2, (side - img.height) // 2))

square.save(
    "assets/icons/app_icon.ico",
    format="ICO",
    sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
)
print("Oluşturuldu: assets/icons/app_icon.ico")