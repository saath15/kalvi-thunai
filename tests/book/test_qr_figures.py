"""The books' QR codes are not shown as figures; real diagrams are."""

import random

from PIL import Image, ImageDraw

from app.book.figures import is_code_square


def test_a_qr_code_is_dropped_and_a_line_drawing_is_kept(tmp_path):
    random.seed(3)
    code = Image.new("RGB", (120, 120), "white")
    draw = ImageDraw.Draw(code)
    for x in range(4, 116, 4):
        for y in range(4, 116, 4):
            if random.random() < 0.5:
                draw.rectangle([x, y, x + 3, y + 3], fill="black")
    diagram = Image.new("RGB", (120, 120), "white")
    d = ImageDraw.Draw(diagram)
    d.ellipse([20, 20, 100, 100], outline="black", width=2)
    d.line([0, 60, 119, 60], fill="black", width=2)
    photo = Image.new("RGB", (120, 120), (40, 120, 60))
    for name, image in (("qr.webp", code), ("diagram.webp", diagram), ("photo.webp", photo)):
        image.save(tmp_path / name, lossless=True)
    assert is_code_square(tmp_path / "qr.webp") is True
    assert is_code_square(tmp_path / "diagram.webp") is False
    assert is_code_square(tmp_path / "photo.webp") is False
    assert is_code_square(tmp_path / "missing.webp") is False
