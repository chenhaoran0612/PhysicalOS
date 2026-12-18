# Start frame for the dark line-up shot: the company's scrubber cut out and graded onto the original shot's backdrop.
import sys
from PIL import Image, ImageFilter, ImageEnhance, ImageChops
S = sys.argv[1]
W, H = 1920, 1080
bg = Image.open('out/q30/clips/fleet/0090.jpg').convert('RGB').resize((W, H)).filter(ImageFilter.GaussianBlur(28))
bg = ImageEnhance.Brightness(bg).enhance(0.8)
robot = Image.open(f'{S}/lift/scrubber.png').convert('RGBA')
robot = robot.crop(robot.getbbox())
scale = 960 / robot.height
robot = robot.resize((round(robot.width * scale), 960), Image.LANCZOS)
rgb, alpha = robot.convert('RGB'), robot.getchannel('A')
rgb = ImageEnhance.Contrast(ImageEnhance.Brightness(rgb).enhance(0.58)).enhance(1.3)
rgb = ImageChops.multiply(rgb, Image.new('RGB', rgb.size, (205, 200, 255)))
rgb = Image.blend(rgb, ImageChops.screen(rgb, Image.new('RGB', rgb.size, (70, 60, 140))), 0.15)
warm = Image.linear_gradient('L').rotate(90).resize(rgb.size).point(lambda v: int(max(0, v - 120) * 0.9))
rgb = ImageChops.screen(rgb, ImageChops.multiply(Image.new('RGB', rgb.size, (255, 150, 60)), Image.merge('RGB', [warm] * 3)))
x, y = (W - robot.width) // 2 + 60, H - robot.height + 40
frame = bg.copy()
frame.paste(rgb.transpose(Image.FLIP_TOP_BOTTOM), (x, y + robot.height - 10), alpha.transpose(Image.FLIP_TOP_BOTTOM).point(lambda v: int(v * 0.18)))
frame.paste(rgb, (x, y), alpha)
frame.save(f'{S}/lift/start.jpg', quality=95)
print(frame.size, robot.size)
