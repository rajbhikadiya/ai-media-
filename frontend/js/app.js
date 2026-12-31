const $ = (id) => document.getElementById(id);

let systemData = null;
let visMode = "video";
let currentProjectId = null;

// ---------------------------------------------------------------------------
// Toast Notification System (Non-blocking Designer Feedback)
// ---------------------------------------------------------------------------
function showToast(msg, type = "info", durationMs = 4200) {
  const box = $("toast-container");
  if (!box) return;
  const el = document.createElement("div");
  el.className = `toast toast-${type === "error" ? "err" : type === "ok" ? "ok" : "info"}`;
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    setTimeout(() => el.remove(), 220);
  }, durationMs);
}

// ---------------------------------------------------------------------------
// Designer Style Cards & Starter Presets
// ---------------------------------------------------------------------------
const STYLE_CARDS = [
  { id: "anime", title: "🌸 2D Anime", sub: "Cel-shaded lineart" },
  { id: "ghibli", title: "🍃 Ghibli Film", sub: "Hand-painted glow" },
  { id: "cartoon", title: "🎨 2D Cartoon", sub: "Bold vibrant toon" },
  { id: "pixar_3d", title: "🧸 3D Stylized", sub: "Pixar illumination" },
  { id: "cinema", title: "🎬 Cinema", sub: "35mm photoreal" },
  { id: "mythology", title: "🏛️ Mythology", sub: "Epic golden light" },
  { id: "scifi", title: "🚀 Sci-Fi", sub: "Neon volumetric" },
  { id: "documentary", title: "🌍 Documentary", sub: "Natural realism" },
];

const STARTER_PRESETS = {
  anime_duel: {
    title: "Tokyo Blossom Anime Episode 1",
    style: "anime",
    engine: "local_animatediff_anime",
    music: "energetic emotional anime orchestral rock with piano and strings",
    sfx: "wind",
    projScript:
      "SCENE: Neon-lit Tokyo rooftop under glowing cherry blossoms at sunset\n" +
      "Ren: The portal above the ancient shrine is finally opening!\n" +
      "Yuki: Hold on, let's leap across the rooftops together!\n" +
      "Ren: Right beside you — full speed!",
    filmPrompt:
      "Two spirited anime heroes leaping across Tokyo rooftops under swirling pink cherry blossoms at sunset, glowing shrine lantern light.",
  },
  cartoon_robot: {
    title: "Robo & Kitsune Cartoon Adventure",
    style: "cartoon",
    engine: "local_cartoon_2d",
    music: "cheerful playful cartoon xylophone and bouncy woodwind adventure music",
    sfx: "whoosh",
    projScript:
      "SCENE: Sunny magical floating meadow with colorful giant mushrooms and crystal stream\n" +
      "Robo: Beep boop! Did that glowing butterfly just steal my battery key?\n" +
      "Kitsune: Catch me if you can, clumsy metal friend — look toward the rainbow hill!\n" +
      "Robo: Activating turbo bounce jets right now!",
    filmPrompt:
      "Cute rounded blue cartoon robot and cheerful orange fox chasing a giant glowing butterfly across a bright colorful animated meadow.",
  },
  ghibli_village: {
    title: "Lantern Valley Ghibli Tale",
    style: "ghibli",
    engine: "local_animatediff_anime",
    music: "gentle nostalgic studio ghibli acoustic piano, flute and warm waltz strings",
    sfx: "river",
    projScript:
      "SCENE: Lush countryside riverside bakery cottage under fluffy towering summer clouds\n" +
      "Yuki: Listen to the river breeze carrying flower petals over the wooden bridge.\n" +
      "Aelira: Every lantern we float carries a quiet wish into the clouds.",
    filmPrompt:
      "Hand-painted lakeside village windmill turning slowly beside crystal clear water under towering glowing summer clouds and floating petals.",
  },
  pixar_cat: {
    title: "Paws & Stars 3D Toon",
    style: "pixar_3d",
    engine: "local_animatediff_anime",
    music: "whimsical warm orchestral pizzicato strings and dreamy glockenspiel",
    sfx: "forest_birds",
    projScript:
      "A brave fluffy ginger kitten wearing tiny aviator goggles learns to fly a paper airplane above sunlit city rooftops.",
    filmPrompt:
      "Adorable big-eyed 3D cartoon ginger kitten in tiny leather aviator goggles soaring happily on a paper airplane above sunlit clouds.",
  },
  cinema_sindhu: {
    title: "Echoes by the Sindhu River",
    style: "cinema",
    engine: "local_cinema",
    music: "serene Indian bamboo flute and warm cinematic tanpura pads",
    sfx: "river",
    projScript:
      "SCENE: Ancient stone river ghat courtyard at golden sunrise with calm glowing lanterns\n" +
      "Dadaji: Long ago, sages gathered along these sacred waters to share stories of courage.\n" +
      "Aarav: Did those stories really cross high mountains and deep oceans?\n" +
      "Dadaji: Yes — wherever truth meets kindness, wisdom lives forever.",
    filmPrompt:
      "Wise elder sage and curious young boy beside an ancient sunlit stone river ghat with glowing brass lanterns at golden sunrise.",
  },
};

function renderStyleGrid(containerId, selectId) {
  const wrap = $(containerId);
  const sel = $(selectId);
  if (!wrap || !sel) return;
  wrap.innerHTML = "";
  STYLE_CARDS.forEach((st) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `style-tile ${sel.value === st.id ? "active" : ""}`;
    btn.dataset.styleId = st.id;
    btn.innerHTML = `<span class="st-title">${st.title}</span><span class="st-sub">${st.sub}</span>`;
    btn.addEventListener("click", () => {
      sel.value = st.id;
      syncStyleTiles(containerId, st.id);
      if (selectId === "vis-style" && visMode === "image") {
        const isAnim = ["anime", "ghibli", "cartoon", "pixar_3d"].includes(st.id);
        if ($("img-model")) $("img-model").value = isAnim ? "mistoon-anime" : "realistic";
      }
    });
    wrap.appendChild(btn);
  });
  sel.addEventListener("change", () => syncStyleTiles(containerId, sel.value));
}

function syncStyleTiles(containerId, styleVal) {
  const wrap = $(containerId);
  if (!wrap) return;
  wrap.querySelectorAll(".style-tile").forEach((b) => {
    b.classList.toggle("active", b.dataset.styleId === styleVal);
  });
}

document.querySelectorAll("[data-starter]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const mode = btn.dataset.starter;
    const preset = STARTER_PRESETS[btn.dataset.preset];
    if (!preset) return;
    if (mode === "proj") {
      if ($("proj-title")) $("proj-title").value = preset.title;
      if ($("proj-style")) $("proj-style").value = preset.style;
      if ($("proj-vbackend")) $("proj-vbackend").value = preset.engine;
      if ($("proj-music")) $("proj-music").value = preset.music;
      if ($("proj-sfx-val")) $("proj-sfx-val").value = preset.sfx;
      if ($("proj-script")) $("proj-script").value = preset.projScript;
      syncStyleTiles("proj-style-cards", preset.style);
    } else if (mode === "film") {
      if ($("film-style")) $("film-style").value = preset.style;
      if ($("film-video-backend")) $("film-video-backend").value = preset.engine;
      if ($("film-music-prompt")) $("film-music-prompt").value = preset.music;
      if ($("film-sfx-value")) $("film-sfx-value").value = preset.sfx;
      if ($("film-prompt")) $("film-prompt").value = preset.filmPrompt;
      syncStyleTiles("film-style-cards", preset.style);
    }
    showToast(`Loaded "${preset.title}" preset!`, "ok", 2500);
  });
});

document.querySelectorAll("#film-ratio-pills .ratio-pill").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#film-ratio-pills .ratio-pill").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    if ($("film-res")) $("film-res").value = btn.dataset.res;
  });
});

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
    if (target === "projects") loadProjectsList();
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
// Cloud UI & Tunnel Backend Connector
// ---------------------------------------------------------------------------
const IS_LOCAL_HOST = ["127.0.0.1", "localhost", ""].includes(window.location.hostname);
const qpBackend = new URLSearchParams(window.location.search).get("backend");
if (qpBackend) {
  localStorage.setItem("ai_studio_backend_url", qpBackend.replace(/\/+$/, ""));
}
const savedBackend = (localStorage.getItem("ai_studio_backend_url") || "").replace(/\/+$/, "");
let apiBase = (IS_LOCAL_HOST ? (qpBackend || "") : (qpBackend || savedBackend || "")).replace(/\/+$/, "");

function apiUrl(path) {
  if (!path) return path;
  if (/^https?:\/\//i.test(path)) return path;
  return apiBase ? `${apiBase}${path}` : path;
}

function mediaUrl(path) {
  return apiUrl(path);
}

function syncEngineBar(connected = null, errMsg = "") {
  const bar = $("remote-engine-bar");
  const pill = $("engine-pill");
  const dot = pill ? pill.querySelector(".dot") : null;
  const txt = $("engine-text");
  const genShareBtn = $("btn-gen-share");
  if (genShareBtn) {
    genShareBtn.style.display = IS_LOCAL_HOST || connected === true ? "inline-flex" : "none";
  }
  if ($("btn-share-device")) {
    $("btn-share-device").style.display = IS_LOCAL_HOST || connected === true ? "inline-flex" : "none";
  }
  if ($("backend-url-input") && !$("backend-url-input").matches(":focus")) {
    $("backend-url-input").value = apiBase || "";
  }
  if (!IS_LOCAL_HOST && bar && connected !== true) {
    bar.style.display = "flex";
  }
  if (connected === true && dot && txt) {
    dot.className = "dot dot-green";
    txt.textContent = apiBase ? `Engine: ${apiBase.replace(/^https?:\/\//, "")}` : "Engine: Local";
  } else if (connected === false && dot && txt) {
    dot.className = "dot dot-amber";
    txt.textContent = "Engine: Needs Link";
    if ($("remote-engine-hint")) {
      if (!apiBase && !IS_LOCAL_HOST) {
        $("remote-engine-hint").innerHTML =
          `<strong>Mobile / Other Device:</strong> Run <code>D:\\AI_Media_Studio\\share_studio.bat</code> on Windows, then open the printed <strong>Phone / Other PC</strong> link or paste the <code>https://...</code> tunnel URL below.`;
      } else if (errMsg) {
        $("remote-engine-hint").innerHTML =
          `<strong>Backend not reachable (${apiBase || "localhost"}):</strong> Start <code>D:\\AI_Media_Studio\\share_studio.bat</code> on Windows to refresh your mobile tunnel link.`;
      }
    }
  }
  if ($("btn-download-colab")) {
    $("btn-download-colab").href = apiUrl("/api/colab/notebook");
  }
}

async function triggerShareTunnel() {
  const hint = $("remote-engine-hint");
  const bar = $("remote-engine-bar");
  if (bar) bar.style.display = "flex";
  if (hint) hint.innerHTML = `<strong>Starting free HTTPS tunnel for phones &amp; other devices...</strong>`;
  try {
    const info = await api("/api/tunnel/start", { method: "POST" });
    if (info.running && info.share_url) {
      if (hint) {
        hint.innerHTML = `<strong>Open on Phone / Any Device:</strong> <a href="${info.share_url}" target="_blank" rel="noreferrer">${info.share_url}</a>`;
      }
      if (navigator.clipboard?.writeText) {
        navigator.clipboard.writeText(info.share_url).catch(() => {});
        showToast("Mobile share link created & copied to clipboard!", "ok");
      }
    } else {
      if (hint) hint.innerHTML = `<strong>Tunnel error:</strong> ${info.error || "Could not create tunnel."}`;
    }
  } catch (err) {
    if (hint) hint.innerHTML = `<strong>Tunnel unavailable:</strong> ${err.message}`;
  }
}

$("btn-share-device")?.addEventListener("click", triggerShareTunnel);
$("btn-gen-share")?.addEventListener("click", triggerShareTunnel);

$("engine-pill")?.addEventListener("click", () => {
  const bar = $("remote-engine-bar");
  if (!bar) return;
  bar.style.display = bar.style.display === "none" ? "flex" : "none";
});

$("btn-connect-backend")?.addEventListener("click", () => {
  const val = ($("backend-url-input")?.value || "").trim().replace(/\/+$/, "");
  apiBase = val;
  if (val) localStorage.setItem("ai_studio_backend_url", val);
  else localStorage.removeItem("ai_studio_backend_url");
  syncEngineBar();
  refreshSystemStatus();
  loadProjectsList();
  loadGallery();
});

$("btn-local-backend")?.addEventListener("click", () => {
  apiBase = IS_LOCAL_HOST ? "" : "http://127.0.0.1:7860";
  if (apiBase) localStorage.setItem("ai_studio_backend_url", apiBase);
  else localStorage.removeItem("ai_studio_backend_url");
  if ($("backend-url-input")) $("backend-url-input").value = apiBase;
  refreshSystemStatus();
  loadProjectsList();
  loadGallery();
});

// ---------------------------------------------------------------------------
// API Helpers & Job Polling
// ---------------------------------------------------------------------------
async function api(url, opts = {}) {
  if (!IS_LOCAL_HOST && !apiBase) {
    throw new Error("Remote backend URL not set");
  }
  const res = await fetch(apiUrl(url), {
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
  $("job-msg").textContent = "Starting task...";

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
      showToast(`${kindLabel} completed!`, "ok", 3000);
      return job.result;
    }
    if (job.status === "failed") {
      throw new Error(job.error || job.message || "Job failed");
    }
  }
}

function renderAudioPreview(containerId, res) {
  const el = $(containerId);
  const url = mediaUrl(res.url);
  el.innerHTML = `
    <audio controls autoplay src="${url}"></audio>
    <div class="meta-bar">
      <span>${res.filename} (${res.duration_sec}s)</span>
      <a class="btn btn-ghost btn-sm" href="${url}" download="${res.filename}">Download</a>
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
    syncEngineBar(true);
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
    console.warn("Backend status unreachable:", err);
    syncEngineBar(false, err.message);
    $("gpu-text").textContent = "Backend Disconnected";
    $("disk-text").textContent = "Remote / Cloud UI";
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
  try {
    await api("/api/gpu/unload", { method: "POST" });
    refreshSystemStatus();
    showToast("GPU VRAM freed.", "info");
  } catch (err) {
    showToast(err.message, "error");
  }
});

// ---------------------------------------------------------------------------
// Tab 1: Quick Anime & Film
// ---------------------------------------------------------------------------
$("btn-run-film").addEventListener("click", async () => {
  const prompt = $("film-prompt").value.trim();
  if (!prompt) return showToast("Please enter a story or animation prompt.", "error");
  const [w, h] = $("film-res").value.split("x").map(Number);

  const btn = $("btn-run-film");
  btn.disabled = true;
  try {
    const res = await runJob("Animated Film", "/api/generate/film", {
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
    $("film-preview").innerHTML = `<video controls autoplay src="${mediaUrl(res.url)}"></video>`;
    $("film-meta").innerHTML = `
      <span>${res.filename} • ${res.duration_sec}s • ${res.scenes_count} scenes (${res.video_backend})</span>
      <a class="btn btn-ghost btn-sm" href="${mediaUrl(res.url)}" download="${res.filename}">Download MP4</a>
    `;
  } catch (err) {
    showToast("Film generation error: " + err.message, "error", 6000);
  } finally {
    btn.disabled = false;
  }
});

// ---------------------------------------------------------------------------
// Tab 2: Animation & Image
// ---------------------------------------------------------------------------
$("btn-run-vis").addEventListener("click", async () => {
  const prompt = $("vis-prompt").value.trim();
  if (!prompt) return showToast("Please enter a prompt first.", "error");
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
      $("vis-preview").innerHTML = `<img src="${mediaUrl(res.url)}" alt="Generated AI image" />`;
      $("vis-meta").innerHTML = `
        <span>${res.model} • ${res.width}×${res.height} • Seed ${res.seed ?? "-"}</span>
        <a class="btn btn-ghost btn-sm" href="${mediaUrl(res.url)}" download="${res.filename}">Download PNG</a>
      `;
    } else {
      const dur = Number($("vid-dur").value);
      const backend = $("vid-backend").value;
      const isColab = backend.startsWith("colab_");
      const res = await runJob("AI Animation", "/api/generate/video", {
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
      $("vis-preview").innerHTML = `<video controls autoplay loop src="${mediaUrl(res.url)}"></video>`;
      $("vis-meta").innerHTML = `
        <span>${res.model} • ${res.width}×${res.height}</span>
        <a class="btn btn-ghost btn-sm" href="${mediaUrl(res.url)}" download="${res.filename}">Download MP4</a>
      `;
    }
  } catch (err) {
    showToast("Visual generation failed: " + err.message, "error", 6000);
  } finally {
    btn.disabled = false;
  }
});

// ---------------------------------------------------------------------------
// Tab 3: Music, SFX & Mixer
// ---------------------------------------------------------------------------
$("btn-gen-music").addEventListener("click", async () => {
  const prompt = $("music-prompt").value.trim();
  if (!prompt) return showToast("Enter a music prompt.", "error");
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
    showToast("Music error: " + err.message, "error", 5000);
  } finally {
    btn.disabled = false;
  }
});

$("btn-gen-sfx").addEventListener("click", async () => {
  const mode = $("sfx-mode").value;
  const prompt = $("sfx-prompt").value.trim();
  const preset = $("sfx-preset").value;
  if (mode !== "dsp" && !prompt) return showToast("Enter an SFX prompt.", "error");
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
    showToast("SFX error: " + err.message, "error", 5000);
  } finally {
    btn.disabled = false;
  }
});

$("btn-mix-audio").addEventListener("click", async () => {
  const voice_rel = $("mix-voice").value || null;
  const music_rel = $("mix-music").value || null;
  const sfx_rel = $("mix-sfx").value || null;
  if (!voice_rel && !music_rel && !sfx_rel) {
    return showToast("Select at least one track from the dropdowns.", "error");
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
    showToast("Mix error: " + err.message, "error", 5000);
  } finally {
    btn.disabled = false;
  }
});

// ---------------------------------------------------------------------------
// Tab 4: Voice & Dialogue
// ---------------------------------------------------------------------------
$("btn-gen-tts").addEventListener("click", async () => {
  const text = $("tts-text").value.trim();
  if (!text) return showToast("Enter text to speak.", "error");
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
    showToast("TTS error: " + err.message, "error", 5000);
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
  if (!lines.length) return showToast("Add at least one dialogue line.", "error");
  const btn = $("btn-gen-dlg");
  btn.disabled = true;
  try {
    const res = await runJob("Dialogue Track", "/api/generate/dialogue", {
      lines,
      engine: $("tts-engine").value,
    });
    renderAudioPreview("dlg-preview", res);
  } catch (err) {
    showToast("Dialogue error: " + err.message, "error", 5000);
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
      <div style="margin-top:8px;">${statusObj.error || "Paste your Colab worker URL above."}</div>
    `;
  }
}

$("btn-connect-colab").addEventListener("click", async () => {
  const url = $("colab-url-input").value.trim();
  if (!url) return showToast("Paste the Colab worker URL first.", "error");
  try {
    const res = await api("/api/colab/connect", {
      method: "POST",
      body: JSON.stringify({ url }),
    });
    updateColabUI(res);
  } catch (err) {
    showToast(err.message, "error");
  }
});

$("btn-ping-colab").addEventListener("click", async () => {
  const res = await api("/api/colab/status");
  updateColabUI(res);
});

// ---------------------------------------------------------------------------
// Tab 6: Models, Hardware & Licenses
// ---------------------------------------------------------------------------
async function loadModels() {
  let sys = null;
  let reg = null;
  try {
    [sys, reg] = await Promise.all([api("/api/system/status"), api("/api/registry/models")]);
  } catch (err) {
    const fbRes = await fetch("/static/registry-fallback.json");
    reg = fbRes.ok ? await fbRes.json() : { models: [], hardware: { ram_available_gb: "-", ram_total_gb: "-" } };
    sys = { disks: { D: { free_gb: "-", total_gb: "-" } }, gpu: { gpu_name: "Offline (Connect Backend)", total_vram_mb: 0 } };
  }
  $("storage-card").innerHTML = `
    <h3>Hardware, Disk &amp; Free-First Policy Overview</h3>
    <div class="row-3">
      <div><strong>Drive D (Studio &amp; Cache):</strong><br/>${sys.disks.D.free_gb} GB free / ${sys.disks.D.total_gb} GB</div>
      <div><strong>System RAM:</strong><br/>${reg.hardware.ram_available_gb} GB avail / ${reg.hardware.ram_total_gb} GB</div>
      <div><strong>Local GPU:</strong><br/>${sys.gpu.gpu_name} (${sys.gpu.total_vram_mb} MB VRAM)</div>
    </div>
  `;

  const grid = $("models-grid");
  grid.innerHTML = "";
  reg.models.forEach((m) => {
    const card = document.createElement("div");
    card.className = "model-card";
    const statusBadge =
      m.target === "colab_worker"
        ? `<span class="badge badge-info">Colab T4 Worker</span>`
        : m.installed
        ? `<span class="badge badge-ok">Ready Locally</span>`
        : `<span class="badge badge-warn">Download Required</span>`;
    const licBadge = m.commercial_safe
      ? `<span class="badge badge-ok">Commercial OK</span>`
      : `<span class="badge badge-warn">Non-Commercial / Check License</span>`;
    const canDownload = m.target === "local_gpu" || (m.target === "local_cpu" && !m.builtin);

    card.innerHTML = `
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:8px;flex-wrap:wrap;">
          <strong>${m.name}</strong>
          ${statusBadge}
        </div>
        <div style="font-size:0.82rem;color:var(--muted);margin-bottom:8px;">${m.description}</div>
        <div style="font-size:0.75rem;color:var(--muted);line-height:1.5;">
          <div>Repo: <code>${m.repo_id}</code></div>
          <div>Disk: ${m.est_size_gb} GB • Min VRAM: ${m.min_vram_mb} MB • ${m.feasibility_reason}</div>
          <div>Code: <strong>${m.code_license}</strong></div>
          <div>Weights: <strong>${m.weight_license}</strong> ${licBadge}</div>
        </div>
      </div>
      ${
        canDownload
          ? `<button class="btn ${m.installed ? "btn-ghost" : "btn-primary"} btn-sm" data-dl="${m.key}">
               ${m.installed ? "Verify / Re-download" : "Download Model"}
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
          showToast("Download failed: " + err.message, "error", 6000);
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
  let data;
  try {
    data = await api("/api/gallery");
  } catch (err) {
    $("gallery-grid").innerHTML = `<div class="empty-state">Connect your running Studio backend to browse generated animations, images &amp; audio.</div>`;
    return;
  }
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
    grid.innerHTML = `<div class="empty-state">No generated files yet. Create anime, cartoon animations, music, or voice!</div>`;
    return;
  }

  data.items.forEach((item) => {
    const card = document.createElement("div");
    card.className = "gal-card";
    let mediaHtml = "";
    const assetSrc = mediaUrl(item.url);
    if (item.kind === "video" || item.kind === "film") {
      mediaHtml = `<video controls src="${assetSrc}"></video>`;
    } else if (item.kind === "image") {
      mediaHtml = `<img src="${assetSrc}" alt="${item.filename}" />`;
    } else {
      mediaHtml = `<audio controls src="${assetSrc}"></audio>`;
    }
    card.innerHTML = `
      <div class="gal-media">${mediaHtml}</div>
      <div>
        <div style="font-size:0.84rem;font-weight:600;word-break:break-all;">${item.filename}</div>
        <div style="font-size:0.75rem;color:var(--muted);margin:4px 0 8px;">${item.kind.toUpperCase()} • ${item.size_kb} KB</div>
        <div style="display:flex;gap:8px;">
          <a class="btn btn-ghost btn-sm" href="${assetSrc}" download="${item.filename}">Download</a>
          <button class="btn btn-danger btn-sm" data-del="${item.url}">Delete</button>
        </div>
      </div>
    `;
    card.querySelector("[data-del]").addEventListener("click", async () => {
      await fetch(apiUrl(`/api/gallery/item?url=${encodeURIComponent(item.url)}`), { method: "DELETE" });
      showToast(`Deleted ${item.filename}`, "info");
      loadGallery();
    });
    grid.appendChild(card);
  });
}

$("btn-refresh-gallery").addEventListener("click", loadGallery);

// ---------------------------------------------------------------------------
// Tab 0: End-to-End Production Studio
// ---------------------------------------------------------------------------
function qcBadge(status) {
  if (status === "PASS") return `<span class="badge badge-ok">QC PASS</span>`;
  if (status === "REVIEW") return `<span class="badge badge-warn">QC REVIEW</span>`;
  if (status === "FAIL") return `<span class="badge badge-fail">QC FAIL</span>`;
  return `<span class="badge badge-info">${status || "pending"}</span>`;
}

function renderStepper(bundle = null) {
  const wrap = $("proj-stepper");
  if (!wrap) return;
  if (!bundle) {
    wrap.innerHTML = `
      <div class="step-pill active"><span class="step-num">1</span>Story &amp; Style</div>
      <div class="step-pill"><span class="step-num">2</span>Character Bibles</div>
      <div class="step-pill"><span class="step-num">3</span>Storyboards</div>
      <div class="step-pill"><span class="step-num">4</span>Animate &amp; Audio</div>
      <div class="step-pill"><span class="step-num">5</span>QC &amp; Export</div>
    `;
    return;
  }
  const hasBibles = (bundle.characters || []).some((c) => c.reference_asset_id);
  const hasSb = (bundle.shots || []).some((s) => s.storyboard_asset_id);
  const hasVid = (bundle.shots || []).some((s) => s.video_asset_id);
  const hasFinal = Boolean(bundle.project?.final_asset_id);
  const steps = [
    { num: 1, label: "Story Planned", state: "done" },
    { num: 2, label: "Character Bibles", state: hasBibles ? "done" : "active" },
    { num: 3, label: "Storyboards", state: hasSb ? "done" : (hasBibles ? "active" : "") },
    { num: 4, label: "Animate & Audio", state: hasVid ? "done" : (hasSb ? "active" : "") },
    { num: 5, label: "QC & Export", state: hasFinal ? "done" : (hasVid ? "active" : "") },
  ];
  wrap.innerHTML = steps
    .map((s) => `<div class="step-pill ${s.state}"><span class="step-num">${s.num}</span>${s.label}</div>`)
    .join("");
}

async function loadProjectsList(selectId = null) {
  let data;
  try {
    data = await api("/api/projects");
  } catch (err) {
    $("proj-workspace").style.display = "none";
    $("proj-create-box").style.display = "block";
    $("proj-metrics").innerHTML = "";
    renderStepper(null);
    return;
  }
  const sel = $("proj-select");
  sel.innerHTML = `<option value="">-- New / Select Project --</option>`;
  data.projects.forEach((p) => {
    const o = document.createElement("option");
    o.value = p.id;
    o.textContent = `${p.title} [${p.status}]`;
    sel.appendChild(o);
  });
  const target = selectId || currentProjectId || (data.projects[0]?.id || "");
  if (target) {
    sel.value = target;
    await openProject(target);
  } else {
    $("proj-workspace").style.display = "none";
    $("proj-create-box").style.display = "block";
    $("proj-metrics").innerHTML = "";
    renderStepper(null);
  }
}

async function openProject(pid) {
  if (!pid) return;
  currentProjectId = pid;
  const bundle = await api(`/api/projects/${pid}`);
  renderProjectWorkspace(bundle);
}

function renderProjectWorkspace(bundle) {
  $("proj-workspace").style.display = "block";
  $("proj-create-box").style.display = "none";
  renderStepper(bundle);

  const m = bundle.metrics || {};
  $("proj-metrics").innerHTML = `
    <div class="metric-tile"><div class="m-label">Tasks Done</div><div class="m-val">${m.tasks_complete}/${m.tasks_total}</div></div>
    <div class="metric-tile"><div class="m-label">Completion</div><div class="m-val">${m.pipeline_completion_rate}%</div></div>
    <div class="metric-tile"><div class="m-label">Recovery</div><div class="m-val">${m.recovery_rate}%</div></div>
    <div class="metric-tile"><div class="m-label">Asset Reuse</div><div class="m-val">${m.asset_reuse_rate}%</div></div>
    <div class="metric-tile"><div class="m-label">Compute</div><div class="m-val">${m.local_compute_sec}s</div></div>
    <div class="metric-tile"><div class="m-label">Storage</div><div class="m-val">${m.storage_mb} MB</div></div>
    <div class="metric-tile"><div class="m-label">API Cost</div><div class="m-val">$0.00</div></div>
  `;

  const assetsById = {};
  (bundle.assets || []).forEach((a) => { assetsById[a.id] = a; });

  // Bibles
  const bGrid = $("proj-bibles-grid");
  bGrid.innerHTML = "";
  (bundle.characters || []).forEach((ch) => {
    const ref = assetsById[ch.reference_asset_id];
    const card = document.createElement("div");
    card.className = "shot-card";
    card.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong>Char: ${ch.name}</strong>
        <span class="badge ${ch.approved ? "badge-ok" : "badge-warn"}">${ch.approved ? "Approved" : "Pending"}</span>
      </div>
      ${ref?.url ? `<img src="${mediaUrl(ref.url)}" alt="${ch.name}" />` : `<div class="empty-state">Reference not generated yet</div>`}
      <div style="font-size:0.78rem;color:var(--muted);">${ch.appearance}<br/>Outfit: ${ch.clothing}<br/>Voice: <code>${ch.voice_id || "auto"}</code></div>
      <button class="btn ${ch.approved ? "btn-ghost" : "btn-primary"} btn-sm" data-appchar="${ch.id}">
        ${ch.approved ? "Approved" : "Approve Character"}
      </button>
    `;
    card.querySelector("[data-appchar]").addEventListener("click", async () => {
      await api(`/api/projects/${bundle.project.id}/characters/${ch.id}/approve?approved=${!ch.approved}`, { method: "POST" });
      openProject(bundle.project.id);
    });
    bGrid.appendChild(card);
  });

  (bundle.environments || []).forEach((env) => {
    const ref = assetsById[env.reference_asset_id];
    const card = document.createElement("div");
    card.className = "shot-card";
    card.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong>Env: ${env.name}</strong>
        <span class="badge ${env.approved ? "badge-ok" : "badge-warn"}">${env.approved ? "Approved" : "Pending"}</span>
      </div>
      ${ref?.url ? `<img src="${mediaUrl(ref.url)}" alt="${env.name}" />` : `<div class="empty-state">Environment ref not generated yet</div>`}
      <div style="font-size:0.78rem;color:var(--muted);">${env.description}<br/>Lighting: ${env.lighting}</div>
      <button class="btn ${env.approved ? "btn-ghost" : "btn-primary"} btn-sm" data-appenv="${env.id}">
        ${env.approved ? "Approved" : "Approve Environment"}
      </button>
    `;
    card.querySelector("[data-appenv]").addEventListener("click", async () => {
      await api(`/api/projects/${bundle.project.id}/environments/${env.id}/approve?approved=${!env.approved}`, { method: "POST" });
      openProject(bundle.project.id);
    });
    bGrid.appendChild(card);
  });

  // Storyboard & Shots
  const sGrid = $("proj-shots-grid");
  sGrid.innerHTML = "";
  (bundle.shots || []).forEach((sh, idx) => {
    const sb = assetsById[sh.storyboard_asset_id];
    const vid = assetsById[sh.video_asset_id];
    const card = document.createElement("div");
    card.className = "shot-card";
    const previewHtml = vid?.url
      ? `<video controls src="${mediaUrl(vid.url)}"></video>`
      : sb?.url
      ? `<img src="${mediaUrl(sb.url)}" alt="Shot ${idx + 1}" />`
      : `<div class="empty-state">No storyboard yet</div>`;

    card.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong>Shot ${idx + 1} (${sh.duration_sec}s • ${sh.camera_framing})</strong>
        ${sb ? qcBadge(sb.qc_status) : ""}
      </div>
      ${previewHtml}
      <div style="font-size:0.78rem;color:var(--muted);">${sh.dialogue_text ? `<strong>Dialogue:</strong> ${sh.dialogue_text}` : sh.action}</div>
      <textarea rows="2" class="shot-prompt-ed" style="font-size:0.78rem;">${sh.visual_prompt}</textarea>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <button class="btn ${sh.storyboard_approved ? "btn-ghost" : "btn-primary"} btn-sm" data-appsb="${sh.id}">
          ${sh.storyboard_approved ? "Storyboard Approved" : "Approve Storyboard"}
        </button>
        <button class="btn btn-ghost btn-sm" data-regensb="${sh.id}">Save &amp; Regen Frame</button>
      </div>
    `;
    card.querySelector("[data-appsb]").addEventListener("click", async () => {
      await api(`/api/projects/${bundle.project.id}/shots/${sh.id}/approve-storyboard?approved=${!sh.storyboard_approved}`, { method: "POST" });
      openProject(bundle.project.id);
    });
    card.querySelector("[data-regensb]").addEventListener("click", async () => {
      const vp = card.querySelector(".shot-prompt-ed").value.trim();
      await api(`/api/projects/${bundle.project.id}/shots/${sh.id}`, {
        method: "PATCH",
        body: JSON.stringify({ visual_prompt: vp }),
      });
      await runJob(`Regen Shot ${idx + 1}`, `/api/projects/${bundle.project.id}/shots/${sh.id}/regenerate?stage=storyboard`, {});
      openProject(bundle.project.id);
    });
    sGrid.appendChild(card);
  });

  // Tasks table
  const tbody = $("proj-tasks-body");
  tbody.innerHTML = "";
  (bundle.tasks || []).forEach((t) => {
    const tr = document.createElement("tr");
    const stClass = t.status === "COMPLETE" ? "badge-ok" : t.status === "FAILED" ? "badge-fail" : "badge-warn";
    tr.innerHTML = `
      <td><code>${t.stage}</code></td>
      <td>${t.title}</td>
      <td>${t.target_worker} / <code>${t.model_key || "auto"}</code></td>
      <td><span class="badge ${stClass}">${t.status}</span></td>
      <td>${t.attempts}</td>
      <td style="max-width:240px;color:var(--muted);">${t.error_message || t.log_text || "-"}</td>
      <td><button class="btn btn-ghost btn-sm" data-retry="${t.id}">Retry</button></td>
    `;
    tr.querySelector("[data-retry]").addEventListener("click", async () => {
      await runJob(`Retry ${t.stage}`, `/api/projects/${bundle.project.id}/tasks/${t.id}/retry?enforce_gates=false`, {});
      openProject(bundle.project.id);
    });
    tbody.appendChild(tr);
  });

  // Timeline & Final Render
  $("btn-download-archive").href = apiUrl(`/api/projects/${bundle.project.id}/archive`);
  if (bundle.timeline) {
    $("tl-transition").value = bundle.timeline.transition || "dissolve";
    $("tl-mvol").value = bundle.timeline.audio_tracks?.music?.volume ?? 0.24;
    $("tl-svol").value = bundle.timeline.audio_tracks?.sfx?.volume ?? 0.32;
  }
  const finalAsset = assetsById[bundle.project.final_asset_id];
  if (finalAsset?.url) {
    $("proj-final-preview").innerHTML = `<video controls src="${mediaUrl(finalAsset.url)}"></video>`;
    const qc = finalAsset.qc_report || {};
    $("proj-qc-summary").innerHTML = `
      ${qcBadge(finalAsset.qc_status)}
      <div style="margin-top:8px;">
        Sync delta: ${qc.sync?.delta_sec ?? "-"}s • Video: ${qc.metrics?.width ?? "-"}×${qc.metrics?.height ?? "-"} @ ${qc.metrics?.fps ?? "-"}fps • Duration: ${qc.metrics?.duration_sec ?? "-"}s
      </div>
    `;
  } else {
    $("proj-final-preview").innerHTML = `<div class="empty-state">Complete storyboard + shots to render final MP4.</div>`;
    $("proj-qc-summary").textContent = "Run QC scan after assets are generated.";
  }
}

$("proj-select").addEventListener("change", () => {
  const val = $("proj-select").value;
  if (val) openProject(val);
});

$("btn-new-proj").addEventListener("click", () => {
  currentProjectId = null;
  $("proj-select").value = "";
  $("proj-workspace").style.display = "none";
  $("proj-create-box").style.display = "block";
  renderStepper(null);
});

$("btn-del-proj").addEventListener("click", async () => {
  if (!currentProjectId) return;
  await fetch(apiUrl(`/api/projects/${currentProjectId}`), { method: "DELETE" });
  currentProjectId = null;
  showToast("Project deleted.", "info");
  loadProjectsList();
});

$("btn-create-project").addEventListener("click", async () => {
  const script = $("proj-script").value.trim();
  if (!script) return showToast("Enter a story idea or script first.", "error");
  try {
    const bundle = await api("/api/projects", {
      method: "POST",
      body: JSON.stringify({
        title: $("proj-title").value.trim() || null,
        brief: script.split("\n")[0].slice(0, 140),
        script_text: script,
        target_duration_sec: Number($("proj-dur").value),
        style: $("proj-style").value,
        video_backend: $("proj-vbackend").value,
        music_prompt: $("proj-music").value.trim(),
        sfx_mode: $("proj-sfx-mode").value,
        sfx_value: $("proj-sfx-val").value.trim(),
        studio_mode: $("proj-mode").value,
      }),
    });
    showToast("AI Director created scenes, characters & shot plan!", "ok");
    await loadProjectsList(bundle.project.id);
  } catch (err) {
    showToast(err.message, "error", 5000);
  }
});

$("btn-gen-bibles").addEventListener("click", async () => {
  if (!currentProjectId) return;
  await runJob("Generate Bibles", `/api/projects/${currentProjectId}/bibles/generate`, {});
  openProject(currentProjectId);
});

$("btn-gen-storyboards").addEventListener("click", async () => {
  if (!currentProjectId) return;
  await runJob("Generate Storyboards", `/api/projects/${currentProjectId}/storyboards/generate`, {});
  openProject(currentProjectId);
});

$("btn-produce-gated").addEventListener("click", async () => {
  if (!currentProjectId) return;
  await runJob("Animate Approved Shots", `/api/projects/${currentProjectId}/produce`, { enforce_gates: true });
  openProject(currentProjectId);
});

$("btn-produce-auto").addEventListener("click", async () => {
  if (!currentProjectId) return;
  await runJob("Full Auto-Produce", `/api/projects/${currentProjectId}/produce`, { enforce_gates: false });
  openProject(currentProjectId);
});

$("btn-resume-proj").addEventListener("click", async () => {
  if (!currentProjectId) return;
  await runJob("Resume Failed Tasks", `/api/projects/${currentProjectId}/resume?enforce_gates=false`, {});
  openProject(currentProjectId);
});

$("btn-run-qc").addEventListener("click", async () => {
  if (!currentProjectId) return;
  const qc = await api(`/api/projects/${currentProjectId}/qc/run`, { method: "POST" });
  showToast(`QC scanned ${qc.checked} asset(s).`, "ok");
  openProject(currentProjectId);
});

$("btn-render-timeline").addEventListener("click", async () => {
  if (!currentProjectId) return;
  const tlData = await api(`/api/projects/${currentProjectId}/timeline`);
  const tl = tlData.timeline;
  tl.transition = $("tl-transition").value;
  if (tl.audio_tracks?.music) tl.audio_tracks.music.volume = Number($("tl-mvol").value);
  if (tl.audio_tracks?.sfx) tl.audio_tracks.sfx.volume = Number($("tl-svol").value);
  await api(`/api/projects/${currentProjectId}/timeline`, { method: "PUT", body: JSON.stringify(tl) });
  await runJob("Render Timeline", `/api/projects/${currentProjectId}/export`, {});
  openProject(currentProjectId);
});

// Boot
renderStyleGrid("proj-style-cards", "proj-style");
renderStyleGrid("film-style-cards", "film-style");
renderStyleGrid("vis-style-cards", "vis-style");
renderStepper(null);
addDialogueRow("Yuki", "Look at the glowing lantern above the rooftops!", "en-US-AriaNeural");
addDialogueRow("Ren", "Let's race across before midnight!", "en-US-AndrewNeural");
syncEngineBar();
refreshSystemStatus();
loadProjectsList();
loadGallery();
api("/api/colab/status").then(updateColabUI).catch(() => {});
