import random

from PIL import Image, ImageDraw

from capehome.photos import SAME, fingerprint, gallery


def picture(seed, size=(1200, 800)):
    r, im = random.Random(seed), Image.new("RGB", (1200, 800))
    pen = ImageDraw.Draw(im)
    for _ in range(60):
        x, y = r.randrange(1200), r.randrange(800)
        pen.rectangle((x, y, x + r.randrange(80, 500), y + r.randrange(80, 400)), fill=tuple(r.randrange(256) for _ in range(3)))
    return im.resize(size)


def gap(a, b):
    return (int(fingerprint(a), 16) ^ int(fingerprint(b), 16)).bit_count()


def test_a_resized_picture_is_recognised_and_another_is_not():
    marked = picture(1, (640, 427))
    ImageDraw.Draw(marked).text((520, 390), "AGENCY", fill="white", font_size=24)
    assert gap(picture(1), marked) <= SAME < gap(picture(1), picture(2))


def test_gallery_shows_each_picture_once_in_its_largest_version():
    one, two = fingerprint(picture(1)), fingerprint(picture(2))
    prints = {"a1": (one, 600, 400), "b1": (one, 1200, 800), "b2": (two, 1200, 800), "dead": ("", 0, 0)}
    got = gallery([("A", ["a1", "dead"]), ("B", ["b1", "b2", "not read yet"])], prints)
    assert got == [dict(url="b1", sources=["A", "B"]), dict(url="b2", sources=["B"]), dict(url="not read yet", sources=["B"])]
