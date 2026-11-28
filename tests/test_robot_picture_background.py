"""Issue #82: a robot's picture has nothing behind the robot.

Every model picture in ``web/robot_images/`` carries transparency and is clear at its edges, and
``scripts/robot_picture.py`` (how a picture is made from a MuJoCo model) keeps only the robot.
"""
import importlib.util
import struct
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PICTURES = sorted((ROOT / 'web' / 'robot_images').glob('*.webp'))
VP8X_ALPHA = 0x10

try:
    from PIL import Image
except ImportError:                       # the project itself does not need Pillow
    Image = None


def load_tool():
    spec = importlib.util.spec_from_file_location('robot_picture', ROOT / 'scripts' / 'robot_picture.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def has_alpha(data):
    """Whether a WebP file says it has transparency (the flag of its extended header)."""
    if data[:4] != b'RIFF' or data[8:12] != b'WEBP':
        return False
    if data[12:16] == b'VP8X':
        return bool(data[20] & VP8X_ALPHA)
    if data[12:16] == b'VP8L':            # lossless: the alpha hint is bit 28 of the header after the signature byte
        return bool(struct.unpack('<I', data[21:25])[0] >> 28 & 1)
    return False                          # plain lossy: no transparency at all


class ShippedPictures(unittest.TestCase):
    def test_there_are_pictures_to_check(self):
        self.assertGreater(len(PICTURES), 30)

    def test_every_model_picture_carries_transparency(self):
        for path in PICTURES:
            with self.subTest(picture=path.name):
                self.assertTrue(has_alpha(path.read_bytes()), '这张图片没有透明通道：它带着背景')

    @unittest.skipIf(Image is None, 'needs Pillow to read the pixels')
    def test_every_model_picture_is_clear_at_its_edges(self):
        for path in PICTURES:
            with self.subTest(picture=path.name):
                alpha = np.asarray(Image.open(path).convert('RGBA'))[:, :, 3]
                edge = np.concatenate([alpha[0], alpha[-1], alpha[:, 0], alpha[:, -1]])
                self.assertEqual(int(edge.max()), 0, '图片的边上有不透明的像素：背景没有去掉')
                self.assertGreater(float((alpha == 0).mean()), 0.25, '透明的部分太少，不像是只有机器人')
                self.assertGreater(float((alpha == 255).mean()), 0.03, '几乎没有不透明的部分：机器人没有画出来')


class Cut(unittest.TestCase):
    """``cut``: from a drawing and the mask of the robot's samples to the picture."""

    def setUp(self):
        self.tool = load_tool()

    def scene(self, top=40, left=100, height=160, width=80, side=400):
        rgb = np.full((side, side, 3), 200, dtype=np.uint8)          # the background: light everywhere
        keep = np.zeros((side, side), dtype=bool)
        keep[top:top + height, left:left + width] = True
        rgb[keep] = (250, 200, 0)
        return rgb, keep

    def test_only_the_robot_is_left_and_it_is_centred(self):
        rgb, keep = self.scene()
        picture = self.tool.cut(rgb, keep, size=40, margin=0.1)
        self.assertEqual(picture.shape, (40, 40, 4))
        alpha = picture[:, :, 3]
        rows, columns = np.nonzero(alpha)
        self.assertEqual((rows.min(), 39 - rows.max()), (4, 4))      # 160 of 200 samples high: a tenth free above and below
        self.assertEqual(columns.min(), 39 - columns.max())
        self.assertTrue((picture[alpha == 255][:, :3] == (250, 200, 0)).all())
        self.assertTrue((picture[alpha == 0] == 0).all())            # nothing of the background, not even its colour

    def test_an_edge_takes_the_robots_colour_not_the_backgrounds(self):
        rgb, keep = self.scene(height=163, width=83)                 # not a whole number of pixels: edge pixels are partly covered
        picture = self.tool.cut(rgb, keep, size=40, margin=0.1)
        partly = picture[(picture[:, :, 3] > 0) & (picture[:, :, 3] < 255)]
        self.assertGreater(len(partly), 0)
        self.assertTrue((partly[:, :3] == (250, 200, 0)).all())

    def test_a_robot_at_the_edge_of_the_drawing_still_gets_its_margin(self):
        rgb, keep = self.scene(top=0, left=0, height=160, width=80)
        alpha = self.tool.cut(rgb, keep, size=40, margin=0.1)[:, :, 3]
        self.assertEqual(int(np.concatenate([alpha[0], alpha[-1], alpha[:, 0], alpha[:, -1]]).max()), 0)
        self.assertEqual(int(alpha.max()), 255)

    def test_a_drawing_without_a_robot_is_refused(self):
        rgb, keep = self.scene(height=0)
        with self.assertRaises(self.tool.PictureError):
            self.tool.cut(rgb, keep, size=40)

    def test_the_picture_is_written_as_a_png_with_transparency(self):
        rgb, keep = self.scene()
        data = self.tool.png(self.tool.cut(rgb, keep, size=40))
        self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
        width, height, depth, colour = struct.unpack('>IIBB', data[16:26])
        self.assertEqual((width, height, depth, colour), (40, 40, 8, 6))   # 6: colour with alpha


if __name__ == '__main__':
    unittest.main()
