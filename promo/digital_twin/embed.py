"""Refresh embedded twin media in the offline exhibition page after rendering."""

from base64 import b64encode
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs/physical-ai-os-showcase.html"


def uri(asset, mime):
    return (
        f"data:{mime};base64,"
        + b64encode((ROOT / "artifacts" / asset).read_bytes()).decode()
    )


def refresh():
    content = PAGE.read_text()
    for scene, poster in (("tour", "wide"), ("station", "scan")):
        pattern = rf'<video data-twin="{scene}"[^>]*>'

        def update(match):
            tag = match.group()
            tag = re.sub(
                r'poster="[^"]*"',
                lambda _: 'poster="' + uri(f"twin-{poster}.jpg", "image/jpeg") + '"',
                tag,
            )
            return re.sub(
                r'src="[^"]*"',
                lambda _: 'src="' + uri(f"twin-{scene}.mp4", "video/mp4") + '"',
                tag,
            )

        content, count = re.subn(pattern, update, content)
        if count != 1:
            raise ValueError(f"Expected one {scene} video, found {count}")
    PAGE.write_text(content)


if __name__ == "__main__":
    refresh()
