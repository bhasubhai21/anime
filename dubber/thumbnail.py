import os
import textwrap

from PIL import Image, ImageDraw, ImageFont

from .media import run

FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"]


def frame_with_text(video, out_jpg, title, at=30.0):
    """Take a frame from the video and write the (translated) title on it."""
    raw = str(out_jpg) + ".raw.jpg"
    run(["ffmpeg", "-y", "-v", "error", "-ss", str(at), "-i", str(video), "-frames:v", "1", raw], "thumbnail frame")
    img = Image.open(raw).convert("RGB")
    img = img.resize((1280, 720))
    draw = ImageDraw.Draw(img, "RGBA")
    font = next((ImageFont.truetype(p, 64) for p in FONTS if os.path.exists(p)), ImageFont.load_default())
    lines = textwrap.wrap(title, width=26)[:3]
    h = 84 * len(lines) + 40
    draw.rectangle([0, 720 - h, 1280, 720], fill=(0, 0, 0, 170))
    y = 720 - h + 20
    for line in lines:
        draw.text((40, y), line, font=font, fill=(255, 255, 255, 255))
        y += 84
    img.save(out_jpg, "JPEG", quality=88)
    os.remove(raw)
    return out_jpg
