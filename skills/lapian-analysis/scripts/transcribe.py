"""视频/音频转写 —— 给口播粗剪和字幕用。

用法:
    python transcribe.py <媒体文件> [--model small] [--device cpu] [--lang zh] [--out 输出目录]

产出四个文件（同名）：
    .srt       字幕，能直接喂给剪映/ffmpeg
    .txt       纯文本，通读用
    .json      分段明细，带时间戳
    .cuts.json 可剪清单：去掉停顿后的有效段落 + 建议删除区

设计说明：
    - 音频用 ffmpeg 解码，绕开 av 库版本冲突（av 19 移除了 metadata_errors 参数，
      faster-whisper 1.2.1 还在用，直接传文件路径会炸）。
    - 默认 CPU/int8，跨平台可用。GPU 需 CUDA 运行库（cublas64_12.dll 等）。
    - 模型默认走 HuggingFace 缓存；可用环境变量 WHISPER_MODEL_ROOT 指定目录。
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel

MODEL_ROOT = os.environ.get("WHISPER_MODEL_ROOT") or None
DEFAULT_LANG = os.environ.get("WHISPER_LANG") or "zh"


def load_audio(path, sr=16000):
    cmd = ["ffmpeg", "-nostdin", "-threads", "0", "-i", str(path),
           "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"]
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg 解码失败: " + p.stderr.decode("utf-8", "ignore")[-500:])
    return np.frombuffer(p.stdout, np.float32)


def detect_silence(path, noise_db=-32, min_dur=0.35):
    """返回静音区间列表 [(start, end), ...]，用于判断哪里该剪。"""
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path),
           "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True)
    text = p.stderr.decode("utf-8", "ignore")
    spans, start = [], None
    for line in text.splitlines():
        if "silence_start:" in line:
            try:
                start = float(line.split("silence_start:")[1].strip().split()[0])
            except (IndexError, ValueError):
                start = None
        elif "silence_end:" in line and start is not None:
            try:
                end = float(line.split("silence_end:")[1].split("|")[0].strip())
                spans.append((round(start, 3), round(end, 3)))
            except (IndexError, ValueError):
                pass
            start = None
    return spans


def fmt_ts(sec, sep=","):
    h = int(sec // 3600)
    m = int(sec % 3600 // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", sep)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--model", default="small")
    ap.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    ap.add_argument("--lang", default=DEFAULT_LANG, help="语言代码，默认 zh")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    src = Path(args.media)
    if not src.exists():
        sys.exit(f"文件不存在: {src}")
    outdir = Path(args.out) if args.out else src.parent
    stem = src.stem

    ctype = "float16" if args.device == "cuda" else "int8"
    t0 = time.time()
    model = WhisperModel(args.model, device=args.device, compute_type=ctype,
                         download_root=MODEL_ROOT)
    print(f"[模型] {args.model} / {args.device} / {ctype}  载入 {time.time()-t0:.1f}s")

    audio = load_audio(src)
    dur = len(audio) / 16000
    print(f"[音频] {dur:.2f}s")

    t1 = time.time()
    segments, info = model.transcribe(audio, language=args.lang, vad_filter=True)
    rows = []
    for s in segments:
        rows.append({
            "start": round(s.start, 3),
            "end": round(s.end, 3),
            "text": s.text.strip(),
        })
    el = time.time() - t1
    print(f"[转写] {len(rows)} 段，耗时 {el:.1f}s，实时倍率 {dur/el:.1f}x")

    (outdir / f"{stem}.txt").write_text("".join(r["text"] for r in rows), encoding="utf-8")
    (outdir / f"{stem}.json").write_text(
        json.dumps({"duration": round(dur, 3), "language": info.language,
                    "segments": rows}, ensure_ascii=False, indent=2), encoding="utf-8")

    srt = []
    for i, r in enumerate(rows, 1):
        srt.append(f"{i}\n{fmt_ts(r['start'])} --> {fmt_ts(r['end'])}\n{r['text']}\n")
    (outdir / f"{stem}.srt").write_text("\n".join(srt), encoding="utf-8")

    silences = detect_silence(src)
    cuts = {"silences": silences, "keep": [], "note": "keep 是建议保留的说话区间"}
    cursor = 0.0
    for st, en in silences:
        if st - cursor > 0.15:
            cuts["keep"].append([round(cursor, 3), round(st, 3)])
        cursor = en
    if dur - cursor > 0.15:
        cuts["keep"].append([round(cursor, 3), round(dur, 3)])
    (outdir / f"{stem}.cuts.json").write_text(
        json.dumps(cuts, ensure_ascii=False, indent=2), encoding="utf-8")

    saved = dur - sum(e - s for s, e in cuts["keep"])
    print(f"[停顿] {len(silences)} 处，剪掉约 {saved:.1f}s，成片约 {dur-saved:.1f}s")
    print(f"[输出] {outdir}  →  {stem}.srt / .txt / .json / .cuts.json")


if __name__ == "__main__":
    main()
