const CLIENT_CHUNK_BYTES = 4 * 1024 * 1024; // 4 MB per HTTP request (faster ack & Cloudflare-safe)

// Views & Auth elements
const authViewEl = document.getElementById("auth-view");
const appViewEl = document.getElementById("app-view");
const userControlsEl = document.getElementById("user-controls");
const userBadgeEl = document.getElementById("user-badge");
const logoutBtn = document.getElementById("logout-btn");
const connBadgeTextEl = document.getElementById("conn-badge-text");
const transportChipTextEl = document.getElementById("transport-chip-text");

const tabLoginBtn = document.getElementById("tab-login");
const tabRegisterBtn = document.getElementById("tab-register");
const loginForm = document.getElementById("login-form");
const registerForm = document.getElementById("register-form");
const loginErrorEl = document.getElementById("login-error");
const registerErrorEl = document.getElementById("register-error");

const authServerUrlEl = document.getElementById("auth-server-url");
const authCopyUrlBtn = document.getElementById("auth-copy-url-btn");
const authQrImgEl = document.getElementById("auth-qr-img");

// Upload workspace elements
const videoInput = document.getElementById("video-input");
const dropzone = document.getElementById("dropzone");
const tagInput = document.getElementById("tag-input");
const userDestHintEl = document.getElementById("user-dest-hint");
const fileListEl = document.getElementById("file-list");
const queueHeaderEl = document.getElementById("queue-header");
const queueSummaryEl = document.getElementById("queue-summary");
const clearQueueBtn = document.getElementById("clear-queue-btn");
const uploadBtn = document.getElementById("upload-btn");
const feedbackEl = document.getElementById("upload-feedback");
const recentListEl = document.getElementById("recent-list");
const refreshRecentBtn = document.getElementById("refresh-recent-btn");
const serverUrlEl = document.getElementById("server-url");
const uploadDirEl = document.getElementById("upload-dir");
const infoIpEl = document.getElementById("info-ip");
const infoUsernameEl = document.getElementById("info-username");
const infoPortEl = document.getElementById("info-port");
const copyUrlBtn = document.getElementById("copy-url-btn");
const qrCodeImgEl = document.getElementById("qr-code-img");

// Dashboard telemetry elements
const kpiSelectedEl = document.getElementById("kpi-selected");
const kpiVolumeEl = document.getElementById("kpi-volume");
const kpiProgressEl = document.getElementById("kpi-progress");
const kpiSpeedEl = document.getElementById("kpi-speed");
const kpiDoneEl = document.getElementById("kpi-done");

const batchPercentEl = document.getElementById("batch-percent");
const batchSpeedEl = document.getElementById("batch-speed");
const batchStatePillEl = document.getElementById("batch-state-pill");
const gaugeArcEl = document.getElementById("gauge-arc");
const gaugeTotalCountEl = document.getElementById("gauge-total-count");
const statPendingEl = document.getElementById("stat-pending");
const statSuccessEl = document.getElementById("stat-success");
const statErrorEl = document.getElementById("stat-error");
const statQueueSizeEl = document.getElementById("stat-queue-size");
const statSentSizeEl = document.getElementById("stat-sent-size");
const statRecentCountEl = document.getElementById("stat-recent-count");

const execPercentEl = document.getElementById("exec-percent");
const execDeltaEl = document.getElementById("exec-delta");
const segmentedBarEl = document.getElementById("segmented-bar");
const activityBarsEl = document.getElementById("activity-bars");
const activityStatusLabelEl = document.getElementById("activity-status-label");

let currentUser = null;
let selectedItems = [];
let isUploading = false;
let currentSpeedMbps = null;
let activityTimer = null;

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let idx = 0;
  let value = bytes;
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024;
    idx++;
  }
  return `${value.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

function showAuthTab(mode) {
  const isLogin = mode === "login";
  tabLoginBtn.classList.toggle("active", isLogin);
  tabRegisterBtn.classList.toggle("active", !isLogin);
  tabLoginBtn.setAttribute("aria-selected", String(isLogin));
  tabRegisterBtn.setAttribute("aria-selected", String(!isLogin));
  loginForm.classList.toggle("hidden", !isLogin);
  registerForm.classList.toggle("hidden", isLogin);
  loginErrorEl.classList.add("hidden");
  registerErrorEl.classList.add("hidden");
}

function setAuthenticatedState(user) {
  currentUser = user;
  const loggedIn = Boolean(user);
  authViewEl.classList.toggle("hidden", loggedIn);
  appViewEl.classList.toggle("hidden", !loggedIn);
  userControlsEl.classList.toggle("hidden", !loggedIn);

  if (loggedIn) {
    userBadgeEl.textContent = `@${user.username}`;
    if (infoUsernameEl) infoUsernameEl.textContent = `@${user.username}`;
    try {
      localStorage.setItem("videodrop_last_user", user.username);
    } catch {}
    if (userDestHintEl) {
      userDestHintEl.textContent = `Área de Trabalho/videos/drop/${user.username}/<tag>/AAAA-MM-DD/`;
    }
    loadServerInfo();
    loadRecentFiles();
  } else {
    if (infoUsernameEl) infoUsernameEl.textContent = "—";
    const loginUserInput = document.getElementById("login-username");
    try {
      const savedUser = localStorage.getItem("videodrop_last_user");
      if (savedUser && loginUserInput && !loginUserInput.value) {
        loginUserInput.value = savedUser;
      }
    } catch {}
    selectedItems = [];
    renderQueue();
    recentListEl.innerHTML = `<p class="empty-state">Faça login para ver seus vídeos.</p>`;
  }
}

async function checkSession() {
  try {
    const res = await fetch("/api/auth/me");
    if (!res.ok) {
      setAuthenticatedState(null);
      return;
    }
    const data = await res.json();
    setAuthenticatedState(data.user);
  } catch {
    setAuthenticatedState(null);
  }
}

function initActivityBars() {
  if (!activityBarsEl) return;
  const baseline = [
    22, 28, 34, 30, 42, 48, 40, 56, 62, 52, 68, 74, 58, 48,
    54, 66, 72, 60, 46, 52, 64, 70, 58, 62, 76, 84, 72, 66,
  ];
  activityBarsEl.innerHTML = baseline
    .map((h) => `<span class="activity-bar" style="height: ${h}%"></span>`)
    .join("");
}

function startActivityWave() {
  if (!activityBarsEl || activityTimer) return;
  activityBarsEl.classList.add("is-active");
  activityStatusLabelEl.textContent = "Transmitindo chunks...";
  activityTimer = setInterval(() => {
    const bars = activityBarsEl.querySelectorAll(".activity-bar");
    bars.forEach((bar) => {
      const h = 25 + Math.floor(Math.random() * 72);
      bar.style.height = `${h}%`;
    });
  }, 280);
}

function stopActivityWave(label = "Em espera") {
  if (activityTimer) {
    clearInterval(activityTimer);
    activityTimer = null;
  }
  if (activityBarsEl) {
    activityBarsEl.classList.remove("is-active");
  }
  if (activityStatusLabelEl) {
    activityStatusLabelEl.textContent = label;
  }
}

function updateDashboardTelemetry() {
  const totalCount = selectedItems.length;
  const pendingCount = selectedItems.filter(
    (i) => i.status === "pending" || i.status === "uploading"
  ).length;
  const successCount = selectedItems.filter((i) => i.status === "success").length;
  const errorCount = selectedItems.filter((i) => i.status === "error").length;

  const totalBytes = selectedItems.reduce((sum, i) => sum + i.file.size, 0);
  const sentBytes = selectedItems.reduce((sum, i) => {
    if (i.status === "success") return sum + i.file.size;
    if (i.status === "uploading") return sum + Math.round((i.progress / 100) * i.file.size);
    return sum;
  }, 0);

  const overallPct =
    totalBytes > 0
      ? Math.min(100, Math.round((sentBytes / totalBytes) * 100))
      : totalCount > 0
      ? Math.round((successCount / totalCount) * 100)
      : 0;

  kpiSelectedEl.textContent = totalCount;
  kpiVolumeEl.textContent = formatBytes(totalBytes);
  kpiProgressEl.textContent = `${overallPct}%`;
  kpiSpeedEl.textContent = currentSpeedMbps ? `${currentSpeedMbps.toFixed(1)} MB/s` : "—";
  kpiDoneEl.textContent = successCount;

  batchPercentEl.textContent = `${overallPct}%`;
  if (isUploading) {
    batchStatePillEl.textContent = "Enviando";
    batchSpeedEl.textContent = currentSpeedMbps
      ? `${currentSpeedMbps.toFixed(1)} MB/s`
      : "Transmitindo...";
  } else if (totalCount > 0 && successCount === totalCount) {
    batchStatePillEl.textContent = "Concluído";
    batchSpeedEl.textContent = `${successCount} arquivo(s) salvo(s)`;
  } else if (totalCount > 0) {
    batchStatePillEl.textContent = "Na fila";
    batchSpeedEl.textContent = `${totalCount} vídeo(s) pronto(s)`;
  } else {
    batchStatePillEl.textContent = "Pronto";
    batchSpeedEl.textContent = "Aguardando fila";
  }

  const arcTotal = 245;
  const arcOffset = arcTotal - (arcTotal * overallPct) / 100;
  gaugeArcEl.style.strokeDashoffset = `${arcOffset}`;
  gaugeTotalCountEl.textContent = totalCount;

  statPendingEl.textContent = pendingCount;
  statSuccessEl.textContent = successCount;
  statErrorEl.textContent = errorCount;

  statQueueSizeEl.textContent = formatBytes(totalBytes);
  statSentSizeEl.textContent = formatBytes(sentBytes);

  execPercentEl.textContent = `${overallPct}%`;
  execDeltaEl.textContent = `+${overallPct}%`;
  const filledSegments = Math.round(overallPct / 10);
  const segments = segmentedBarEl.querySelectorAll("span");
  segments.forEach((seg, idx) => {
    seg.classList.toggle("filled", idx < filledSegments);
  });
}

const modeLanBtn = document.getElementById("mode-lan-btn");
const modeHttpsBtn = document.getElementById("mode-https-btn");
let detectedLanUrl = window.location.origin;
let detectedHttpsUrl = "https://videodrop-inac.onrender.com";

function setConnectionMode(mode) {
  const isHttps = mode === "https";
  modeLanBtn?.classList.toggle("active", !isHttps);
  modeHttpsBtn?.classList.toggle("active", isHttps);
  const targetUrl = isHttps ? detectedHttpsUrl : detectedLanUrl;
  serverUrlEl.textContent = targetUrl;
  authServerUrlEl.textContent = targetUrl;
  connBadgeTextEl.textContent = isHttps ? "HTTPS Nuvem" : "LAN Ativa";
  transportChipTextEl.textContent = isHttps ? "Nuvem (HTTPS)" : "Wi-Fi / LAN Local";
}

modeLanBtn?.addEventListener("click", () => setConnectionMode("lan"));
modeHttpsBtn?.addEventListener("click", () => setConnectionMode("https"));

async function loadServerInfo() {
  try {
    const res = await fetch("/api/info");
    if (!res.ok) throw new Error();
    const data = await res.json();
    if (data.local_ip && data.port) {
      detectedLanUrl = `http://${data.local_ip}:${data.port}`;
    } else if (!data.https) {
      detectedLanUrl = data.url;
    }
    if (data.https && data.url) {
      detectedHttpsUrl = data.url;
    }
    setConnectionMode(data.https ? "https" : "lan");
    if (uploadDirEl && data.upload_dir) {
      uploadDirEl.textContent = data.upload_dir;
    }
    if (infoIpEl) infoIpEl.textContent = data.local_ip || "—";
    if (infoPortEl) infoPortEl.textContent = data.port || "8000";

    const isHttps = Boolean(data.https_active || window.location.protocol === "https:");
    connBadgeTextEl.textContent = isHttps ? "Online (HTTPS)" : "LAN Ativa";
    if (transportChipTextEl) {
      transportChipTextEl.textContent = isHttps ? "HTTPS Seguro" : "Wi-Fi Local";
    }
    const qrSrc = `/api/qr?t=${Date.now()}`;
    if (qrCodeImgEl) qrCodeImgEl.src = qrSrc;
    if (authQrImgEl) authQrImgEl.src = qrSrc;
  } catch {
    serverUrlEl.textContent = window.location.origin;
    authServerUrlEl.textContent = window.location.origin;
  }
}

async function loadRecentFiles() {
  if (!currentUser) return;
  try {
    const res = await fetch("/api/recent");
    if (res.status === 401) {
      setAuthenticatedState(null);
      return;
    }
    if (!res.ok) throw new Error();
    const data = await res.json();
    const files = data.files || [];
    renderRecentFiles(files);
    if (statRecentCountEl) statRecentCountEl.textContent = files.length;
  } catch {
    recentListEl.innerHTML = `<p class="empty-state">Erro ao carregar arquivos recentes.</p>`;
  }
}

function renderRecentFiles(files) {
  if (!files.length) {
    recentListEl.innerHTML = `<p class="empty-state">Nenhum vídeo recebido ainda.</p>`;
    return;
  }

  recentListEl.innerHTML = files
    .map((file, idx) => {
      const tagBadge = file.tag ? ` • ${escapeHtml(file.tag)}` : "";
      const downloadUrl = `/api/download?path=${encodeURIComponent(file.relative_path)}`;
      return `
        <div class="recent-item" style="animation-delay: ${Math.min(idx * 30, 240)}ms;">
          <div class="recent-info">
            <div class="recent-name">${escapeHtml(file.name)}</div>
            <div class="recent-sub">${escapeHtml(file.uploaded_at)}${tagBadge}</div>
          </div>
          <div class="recent-actions">
            <span class="recent-size">${formatBytes(file.size_bytes)}</span>
            <a class="btn-download" href="${downloadUrl}" download="${escapeHtml(file.name)}">Baixar</a>
            <button type="button" class="btn-delete" data-path="${escapeHtml(file.relative_path)}" data-name="${escapeHtml(file.name)}">Excluir</button>
          </div>
        </div>
      `;
    })
    .join("");
}

function addFilesToQueue(fileList) {
  if (isUploading) return;
  const incoming = Array.from(fileList || []);
  if (!incoming.length) return;

  for (const file of incoming) {
    selectedItems.push({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      file,
      progress: 0,
      status: "pending",
      error: null,
    });
  }
  renderQueue();
}

function renderQueue() {
  const count = selectedItems.length;
  queueHeaderEl.classList.toggle("hidden", count === 0);
  uploadBtn.disabled = count === 0 || isUploading;

  const totalBytes = selectedItems.reduce((sum, item) => sum + item.file.size, 0);
  queueSummaryEl.textContent = `${count} vídeo(s) selecionado(s) • ${formatBytes(totalBytes)}`;

  fileListEl.innerHTML = selectedItems
    .map((item) => {
      const statusLabels = {
        pending: "Aguardando",
        uploading: `${item.progress}%`,
        success: "Enviado",
        error: "Erro",
      };
      const fillClass =
        item.status === "success"
          ? "done"
          : item.status === "error"
          ? "error"
          : item.status === "uploading"
          ? "uploading"
          : "";
      const errorHtml = item.error
        ? `<div class="file-error-msg">${escapeHtml(item.error)}</div>`
        : "";

      return `
        <li class="file-item" data-id="${item.id}">
          <div class="file-item-top">
            <span class="file-name">${escapeHtml(item.file.name)}</span>
            <div class="file-meta">
              <span>${formatBytes(item.file.size)}</span>
              <span class="status-pill status-${item.status}">${statusLabels[item.status]}</span>
            </div>
          </div>
          <div class="progress-track">
            <div class="progress-fill ${fillClass}" style="width: ${item.progress}%"></div>
          </div>
          ${errorHtml}
        </li>
      `;
    })
    .join("");

  updateDashboardTelemetry();
}

function updateItemUI(item) {
  const li = fileListEl.querySelector(`[data-id="${item.id}"]`);
  if (!li) return;

  const pill = li.querySelector(".status-pill");
  const fill = li.querySelector(".progress-fill");
  const statusLabels = {
    pending: "Aguardando",
    uploading: `${item.progress}%`,
    success: "Enviado",
    error: "Erro",
  };

  pill.className = `status-pill status-${item.status}`;
  pill.textContent = statusLabels[item.status];
  fill.style.width = `${item.progress}%`;
  fill.className = `progress-fill ${
    item.status === "success"
      ? "done"
      : item.status === "error"
      ? "error"
      : item.status === "uploading"
      ? "uploading"
      : ""
  }`;

  if (item.error) {
    let errEl = li.querySelector(".file-error-msg");
    if (!errEl) {
      errEl = document.createElement("div");
      errEl.className = "file-error-msg";
      li.appendChild(errEl);
    }
    errEl.textContent = item.error;
  }

  updateDashboardTelemetry();
}

function sendChunkXhr(uploadId, blob, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const formData = new FormData();
    formData.append("upload_id", uploadId);
    formData.append("chunk", blob, "chunk.bin");

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(event.loaded);
      }
    };

    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve();
      } else if (xhr.status === 401) {
        reject(new Error("Sessão expirada. Faça login novamente."));
      } else {
        reject(new Error(`Erro HTTP ${xhr.status} ao enviar bloco.`));
      }
    };

    xhr.onerror = () => reject(new Error("Falha de rede durante o envio."));
    xhr.open("POST", "/api/upload/chunk");
    xhr.send(formData);
  });
}

let wakeLockSentinel = null;

async function acquireWakeLock() {
  try {
    if ("wakeLock" in navigator && !wakeLockSentinel) {
      wakeLockSentinel = await navigator.wakeLock.request("screen");
    }
  } catch {
    wakeLockSentinel = null;
  }
}

async function releaseWakeLock() {
  try {
    if (wakeLockSentinel) {
      await wakeLockSentinel.release();
      wakeLockSentinel = null;
    }
  } catch {
    wakeLockSentinel = null;
  }
}

async function uploadSingleItemChunked(item, tag) {
  item.status = "uploading";
  item.error = null;
  updateItemUI(item);

  let uploadId = item.uploadId || null;
  let resumeOffset = 0;

  try {
    if (uploadId) {
      const statusRes = await fetch(`/api/upload/status/${encodeURIComponent(uploadId)}`);
      if (statusRes.ok) {
        const statusData = await statusRes.json();
        resumeOffset = Math.min(statusData.bytes_written || 0, item.file.size);
      } else {
        uploadId = null;
      }
    }

    if (!uploadId) {
      const initRes = await fetch("/api/upload/init", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filename: item.file.name,
          content_type: item.file.type || "",
          tag,
        }),
      });

      if (initRes.status === 401) {
        setAuthenticatedState(null);
        throw new Error("Sessão expirada.");
      }
      if (!initRes.ok) {
        const errData = await initRes.json().catch(() => ({}));
        throw new Error(errData.detail || "Não foi possível iniciar o envio.");
      }

      const initData = await initRes.json();
      uploadId = initData.upload_id;
      item.uploadId = uploadId;
    }

    const totalSize = item.file.size;
    const startTime = performance.now();

    for (let start = resumeOffset; start < totalSize || (totalSize === 0 && start === 0); ) {
      const end = Math.min(start + CLIENT_CHUNK_BYTES, totalSize);
      const blob = item.file.slice(start, end);

      await sendChunkXhr(uploadId, blob, (loadedInChunk) => {
        const uploadedTotal = Math.min(start + loadedInChunk, totalSize);
        const sentSinceResume = Math.max(uploadedTotal - resumeOffset, 0);
        const elapsedSec = Math.max((performance.now() - startTime) / 1000, 0.05);
        currentSpeedMbps = sentSinceResume / (1024 * 1024) / elapsedSec;
        item.progress = totalSize > 0 ? Math.round((uploadedTotal / totalSize) * 100) : 100;
        updateItemUI(item);
      });

      start = end;
      if (totalSize === 0) break;
    }

    const completeRes = await fetch("/api/upload/complete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ upload_id: uploadId }),
    });

    if (!completeRes.ok) {
      const errData = await completeRes.json().catch(() => ({}));
      throw new Error(errData.detail || "Falha ao finalizar o vídeo.");
    }

    item.uploadId = null;
    item.status = "success";
    item.progress = 100;
    updateItemUI(item);
  } catch (err) {
    item.status = "error";
    item.error = err.message || "Falha ao enviar arquivo. Clique em Enviar para retomar.";
    updateItemUI(item);
  }
}

async function handleUploadAll() {
  if (isUploading || !selectedItems.length || !currentUser) return;
  isUploading = true;
  currentSpeedMbps = null;
  uploadBtn.disabled = true;
  clearQueueBtn.disabled = true;
  feedbackEl.classList.add("hidden");
  startActivityWave();
  updateDashboardTelemetry();
  await acquireWakeLock();

  const tag = tagInput.value.trim();

  try {
    for (const item of selectedItems) {
      if (item.status === "success") continue;
      await uploadSingleItemChunked(item, tag);
    }
  } finally {
    await releaseWakeLock();
  }

  const succeeded = selectedItems.filter((i) => i.status === "success").length;
  const failed = selectedItems.filter((i) => i.status === "error").length;

  feedbackEl.className = `feedback ${failed ? "warning" : "success"}`;
  feedbackEl.textContent = failed
    ? `${succeeded} vídeo(s) enviado(s), ${failed} com erro.`
    : `Todos os ${succeeded} vídeo(s) foram salvos na sua pasta!`;
  feedbackEl.classList.remove("hidden");

  isUploading = false;
  uploadBtn.disabled = false;
  clearQueueBtn.disabled = false;
  stopActivityWave(failed ? "Finalizado com alertas" : "Lote concluído");
  updateDashboardTelemetry();
  await loadRecentFiles();
}

// Auth event listeners
tabLoginBtn.addEventListener("click", () => showAuthTab("login"));
tabRegisterBtn.addEventListener("click", () => showAuthTab("register"));

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  loginErrorEl.classList.add("hidden");
  const username = document.getElementById("login-username").value.trim();
  const password = document.getElementById("login-password").value;

  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      loginErrorEl.textContent = data.detail || "Não foi possível entrar.";
      loginErrorEl.classList.remove("hidden");
      return;
    }
    loginForm.reset();
    setAuthenticatedState(data.user);
  } catch {
    loginErrorEl.textContent = "Erro de conexão com o servidor.";
    loginErrorEl.classList.remove("hidden");
  }
});

registerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  registerErrorEl.classList.add("hidden");

  const username = document.getElementById("reg-username").value.trim();
  const displayName = document.getElementById("reg-display").value.trim();
  const password = document.getElementById("reg-password").value;
  const confirm = document.getElementById("reg-password-confirm").value;

  if (password !== confirm) {
    registerErrorEl.textContent = "As senhas não coincidem.";
    registerErrorEl.classList.remove("hidden");
    return;
  }

  try {
    const res = await fetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username,
        display_name: displayName,
        password,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      registerErrorEl.textContent = data.detail || "Não foi possível criar a conta.";
      registerErrorEl.classList.remove("hidden");
      return;
    }
    registerForm.reset();
    setAuthenticatedState(data.user);
  } catch {
    registerErrorEl.textContent = "Erro de conexão com o servidor.";
    registerErrorEl.classList.remove("hidden");
  }
});

logoutBtn.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" }).catch(() => {});
  setAuthenticatedState(null);
});

// Upload event listeners
videoInput.addEventListener("change", (event) => {
  addFilesToQueue(event.target.files);
  videoInput.value = "";
});

dropzone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropzone.classList.add("drag-over");
});

dropzone.addEventListener("dragleave", () => {
  dropzone.classList.remove("drag-over");
});

dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("drag-over");
  addFilesToQueue(event.dataTransfer.files);
});

clearQueueBtn.addEventListener("click", () => {
  if (isUploading) return;
  selectedItems = [];
  currentSpeedMbps = null;
  feedbackEl.classList.add("hidden");
  stopActivityWave("Em espera");
  renderQueue();
});

uploadBtn.addEventListener("click", handleUploadAll);
refreshRecentBtn.addEventListener("click", loadRecentFiles);

function attachCopyHandler(btn, sourceEl) {
  if (!btn || !sourceEl) return;
  btn.addEventListener("click", async () => {
    const url = sourceEl.textContent;
    try {
      await navigator.clipboard.writeText(url);
      btn.textContent = "Copiado ✓";
      setTimeout(() => (btn.textContent = "Copiar URL"), 1600);
    } catch {
      btn.textContent = "Copie manualmente";
    }
  });
}

attachCopyHandler(copyUrlBtn, serverUrlEl);
attachCopyHandler(authCopyUrlBtn, authServerUrlEl);

const videoModalEl = document.getElementById("video-modal");
const modalVideoEl = document.getElementById("modal-video");
const modalVideoTitleEl = document.getElementById("modal-video-title");
const modalCloseBtn = document.getElementById("modal-close-btn");

function closeVideoModal() {
  modalVideoEl.pause();
  modalVideoEl.removeAttribute("src");
  modalVideoEl.load();
  videoModalEl.classList.add("hidden");
}

modalCloseBtn.addEventListener("click", closeVideoModal);
videoModalEl.addEventListener("click", (e) => {
  if (e.target === videoModalEl) closeVideoModal();
});

recentListEl.addEventListener("click", async (e) => {
  const watchBtn = e.target.closest(".btn-watch");
  if (watchBtn) {
    const path = watchBtn.dataset.path;
    const name = watchBtn.dataset.name || "Vídeo";
    modalVideoTitleEl.textContent = name;
    modalVideoEl.src = `/api/stream?path=${encodeURIComponent(path)}`;
    videoModalEl.classList.remove("hidden");
    modalVideoEl.play().catch(() => {});
    return;
  }

  const deleteBtn = e.target.closest(".btn-delete");
  if (deleteBtn) {
    const path = deleteBtn.dataset.path;
    const name = deleteBtn.dataset.name || "este vídeo";
    if (!confirm(`Excluir "${name}" permanentemente?`)) return;
    deleteBtn.disabled = true;
    try {
      const res = await fetch(`/api/file?path=${encodeURIComponent(path)}`, {
        method: "DELETE",
      });
      if (res.ok) {
        await loadRecentFiles();
      }
    } finally {
      deleteBtn.disabled = false;
    }
  }
});

initActivityBars();
updateDashboardTelemetry();
loadServerInfo();
checkSession();

setInterval(() => {
  if (currentUser && !isUploading && document.visibilityState === "visible") {
    loadRecentFiles();
  }
}, 5000);
