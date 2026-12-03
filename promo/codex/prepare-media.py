"""Rebuild the documentary crops from the supplied read-only screenshots."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'codex' / 'media'
REFERENCE_WIDTH = 840


def crop_shot(source, target, frame, soft_regions, covered_regions=()):
    with Image.open(ROOT / 'assets' / 'shots' / f'{source}.jpg') as original:
        factor = original.width / REFERENCE_WIDTH

        def scale(box):
            return tuple(round(coordinate * factor) for coordinate in box)

        preview = original.filter(ImageFilter.GaussianBlur(radius=5.3 * factor))
        edited = original.copy()
        for region in soft_regions:
            box = scale(region)
            edited.paste(preview.crop(box), box)
        draw = ImageDraw.Draw(edited)
        for region, background_at in covered_regions:
            draw.rectangle(scale(region), fill=original.getpixel(scale(background_at)))
        cropped = edited.crop(scale(frame))
        cropped.thumbnail((1440, 900), Image.Resampling.LANCZOS)
        cropped.save(DEST / f'{target}.jpg', quality=94, optimize=True)


def main():
    DEST.mkdir(exist_ok=True)
    dataset_cards = [(x, 253, x + 144, 406) for x in (152, 322, 490, 662)]
    dataset_bottom = [(x, 439, x + 144, 492) for x in (152, 322, 490, 662)]
    crop_shot('30-datasets', 'datasets', (140, 52, 819, 480), [
        (156, 120, 803, 186), (174, 209, 184, 225), (715, 209, 812, 228),
        *dataset_cards, *dataset_bottom,
    ], [
        ((158, 126, 228, 188), (232, 152)),
        *[((x, 300, x + 49, 329), (x + 50, 321)) for x in (153, 323, 491, 663)],
    ])
    training_rows = [(456, y, 738, y + 58) for y in (96, 177, 271, 352, 435)]
    crop_shot('29-training-c', 'training', (153, 71, 814, 471), [
        (167, 300, 435, 336), *training_rows,
    ])
    crop_shot('32-live-unitree-go2', 'simulation', (179, 32, 661, 339), [
        (193, 61, 294, 80), (190, 286, 505, 319),
    ])
    crop_shot('31-task', 'delivery', (140, 62, 822, 478), [
        (155, 117, 719, 136), (155, 148, 708, 184), (188, 203, 217, 220),
        (774, 200, 812, 219), (197, 235, 245, 250), (196, 254, 468, 285),
        (726, 231, 810, 254), (159, 394, 318, 410), (158, 421, 813, 477),
    ])
    crop_shot('15-record', 'record', (140, 55, 819, 471), [
        (321, 150, 400, 175), (487, 149, 526, 175), (159, 249, 720, 267),
        (158, 219, 174, 235), (288, 220, 303, 235), (418, 220, 433, 235),
        (545, 220, 560, 235), (673, 220, 689, 235), (452, 311, 493, 330),
        (158, 405, 257, 425),
    ])


if __name__ == '__main__':
    main()
