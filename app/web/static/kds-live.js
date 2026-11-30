(() => {
  "use strict";
  const root = document.getElementById("kds-live-root");
  if (!root) return;
  const board = document.getElementById("kds-board-content");
  const indicator = document.getElementById("kds-live-indicator");
  const indicatorText = indicator.querySelector("span");
  const soundToggle = document.getElementById("kds-sound-toggle");
  const typeTabs = document.getElementById("kds-type-tabs");
  const visibleInterval = 5000;
  const hiddenInterval = 30000;
  let signature = root.dataset.signature || "";
  let knownIds = new Set([...board.querySelectorAll("[data-ticket-id]")].map(node => node.dataset.ticketId));
  let timer = null;
  let refreshing = false;
  let actionInFlight = false;
  let failures = 0;
  let audioContext = null;
  let selectedType = "";

  // Display only: polling and new-ticket alerts still cover every order type.
  function applyTypeFilter() {
    board.querySelectorAll(".kds-column, .kds-history-grid").forEach(group => {
      let visible = 0;
      group.querySelectorAll(".kds-ticket").forEach(ticket => {
        ticket.hidden = selectedType !== "" && ticket.dataset.orderType !== selectedType;
        if (!ticket.hidden) visible += 1;
      });
      const count = group.querySelector(":scope > header b");
      if (count) count.textContent = visible;
      group.querySelector("[data-kds-empty]").hidden = visible > 0;
    });
  }

  function setIndicator(state, message) {
    indicator.className = "kds-live-indicator " + state;
    indicatorText.textContent = message;
  }
  function setSoundToggle(enabled) {
    soundToggle.querySelector("span").textContent = enabled ? "New-ticket sound on" : "Enable new-ticket sound";
    soundToggle.querySelector("use").setAttribute("href", enabled ? "#i-volume-2" : "#i-volume-x");
    soundToggle.setAttribute("aria-pressed", String(enabled));
  }
  function schedule(delay) {
    window.clearTimeout(timer);
    const retryDelay = document.hidden ? hiddenInterval : Math.min(30000, visibleInterval * Math.max(1, failures));
    timer = window.setTimeout(refresh, delay ?? retryDelay);
  }
  function notifyNewTicket() {
    if (!audioContext) return;
    const oscillator = audioContext.createOscillator();
    const gain = audioContext.createGain();
    oscillator.frequency.value = 880;
    gain.gain.setValueAtTime(0.12, audioContext.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, audioContext.currentTime + 0.35);
    oscillator.connect(gain); gain.connect(audioContext.destination);
    oscillator.start(); oscillator.stop(audioContext.currentTime + 0.35);
  }
  async function refresh() {
    if (refreshing || actionInFlight) { schedule(1000); return; }
    refreshing = true;
    setIndicator("updating", "Checking for updates…");
    try {
      const response = await fetch(root.dataset.snapshotUrl, {headers: {"Accept": "application/json"}, cache: "no-store"});
      if (!response.ok) throw new Error("KDS update failed (" + response.status + ")");
      const payload = await response.json();
      const nextIds = new Set(payload.tickets.map(ticket => String(ticket.id)));
      const hasNewTicket = root.dataset.view === "active" && [...nextIds].some(id => !knownIds.has(id));
      if (payload.signature !== signature) {
        board.innerHTML = payload.html;
        applyTypeFilter();
        signature = payload.signature;
        root.dataset.signature = signature;
      }
      knownIds = nextIds;
      if (hasNewTicket) notifyNewTicket();
      failures = 0;
      setIndicator("online", "Live · updated " + new Date().toLocaleTimeString([], {hour: "2-digit", minute: "2-digit", second: "2-digit"}));
    } catch (error) {
      failures += 1;
      setIndicator("offline", "Connection lost · retrying automatically");
    } finally {
      refreshing = false;
      schedule();
    }
  }
  async function transition(button) {
    if (actionInFlight) return;
    actionInFlight = true;
    const original = button.textContent;
    button.disabled = true; button.textContent = "Updating…";
    setIndicator("updating", "Updating ticket…");
    try {
      const response = await fetch("/api/restaurant/kds/" + button.dataset.ticketId + "/transition", {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-CSRF-Token": window.kaanixCsrf},
        body: JSON.stringify({command_id: crypto.randomUUID(), target: button.dataset.target})
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "Unable to update ticket");
      actionInFlight = false;
      await refresh();
    } catch (error) {
      button.disabled = false; button.textContent = original;
      setIndicator("offline", error.message);
      window.alert(error.message);
    } finally {
      actionInFlight = false;
    }
  }
  typeTabs.addEventListener("click", event => {
    const tab = event.target.closest("button[data-type]");
    if (!tab) return;
    selectedType = tab.dataset.type;
    typeTabs.querySelectorAll("button").forEach(button => {
      button.classList.toggle("active", button === tab);
      button.setAttribute("aria-pressed", String(button === tab));
    });
    applyTypeFilter();
  });
  board.addEventListener("click", event => {
    const button = event.target.closest("button.kds-action");
    if (button) transition(button);
  });
  if (soundToggle) soundToggle.addEventListener("click", async () => {
    if (audioContext) {
      await audioContext.close(); audioContext = null;
      setSoundToggle(false);
      return;
    }
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (!AudioContext) { soundToggle.hidden = true; return; }
    audioContext = new AudioContext(); await audioContext.resume();
    setSoundToggle(true);
  });
  document.addEventListener("visibilitychange", () => schedule(document.hidden ? hiddenInterval : 250));
  window.addEventListener("online", () => schedule(100));
  window.addEventListener("offline", () => setIndicator("offline", "Offline · waiting for connection"));
  schedule(visibleInterval);
})();
