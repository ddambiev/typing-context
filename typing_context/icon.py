from __future__ import annotations


def create_app_image(size: int = 256):
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 8, 248, 248), radius=58, fill="#3457d5")
    draw.rounded_rectangle((36, 72, 220, 190), radius=20, fill="#ffffff")
    for row in range(2):
        for column in range(5):
            x = 52 + column * 31
            y = 90 + row * 39
            draw.rounded_rectangle((x, y, x + 20, y + 22), radius=4, fill="#82a1ff")
    draw.rounded_rectangle((91, 165, 165, 176), radius=4, fill="#3457d5")
    draw.line((44, 48, 88, 48), fill="#ffffff", width=12)
    draw.polygon(((82, 34), (104, 48), (82, 62)), fill="#ffffff")
    draw.line((212, 212, 168, 212), fill="#ffffff", width=12)
    draw.polygon(((174, 198), (152, 212), (174, 226)), fill="#ffffff")
    return image.resize((size, size), Image.Resampling.LANCZOS)
