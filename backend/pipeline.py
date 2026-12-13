"""歌曲處理流程：抽音軌 → AI 分離 → 產生伴奏／導唱／卡拉 OK 左右聲道 → 變調。"""

from __future__ import annotations

import shutil
from pathlib import Path

from . import config, jobs, library, media, separator


def _song_path(song_id: str, name: str) -> Path:
    return library.song_dir(song_id) / name


def progress(job: dict, value: float, step: str) -> None:
    job["progress"] = max(0.0, min(1.0, float(value)))
    job["step"] = step


def _find_source(song_id: str) -> Path | None:
    meta = library.load(song_id)
    if not meta:
        return None
    name = meta.get("source_file")
    if not name:
        return None
    path = _song_path(song_id, name)
    return path if path.exists() else None


# ------------------------------------------------------------------ 準備階段

@jobs.handler("prepare")
def prepare(job: dict) -> dict:
    try:
        return _prepare(job)
    except Exception as exc:
        library.update(job["song"], status="error", error=str(exc))
        raise


def _prepare(job: dict) -> dict:
    sid = job["song"]
    meta = library.load(sid)
    if meta is None:
        raise RuntimeError("找不到這首歌")

    src = _find_source(sid)
    if src is None:
        raise RuntimeError("找不到原始檔案")

    progress(job, 0.05, "讀取檔案資訊")
    info = media.probe(src)
    if not info["has_audio"]:
        raise RuntimeError("這個檔案沒有音軌，無法製作卡拉 OK")

    progress(job, 0.15, "抽取音軌")
    audio_wav = _song_path(sid, "audio.wav")
    media.extract_audio(src, audio_wav, config.SAMPLE_RATE)
    jobs.log_to(job["id"], f"已抽取音軌，長度 {info['duration']:.1f} 秒")

    progress(job, 0.7, "分析波形")
    peaks = media.peaks_from_audio(audio_wav, 1400)

    thumb = ""
    if info["has_video"]:
        progress(job, 0.85, "截取畫面")
        png = _song_path(sid, "thumb.jpg")
        if media.extract_frame(src, png, min(5.0, max(0.5, info["duration"] * 0.2))):
            thumb = "thumb.jpg"

    meta.update({
        "status": "ready_to_split",
        "duration": info["duration"],
        "has_video": info["has_video"],
        "width": info["width"],
        "height": info["height"],
        "video_codec": info["video_codec"],
        "audio_codec": info["audio_codec"],
        "peaks": peaks,
        "thumb": thumb,
        "error": "",
    })
    if not meta.get("title") or meta["title"] == Path(meta["filename"]).stem:
        meta["title"] = Path(meta["filename"]).stem
    library.save(meta)
    progress(job, 1.0, "就緒")
    return {"status": "ready_to_split"}


# ------------------------------------------------------------------ 分離階段

@jobs.handler("separate")
def separate(job: dict) -> dict:
    try:
        return _separate(job)
    except Exception as exc:
        meta = library.load(job["song"])
        fallback = "ready" if meta and meta.get("status") == "ready" else "ready_to_split"
        library.update(job["song"], status=fallback, error=str(exc))
        raise


def _separate(job: dict) -> dict:
    sid = job["song"]
    meta = library.load(sid)
    if meta is None:
        raise RuntimeError("找不到這首歌")

    params = job.get("params") or {}
    mode = params.get("mode", "ai")
    model_key = params.get("model", separator.DEFAULT_MODEL_KEY)

    audio_wav = _song_path(sid, "audio.wav")
    if not audio_wav.exists():
        src = _find_source(sid)
        if src is None:
            raise RuntimeError("找不到原始檔案")
        media.extract_audio(src, audio_wav, config.SAMPLE_RATE)

    out_dir = _song_path(sid, "stems")
    if out_dir.exists():
        shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    def cb(value: float, step: str) -> None:
        progress(job, 0.03 + 0.77 * value, step)

    if mode == "fast":
        jobs.log_to(job["id"], "使用內建快速頻譜分離")
        result = separator.separate_fast(
            audio_wav, out_dir, progress_cb=cb,
            log=lambda m: jobs.log_to(job["id"], m),
        )
    else:
        model_label = separator.AI_MODELS.get(model_key, ("", model_key, ""))[1]
        jobs.log_to(job["id"], f"使用 AI 分離模型：{model_label}")
        result = separator.separate_ai(
            audio_wav, out_dir, model_key=model_key,
            progress_cb=cb, log=lambda m: jobs.log_to(job["id"], m),
        )

    vocals_wav = Path(result["vocals"])
    inst_wav = Path(result["instrumental"])

    progress(job, 0.82, "製作伴奏與導唱")
    inst_mp3 = _song_path(sid, "instrumental.mp3")
    voc_mp3 = _song_path(sid, "vocals.mp3")
    media.encode_mp3(inst_wav, inst_mp3)
    media.encode_mp3(vocals_wav, voc_mp3)

    progress(job, 0.9, "製作卡拉 OK 左右聲道")
    karaoke_mp3 = _song_path(sid, "karaoke.mp3")
    media.build_karaoke_stereo(inst_wav, vocals_wav, karaoke_mp3)

    mix_wav = _song_path(sid, "mix.tmp.wav")
    media.build_mix_wav(inst_wav, vocals_wav, mix_wav, vocal_gain=0.30)
    media.encode_mp3(mix_wav, _song_path(sid, "mix.mp3"))
    mix_wav.unlink(missing_ok=True)

    progress(job, 0.96, "分析波形")
    peaks = media.peaks_from_audio(inst_wav, 1400)

    # 清掉舊的變調快取，避免與新分離結果不一致
    shutil.rmtree(_song_path(sid, "key"), ignore_errors=True)

    meta.update({
        "status": "ready",
        "engine": result["engine"],
        "model": result["model"],
        "key": 0,
        "peaks": peaks,
        "files": {
            "instrumental": "instrumental.mp3",
            "vocals": "vocals.mp3",
            "karaoke": "karaoke.mp3",
            "mix": "mix.mp3",
            "instrumental_wav": "stems/instrumental.wav",
            "vocals_wav": "stems/vocals.wav",
        },
        "error": "",
    })
    library.save(meta)
    progress(job, 1.0, "完成")
    return {"status": "ready", "engine": result["engine"], "model": result["model"]}


# ------------------------------------------------------------------ 變調階段

def key_folder(song_id: str, semitones: int) -> Path:
    return _song_path(song_id, f"key/{semitones:+d}")


def ensure_key(song_id: str, semitones: int, job: dict | None = None) -> dict:
    semitones = max(-12, min(12, int(semitones)))
    meta = library.load(song_id)
    if meta is None:
        raise RuntimeError("找不到這首歌")
    if meta.get("status") != "ready":
        raise RuntimeError("這首歌還沒完成分離")

    folder = key_folder(song_id, semitones)
    inst_mp3 = folder / "instrumental.mp3"
    voc_mp3 = folder / "vocals.mp3"
    kara_mp3 = folder / "karaoke.mp3"
    mix_mp3 = folder / "mix.mp3"

    if semitones == 0:
        # 原 KEY 直接用主資料夾的檔案，不另外複製一份
        library.update(song_id, key=0)
        return {
            "key": 0,
            "instrumental": "instrumental.mp3",
            "vocals": "vocals.mp3",
            "karaoke": "karaoke.mp3",
            "mix": "mix.mp3",
        }

    if not (inst_mp3.exists() and voc_mp3.exists()):
        folder.mkdir(parents=True, exist_ok=True)
        base_inst = _song_path(song_id, "stems/instrumental.wav")
        base_voc = _song_path(song_id, "stems/vocals.wav")
        if not base_inst.exists():
            base_inst = _song_path(song_id, "instrumental.mp3")
        if not base_voc.exists():
            base_voc = _song_path(song_id, "vocals.mp3")

        if job:
            progress(job, 0.15, f"伴奏變調 {semitones:+d} 半音")
        media.shift_key(base_inst, inst_mp3, semitones)
        if job:
            progress(job, 0.55, f"人聲變調 {semitones:+d} 半音")
        media.shift_key(base_voc, voc_mp3, semitones)

    if not kara_mp3.exists():
        if job:
            progress(job, 0.75, "合成卡拉 OK 聲道")
        media.build_karaoke_stereo(inst_mp3, voc_mp3, kara_mp3)
    if not mix_mp3.exists():
        if job:
            progress(job, 0.9, "合成混音")
        media.build_mix_wav(inst_mp3, voc_mp3, folder / "mix.tmp.wav", vocal_gain=0.30)
        media.encode_mp3(folder / "mix.tmp.wav", mix_mp3)
        (folder / "mix.tmp.wav").unlink(missing_ok=True)

    prefix = f"key/{semitones:+d}/"
    library.update(song_id, key=semitones)
    return {
        "key": semitones,
        "instrumental": prefix + "instrumental.mp3",
        "vocals": prefix + "vocals.mp3",
        "karaoke": prefix + "karaoke.mp3",
        "mix": prefix + "mix.mp3",
    }


@jobs.handler("key")
def key_job(job: dict) -> dict:
    params = job.get("params") or {}
    result = ensure_key(job["song"], int(params.get("semitones", 0)), job)
    progress(job, 1.0, "完成")
    return result


@jobs.handler("export")
def export_job(job: dict) -> dict:
    params = job.get("params") or {}
    from . import exporter

    return exporter.export_song(
        job["song"],
        params.get("dest_dir") or "",
        params.get("kinds") or ["instrumental", "vocals", "karaoke", "mix", "original"],
        progress_cb=lambda v, s: progress(job, v, s),
    )
