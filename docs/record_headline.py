"""Record the headline view's hero video from the real running page: start at the fleet of fleets, press → ten times,
end on the code. Also takes one still per level and a mid-zoom still.

    uv run --with playwright python /home/bam/robot_sdk/docs/record_headline.py [http://127.0.0.1:8890/]

Needs `serve.py` running (uv run --directory /home/bam/robot_sdk/headline python serve.py). Headless Chrome, the
installed /usr/bin/google-chrome (no browser download), WebGL on the GPU through ANGLE/Vulkan. Writes into
reports/media/headline/: hero.webm (raw), level-NN-<id>.png, mid-zoom.png; then ffmpeg makes hero.mp4 and hero.gif.
"""

import pathlib
import shutil
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8890/"
OUT = pathlib.Path("/home/bam/robot_sdk/reports/media/headline")
SIZE = {"width": 1440, "height": 810}
HOLD_S = 0.55  # after each 1.1 s flight
ARGS = ["--use-angle=vulkan", "--enable-gpu", "--ignore-gpu-blocklist"]


def settle(page) -> None:
    page.wait_for_function("window.__headline && !window.__headline.busy")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    raw = OUT / "_video"
    shutil.rmtree(raw, ignore_errors=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=ARGS)
        # Stills first, in their own context (no video), so the hero's timing is not disturbed by screenshots.
        context = browser.new_context(viewport=SIZE, device_scale_factor=1)
        page = context.new_page()
        page.goto(URL, wait_until="load")
        page.wait_for_function("window.__headline !== undefined")
        time.sleep(6)  # viser connects and streams the meshes
        ids = page.evaluate("window.__headline.levels")
        for i, level in enumerate(ids):
            if i:
                page.keyboard.press("ArrowRight")
                if i == 4:
                    time.sleep(0.5)
                    page.screenshot(path=str(OUT / "mid-zoom.png"))
                settle(page)
                time.sleep(0.9)
            page.screenshot(path=str(OUT / f"level-{i + 1:02d}-{level}.png"))
        context.close()

        context = browser.new_context(viewport=SIZE, device_scale_factor=1, record_video_dir=str(raw),
                                      record_video_size=SIZE)
        page = context.new_page()
        page.goto(URL, wait_until="load")
        page.wait_for_function("window.__headline !== undefined")
        time.sleep(6)
        start = time.monotonic()  # the hero starts here: everything before is loading, trimmed below
        loaded_at = page.evaluate("performance.now()")
        time.sleep(1.4)
        for _ in ids[1:]:
            page.keyboard.press("ArrowRight")
            settle(page)
            time.sleep(HOLD_S)
        time.sleep(1.6)
        length = time.monotonic() - start
        video = page.video.path()
        context.close()
        browser.close()
    lead = loaded_at / 1000.0
    webm = OUT / "hero.webm"
    shutil.move(video, webm)
    shutil.rmtree(raw, ignore_errors=True)
    mp4, gif = OUT / "hero.mp4", OUT / "hero.gif"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{lead:.2f}", "-i", str(webm), "-t", f"{length:.2f}",
                    "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24", "-preset", "slow", "-r", "30",
                    "-movflags", "+faststart", str(mp4)], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf",
                    "fps=8,scale=800:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=64:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
                    str(gif)], check=True)
    print(f"hero {length:.1f} s -> {mp4} ({mp4.stat().st_size / 1e6:.1f} MB), {gif} ({gif.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
