(() => {
  const $ = (id) => document.getElementById(id);
  const classes = ["Healthy", "Damaged", "Chemically Treated"];
  const recs = {
    "Healthy": "Hair looks healthy. Most services are suitable.",
    "Damaged": "Signs of damage. Suggest a treatment first, and use caution with rebond or bleach.",
    "Chemically Treated": "Looks previously treated. Do a strand test before any new chemical service."
  };
  let photoBlob = null, photoSource = "upload", aiResult = null, stream = null, chosenDevice = "";
  const role = $("role");
  role.value = sessionStorage.getItem("hairscan-role") || "Salon Owner";
  role.addEventListener("change", () => { sessionStorage.setItem("hairscan-role", role.value); renderRole(); });
  function text(node, value) { node.textContent = value == null ? "" : String(value); }
  function setFileMessage(message) { text($("file-message"), message); }
  function updateAnalyze() { $("analyze").disabled = !photoBlob || !$("consent").checked || Boolean($("analyze").dataset.busy); }
  function setPhoto(file, source) {
    setFileMessage("");
    if (!file) return;
    if (file.size > 8 * 1024 * 1024) { photoBlob = null; $("upload-preview").classList.add("hidden"); $("camera-preview").classList.add("hidden"); setFileMessage("File is too large. Choose an image under 8 MB."); updateAnalyze(); return; }
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) { photoBlob = null; $("upload-preview").classList.add("hidden"); $("camera-preview").classList.add("hidden"); setFileMessage("Unsupported file. Choose a JPEG, PNG, or WebP image."); updateAnalyze(); return; }
    photoBlob = file; photoSource = source; const url = URL.createObjectURL(file);
    const preview = source === "camera" ? $("camera-preview") : $("upload-preview");
    const other = source === "camera" ? $("upload-preview") : $("camera-preview");
    preview.src = url; preview.classList.remove("hidden"); other.classList.add("hidden");
    if (source === "camera") $("retake").classList.remove("hidden");
    updateAnalyze();
  }
  $("upload-file").addEventListener("change", e => setPhoto(e.target.files[0], "upload"));
  $("phone-file").addEventListener("change", e => setPhoto(e.target.files[0], "camera"));
  $("consent").addEventListener("change", updateAnalyze);
  function stopCamera() {
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = null; $("video").srcObject = null; $("video").classList.add("hidden"); $("capture").disabled = true;
  }
  async function startCamera(deviceId = "") {
    stopCamera();
    try {
      const video = deviceId ? { deviceId: { exact: deviceId }, width: { ideal: 1280 }, height: { ideal: 720 } } : { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } };
      stream = await navigator.mediaDevices.getUserMedia({ video, audio: false });
      $("video").srcObject = stream; $("video").classList.remove("hidden"); $("capture").disabled = false; text($("camera-message"), "Camera ready. Frame the hair mid-length and ends.");
    } catch (err) {
      const messages = { NotAllowedError: "Camera access was blocked. Allow camera access or use the phone camera button.", NotFoundError: "No camera was found. Use the phone camera button to take a photo.", NotReadableError: "The camera is busy in another app. Close that app or use the phone camera button." };
      text($("camera-message"), messages[err.name] || "Could not start the camera. Use the phone camera button instead.");
    }
  }
  $("enable-camera").addEventListener("click", async () => {
    if (!navigator.mediaDevices || !window.isSecureContext) { $("camera-explainer").classList.remove("hidden"); return; }
    try {
      const promptStream = await navigator.mediaDevices.getUserMedia({ video: true }); promptStream.getTracks().forEach(t => t.stop());
      const devices = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "videoinput");
      const select = $("camera-select"); select.replaceChildren();
      devices.forEach((device, index) => { const option = document.createElement("option"); option.value = device.deviceId; option.textContent = device.label || `Camera ${index + 1}`; select.append(option); });
      select.disabled = devices.length === 0;
      chosenDevice = devices.find(d => /back|rear|environment/i.test(d.label))?.deviceId || devices[0]?.deviceId || "";
      if (chosenDevice) select.value = chosenDevice;
      await startCamera(chosenDevice);
    } catch (err) { text($("camera-message"), err.name === "NotAllowedError" ? "Camera access was blocked. Allow camera access or use the phone camera button." : "Could not access a camera. Use the phone camera button instead."); }
  });
  $("camera-select").addEventListener("change", e => { chosenDevice = e.target.value; if (chosenDevice) startCamera(chosenDevice); });
  $("capture").addEventListener("click", () => {
    const video = $("video"), canvas = $("canvas"); if (!video.videoWidth) return;
    const scale = Math.min(1, 1024 / Math.max(video.videoWidth, video.videoHeight)); canvas.width = Math.round(video.videoWidth * scale); canvas.height = Math.round(video.videoHeight * scale);
    const ctx = canvas.getContext("2d"); ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(blob => { if (blob) setPhoto(new File([blob], "camera-capture.jpg", { type: "image/jpeg" }), "camera"); }, "image/jpeg", 0.9);
  });
  $("retake").addEventListener("click", () => { $("camera-preview").classList.add("hidden"); $("retake").classList.add("hidden"); photoBlob = null; updateAnalyze(); });
  document.querySelectorAll(".tab").forEach(button => button.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(b => { b.classList.toggle("active", b === button); b.setAttribute("aria-selected", b === button ? "true" : "false"); });
    const camera = button.dataset.tab === "camera"; $("upload-panel").classList.toggle("hidden", camera); $("camera-panel").classList.toggle("hidden", !camera);
    if (!camera) stopCamera(); else if (!navigator.mediaDevices || !window.isSecureContext) $("camera-explainer").classList.remove("hidden");
  }));
  function drawOptions(selected) {
    const parent = $("condition-options"); parent.replaceChildren();
    classes.forEach(label => { const wrap = document.createElement("label"); wrap.className = "radio-option"; const input = document.createElement("input"); input.type = "radio"; input.name = "final-condition"; input.value = label; input.checked = label === selected; input.addEventListener("change", renderOverride); wrap.append(input, document.createTextNode(` ${label}`)); parent.append(wrap); });
  }
  function finalChoice() { return document.querySelector('input[name="final-condition"]:checked')?.value; }
  function renderOverride() {
    const overridden = aiResult && finalChoice() !== aiResult.condition; $("override-wrap").classList.toggle("hidden", !overridden);
    if (overridden) text($("final-recommendation"), recs[finalChoice()]);
  }
  function showResult(result) {
    aiResult = result; $("empty-result").classList.add("hidden"); $("result-content").classList.remove("hidden");
    text($("condition-badge"), result.condition); text($("confidence"), `${result.confidence}%`); text($("notes"), result.notes); text($("recommendation"), result.recommendation);
    $("low-confidence").classList.toggle("hidden", result.confidence >= 60); drawOptions(result.condition); renderOverride();
  }
  $("analyze").addEventListener("click", async () => {
    if (!photoBlob || !$("consent").checked) return;
    const button = $("analyze"); button.dataset.busy = "1"; button.textContent = "Analyzing…"; updateAnalyze(); setFileMessage("");
    try { const form = new FormData(); form.append("photo", photoBlob, "hair-photo.jpg"); const response = await fetch("/api/analyze", { method: "POST", body: form }); const data = await response.json(); if (!response.ok) throw new Error(data.error || "Analysis failed."); showResult(data); }
    catch (err) { setFileMessage(err instanceof TypeError ? "Server unreachable. Check that the local app is running." : err.message); }
    finally { delete button.dataset.busy; button.textContent = "Analyze hair"; updateAnalyze(); }
  });
  $("save").addEventListener("click", async () => {
    if (!aiResult) return;
    const final = finalChoice(), reason = $("override-reason").value.trim();
    if (final !== aiResult.condition && reason.length < 3) { text($("file-message"), "Give a reason of at least 3 characters for the override."); return; }
    try {
      const response = await fetch("/api/scans", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ client_label: $("client-label").value, source: photoSource, consent: $("consent").checked, role: role.value, ai: aiResult, final_condition: final, override_reason: final !== aiResult.condition ? reason : null }) });
      const data = await response.json(); if (!response.ok) throw new Error(data.error || "Could not save scan.");
      aiResult = null; photoBlob = null; $("result-content").classList.add("hidden"); $("empty-result").classList.remove("hidden"); $("upload-preview").classList.add("hidden"); $("camera-preview").classList.add("hidden"); $("upload-file").value = ""; $("phone-file").value = ""; $("client-label").value = ""; $("override-reason").value = ""; $("consent").checked = false; text($("file-message"), "Saved."); updateAnalyze(); await refreshScans();
    } catch (err) { text($("file-message"), err instanceof TypeError ? "Server unreachable. Check that the local app is running." : err.message); }
  });
  function safeCell(row, value) { const cell = document.createElement("td"); text(cell, value); row.append(cell); }
  function appendRecord(target, scan) {
    const tr = document.createElement("tr"); const time = new Date(scan.timestamp).toLocaleString();
    [time, scan.client_label || "—", `${scan.ai.condition} (${scan.ai.confidence}%)`, scan.final_condition, scan.overridden ? "Yes" : "No", scan.override_reason || "—"].forEach(value => safeCell(tr, value)); target.append(tr);
  }
  async function refreshScans() {
    try { const response = await fetch("/api/scans?limit=500"); const scans = await response.json(); if (!response.ok) throw new Error();
      const recent = scans.slice(0, 5), body = $("recent-body"); body.replaceChildren(); recent.forEach(scan => appendRecord(body, scan)); $("recent-empty").classList.toggle("hidden", recent.length > 0);
      if (role.value === "Salon Owner") { const all = $("all-body"); all.replaceChildren(); scans.forEach(scan => appendRecord(all, scan)); const counts = Object.fromEntries(classes.map(label => [label, scans.filter(s => s.final_condition === label).length])); const overridden = scans.filter(s => s.overridden).length; text($("summary"), `Total: ${scans.length} · Healthy: ${counts.Healthy} · Damaged: ${counts.Damaged} · Chemically Treated: ${counts["Chemically Treated"]} · Overridden: ${overridden} (${scans.length ? Math.round(overridden * 100 / scans.length) : 0}%)`); }
    } catch { text($("recent-empty"), "Could not load scans. The server may be unreachable."); }
  }
  $("refresh-recent").addEventListener("click", refreshScans);
  function selectLogTab(showLog) {
    $("recent-section").classList.toggle("hidden", showLog);
    $("owner-log").classList.toggle("hidden", !showLog || role.value !== "Salon Owner");
    $("recent-tab").classList.toggle("active", !showLog); $("recent-tab").setAttribute("aria-selected", String(!showLog));
    $("log-tab").classList.toggle("active", showLog); $("log-tab").setAttribute("aria-selected", String(showLog));
  }
  $("recent-tab").addEventListener("click", () => selectLogTab(false));
  $("log-tab").addEventListener("click", () => selectLogTab(true));
  $("clear-log").addEventListener("click", async () => { if (!window.confirm("Clear all saved scans? This cannot be undone.")) return; try { const response = await fetch("/api/scans", { method: "DELETE" }); if (!response.ok) throw new Error(); await refreshScans(); } catch { window.alert("Could not clear the scan log. Check that the server is running."); } });
  function renderRole() { const owner = role.value === "Salon Owner"; $("owner-tabs").classList.toggle("hidden", !owner); if (!owner) selectLogTab(false); refreshScans(); }
  async function boot() {
    renderRole();
    try { const response = await fetch("/api/health"); const health = await response.json(); text($("example-count"), health.fewshot_examples); if (!health.ok) { text($("health-banner"), health.message); $("health-banner").classList.remove("hidden"); } }
    catch { text($("health-banner"), "Server unreachable. Check that the local app is running."); $("health-banner").classList.remove("hidden"); }
  }
  boot();
})();
