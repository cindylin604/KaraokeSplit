"""FFmpeg 影音處理：抽音軌、波形峰值、變調、卡拉 OK 左右聲道混音、編碼。"""

from __future__ import annotations

import json
import math
import subprocess
import time
from pathlib import Path

import numpy as np

from . import config

VIDEO_EXT = {
    ".mp4", ".m4v", ".mov", ".mkv", ".avi", ".webm", ".flv",
    ".wmv", ".mpg", ".mpeg", ".ts", ".3gp", ".ogv",
}
AUDIO_EXT = {
    ".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".oga",
    ".opus", ".wma", ".aiff", ".aif", ".ape", ".alac", ".amr", ".ac3",
}
SUPPORTED_EXT = VIDEO_EXT | AUDIO_EXT


class MediaError(RuntimeError):
    pass


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise MediaError((proc.stderr or proc.stdout or "FFmpeg 執行失敗").strip()[:1500])


def ffmpeg(*args: str) -> None:
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args])


def probe(path: str | Path) -> dict:
    """回傳容器資訊：長度、是否有影格、影像尺寸等。"""
    cmd = [
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise MediaError("無法解析此檔案，請確認格式是否支援。")
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:  # pragma: no cover
        raise MediaError("FFprobe 輸出無法解析") from exc

    streams = data.get("streams", [])
    fmt = data.get("format", {})
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition", {}) or {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    try:
        duration = float(fmt.get("duration") or (audio or {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0

    width = int(video.get("width") or 0) if video else 0
    height = int(video.get("height") or 0) if video else 0

    return {
        "duration": round(duration, 3),
        "has_video": bool(video),
        "has_audio": bool(audio),
        "width": width,
        "height": height,
        "video_codec": (video or {}).get("codec_name", ""),
        "audio_codec": (audio or {}).get("codec_name", ""),
        "container": fmt.get("format_name", ""),
        "size": int(fmt.get("size") or 0),
    }


def extract_audio(src: str | Path, dst_wav: str | Path, sample_rate: int = 44100) -> None:
    """把任意影音檔的音軌抽成 float32 立體聲 WAV。"""
    ffmpeg(
        "-i", str(src),
        "-map", "0:a:0",
        "-vn",
        "-ac", "2",
        "-ar", str(sample_rate),
        "-c:a", "pcm_f32le",
        str(dst_wav),
    )


def read_wav(path: str | Path) -> tuple[int, np.ndarray]:
    from scipy.io import wavfile

    sr, data = wavfile.read(str(path))
    data = np.asarray(data)
    if data.dtype == np.int16:
        data = data.astype(np.float32) / 32768.0
    elif data.dtype == np.int32:
        data = data.astype(np.float32) / 2147483648.0
    else:
        data = data.astype(np.float32)
    if data.ndim == 1:
        data = np.stack([data, data], axis=-1)
    return sr, data


def load_audio(path: str | Path, sample_rate: int = 44100) -> tuple[int, np.ndarray]:
    """讀取任意音檔（MP3/WAV/…）：非 WAV 先用 FFmpeg 解成暫存 WAV。"""
    path = Path(path)
    if path.suffix.lower() == ".wav":
        return read_wav(path)

    config.TMP_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.TMP_DIR / f"decode_{abs(hash(str(path))) % 100000:05d}_{int(time.time() * 1000) % 100000}.wav"
    try:
        ffmpeg("-i", str(path), "-vn", "-ac", "2", "-ar", str(sample_rate),
               "-c:a", "pcm_f32le", str(tmp))
        return read_wav(tmp)
    finally:
        tmp.unlink(missing_ok=True)


def write_wav(path: str | Path, sample_rate: int, data: np.ndarray) -> None:
    from scipy.io import wavfile

    out = np.asarray(data, dtype=np.float32)
    if out.ndim == 1:
        out = np.stack([out, out], axis=-1)
    peak = float(np.max(np.abs(out)) + 1e-9)
    if peak > 0.99:
        out = out * (0.98 / peak)
    wavfile.write(str(path), sample_rate, (np.clip(out, -1.0, 1.0) * 32767.0).astype(np.int16))


def encode_mp3(wav_path: str | Path, mp3_path: str | Path, bitrate: str = "192k") -> None:
    ffmpeg(
        "-i", str(wav_path),
        "-vn", "-ar", "44100", "-ac", "2",
        "-c:a", "libmp3lame", "-b:a", bitrate,
        str(mp3_path),
    )


def shift_key(src: str | Path, dst: str | Path, semitones: int) -> None:
    """用 rubberband 變調不變速。"""
    semitones = max(-12, min(12, int(semitones)))
    if semitones == 0:
        ffmpeg("-i", str(src), "-vn", "-ar", "44100", "-ac", "2",
               "-c:a", "libmp3lame", "-b:a", "192k", str(dst))
        return
    factor = math.pow(2.0, semitones / 12.0)
    ffmpeg(
        "-i", str(src), "-vn",
        "-af", f"rubberband=pitch={factor:.8f}:tempo=1.0:formant=preserved",
        "-ar", "44100", "-ac", "2",
        "-c:a", "libmp3lame", "-b:a", "192k",
        str(dst),
    )


def _mono(data: np.ndarray) -> np.ndarray:
    return np.mean(data, axis=1) if data.ndim == 2 else data


def peaks_from_audio(path: str | Path, buckets: int = 1400) -> list[float]:
    """把音檔縮成給前端畫波形用的峰值陣列（0~1）。"""
    sr, data = load_audio(path)
    mono = _mono(data)
    if mono.size == 0:
        return []
    step = max(1, int(math.ceil(mono.size / buckets)))
    usable = (mono.size // step) * step
    if usable == 0:
        return [0.0]
    frames = mono[:usable].reshape(-1, step)
    values = np.max(np.abs(frames), axis=1).astype(np.float32)
    peak = float(values.max() + 1e-9)
    return [round(float(v / peak), 4) for v in values]


def build_karaoke_stereo(
    instrumental_wav: str | Path,
    vocals_wav: str | Path,
    out_mp3: str | Path,
    vocal_gain: float = 1.0,
    inst_gain: float = 1.0,
    tmp_wav: str | Path | None = None,
) -> None:
    """左聲道＝伴奏、右聲道＝人聲，標準卡拉 OK 雙聲道格式。"""
    sr_i, inst = load_audio(instrumental_wav)
    sr_v, voc = load_audio(vocals_wav)
    if sr_i != sr_v:
        raise MediaError("取樣率不一致，無法合併")
    length = min(inst.shape[0], voc.shape[0])
    left = _mono(inst[:length]) * float(inst_gain)
    right = _mono(voc[:length]) * float(vocal_gain)
    stereo = np.stack([left, right], axis=-1)

    peak = float(np.max(np.abs(stereo)) + 1e-9)
    if peak > 0.95:
        stereo = stereo * (0.92 / peak)

    target_wav = Path(tmp_wav) if tmp_wav else Path(out_mp3).with_suffix(".tmp.wav")
    write_wav(target_wav, sr_i, stereo)
    encode_mp3(target_wav, out_mp3)
    if not tmp_wav:
        Path(target_wav).unlink(missing_ok=True)


def build_mix_wav(
    instrumental_wav: str | Path,
    vocals_wav: str | Path,
    out_wav: str | Path,
    vocal_gain: float = 0.35,
    inst_gain: float = 1.0,
) -> None:
    """伴奏為主、人聲微量墊底（導唱輔助）的立體混音。"""
    sr_i, inst = load_audio(instrumental_wav)
    sr_v, voc = load_audio(vocals_wav)
    length = min(inst.shape[0], voc.shape[0])
    mix = inst[:length] * float(inst_gain) + voc[:length] * float(vocal_gain)
    write_wav(out_wav, sr_i, mix)


def extract_frame(src: str | Path, dst_png: str | Path, at_sec: float = 5.0) -> bool:
    """從影片抽一張封面圖；失敗回傳 False。"""
    try:
        ffmpeg("-ss", f"{max(0.0, at_sec):.2f}", "-i", str(src),
               "-frames:v", "1", "-vf", "scale=640:-2", str(dst_png))
        return Path(dst_png).exists() and Path(dst_png).stat().st_size > 0
    except MediaError:
        return False


def mux_video_with_audio(
    video_src: str | Path,
    audio_src: str | Path,
    out_path: str | Path,
    audio_bitrate: str = "192k",
    copy_video: bool = True,
) -> None:
    """把分離後的音軌換進原影片，輸出 MP4（影片不重新編碼，秒級完成）。

    - video_src 必須有影像串流
    - 音軌以 AAC 編碼（卡拉 OK 機器、手機、播放器都支援）
    - 影片較長時以 -shortest 對齊，避免尾巴靜音
    """
    info = probe(video_src)
    if not info["has_video"]:
        raise MediaError("這個檔案沒有影像串流，無法合成 MP4（請用音訊匯出）")

    args = [
        "-i", str(video_src),
        "-i", str(audio_src),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:a", "aac", "-b:a", audio_bitrate,
        "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        "-shortest",
    ]
    if copy_video:
        args += ["-c:v", "copy"]
    else:
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    args.append(str(out_path))
    ffmpeg(*args)


def duration_of(path: str | Path) -> float:
    try:
        return probe(path)["duration"]
    except MediaError:
        return 0.0
