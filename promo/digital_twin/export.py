"""Render the standalone local HTML to a shareable 1080p movie."""

from pathlib import Path
from tempfile import TemporaryDirectory
from base64 import b64decode
import subprocess
from playwright.sync_api import sync_playwright
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
VIDEO = ROOT / "artifacts/physical-ai-os-showcase.mp4"
HTML = ROOT / "docs/physical-ai-os-showcase.html"


def encode_segment(page, scene, number, folder):
    shot = folder / f"{number}.png"
    scene.locator("img").evaluate_all(
        "(images) => Promise.all(images.map(img => img.decode()))"
    )
    movie = scene.locator("video")
    if movie.count():
        movie.evaluate("v => {v.pause(); v.style.visibility='hidden'}")
    page.screenshot(path=str(shot))
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-loop",
        "1",
        "-framerate",
        "24",
        "-i",
        str(shot),
    ]
    if movie.count():
        data = movie.evaluate("v => v.src.split(',')[1]")
        clip = folder / f"clip-{number}.mp4"
        clip.write_bytes(b64decode(data))
        bounds = movie.evaluate("v => v.getBoundingClientRect().toJSON()")
        x, y = round(bounds["x"]), round(bounds["y"])
        w, h = (round(bounds[k] / 2) * 2 for k in ("width", "height"))
        overlay = (
            f"[1:v]fps=24,scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x09120f,setsar=1[clip];"
            f"[0:v][clip]overlay={x}:{y}"
        )
        cmd += ["-stream_loop", "-1", "-i", str(clip), "-filter_complex", overlay]
        movie.evaluate("v => {v.style.visibility='visible'; v.currentTime=0}")
        page.screenshot(path=str(shot.with_suffix(".jpg")))
    cmd += [
        "-t",
        "12",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "19",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "24",
        str(folder / f"{number}.mp4"),
    ]
    subprocess.run(cmd, check=True)
    return shot.with_suffix(".jpg") if movie.count() else shot


def main():
    VIDEO.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder = Path(tmp)
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.clock.install()
        page.goto(HTML.as_uri())
        page.add_style_tag(content=".controls{visibility:hidden}")
        count = page.locator("article").count()
        sheet = Image.new("RGB", (1200, 338 * ((count + 1) // 2)))
        for n in range(count):
            shot = encode_segment(page, page.locator("article:visible"), n, folder)
            sheet.paste(
                Image.open(shot).resize((600, 338)), (600 * (n % 2), 338 * (n // 2))
            )
            page.clock.run_for(12000)
        browser.close()
        sheet.save(VIDEO.parent / "showcase-contact.jpg", quality=90)
        manifest = folder / "files.txt"
        manifest.write_text("".join(f"file '{i}.mp4'\n" for i in range(count)))
        out = folder / "preview.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(manifest),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(out),
            ],
            check=True,
        )
        duration = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(out),
            ],
            text=True,
        ).strip()
        assert abs(float(duration) - count * 12) < 0.1, duration
        VIDEO.write_bytes(out.read_bytes())
        print(f"{duration} s / {VIDEO.stat().st_size} bytes")


if __name__ == "__main__":
    main()
