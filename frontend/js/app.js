const $ = (id) => document.getElementById(id);

let systemData = null;
let visMode = "video";

// ---------------------------------------------------------------------------
// Navigation
// ---------------------------------------------------------------------------
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    const target = btn.dataset.tab;
    $(`tab-${target}`).classList.add("active");
    if (target === "models") loadModels();
    if (target === "gallery") loadGallery();
  });
});

document.querySelectorAll("#vis-mode-switch .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#vis-mode-switch .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    visMode = btn.dataset.vismode;
    $("vis-video-opts").style.display = visMode === "video" ? "block" : "none";
    $("vis-image-opts").style.display = visMode === "image" ? "block" : "none";
  });
});

$("sfx-mode").addEventListener("change", () => {
  const mode = $("sfx-mode").value;
  $("sfx-preset-wrap").style.display = mode === "dsp" ? "block" : "none";
  $("sfx-prompt-wrap").style.display = mode === "dsp" ? "none" : "block";
});

// ---------------------------------------------------------------------------
// API Helpers & Job Polling
// ---------------------------------------------------------------------------
async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    let msg = await res.text();
    try {
      const j = JSON.parse(msg);
      msg = j.detail || msg;
    } catch {}
    throw new Error(msg);
  }
  return res.json();
}

async function runJob(kindLabel, endpoint, payload) {
  $("job-title").textContent = kindLabel;
  $("job-pct").textContent = "5%";
  $("job-bar").style.width = "5%";
  $("job-msg").textContent = "Submitting job...";

  const { job_id } = await api(endpoint, {
    method: "POST",
    body: JSON.stringify(payload),
  });

  while (true) {
    await new Promise((r) => setTimeout(r, 850));
    const job = await api(`/api/jobs/${job_id}`);
    $("job-pct").textContent = `${job.progress}%`;
    $("job-bar").style.width = `${job.progress}%`;
    $("job-msg").textContent = job.message || job.status;

    if (job.status === "completed") {
      refreshSystemStatus();
      loadGallery();
      return job.result;
    }
    if (job.status === "failed") {
      throw new Error(job.error || job.message || "Job failed");
    }
  }
}

function renderAudioPreview(containerId, res) {
  const el = $(containerId);
  el.innerHTML = `
    <audio controls autoplay src="${res.url}"></audio>
    <div class="meta-bar">
      <span>${res.filename} (${res.duration_sec}s)</span>
      <a class="btn btn-ghost btn-sm" href="${res.url}" download="${res.filename}">Download</a>
    </div>
  `;
}

// ---------------------------------------------------------------------------
// System & Presets
// ---------------------------------------------------------------------------
async function refreshSystemStatus() {
  try {
    const data = await api("/api/system/status");
    systemData = data;
    const gpu = data.gpu;
    const gpuDot = $("gpu-pill").querySelector(".dot");
    if (gpu.cuda_available) {
      gpuDot.className = "dot dot-green";
      $("gpu-text").textContent = `${gpu.gpu_name} (${gpu.allocated_vram_mb}/${gpu.total_vram_mb} MB)`;
    } else {
      gpuDot.className = "dot dot-amber";
      $("gpu-text").textContent = `CPU Mode (${gpu.gpu_name})`;
    }

    const dFree = data.disks?.D?.free_gb ?? "?";
    $("disk-text").textContent = `D: ${dFree} GB Free`;

    if (data.colab_url) {
      $("colab-url-input").value = data.colab_url;
    }

    populateVoices();
    populateSfxPresets();
  } catch (err) {
    console.error("Status fetch error", err);
  }
}

function populateVoices() {
  if (!systemData) return;
  const edge = systemData.presets.edge_voices || [];
  const kokoro = systemData.presets.kokoro_voices || [];
  const all = [...edge, ...kokoro];

  for (const id of ["film-voice", "tts-voice"]) {
    const sel = $(id);
    if (sel.options.length > 0) continue;
    const autoOpt = document.createElement("option");
    autoOpt.value = "";
    autoOpt.textContent = "Auto-detect (Hindi/English)";
    sel.appendChild(autoOpt);
    all.forEach((v) => {
      const o = document.createElement("option");
      o.value = v.id;
      o.textContent = v.label;
      sel.appendChild(o);
    });
  }
}

function populateSfxPresets() {
  if (!systemData) return;
  const sel = $("sfx-preset");
  if (sel.options.length > 0) return;
  (systemData.presets.dsp_sfx || []).forEach((p) => {
    const o = document.createElement("option");
    o.value = p;
    o.textContent = p.replace(/_/g, " ").toUpperCase();
    sel.appendChild(o);
  });
}

$("btn-unload-gpu").addEventListener("click", async () => {
  await api("/api/gpu/unload", { method: "POST" });
  refreshSystemStatus();
});

// ---------------------------------------------------------------------------
// Tab 1: Full Film
// ---------------------------------------------------------------------------
$("btn-run-film").addEventListener("click", async () => {
  const prompt = $("film-prompt").value.trim();
  if (!prompt) return alert("Please enter a story or video prompt.");
  const [w, h] = $("film-res").value.split("x").map(Number);

  const btn = $("btn-run-film");
  btn.disabled = true;
  try {
    const res = await runJob("Full AI Film", "/api/generate/film", {
      prompt,
      style: $("film-style").value,
      transition: $("film-transition").value,
      transition_dur: 0.6,
      video_backend: $("film-video-backend").value,
      tts_engine: $("film-tts-engine").value,
      voice: $("film-voice").value || null,
      music_prompt: $("film-music-prompt").value.trim(),
      sfx_mode: $("film-sfx-mode").value,
      sfx_prompt_or_preset: $("film-sfx-value").value.trim(),
      width: w,
      height: h,
      include_subtitles: $("film-subtitles").checked,
    });
    $("film-preview").innerHTML = `<video controls autoplay src="${res.url}"></video>`;
    $("film-meta").innerHTML = `
      <span>${res.filename} • ${res.duration_sec}s • ${res.scenes_count} scenes (${res.video_backend})</span>
      <a class="btn btn-ghost btn-sm" href="${res.url}" download="${res.filename}">Download MP4</a>
    `;
  } catch (err) {
    alert("Film generation error: " + err.message);
  } finally {
    btn.disabled = false;
  }
});

// ---------------------------------------------------------------------------
// Tab 2: Video & Image
// ---------------------------------------------------------------------------
$("btn-run-vis").addEventListener("click", async () => {
  const prompt = $("vis-prompt").value.trim();
  if (!prompt) return alert("Please enter a prompt.");
  const btn = $("btn-run-vis");
  btn.disabled = true;
  const stepsVal = $("vis-steps").value ? Number($("vis-steps").value) : null;
  const seedVal = $("vis-seed").value ? Number($("vis-seed").value) : null;

  try {
    if (visMode === "image") {
      const res = await runJob("AI Image", "/api/generate/image", {
        prompt,
        negative_prompt: $("vis-neg").value,
        model_choice: $("img-model").value,
        style: $("vis-style").value,
        width: Number($("img-width").value),
        height: Number($("img-height").value),
        steps: stepsVal,
        seed: seedVal,
      });
      $("vis-preview").innerHTML = `<img src="${res.url}" alt="Generated AI image" />`;
      $("vis-meta").innerHTML = `
        <span>${res.model} • ${res.width}×${res.height} • Seed ${res.seed ?? "-"}</span>
        <a class="btn btn-ghost btn-sm" href="${res.url}" download="${res.filename}">Download PNG</a>
      `;
    } else {
      const dur = Number($("vid-dur").value);
      const backend = $("vid-backend").value;
      const isColab = backend.startsWith("colab_");
      const res = await runJob("AI Video", "/api/generate/video", {
        prompt,
        negative_prompt: $("vis-neg").value,
        backend,
        style: $("vis-style").value,
        motion: $("vid-motion").value,
        width: Number($("vid-width").value),
        height: Number($("vid-height").value),
        duration_sec: dur,
        num_frames: isColab ? Math.min(81, Math.max(33, Math.round(dur * 12))) : 16,
        steps: stepsVal,
        seed: seedVal,
      });
      $("vis-preview").innerHTML = `<video controls autoplay loop src="${res.url}"></video>`;
      $("vis-meta").innerHTML = `
        <span>${res.model} • ${res.width}×${res.height}</span>
        <a class="btn btn-ghost btn-sm" href="${res.url}" download="${res.filename}">Download MP4</a>
      `;
    }
  } catch (err) {
    alert("Visual generation failed: " + err.message);
  } finally {
    btn.disabled = false;
  }
});

// ---------------------------------------------------------------------------
// Tab 3: Music, SFX & Mixer
// ---------------------------------------------------------------------------
$("btn-gen-music").addEventListener("click", async () => {
  const prompt = $("music-prompt").value.trim();
  if (!prompt) return alert("Enter a music prompt.");
  const btn = $("btn-gen-music");
  btn.disabled = true;
  try {
    const res = await runJob("AI Music", "/api/generate/music", {
      prompt,
      duration_sec: Number($("music-dur").value),
      backend: $("music-backend").value,
    });
    renderAudioPreview("music-preview", res);
  } catch (err) {
    alert("Music generation error: " + err.message);
  } finally {
    btn.disabled = false;
  }
});

$("btn-gen-sfx").addEventListener("click", async () => {
  const mode = $("sfx-mode").value;
  const prompt = $("sfx-prompt").value.trim();
  const preset = $("sfx-preset").value;
  if (mode !== "dsp" && !prompt) return alert("Enter an SFX prompt.");
  const btn = $("btn-gen-sfx");
  btn.disabled = true;
  try {
    const res = await runJob("Sound Effect", "/api/generate/sfx", {
      mode,
      prompt,
      preset,
      duration_sec: Number($("sfx-dur").value),
    });
    renderAudioPreview("sfx-preview", res);
  } catch (err) {
    alert("SFX error: " + err.message);
  } finally {
    btn.disabled = false;
  }
});

$("btn-mix-audio").addEventListener("click", async () => {
  const voice_rel = $("mix-voice").value || null;
  const music_rel = $("mix-music").value || null;
  const sfx_rel = $("mix-sfx").value || null;
  if (!voice_rel && !music_rel && !sfx_rel) {
    return alert("Select at least one track from the dropdowns.");
  }
  const btn = $("btn-mix-audio");
  btn.disabled = true;
  try {
    const res = await runJob("Audio Mix", "/api/audio/mix", {
      voice_rel,
      music_rel,
      sfx_rel,
      music_volume: Number($("mix-mvol").value),
      sfx_volume: Number($("mix-svol").value),
    });
    renderAudioPreview("mix-preview", res);
  } catch (err) {
    alert("Mix error: " + err.message);
  } finally {
    btn.disabled = false;
  }
});

// ---------------------------------------------------------------------------
// Tab 4: Voice & Dialogue
// ---------------------------------------------------------------------------
$("btn-gen-tts").addEventListener("click", async () => {
  const text = $("tts-text").value.trim();
  if (!text) return alert("Enter text to speak.");
  const btn = $("btn-gen-tts");
  btn.disabled = true;
  try {
    const res = await runJob("AI Voiceover", "/api/generate/tts", {
      text,
      engine: $("tts-engine").value,
      voice: $("tts-voice").value || null,
      speed: Number($("tts-speed").value),
      pitch_hz: Number($("tts-pitch").value),
    });
    renderAudioPreview("tts-preview", res);
  } catch (err) {
    alert("TTS error: " + err.message);
  } finally {
    btn.disabled = false;
  }
});

function addDialogueRow(speaker = "Narrator", text = "", voice = "") {
  const row = document.createElement("div");
  row.className = "dlg-row";
  row.innerHTML = `
    <input type="text" class="dlg-spk" value="${speaker}" placeholder="Speaker" />
    <div>
      <input type="text" class="dlg-txt" value="${text}" placeholder="Dialogue line (Hindi or English)..." style="margin-bottom:6px;" />
      <input type="text" class="dlg-voc" value="${voice}" placeholder="Optional voice ID (e.g. hi-IN-MadhurNeural, af_heart)" />
    </div>
    <button class="btn btn-danger btn-sm dlg-del">×</button>
  `;
  row.querySelector(".dlg-del").addEventListener("click", () => row.remove());
  $("dlg-lines").appendChild(row);
}

$("btn-add-line").addEventListener("click", () => addDialogueRow());

$("btn-gen-dlg").addEventListener("click", async () => {
  const lines = [];
  document.querySelectorAll(".dlg-row").forEach((r) => {
    const text = r.querySelector(".dlg-txt").value.trim();
    if (text) {
      lines.push({
        speaker: r.querySelector(".dlg-spk").value.trim() || "Speaker",
        text,
        voice: r.querySelector(".dlg-voc").value.trim() || null,
      });
    }
  });
  if (!lines.length) return alert("Add at least one dialogue line.");
  const btn = $("btn-gen-dlg");
  btn.disabled = true;
  try {
    const res = await runJob("Dialogue Track", "/api/generate/dialogue", {
      lines,
      engine: $("tts-engine").value,
    });
    renderAudioPreview("dlg-preview", res);
  } catch (err) {
    alert("Dialogue error: " + err.message);
  } finally {
    btn.disabled = false;
  }
});

// ---------------------------------------------------------------------------
// Tab 5: Colab GPU Bridge
// ---------------------------------------------------------------------------
async function updateColabUI(statusObj) {
  const dot = $("colab-pill").querySelector(".dot");
  if (statusObj.connected) {
    dot.className = "dot dot-green";
    $("colab-text").textContent = `Colab: ${statusObj.gpu_name || "Connected"}`;
    $("colab-status-box").innerHTML = `
      <span class="badge badge-ok">Connected</span>
      <div style="margin-top:8px;">
        <strong>GPU:</strong> ${statusObj.gpu_name} (${statusObj.total_vram_mb} MB VRAM)<br/>
        <strong>URL:</strong> ${statusObj.url}
      </div>
    `;
  } else {
    dot.className = "dot dot-muted";
    $("colab-text").textContent = "Colab: Disconnected";
    $("colab-status-box").innerHTML = `
      <span class="badge badge-warn">Not Connected</span>
      <div style="margin-top:8px;">${statusObj.error || "Paste your Colab trycloudflare.com URL above."}</div>
    `;
  }
}

$("btn-connect-colab").addEventListener("click", async () => {
  const url = $("colab-url-input").value.trim();
  if (!url) return alert("Paste the Colab worker URL first.");
  const res = await api("/api/colab/connect", {
    method: "POST",
    body: JSON.stringify({ url }),
  });
  updateColabUI(res);
});

$("btn-ping-colab").addEventListener("click", async () => {
  const res = await api("/api/colab/status");
  updateColabUI(res);
});

// ---------------------------------------------------------------------------
// Tab 6: Models & Storage
// ---------------------------------------------------------------------------
async function loadModels() {
  const [sys, cat] = await Promise.all([api("/api/system/status"), api("/api/models/catalog")]);
  $("storage-card").innerHTML = `
    <h3>Hardware &amp; Disk Overview</h3>
    <div class="row-3">
      <div><strong>Drive D (Studio &amp; Cache):</strong><br/>${sys.disks.D.free_gb} GB free / ${sys.disks.D.total_gb} GB</div>
      <div><strong>Drive C (System):</strong><br/>${sys.disks.C.free_gb} GB free / ${sys.disks.C.total_gb} GB</div>
      <div><strong>Local GPU:</strong><br/>${sys.gpu.gpu_name} (${sys.gpu.total_vram_mb} MB VRAM)</div>
    </div>
  `;

  const grid = $("models-grid");
  grid.innerHTML = "";
  cat.models.forEach((m) => {
    const card = document.createElement("div");
    card.className = "model-card";
    const statusBadge =
      m.target === "colab"
        ? `<span class="badge badge-info">Runs on Colab T4</span>`
        : m.cached
        ? `<span class="badge badge-ok">Downloaded on D:</span>`
        : `<span class="badge badge-warn">Not Downloaded Yet</span>`;

    card.innerHTML = `
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;">
          <strong>${m.name}</strong>
          ${statusBadge}
        </div>
        <div style="font-size:0.82rem;color:var(--muted);margin-bottom:8px;">${m.description}</div>
        <div style="font-size:0.76rem;color:var(--muted);">
          Repo: <code>${m.repo_id}</code><br/>
          Size: ${m.size_hint} • ${m.vram_hint}
        </div>
      </div>
      ${
        m.target === "local"
          ? `<button class="btn ${m.cached ? "btn-ghost" : "btn-primary"} btn-sm" data-dl="${m.key}">
               ${m.cached ? "Verify / Re-download" : "Download to D:"}
             </button>`
          : ""
      }
    `;
    const btn = card.querySelector("[data-dl]");
    if (btn) {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          await runJob(`Download ${m.key}`, "/api/models/download", { model_key: m.key });
          loadModels();
        } catch (err) {
          alert("Download failed: " + err.message);
        } finally {
          btn.disabled = false;
        }
      });
    }
    grid.appendChild(card);
  });
}

// ---------------------------------------------------------------------------
// Tab 7: Gallery & Mixer Dropdowns
// ---------------------------------------------------------------------------
async function loadGallery() {
  const data = await api("/api/gallery");
  const grid = $("gallery-grid");
  grid.innerHTML = "";

  const audioItems = data.items.filter((i) => i.kind === "audio");
  for (const id of ["mix-voice", "mix-music", "mix-sfx"]) {
    const sel = $(id);
    const prev = sel.value;
    sel.innerHTML = `<option value="">None</option>`;
    audioItems.forEach((a) => {
      const o = document.createElement("option");
      o.value = a.url;
      o.textContent = `${a.filename} (${a.size_kb} KB)`;
      sel.appendChild(o);
    });
    if (prev) sel.value = prev;
  }

  if (!data.items.length) {
    grid.innerHTML = `<div class="empty-state">No generated files yet. Create audio, images, or videos!</div>`;
    return;
  }

  data.items.forEach((item) => {
    const card = document.createElement("div");
    card.className = "gal-card";
    let mediaHtml = "";
    if (item.kind === "video" || item.kind === "film") {
      mediaHtml = `<video controls src="${item.url}"></video>`;
    } else if (item.kind === "image") {
      mediaHtml = `<img src="${item.url}" alt="${item.filename}" />`;
    } else {
      mediaHtml = `<audio controls src="${item.url}"></audio>`;
    }
    card.innerHTML = `
      <div class="gal-media">${mediaHtml}</div>
      <div>
        <div style="font-size:0.84rem;font-weight:600;word-break:break-all;">${item.filename}</div>
        <div style="font-size:0.75rem;color:var(--muted);margin:4px 0 8px;">${item.kind.toUpperCase()} • ${item.size_kb} KB</div>
        <div style="display:flex;gap:8px;">
          <a class="btn btn-ghost btn-sm" href="${item.url}" download="${item.filename}">Download</a>
          <button class="btn btn-danger btn-sm" data-del="${item.url}">Delete</button>
        </div>
      </div>
    `;
    card.querySelector("[data-del]").addEventListener("click", async () => {
      await fetch(`/api/gallery/item?url=${encodeURIComponent(item.url)}`, { method: "DELETE" });
      loadGallery();
    });
    grid.appendChild(card);
  });
}

$("btn-refresh-gallery").addEventListener("click", loadGallery);

// Boot
addDialogueRow("Aarav", "दादाजी, आज हमें कौन सी कहानी सुनाओगे?", "hi-IN-MadhurNeural");
addDialogueRow("Dadaji", "आज मैं तुम्हें हिमालय के ऋषियों की कहानी सुनाऊँगा।", "hi-IN-SwaraNeural");
refreshSystemStatus();
loadGallery();
api("/api/colab/status").then(updateColabUI).catch(() => {});
