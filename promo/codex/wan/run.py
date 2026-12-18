"""Generate and edit the promo using a locally installed Wan 2.2 TI2V model."""

import argparse
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import re
import subprocess
import sys

PROMO = Path(__file__).resolve().parents[2]
WORK = PROMO / "out" / "codex" / "wan"
CLIPS = WORK / "clips"
MODELS = WORK / "models"
OUTPUT = PROMO / "out" / "agentos-physical-agent-wan22.mp4"

LOOK = (
    "Premium cinematic industrial technology commercial, photographic and realistic, controlled indigo shadows, "
    "graphite metal, warm amber highlights, real mechanical motion and accurate reflections, stable cinematic camera. "
    "Clean frame without typography, branding, captions, or watermarks. "
)
HERO = (
    "Animate the exact original machine and exact original aisle shown in the input image. Keep the same low "
    "graphite four-wheel base with one amber strip, same brushed-metal arm and closed two-jaw gripper, same blue "
    "steel structure, amber floor guide line, and same single round amber button on the brushed steel panel. "
)
NEGATIVE = (
    "text, subtitles, watermark, logo, morphed body, distorted joints, duplicated robot, extra gripper, "
    "duplicated button, warped background, camera shake, flicker, blurred motion, oversaturated neon, noise, cartoon"
)


@dataclass(frozen=True)
class Generation:
    prompt: str
    frames: int
    seed: int
    reference: str = ""


SHOTS = {
    "patrol": Generation(LOOK + HERO +
        "Low three-quarter camera tracks slowly sideways. The robot drives purposefully to the right, its wheels "
        "rotate naturally, and the low arm stays folded while it follows the existing floor guide line. "
        "Realistic slow acceleration, crisp metal reflections, visible smooth translation. One continuous shot.",
        81, 523016, "patrol-reference.png"),
    "route": Generation(LOOK + HERO +
        "Keep the camera steady at low height as the same robot rolls toward the same panel and makes a small "
        "steering adjustment. It smoothly decelerates and stops beside the panel. The amber strip and the single "
        "round button stay visible, with a calm tracking camera. Blue steel and the floor line remain fixed.",
        81, 525164, "route-reference.png"),
    "confirm": Generation(LOOK + HERO +
        "Tight close-up of the same steel two-jaw gripper, fixed camera and single circular amber push button. "
        "In the first second the closed jaws move smoothly forward a few centimeters and contact the center "
        "of the button. The button cap depresses and its amber glow brightens once. Hold there briefly, then "
        "the gripper retracts to its original position. Mechanically plausible single-axis motion.",
        81, 525172, "panel-reference.png"),
    "chip": Generation(LOOK +
        "Macro tracking camera glides forward across a real sophisticated dark printed circuit board, then "
        "travels to the right to reveal three real different graphite edge computing modules with intricate "
        "copper traces and heat fins. Restrained point light reflections move across their black metal lids. "
        "Wide landscape, shallow depth of field, dark calm negative space at left, chips grouped at right.",
        81, 235251),
    "fleet": Generation(LOOK +
        "Single wide studio product shot of exactly five distinct robotic bodies in a row, each a real machine: "
        "one four-legged robot, one tall biped humanoid, one fixed industrial robot arm on its table, one low "
        "wheeled mobile robot, and one autonomous floor scrubber. Camera slowly dollies sideways as the light "
        "moves across the stationary machines. Keep each separate, grounded on a shared polished factory floor. "
        "dark graphite silhouettes with amber practical lighting, clear quiet space above them.",
        81, 725370, "fleet-reference.png"),
    "cloud": Generation(LOOK +
        "A smooth push through a modern robotics engineering server facility. Dark blue server cabinets and "
        "thin amber activity lamps stand in perfect rows. A restrained abstract visual layer showing amber "
        "data moving along thin lines cycles toward the center. The camera reveals a pale cyan wireframe model "
        "of a corridor on the right from the same stable viewpoint. Cinematic, real lighting, no readable UI.",
        81, 124260),
    "ecosystem": Generation(LOOK +
        "Low cinematic dolly in a high-end automated industrial facility. A machine vision head and its "
        "exposed precision motor in the foreground pass close to camera, revealing a four-legged inspection "
        "robot, a wheeled floor scrubber gliding past, and a distinct industrial arm slowly moving a metal part in separate bays. "
        "Visible machine motion, accurate metal surfaces and reflections, orderly realistic floor plan.",
        81, 303404),
}


def cli_binary():
    candidates = sorted((WORK / "runtime").rglob("sd-cli"), key=lambda p: ("build" not in p.parts, len(p.parts)))
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            try:
                probe = subprocess.run([str(path), "--help"], capture_output=True, text=True, timeout=12)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if "--video-frames" in probe.stdout + probe.stderr:
                return path, probe.stdout + probe.stderr
    raise SystemExit("No executable stable-diffusion.cpp with video support found")


def probe_video(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,nb_frames,duration,r_frame_rate", "-of", "json", str(path)],
        check=True, text=True, capture_output=True,
    )
    streams = json.loads(result.stdout)["streams"]
    if len(streams) != 1 or int(streams[0].get("nb_frames", 0)) < 2:
        raise RuntimeError(f"{path.name} has no usable video frames")
    return streams[0]


def generation_command(binary, help_text, shot, stage, width, height, steps, fast=False):
    model_files = ("Wan2.2-TI2V-5B-Q4_K_S.gguf", "wan2.2_vae.safetensors", "umt5-xxl-encoder-Q4_K_M.gguf")
    model, vae, text_encoder = (MODELS / name for name in model_files)
    if fast:
        model = MODELS / "FastWan2.2-TI2V-5B-Q6_K.gguf"
    missing = [p.name for p in (model, vae, text_encoder) if not p.is_file()]
    if missing:
        raise SystemExit("Model files still missing: " + ", ".join(missing))
    tiny_vae = MODELS / "taew2_2.safetensors"
    vae_option = ["--tae", str(tiny_vae)] if tiny_vae.is_file() else ["--vae", str(vae)]
    cmd = [
        str(binary), "-M", "vid_gen", "--diffusion-model", str(model), *vae_option,
        "--t5xxl", str(text_encoder), "-W", str(width), "-H", str(height),
        "--video-frames", str(shot.frames), "--steps", str(steps), "--cfg-scale", "1.0" if fast else "5.0",
        "--sampling-method", "euler", "--flow-shift", "3.0", "--seed", str(shot.seed),
        "-p", shot.prompt, "-n", NEGATIVE, "-o", str(stage), "-v",
    ]
    if fast:
        cmd += ["--scheduler", "lcm"]
    for flag in ("--video-fps", "--fps"):
        if re.search(rf"(?<!\S){flag}(?![\w-])", help_text):
            cmd += [flag, "24"]
            break
    flags = ("--fa",) if tiny_vae.is_file() else ("--fa", "--vae-conv-direct", "--vae-tiling")
    for flag in flags:
        if re.search(rf"(?<!\S){flag}(?![\w-])", help_text):
            cmd.append(flag)
    if shot.reference:
        reference = WORK / "refs" / shot.reference
        if not reference.is_file():
            raise FileNotFoundError(reference)
        cmd += ["-i", str(reference)]
    return cmd


def generate(names, smoke=False, fast=False):
    binary, help_text = cli_binary()
    for name in names:
        target = CLIPS / f"{name}.mp4"
        if target.is_file():
            print(f"{name}: verified {probe_video(target)}", flush=True)
            continue
        shot = replace(SHOTS["patrol"], frames=17) if smoke else SHOTS[name]
        width, height, steps = (384, 224, 2) if smoke else (640, 352, 8)
        attempt = name
        if fast:
            if not smoke:
                shot = replace(shot, frames=65 if name == "confirm" else 57)
                width, height, steps = 576, 320, 3
            else:
                steps = 3
            attempt = f"{name}-fast"
        stage = CLIPS / f"{attempt}.pending.avi"
        if stage.is_file():
            raise RuntimeError(f"Previous interrupted attempt is present at {stage}")
        cmd = generation_command(binary, help_text, shot, stage, width, height, steps, fast)
        print(f"{name}: starting {shot.frames}-frame video render at {width}×{height}", flush=True)
        with (CLIPS / f"{attempt}.log").open("w") as log:
            result = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            raise RuntimeError(f"{name}: video runtime exited {result.returncode}; see {attempt}.log")
        info = probe_video(stage)
        if int(info["nb_frames"]) != shot.frames or (info["width"], info["height"]) != (width, height):
            raise RuntimeError(f"{attempt}: expected {shot.frames} frames at {width}×{height}, got {info}")
        converted = CLIPS / f"{attempt}.encoded.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(stage),
                        "-map", "0:v:0", "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "15",
                        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(converted)], check=True)
        converted.replace(target)
        print(f"{name}: completed {probe_video(target)}", flush=True)


def edit_timed_effects(editor):
    import cv2
    import numpy as np

    original_cover = editor.cover

    def cover(frame, beat, at):
        if beat.style == "twin" and at < 3:
            # Outline the same live frame to show the digital twin without a different model or location.
            small = cv2.resize(frame, (960, 540))
            outline = cv2.Canny(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), 36, 86)
            outline = cv2.resize(outline, (editor.WIDTH, editor.HEIGHT), interpolation=cv2.INTER_LINEAR)
            overlay = np.zeros_like(frame)
            overlay[:, :, 0] = outline
            overlay[:, :, 1] = outline * 0.72
            strength = 0.71 if at < 2.5 else 0.71 * (3 - at) * 2
            frame = cv2.addWeighted(frame, 1 - strength * 0.35, overlay, strength, 0)
        result = original_cover(frame, beat, at)
        if beat.headline == "断网，任务继续。":
            moment = 1.14
            linked = at < moment
            editor.plate(result, 1388, 101, 420, 80)
            editor.raster.dot(result, 1423, 139, 6, editor.MINT if linked else editor.AMBER)
            editor.text(result, "云端连线" if linked else "端侧执行", 1450, 120, 33, editor.WHITE)
        return result

    editor.cover = cover


def add_sound_cues(editor):
    import wave

    import numpy as np

    original_score = editor.build_score

    def score():
        path = original_score()
        with wave.open(str(path), "rb") as source:
            params = source.getparams()
            audio = np.frombuffer(source.readframes(params.nframes), dtype="<i2").copy()
        sample_rate = params.framerate
        audio = audio.reshape(-1, params.nchannels).astype(np.float32) / 32768
        rng = np.random.default_rng(391)
        for second, duration, pitch, strength in ((3.82, .17, 58, .13), (37.14, .10, 380, .08), (46.38, .14, 910, .17)):
            t = np.arange(round(duration * sample_rate), dtype=np.float32) / sample_rate
            fade = np.minimum(1, t / .0025) * np.exp(-t / (duration / 7))
            grit = rng.standard_normal(len(t)).astype(np.float32)
            pulse = fade * (.75 * np.sin(2 * np.pi * pitch * t) + .25 * grit) * strength
            index = round(second * sample_rate)
            audio[index:index + len(t)] += pulse[:, None]
        staged = path.with_name("music-with-cues.wav")
        with wave.open(str(staged), "wb") as output:
            output.setparams(params)
            output.writeframes((np.clip(audio, -.99, .99) * 32767).astype("<i2").tobytes())
        return staged

    editor.build_score = score


def edit():
    sys.path.insert(0, str(PROMO / "codex" / "seedance"))
    import edit as editor
    editor.INTERPOLATE_SLOW_MOTION = True
    editor.PTM_REVEAL_SECONDS = 4.2
    editor.WORK = CLIPS
    editor.OUTPUT = OUTPUT
    Shot = editor.Shot
    replacements = {
        0: (Shot("confirm", 4, 0.0, .40),),
        1: (Shot("chip", 5, .02, .83),),
        2: (Shot("patrol", 3, .03, .70), Shot("route", 3, .22, .92)),
        3: (Shot("patrol", 4, .02, .94), Shot("route", 5, .02, .99)),
        5: (Shot("chip", 6, .16, .99),),
        6: (Shot("route", 6, .06, .99),),
        7: (Shot("route", 2, .65, .99), Shot("confirm", 6, .55, .99)),
        8: (Shot("cloud", 7, .06, .98),),
        9: (Shot("confirm", 2, .77, .99), Shot("cloud", 7, .04, .96)),
        11: (Shot("cloud", 2, .12, .67), Shot("confirm", 2, .36, .89), Shot("cloud", 3, .37, .99)),
    }
    editor.BEATS = tuple(replace(beat, shots=replacements[index]) if index in replacements else beat
                         for index, beat in enumerate(editor.BEATS))
    edit_timed_effects(editor)
    add_sound_cues(editor)
    editor.export()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("smoke", "generate", "edit"))
    parser.add_argument("names", nargs="*")
    parser.add_argument("--fast", action="store_true", help="Use the 3-step FastWan checkpoint")
    args = parser.parse_args()
    names = tuple(dict.fromkeys(args.names)) or tuple(SHOTS)
    if any(name not in SHOTS for name in names):
        parser.error("Unknown shot requested")
    CLIPS.mkdir(parents=True, exist_ok=True)
    if args.action == "edit":
        edit()
    elif args.action == "smoke":
        generate(("smoke",), smoke=True, fast=args.fast)
    else:
        generate(names, fast=args.fast)


if __name__ == "__main__":
    main()
