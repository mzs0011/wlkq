#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""拉片分析法 · 切片抽帧工具

用法:
    python probe.py <视频路径> [--out DIR] [--threshold 0.3] [--grid 4] [--cell 440]
    python probe.py --selftest

产出（默认写到 <视频同级>/<文件名>_lapian/）:
    probe.json      时长/分辨率/fps/编码/音轨
    shots.json      镜号 / 起止时间 / 时长
    frames/         每个镜头首帧
    contact-N.jpg   4x4 联系表（带镜号角标，用来省 token 通读全片）

设计说明:
    - 场景检测用 ffmpeg select+showinfo，只解析 stderr 的 pts_time，不依赖额外库
    - 抽帧用 -ss 前置快速定位，失败自动重试一次（-ss 放到 -i 之后精确解码）
    - 镜头数超过 --max-frames 时，contact 联系表按均匀抽样，shots.json 仍保留全部
    - 只用 stdlib + Pillow，无 ffmpeg-python 依赖
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")

if not FFMPEG or not FFPROBE:
    sys.stderr.write(
        "找不到 ffmpeg / ffprobe。请先安装并加入 PATH：\n"
        "  Windows: winget install Gyan.FFmpeg\n"
        "  macOS:   brew install ffmpeg\n"
        "  Linux:   sudo apt install ffmpeg\n"
    )
    sys.exit(1)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")


def run(cmd, check=True):
    p = subprocess.run(cmd, capture_output=True)
    if check and p.returncode != 0:
        raise RuntimeError(
            "命令失败: {}\n{}".format(" ".join(map(str, cmd)),
                                   p.stderr.decode("utf-8", "ignore")[-800:])
        )
    return p


def probe_meta(path):
    out = run([FFPROBE, "-v", "error", "-print_format", "json",
               "-show_format", "-show_streams", str(path)]).stdout
    data = json.loads(out.decode("utf-8", "ignore"))
    fmt = data.get("format", {})
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not v:
        raise RuntimeError("没有视频流: {}".format(path))
    fps = 0.0
    if v.get("avg_frame_rate") and v["avg_frame_rate"] != "0/0":
        num, den = v["avg_frame_rate"].split("/")
        fps = round(float(num) / float(den), 3) if float(den) else 0.0
    return {
        "file": str(path),
        "duration": round(float(fmt.get("duration") or v.get("duration") or 0), 3),
        "size_mb": round(float(fmt.get("size") or 0) / 1048576, 2),
        "width": v.get("width"),
        "height": v.get("height"),
        "fps": fps,
        "video_codec": v.get("codec_name"),
        "pix_fmt": v.get("pix_fmt"),
        "audio_codec": (a or {}).get("codec_name"),
        "audio_channels": (a or {}).get("channels"),
        "audio_sample_rate": (a or {}).get("sample_rate"),
        "has_audio": a is not None,
    }


def detect_cuts(path, threshold):
    """返回切点时间列表（不含 0）。"""
    flt = "select=gt(scene\\,{}),showinfo".format(threshold)
    p = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-i", str(path),
                        "-filter:v", flt, "-an", "-f", "null", "-"],
                       capture_output=True)
    err = p.stderr.decode("utf-8", "ignore")
    cuts = []
    for m in re.finditer(r"pts_time:([0-9]+\.?[0-9]*)", err):
        t = round(float(m.group(1)), 3)
        if t > 0.05:
            cuts.append(t)
    # 去重 + 排序
    return sorted(set(cuts))


def build_shots(cuts, duration):
    points = [0.0] + [c for c in cuts if 0 < c < duration - 0.05] + [duration]
    shots = []
    for i in range(len(points) - 1):
        start, end = points[i], points[i + 1]
        if end - start < 0.1:
            continue
        shots.append({
            "shot": len(shots) + 1,
            "start": round(start, 3),
            "end": round(end, 3),
            "duration": round(end - start, 3),
        })
    return shots


def grab_frame(video, t, out_path, duration):
    t = max(0.0, min(t, max(0.0, duration - 0.08)))
    base = [FFMPEG, "-hide_banner", "-nostdin", "-y", "-ss", "{:.3f}".format(t),
            "-i", str(video), "-frames:v", "1", "-q:v", "3", str(out_path)]
    p = subprocess.run(base, capture_output=True)
    if p.returncode != 0 or not Path(out_path).exists():
        base2 = [FFMPEG, "-hide_banner", "-nostdin", "-y", "-i", str(video),
                 "-ss", "{:.3f}".format(t), "-frames:v", "1", "-q:v", "3", str(out_path)]
        subprocess.run(base2, capture_output=True)


def make_contact_sheets(shots, frames_dir, out_dir, grid, cell):
    from PIL import Image, ImageDraw, ImageFont
    picked = shots
    per = grid * grid
    if len(picked) > 64:
        step = max(1, len(picked) // 64)
        picked = picked[::step][:64]
    sheets = []
    for s in range(0, len(picked), per):
        chunk = picked[s:s + per]
        imgs = []
        for sh in chunk:
            fp = frames_dir / "shot-{:03d}.jpg".format(sh["shot"])
            if not fp.exists():
                continue
            im = Image.open(fp).convert("RGB")
            w, h = im.size
            nh = cell
            nw = max(1, int(w * cell / h))
            imgs.append((sh, im.resize((nw, nh), Image.LANCZOS)))
        if not imgs:
            continue
        cols = grid
        rows = (len(imgs) + cols - 1) // cols
        cw = max(i[1].size[0] for i in imgs)
        canvas = Image.new("RGB", (cw * cols, cell * rows), (18, 18, 18))
        draw = ImageDraw.Draw(canvas)
        font = None
        fsize = max(14, cell // 12)
        for cand in (
            r"C:\Windows\Fonts\arialbd.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ):
            try:
                font = ImageFont.truetype(cand, fsize)
                break
            except Exception:
                continue
        if font is None:
            font = ImageFont.load_default()
        for idx, (sh, im) in enumerate(imgs):
            r, c = divmod(idx, cols)
            x, y = c * cw, r * cell
            canvas.paste(im, (x + (cw - im.size[0]) // 2, y))
            label = "{:02d}  {:.1f}s".format(sh["shot"], sh["duration"])
            draw.rectangle([x, y, x + 8 + 7 * len(label), y + cell // 9], fill=(0, 0, 0))
            draw.text((x + 4, y + 2), label, fill=(255, 255, 0), font=font)
        out = out_dir / "contact-{:03d}.jpg".format(s // per + 1)
        canvas.save(out, quality=88)
        sheets.append(str(out))
    return sheets


def do_probe(video, out_dir, threshold, grid, cell, max_frames):
    video = Path(video)
    if not video.exists():
        raise SystemExit("文件不存在: {}".format(video))
    out_dir = Path(out_dir) if out_dir else video.parent / (video.stem + "_lapian")
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    meta = probe_meta(video)
    cuts = detect_cuts(video, threshold)
    shots = build_shots(cuts, meta["duration"])

    (out_dir / "probe.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "shots.json").write_text(
        json.dumps({"meta": meta, "threshold": threshold,
                    "cut_count": len(cuts), "shots": shots},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    for sh in shots:
        if len(shots) > max_frames and sh["shot"] % max(1, len(shots) // max_frames) != 1:
            continue
        fp = frames_dir / "shot-{:03d}.jpg".format(sh["shot"])
        grab_frame(video, sh["start"] + 0.04, fp, meta["duration"])

    sheets = make_contact_sheets(shots, frames_dir, out_dir, grid, cell)

    dur = meta["duration"]
    per_min = round(len(shots) / dur * 60, 1) if dur else 0
    print("PROBE OK")
    print("  file      : {}".format(meta["file"]))
    print("  duration  : {}s  {}x{}  {}fps  {} / {}".format(
        dur, meta["width"], meta["height"], meta["fps"],
        meta["video_codec"], meta["audio_codec"] or "no audio"))
    print("  shots     : {}  ({}/min, avg {:.2f}s, threshold {})".format(
        len(shots), per_min, (dur / len(shots)) if shots else 0, threshold))
    print("  frames    : {}".format(frames_dir))
    print("  sheets    : {}".format(len(sheets)))
    for s in sheets:
        print("              {}".format(s))
    print("  json      : {} , {}".format(out_dir / "probe.json", out_dir / "shots.json"))
    return shots


def selftest():
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="lapian-selftest-"))
    try:
        for exe in (FFMPEG, FFPROBE):
            if not Path(exe).exists() and not shutil.which(exe):
                print("SELFTEST FAIL: 找不到 {}".format(exe))
                return 1
        try:
            import PIL  # noqa: F401
        except Exception:
            print("SELFTEST FAIL: 缺 Pillow，执行 pip install pillow")
            return 1
        sample = tmp / "sample.mp4"
        run([FFMPEG, "-hide_banner", "-nostdin", "-y",
             "-f", "lavfi", "-i", "color=c=0x112233:s=480x854:r=30:d=1",
             "-f", "lavfi", "-i", "color=c=0xB04A00:s=480x854:r=30:d=1",
             "-f", "lavfi", "-i", "color=c=0x0050A0:s=480x854:r=30:d=1",
             "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
             "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
             "-map", "[v]", "-map", "3:a", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-shortest", str(sample)])
        out = tmp / "out"
        shots = do_probe(sample, out, 0.3, 4, 320, 80)
        ok = (len(shots) >= 2 and (out / "probe.json").exists()
              and (out / "shots.json").exists()
              and any(out.glob("contact-*.jpg")))
        print("SELFTEST {} (tmp={})".format("OK" if ok else "FAIL", tmp))
        return 0 if ok else 1
    finally:
        if "-k" not in sys.argv:
            shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video", nargs="?")
    ap.add_argument("--out", default=None)
    ap.add_argument("--threshold", type=float, default=0.3)
    ap.add_argument("--grid", type=int, default=4)
    ap.add_argument("--cell", type=int, default=440)
    ap.add_argument("--max-frames", type=int, default=120)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("-k", action="store_true", help="selftest 保留临时目录")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    if not a.video:
        ap.error("需要视频路径，或 --selftest")
    do_probe(a.video, a.out, a.threshold, a.grid, a.cell, a.max_frames)


if __name__ == "__main__":
    main()
