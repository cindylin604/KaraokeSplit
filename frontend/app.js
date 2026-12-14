/* 卡拉 OK 分離工作站 — 前端 */
'use strict';

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const state = {
  songs: [],
  song: null,
  key: 0,
  mode: 'karaoke',
  playing: false,
  lyricLines: [],
  pollTimer: null,
  jobTimer: null,
  deviceKind: 'cpu',
};

/* ------------------------------------------------------------------ 音訊引擎 */

const Audio = {
  ctx: null,
  gainInst: null,
  gainVoc: null,
  panInst: null,
  panVoc: null,
  srcInst: null,
  srcVoc: null,
  bufInst: null,
  bufVoc: null,
  playing: false,
  startedAt: 0,
  offset: 0,
  duration: 0,

  ensure() {
    if (this.ctx) return this.ctx;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    this.ctx = new Ctx({ latencyHint: 'playback' });
    this.gainInst = this.ctx.createGain();
    this.gainVoc = this.ctx.createGain();
    this.panInst = this.ctx.createStereoPanner();
    this.panVoc = this.ctx.createStereoPanner();
    this.gainInst.connect(this.panInst).connect(this.ctx.destination);
    this.gainVoc.connect(this.panVoc).connect(this.ctx.destination);
    return this.ctx;
  },

  async load(urlInst, urlVoc) {
    this.ensure();
    const [a, b] = await Promise.all([fetchBuf(urlInst), fetchBuf(urlVoc)]);
    this.bufInst = a ? await this.ctx.decodeAudioData(a) : null;
    this.bufVoc = b ? await this.ctx.decodeAudioData(b) : null;
    this.duration = Math.max(
      this.bufInst ? this.bufInst.duration : 0,
      this.bufVoc ? this.bufVoc.duration : 0
    );
    if (!this.playing) this.offset = Math.min(this.offset, this.duration);
  },

  stopSources() {
    for (const src of [this.srcInst, this.srcVoc]) {
      if (!src) continue;
      try { src.onended = null; src.stop(); } catch (e) { /* 已停止 */ }
    }
    this.srcInst = this.srcVoc = null;
  },

  position() {
    if (!this.ctx) return 0;
    if (!this.playing) return this.offset;
    return Math.min(this.duration, this.offset + (this.ctx.currentTime - this.startedAt));
  },

  async play() {
    if (!this.bufInst && !this.bufVoc) return;
    this.ensure();
    await this.ctx.resume();
    if (this.offset >= this.duration - 0.02) this.offset = 0;
    this.stopSources();
    const at = this.ctx.currentTime + 0.07;
    const start = this.offset;
    if (this.bufInst) {
      this.srcInst = this.ctx.createBufferSource();
      this.srcInst.buffer = this.bufInst;
      this.srcInst.connect(this.gainInst);
      this.srcInst.start(at, Math.min(start, this.bufInst.duration));
    }
    if (this.bufVoc) {
      this.srcVoc = this.ctx.createBufferSource();
      this.srcVoc.buffer = this.bufVoc;
      this.srcVoc.connect(this.gainVoc);
      this.srcVoc.start(at, Math.min(start, this.bufVoc.duration));
    }
    this.startedAt = at;
    this.playing = true;
    state.playing = true;
    $('#btn-play').textContent = '❚❚';
    startClock();
  },

  pause() {
    if (!this.playing) return;
    this.offset = this.position();
    this.playing = false;
    state.playing = false;
    this.stopSources();
    $('#btn-play').textContent = '▶';
  },

  seek(sec) {
    const wasPlaying = this.playing;
    if (wasPlaying) {
      this.pause();
      this.offset = clamp(sec, 0, this.duration);
      this.play();
    } else {
      this.offset = clamp(sec, 0, this.duration);
      renderTime();
    }
  },

  applyMix() {
    if (!this.ctx) return;
    const instPct = Number($('#f-inst').value);
    let vocPct = Number($('#f-voc').value);
    let panI = 0, panV = 0;

    if (state.mode === 'karaoke') { panI = -1; panV = 1; }
    else if (state.mode === 'inst') { vocPct = 0; }
    else if (state.mode === 'guide') { vocPct = Math.max(60, vocPct); }

    this.gainInst.gain.value = instPct / 100;
    this.gainVoc.gain.value = vocPct / 100;
    this.panInst.pan.value = panI;
    this.panVoc.pan.value = panV;
  },
};

function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

async function fetchBuf(url) {
  const res = await fetch(url);
  if (!res.ok) return null;
  return res.arrayBuffer();
}

/* ------------------------------------------------------------------ 時鐘 */

let clockRaf = null;
function startClock() {
  if (clockRaf) cancelAnimationFrame(clockRaf);
  const step = () => {
    if (!state.playing) return;
    const pos = Audio.position();
    if (pos >= Audio.duration - 0.03) {
      Audio.pause();
      Audio.offset = 0;
      renderTime();
      return;
    }
    renderTime();
    clockRaf = requestAnimationFrame(step);
  };
  clockRaf = requestAnimationFrame(step);
}

function renderTime() {
  const pos = Audio.position();
  const dur = Audio.duration || (state.song ? state.song.duration : 0);
  $('#t-cur').textContent = fmtTime(pos);
  $('#t-dur').textContent = fmtTime(dur);
  const pct = dur > 0 ? clamp((pos / dur) * 100, 0, 100) : 0;
  $('#playhead').style.left = pct + '%';
  const played = $('#played');
  if (played) played.style.width = pct + '%';
  renderLyric(pos);
  syncVideo(pos);
}

function fmtTime(sec) {
  sec = Math.max(0, sec || 0);
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return m + ':' + String(s).padStart(2, '0');
}

/* ------------------------------------------------------------------ 波形 */

function drawWave(peaks) {
  const canvas = $('#wave');
  const wrap = $('#wavewrap');
  const dpr = window.devicePixelRatio || 1;
  const w = wrap.clientWidth || 800;
  const h = 96;
  canvas.width = Math.floor(w * dpr);
  canvas.height = Math.floor(h * dpr);
  canvas.style.width = '100%';
  canvas.style.height = h + 'px';
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  if (!peaks || !peaks.length) return;

  const mid = h / 2;
  const bars = Math.max(1, Math.min(peaks.length, Math.floor(w / 3)));
  const step = peaks.length / bars;
  const barW = w / bars;

  for (let i = 0; i < bars; i++) {
    let peak = 0;
    const from = Math.floor(i * step);
    const to = Math.min(peaks.length, Math.floor((i + 1) * step));
    for (let j = from; j < to; j++) peak = Math.max(peak, peaks[j]);
    const bh = Math.max(1.5, peak * (h - 14));
    ctx.fillStyle = i % 2 ? 'rgba(255,182,72,0.72)' : 'rgba(255,182,72,0.55)';
    ctx.fillRect(i * barW + 0.4, mid - bh / 2, Math.max(1, barW - 1.4), bh);
  }
}

/* ------------------------------------------------------------------ 歌曲清單 */

async function loadSongs(keepSelection = true) {
  const res = await fetch('/api/songs');
  const data = await res.json();
  state.songs = data.songs || [];
  renderSongList();
  const hasJob = state.songs.some((s) => s.job);
  if (hasJob && !state.pollTimer) {
    state.pollTimer = setInterval(() => loadSongs(), 2500);
  } else if (!hasJob && state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
  if (keepSelection && state.song) {
    const fresh = state.songs.find((s) => s.id === state.song.id);
    if (fresh) state.song = fresh;
  }
}

function renderSongList() {
  const box = $('#songlist');
  box.innerHTML = '';
  if (!state.songs.length) {
    box.innerHTML = '<p class="hint" style="padding:8px 4px">還沒有歌曲，先上傳一個檔案。</p>';
    return;
  }
  for (const song of state.songs) {
    const el = document.createElement('div');
    el.className = 'song' + (state.song && state.song.id === song.id ? ' active' : '');
    const art = song.thumb
      ? `<img src="/api/media/${song.id}/${song.thumb}" alt="" />`
      : (song.has_video ? '🎬' : '🎵');
    const statusText = {
      uploading: '等待中', preparing: '抽音軌…', ready_to_split: '待分離',
      separating: 'AI 分離中…', ready: '完成', error: '失敗',
    }[song.status] || song.status;
    const pct = song.job_progress ? Math.round(song.job_progress * 100) : 0;
    el.innerHTML = `
      <div class="art">${art}</div>
      <div class="meta">
        <b>${escapeHtml(song.title || song.filename || '未命名')}</b>
        <span>${escapeHtml(statusText)} · ${fmtTime(song.duration)}</span>
        ${song.job ? `<div class="mini-bar"><i style="width:${pct}%"></i></div>` : ''}
      </div>`;
    el.onclick = () => selectSong(song.id);
    box.appendChild(el);
  }
}

function escapeHtml(text) {
  return String(text || '').replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}

async function selectSong(id) {
  const res = await fetch('/api/songs/' + id);
  if (!res.ok) return;
  const song = await res.json();
  state.song = song;
  state.key = song.key || 0;
  renderSongList();
  await openSong(song);
}

async function openSong(song) {
  $('#empty').hidden = true;
  $('#player').hidden = false;
  $('#p-title').textContent = song.title || song.filename;
  const bits = [];
  if (song.has_video) bits.push(`${song.width}×${song.height} 影片`);
  bits.push(`${song.audio_codec || '音訊'} · ${fmtTime(song.duration)}`);
  if (song.model) bits.push(song.model);
  if (song.videos && (song.videos.instrumental || song.videos.karaoke)) bits.push('伴奏 MP4 ✓');
  $('#p-sub').textContent = bits.join(' · ');

  const badge = $('#p-badge');
  if (song.status === 'ready') {
    badge.textContent = song.engine === 'ai' ? 'AI 已分離' : '快速已分離';
    badge.classList.remove('pending');
  } else if (song.status === 'error') {
    badge.textContent = '失敗：' + (song.error || '未知錯誤');
    badge.classList.add('pending');
  } else {
    badge.textContent = '尚未分離';
    badge.classList.add('pending');
  }

  $('#lyrics').value = song.lyrics || '';
  state.lyricLines = parseLyrics(song.lyrics || '');
  drawWave(song.peaks || []);
  $('#key-val').textContent = fmtKey(state.key);

  const ready = song.status === 'ready';
  $('#btn-play').disabled = !ready;
  $('#card-split').style.display = '';
  $('#btn-ai').disabled = false;
  $('#btn-fast').disabled = false;
  $('#btn-ai').textContent = ready ? '重新 AI 分離' : 'AI 高品質分離';

  Audio.stopSources();
  state.playing = false;
  $('#btn-play').textContent = '▶';
  Audio.offset = 0;

  if (ready && song.paths) {
    setJob('載入音軌…', 0.2, '');
    try {
      await Audio.load(song.paths.instrumental, song.paths.vocals);
      Audio.applyMix();
      renderTime();
      setJob('就緒', 1, '');
      setTimeout(hideJob, 600);
    } catch (err) {
      setJob('載入失敗：' + err.message, 0, '');
    }
  } else {
    Audio.bufInst = Audio.bufVoc = null;
    Audio.duration = song.duration || 0;
    renderTime();
  }
  setupVideo(song);
  updateMp4Controls(song);

  // 重新整理頁面時，若這首歌還有工作在跑，接回進度顯示
  if (song.job && !state.jobTimer) {
    pollJob(song.job, async () => {
      const fresh = await (await fetch('/api/songs/' + song.id)).json();
      state.song = fresh;
      state.key = fresh.key || 0;
      await openSong(fresh);
      hideJob();
    });
  }
}

/* ------------------------------------------------------------------ 模式 / 音量 / KEY */

function setMode(mode) {
  state.mode = mode;
  $$('#modes button').forEach((b) => b.classList.toggle('on', b.dataset.mode === mode));
  Audio.applyMix();
  const hint = $('#chanhint');
  if (hint) {
    hint.innerHTML = mode === 'karaoke'
      ? '現在：<b>左聲道 = 伴奏</b>　<b>右聲道 = 人聲</b>（耳機聽會偏一邊，接卡拉 OK 擴大機才正常）'
      : mode === 'inst'
        ? '現在：<b>純伴奏</b>（人聲完全靜音，雙聲道）'
        : '現在：<b>導唱</b>（伴奏 + 人聲混在雙聲道，適合先熟悉旋律）';
  }
}

$('#modes').addEventListener('click', (e) => {
  const btn = e.target.closest('button[data-mode]');
  if (btn) setMode(btn.dataset.mode);
});

for (const id of ['f-inst', 'f-voc']) {
  const input = $('#' + id);
  input.addEventListener('input', () => {
    const out = id === 'f-inst' ? $('#out-inst') : $('#out-voc');
    out.textContent = input.value + '%';
    Audio.applyMix();
  });
}

async function changeKey(delta) {
  if (!state.song) return;
  const next = clamp((state.key || 0) + delta, -12, 12);
  if (next === state.key) return;
  await applyKey(next);
}

async function applyKey(target) {
  const song = state.song;
  if (!song) return;
  setJob(`變調 ${fmtKey(target)}…`, 0.05, '送出請求');
  const res = await fetch(`/api/songs/${song.id}/key`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ semitones: target }),
  });
  if (!res.ok) {
    setJob('變調失敗', 0, (await res.text()).slice(0, 200));
    return;
  }
  const data = await res.json();
  if (data.job) {
    await pollJob(data.job, async () => {
      const fresh = await (await fetch('/api/songs/' + song.id)).json();
      state.song = fresh;
      state.key = fresh.key || 0;
      $('#key-val').textContent = fmtKey(state.key);
      await reloadAudio();
    });
  } else {
    state.key = data.key;
    $('#key-val').textContent = fmtKey(state.key);
    await reloadAudio();
  }
  hideJob();
}

async function reloadAudio() {
  const song = state.song;
  if (!song || !song.paths) return;
  const pos = Audio.position();
  const wasPlaying = state.playing;
  Audio.pause();
  await Audio.load(song.paths.instrumental, song.paths.vocals);
  Audio.applyMix();
  Audio.offset = Math.min(pos, Audio.duration - 0.05);
  renderTime();
  if (wasPlaying) await Audio.play();
}

function fmtKey(n) { return (n > 0 ? '+' : '') + n; }

/* ------------------------------------------------------------------ 歌詞 */

function parseLyrics(text) {
  if (!text) return [];
  const lines = [];
  const re = /\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]/g;
  for (const raw of text.split(/\r?\n/)) {
    const stamps = [];
    let m;
    re.lastIndex = 0;
    while ((m = re.exec(raw))) {
      const sec = Number(m[1]) * 60 + Number(m[2]) + (m[3] ? Number('0.' + m[3]) : 0);
      stamps.push(sec);
    }
    const body = raw.replace(re, '').trim();
    if (!body) continue;
    if (!stamps.length) { continue; }
    for (const t of stamps) lines.push({ t, text: body });
  }
  lines.sort((a, b) => a.t - b.t);
  return lines;
}

function renderLyric(pos) {
  const box = $('#lyricline');
  if (!box) return;
  if (!state.lyricLines.length) { box.textContent = ''; return; }
  let current = null;
  for (const line of state.lyricLines) {
    if (line.t <= pos + 0.15) current = line; else break;
  }
  box.textContent = current ? current.text : '';
}

/* ------------------------------------------------------------------ 影片背景 */

function setupVideo(song) {
  const video = $('#video');
  if (song.has_video && song.paths && song.paths.source) {
    video.src = song.paths.source;
    video.hidden = false;
    video.muted = true;
    video.loop = true;
  } else {
    video.removeAttribute('src');
    video.hidden = true;
  }
}

function syncVideo(pos) {
  const video = $('#video');
  if (!video || video.hidden || !video.src) return;
  if (state.playing) {
    if (video.readyState >= 1 && Math.abs(video.currentTime - pos) > 0.60) {
      video.currentTime = pos;
    }
    if (video.paused) video.play().catch(() => {});
  } else if (!video.paused) {
    video.pause();
  }
}

/* ------------------------------------------------------------------ 上傳 */

$('#file').addEventListener('change', async (e) => {
  const files = Array.from(e.target.files || []);
  e.target.value = '';
  for (const file of files) await uploadFile(file);
});

function setupDrop() {
  const drop = $('#drop');
  for (const type of ['dragenter', 'dragover']) {
    drop.addEventListener(type, (e) => {
      e.preventDefault(); drop.classList.add('over');
    });
  }
  for (const type of ['dragleave', 'drop']) {
    drop.addEventListener(type, (e) => {
      e.preventDefault(); drop.classList.remove('over');
    });
  }
  drop.addEventListener('drop', async (e) => {
    const files = Array.from((e.dataTransfer && e.dataTransfer.files) || []);
    for (const file of files) await uploadFile(file);
  });
  drop.addEventListener('click', () => $('#file').click());
}

function uploadFile(file) {
  return new Promise((resolve) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/upload?name=' + encodeURIComponent(file.name));
    xhr.upload.onprogress = (e) => {
      if (!e.lengthComputable) return;
      const pct = e.loaded / e.total;
      setJob(`上傳 ${file.name}`, pct, `${(e.loaded / 1048576).toFixed(1)} / ${(e.total / 1048576).toFixed(1)} MB`);
    };
    xhr.onload = async () => {
      if (xhr.status >= 400) {
        setJob('上傳失敗', 0, xhr.responseText.slice(0, 200));
        resolve();
        return;
      }
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch (err) { /* 忽略 */ }
      await loadSongs();
      if (data.song && data.song.id) {
        await selectSong(data.song.id);
        if (data.job) {
          await pollJob(data.job, async () => {
            const fresh = await (await fetch('/api/songs/' + data.song.id)).json();
            state.song = fresh;
            renderSongList();
            openSong(fresh);
          });
        }
      }
      hideJob();
      resolve();
    };
    xhr.onerror = () => { setJob('上傳中斷', 0, '請確認服務是否仍在執行'); resolve(); };
    xhr.send(file);
  });
}

/* ------------------------------------------------------------------ 工作 */

function setJob(label, progress, step) {
  const card = $('#jobcard');
  card.hidden = false;
  $('#job-label').textContent = label || '處理中';
  $('#job-pct').textContent = Math.round(clamp(progress, 0, 1) * 100) + '%';
  $('#job-bar').style.width = clamp(progress, 0, 1) * 100 + '%';
  $('#job-step').textContent = step || '';
}

function hideJob() {
  if (state.jobTimer) { clearTimeout(state.jobTimer); state.jobTimer = null; }
  $('#jobcard').hidden = true;
  $('#job-log').textContent = '';
}

function pollJob(jobId, onDone) {
  return new Promise((resolve) => {
    const tick = async () => {
      let job = null;
      try {
        const res = await fetch('/api/jobs/' + jobId);
        if (!res.ok) { resolve(); return; }
        job = await res.json();
      } catch (err) {
        state.jobTimer = setTimeout(tick, 1500);
        return;
      }
      setJob(job.label || '處理中', job.progress || 0, job.step || '');
      $('#job-log').textContent = (job.log || []).slice(-6).join('\n');

      if (job.status === 'running' || job.status === 'queued') {
        state.jobTimer = setTimeout(tick, 800);
        return;
      }
      if (job.status === 'error') {
        setJob('失敗', 0, job.error || '未知錯誤');
        $('#job-log').textContent = (job.log || []).slice(-8).join('\n');
        resolve();
        return;
      }
      setJob('完成', 1, job.step || '');
      if (onDone) { try { await onDone(job); } catch (err) { console.warn(err); } }
      loadSongs();
      resolve();
    };
    tick();
  });
}

/* ------------------------------------------------------------------ 分離 / 匯出 */

async function startSeparate(mode) {
  if (!state.song) return;
  const model = $('#model').value;
  const res = await fetch(`/api/songs/${state.song.id}/separate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode, model }),
  });
  if (!res.ok) {
    setJob('無法開始分離', 0, (await res.text()).slice(0, 200));
    return;
  }
  const data = await res.json();
  await pollJob(data.job, async () => {
    const fresh = await (await fetch('/api/songs/' + state.song.id)).json();
    state.song = fresh;
    state.key = fresh.key || 0;
    await openSong(fresh);
  });
  hideJob();
}

function selectedKinds() {
  return $$('.checks input:checked').map((i) => i.value);
}

/* ------------------------------------------------------------------ MP4 合成 */

function updateMp4Controls(song) {
  const btn = $('#btn-mp4');
  const link = $('#link-mp4');
  if (!btn || !link) return;

  const videos = (song && song.videos) || {};
  const canMux = !!(song && song.has_video && song.status === 'ready');
  btn.disabled = !canMux;
  btn.textContent = canMux
    ? (videos.instrumental ? '重新合成伴奏 MP4' : '合成伴奏 MP4')
    : '合成伴奏 MP4';
  btn.title = canMux
    ? '把伴奏音軌（卡拉 OK 左聲道的內容）換回原影片'
    : '需要上傳影片並完成分離';

  const main = (song && song.primary_video) || videos.instrumental || videos.karaoke;
  if (main) {
    link.href = main;
    link.download = (song.title || 'karaoke') + '.mp4';
    link.hidden = false;
    link.textContent = videos.instrumental ? '下載伴奏 MP4' : '下載 MP4';
  } else {
    link.hidden = true;
    link.removeAttribute('href');
  }
}

async function buildMp4() {
  const song = state.song;
  if (!song) return;
  if (!song.has_video) {
    setJob('無法合成 MP4', 0, '這首歌沒有影像串流');
    return;
  }
  setJob('合成伴奏 MP4…', 0.05, '送出請求');
  const res = await fetch(`/api/songs/${song.id}/mux`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ kinds: ['instrumental'], key: state.key || 0 }),
  });
  if (!res.ok) {
    setJob('合成失敗', 0, (await res.text()).slice(0, 200));
    return;
  }
  const data = await res.json();
  await pollJob(data.job, async () => {
    const fresh = await (await fetch('/api/songs/' + song.id)).json();
    state.song = fresh;
    updateMp4Controls(fresh);
    if (fresh.videos && fresh.videos.instrumental) {
      setJob('伴奏 MP4 已完成', 1, '可按「下載伴奏 MP4」');
      setTimeout(hideJob, 2200);
    }
  });
}

$('#btn-mp4').addEventListener('click', buildMp4);

$('#btn-ai').addEventListener('click', () => startSeparate('ai'));
$('#btn-fast').addEventListener('click', () => startSeparate('fast'));

$('#btn-zip').addEventListener('click', () => {
  if (!state.song) return;
  const kinds = selectedKinds().join(',');
  const a = document.createElement('a');
  a.href = `/api/songs/${state.song.id}/export.zip?kinds=${encodeURIComponent(kinds)}`;
  a.click();
});

$('#btn-save').addEventListener('click', async () => {
  if (!state.song) return;
  const dest_dir = $('#dest').value.trim();
  const kinds = selectedKinds();
  const res = await fetch(`/api/songs/${state.song.id}/export`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ dest_dir, kinds }),
  });
  if (!res.ok) { setJob('存檔失敗', 0, (await res.text()).slice(0, 200)); return; }
  const data = await res.json();
  await pollJob(data.job, (job) => {
    if (job.result && job.result.folder) {
      setJob('已存到資料夾', 1, job.result.folder + `（${job.result.saved} 個檔案）`);
    }
  });
});

$('#btn-lyrics').addEventListener('click', async () => {
  if (!state.song) return;
  const text = $('#lyrics').value;
  await fetch('/api/songs/' + state.song.id, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ lyrics: text }),
  });
  state.lyricLines = parseLyrics(text);
  setJob('歌詞已儲存', 1, '');
  setTimeout(hideJob, 1200);
});

$('#p-delete').addEventListener('click', async () => {
  if (!state.song) return;
  if (!confirm('確定要刪除《' + state.song.title + '》？')) return;
  await fetch('/api/songs/' + state.song.id, { method: 'DELETE' });
  Audio.pause();
  state.song = null;
  $('#player').hidden = true;
  $('#empty').hidden = false;
  loadSongs();
});

/* ------------------------------------------------------------------ 播放控制 */

$('#btn-play').addEventListener('click', () => {
  if (state.playing) Audio.pause(); else Audio.play();
  renderTime();
});

$('#btn-back').addEventListener('click', () => Audio.seek(Audio.position() - 5));
$('#btn-fwd').addEventListener('click', () => Audio.seek(Audio.position() + 5));

$('#wavewrap').addEventListener('click', (e) => {
  const rect = e.currentTarget.getBoundingClientRect();
  const ratio = clamp((e.clientX - rect.left) / rect.width, 0, 1);
  Audio.seek(ratio * (Audio.duration || 0));
});

$('#key-down').addEventListener('click', () => changeKey(-1));
$('#key-up').addEventListener('click', () => changeKey(1));
$('#key-reset').addEventListener('click', () => applyKey(0));

$('#refresh').addEventListener('click', () => loadSongs());

document.addEventListener('keydown', (e) => {
  if (e.target.matches('input, textarea, select')) return;
  if (e.code === 'Space') { e.preventDefault(); state.playing ? Audio.pause() : Audio.play(); }
  if (e.code === 'ArrowUp') { e.preventDefault(); changeKey(1); }
  if (e.code === 'ArrowDown') { e.preventDefault(); changeKey(-1); }
  if (e.code === 'ArrowLeft') Audio.seek(Audio.position() - 5);
  if (e.code === 'ArrowRight') Audio.seek(Audio.position() + 5);
});

/* ------------------------------------------------------------------ 系統資訊 */

async function loadSystem() {
  const res = await fetch('/api/system');
  const data = await res.json();
  const sep = data.separator || {};
  const models = (sep.models || []).filter((m) => true);
  const select = $('#model');
  select.innerHTML = models
    .map((m) => `<option value="${m.key}">${m.name}${m.downloaded ? '' : '（需下載）'}</option>`)
    .join('');
  if (models.length) select.value = sep.default_model || models[0].key;

  const engine = $('#engine');
  const kind = sep.device_kind || 'cpu';
  const kindLabel = { cuda: 'GPU · CUDA', dml: 'GPU · DirectML', cpu: 'CPU' }[kind] || 'CPU';
  const deviceBadge = `<span class="dev dev-${kind}">${escapeHtml(kindLabel)}</span>`;
  const deviceName = sep.device_name && kind !== 'cpu'
    ? `<br><span class="devname">${escapeHtml(sep.device_name)}${sep.vram_mb ? ' · ' + sep.vram_mb + ' MB' : ''}</span>`
    : '';
  const hint = sep.install_hint || {};

  if (sep.ai_available) {
    engine.innerHTML = `<b>AI 分離已就緒</b> ${deviceBadge}${deviceName}`
      + `<br>${escapeHtml(sep.engine || '')}`
      + `<br>模型：${models.filter((m) => m.downloaded).length}/${models.length} 已下載`
      + (hint.needed ? `<br><span class="warn">${escapeHtml(hint.text)}</span>` : '')
      + `<br><button class="mini" data-act="refresh-device" title="重新偵測運算裝置">↻ 重新偵測</button>`;
  } else {
    engine.innerHTML = `<span class="warn">AI 分離套件未安裝</span><br>目前只能用「快速分離」`
      + '<br><small>執行 scripts\\install.ps1 安裝後即可使用 AI</small>';
  }

  const speedHint = {
    cuda: 'GPU 加速已啟用，速度通常是 CPU 的 5–15 倍。',
    dml: 'DirectML 加速已啟用（若出錯請改用 CPU 版）。',
    cpu: '目前用 CPU 推論。若這台有 NVIDIA 顯卡，請執行 scripts\\install.ps1。',
  }[kind];
  $('#split-hint').textContent = sep.ai_available
    ? `AI 分離使用 UVR MDX-Net 模型，首次會下載約 50–70 MB。${speedHint}`
    : '目前環境沒有 AI 分離套件，只能用快速（頻譜）分離。';

  state.deviceKind = kind;
}

async function refreshDevice() {
  try {
    const res = await fetch('/api/device/refresh', { method: 'POST' });
    const data = await res.json();
    setJob('運算裝置：' + (data.name || data.kind), 1, data.reason || '');
    await loadSystem();
    setTimeout(hideJob, 2500);
  } catch (err) {
    setJob('重新偵測失敗', 0, String(err));
  }
}

$('#engine').addEventListener('click', (e) => {
  if (e.target.closest('[data-act="refresh-device"]')) refreshDevice();
});

/* ------------------------------------------------------------------ 歌詞列 */

function insertLyricLine() {
  const bar = document.createElement('div');
  bar.id = 'lyricline';
  bar.className = 'lyricline';
  $('.player .timebar').insertAdjacentElement('afterend', bar);

  const played = document.createElement('div');
  played.id = 'played';
  played.className = 'played';
  $('#wavewrap').insertBefore(played, $('#playhead'));
}

/* ------------------------------------------------------------------ 啟動 */

(async function boot() {
  setupDrop();
  insertLyricLine();
  await loadSystem();
  await loadSongs(false);
  window.addEventListener('resize', () => {
    if (state.song) drawWave(state.song.peaks || []);
  });
})();
