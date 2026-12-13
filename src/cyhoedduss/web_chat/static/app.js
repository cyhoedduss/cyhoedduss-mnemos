"use strict";

(() => {
    const status = document.getElementById("connection-status");
    const messages = document.getElementById("messages");
    const welcome = document.getElementById("welcome");
    const form = document.getElementById("message-form");
    const input = document.getElementById("message-input");
    const sendButton = document.getElementById("send-button");
    const backButton = document.getElementById("back-button");
    const fullscreenButton = document.getElementById("fullscreen-button");
    const suggestions = document.getElementById("suggestions");

    if (
        !status || !messages || !form || !input ||
        !sendButton || !backButton || !fullscreenButton || !suggestions
    ) {
        return;
    }

    const token = new URLSearchParams(location.search).get("token");

    if (!token) {
        status.textContent = "Sesi tidak valid";
        return;
    }

    const endpoint = (path) =>
        `${path}?${new URLSearchParams({ token })}`;

    // Sesuaikan layout dengan area layar yang benar-benar terlihat.
    function updateVisualViewport() {
        const viewport = window.visualViewport;

        const height = viewport
            ? viewport.height
            : window.innerHeight;

        const top = viewport
            ? viewport.offsetTop
            : 0;

        document.documentElement.style.setProperty(
            "--app-height",
            `${Math.max(1, Math.round(height))}px`
        );

        document.documentElement.style.setProperty(
            "--app-top",
            `${Math.max(0, Math.round(top))}px`
        );
    }

    updateVisualViewport();

    if (window.visualViewport) {
        window.visualViewport.addEventListener(
            "resize", updateVisualViewport
        );
        window.visualViewport.addEventListener(
            "scroll", updateVisualViewport
        );
    }

    window.addEventListener("resize", updateVisualViewport);

    let commands = [];
    let selectedSuggestion = -1;
    let busy = false;
    let ending = false;
    let polling = false;
    let activeStream = null;

    function setStatus(value) {
        status.textContent = value;
    }

    function removeWelcome() {
        if (welcome && welcome.isConnected) {
            welcome.remove();
        }
    }

    function addMessage(text, className, compact = false) {
        removeWelcome();

        const element = document.createElement("div");
        element.className = className;

        if (compact) {
            element.classList.add("compact");
        }

        element.textContent = text;
        messages.appendChild(element);
        messages.scrollTop = messages.scrollHeight;

        return element;
    }

    function appendAssistant(text, compact = false) {
        if (!text) return;

        if (activeStream) {
            activeStream.textContent += text;
            messages.scrollTop = messages.scrollHeight;
            return;
        }

        addMessage(text, "assistant-message", compact);
    }

    function startStream(text) {
        activeStream = addMessage(text || "", "assistant-message");
    }

    function finishStream() {
        activeStream = null;
    }

    function handleEvent(event) {
        if (!event || typeof event.type !== "string") return;

        switch (event.type) {
            case "output":
                appendAssistant(
                    typeof event.text === "string" ? event.text : "",
                    event.compact === true
                );
                break;

            case "stream_start":
                finishStream();
                startStream(
                    typeof event.text === "string" ? event.text : ""
                );
                break;

            case "stream_chunk":
                if (activeStream && typeof event.text === "string") {
                    activeStream.textContent += event.text;
                    messages.scrollTop = messages.scrollHeight;
                }
                break;

            case "stream_end":
                finishStream();
                break;

            case "status":
                if (typeof event.text === "string") {
                    setStatus(event.text);
                }
                break;

            case "vault_status":
            case "memory_status":
                // Status internal tidak ditampilkan sebagai pesan chat.
                break;

            case "event_gap":
                finishStream();
                appendAssistant(
                    "Pemberitahuan: sebagian pembaruan percakapan terlewat."
                );
                break;
        }
    }

    async function loadCommands() {
        try {
            const response = await fetch(endpoint("/api/commands"), {
                method: "GET",
                cache: "no-store",
                credentials: "same-origin"
            });

            if (!response.ok) return;

            const data = await response.json();

            if (
                data &&
                Array.isArray(data.commands) &&
                data.commands.every(
                    item => typeof item === "string" && item.startsWith("/")
                )
            ) {
                commands = data.commands;
            }
        } catch (_) {
            // Autocomplete tidak menghalangi percakapan.
        }
    }

    function hideSuggestions() {
        suggestions.replaceChildren();
        suggestions.hidden = true;
        selectedSuggestion = -1;
    }

    function chooseSuggestion(value) {
        input.value = value + " ";
        hideSuggestions();
        input.focus();
        resizeInput();
    }

    function updateSuggestions() {
        const value = input.value.trimStart();

        if (!value.startsWith("/") || !commands.length || busy || ending) {
            hideSuggestions();
            return;
        }

        const matches = commands
            .filter(command => command.startsWith(value))
            .slice(0, 12);

        if (!matches.length) {
            hideSuggestions();
            return;
        }

        suggestions.replaceChildren();
        suggestions.hidden = false;
        selectedSuggestion = -1;

        matches.forEach((command, index) => {
            const item = document.createElement("button");
            item.type = "button";
            item.className = "suggestion-item";
            item.textContent = command;
            item.setAttribute("aria-selected", "false");

            item.addEventListener("click", () => {
                chooseSuggestion(command);
            });

            suggestions.appendChild(item);
        });
    }

    function moveSuggestion(direction) {
        const items = suggestions.querySelectorAll(".suggestion-item");

        if (!items.length) return false;

        selectedSuggestion =
            (selectedSuggestion + direction + items.length) % items.length;

        items.forEach((item, index) => {
            item.setAttribute(
                "aria-selected",
                index === selectedSuggestion ? "true" : "false"
            );
        });

        items[selectedSuggestion].scrollIntoView({
            block: "nearest"
        });

        return true;
    }

    function resizeInput() {
        input.style.height = "auto";
        input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
    }

    function setBusy(value) {
        busy = value;
        input.disabled = value || ending;
        sendButton.disabled = value || ending;
        backButton.disabled = value || ending;
        if (value) hideSuggestions();
    }

    async function sendMessage() {
        const message = input.value.trim();

        if (!message || busy || ending) return;

        addMessage(message, "user-message");
        input.value = "";
        resizeInput();
        setBusy(true);

        try {
            const response = await fetch(endpoint("/api/message"), {
                method: "POST",
                credentials: "same-origin",
                cache: "no-store",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({ message })
            });

            if (!response.ok) {
                let detail = "Pesan tidak dapat diproses.";

                try {
                    const data = await response.json();

                    if (data.error === "session_busy") {
                        detail = "Sesi sedang sibuk. Coba lagi.";
                    } else if (data.error === "session_closing") {
                        detail = "Sesi sedang ditutup.";
                        ending = true;
                    } else if (data.error === "message_processing_failed") {
                        detail = "Terjadi kesalahan saat memproses pesan.";
                    }
                } catch (_) {
                    // Gunakan pesan aman bawaan.
                }

                appendAssistant(detail);
            }
        } catch (_) {
            appendAssistant("Koneksi ke server percakapan terputus.");
            setStatus("Koneksi terputus");
        } finally {
            setBusy(false);
        }
    }

    async function returnToMenu() {
        if (busy || ending) return;

        ending = true;
        hideSuggestions();
        input.disabled = true;
        sendButton.disabled = true;
        backButton.disabled = true;

        setStatus("Mengakhiri sesi...");

        try {
            const response = await fetch(endpoint("/api/exit"), {
                method: "POST",
                credentials: "same-origin",
                cache: "no-store"
            });

            if (!response.ok) {
                ending = false;
                input.disabled = false;
                sendButton.disabled = false;
                backButton.disabled = false;
                setStatus("Gagal mengakhiri sesi");
                appendAssistant("Permintaan kembali ke menu gagal.");
                return;
            }

            finishStream();
            setStatus("Sesi berakhir · Kembali ke Termux");
            appendAssistant("Percakapan selesai. Kamu dapat melanjutkan dari menu utama CYHOEDDUSS di Termux.");
        } catch (_) {
            setStatus("Koneksi sesi berakhir");
        }
    }

    async function pollEvents() {
        if (polling || ending) return;

        polling = true;

        try {
            const response = await fetch(endpoint("/api/events"), {
                method: "GET",
                cache: "no-store",
                credentials: "same-origin"
            });

            if (!response.ok) {
                throw new Error("event_poll_failed");
            }

            const data = await response.json();

            if (data && Array.isArray(data.events)) {
                data.events.forEach(handleEvent);
            }
        } catch (_) {
            if (!ending) {
                setStatus("Menghubungkan kembali...");
            }
        } finally {
            polling = false;

            if (!ending) {
                window.setTimeout(pollEvents, 250);
            }
        }
    }

    form.addEventListener("submit", event => {
        event.preventDefault();

        if (suggestions.querySelector(".suggestion-item[aria-selected='true']")) {
            const item = suggestions.querySelector(
                ".suggestion-item[aria-selected='true']"
            );

            chooseSuggestion(item.textContent);
            return;
        }

        sendMessage();
    });

    input.addEventListener("input", () => {
        resizeInput();
        updateSuggestions();
    });

    input.addEventListener("keydown", event => {
        if (event.key === "ArrowDown" && !suggestions.hidden) {
            event.preventDefault();
            moveSuggestion(1);
        } else if (event.key === "ArrowUp" && !suggestions.hidden) {
            event.preventDefault();
            moveSuggestion(-1);
        } else if (event.key === "Escape") {
            hideSuggestions();
        } else if (
            event.key === "Enter" &&
            !event.shiftKey &&
            !event.isComposing
        ) {
            event.preventDefault();

            const selected = suggestions.querySelector(
                ".suggestion-item[aria-selected='true']"
            );

            if (selected) {
                chooseSuggestion(selected.textContent);
            } else {
                form.requestSubmit();
            }
        }
    });

    async function toggleFullscreen() {
        try {
            if (document.fullscreenElement) {
                await document.exitFullscreen();
                return;
            }

            if (!document.documentElement.requestFullscreen) {
                fullscreenButton.title = "Fullscreen tidak didukung browser";
                return;
            }

            await document.documentElement.requestFullscreen();
        } catch (_) {
            fullscreenButton.title = "Fullscreen tidak dapat diaktifkan";
        }
    }

    function updateFullscreenButton() {
        const active = Boolean(document.fullscreenElement);

        fullscreenButton.textContent = active ? "×" : "⛶";
        fullscreenButton.title = active
            ? "Keluar dari layar penuh"
            : "Masuk layar penuh";
        fullscreenButton.setAttribute(
            "aria-label",
            fullscreenButton.title
        );
    }

    fullscreenButton.addEventListener("click", toggleFullscreen);
    document.addEventListener("fullscreenchange", updateFullscreenButton);
    backButton.addEventListener("click", returnToMenu);

    const storageButton = document.getElementById("storage-button");
    const storagePanel = document.getElementById("storage-panel");
    const storagePathEl = document.getElementById("storage-path");
    const storageStatusEl = document.getElementById("storage-status");
    const storageListEl = document.getElementById("storage-list");
    const storageUploadBtn = document.getElementById("storage-upload-btn");
    const storageRefreshBtn = document.getElementById("storage-refresh-btn");
    const storageCloseBtn = document.getElementById("storage-close-btn");
    const composerUploadBtn = document.getElementById("composer-upload-btn");
    const storageFileInput = document.getElementById("storage-file-input");

    function setStorageStatus(msg) {
        if (!storageStatusEl) return;
        storageStatusEl.hidden = !msg;
        storageStatusEl.textContent = msg || "";
    }

    async function loadStorageFiles() {
        if (!storageListEl) return;
        setStorageStatus("Memuat daftar file...");
        try {
            const res = await fetch(endpoint("/api/storage"));
            const data = await res.json();
            if (!res.ok) { setStorageStatus(data.error || "Gagal memuat storage."); return; }
            if (storagePathEl) storagePathEl.textContent = data.storage_dir || "";
            storageListEl.innerHTML = "";
            const files = Array.isArray(data.files) ? data.files : [];
            if (!files.length) { setStorageStatus("Storage masih kosong."); return; }
            setStorageStatus("");
            for (const item of files) {
                const row = document.createElement("div"); row.className = "storage-item";
                const meta = document.createElement("div"); meta.className = "storage-item-meta";
                const n = document.createElement("div"); n.className = "storage-item-name"; n.textContent = item.name;
                const s = document.createElement("div"); s.className = "storage-item-sub"; s.textContent = `${item.size_human || ""} · ${item.kind || ""}`;
                meta.appendChild(n); meta.appendChild(s);
                const dl = document.createElement("a"); dl.className = "storage-btn"; dl.textContent = "Download";
                dl.href = endpoint(`/api/storage/download/${encodeURIComponent(item.name)}`);
                dl.setAttribute("download", item.name);
                row.appendChild(meta); row.appendChild(dl);
                storageListEl.appendChild(row);
            }
        } catch (_e) { setStorageStatus("Gagal terhubung ke server storage."); }
    }

    async function uploadStorageFile(file) {
        if (!file) return;
        if (storagePanel) storagePanel.hidden = false;
        setStorageStatus(`Mengunggah ${file.name}...`);
        try {
            const res = await fetch(endpoint("/api/storage/upload"), {
                method: "POST", headers: { "X-Filename": encodeURIComponent(file.name) }, body: file,
            });
            const data = await res.json();
            if (!res.ok) { setStorageStatus(data.error || "Upload gagal."); return; }
            setStorageStatus(`Berhasil diunggah: ${data.file ? data.file.name : file.name}`);
            await loadStorageFiles();
        } catch (_e) { setStorageStatus("Gagal mengunggah file."); }
    }

    if (storageButton && storagePanel) {
        storageButton.addEventListener("click", () => {
            storagePanel.hidden = !storagePanel.hidden;
            if (!storagePanel.hidden) loadStorageFiles();
        });
    }
    if (storageCloseBtn && storagePanel) storageCloseBtn.addEventListener("click", () => { storagePanel.hidden = true; });
    if (storageRefreshBtn) storageRefreshBtn.addEventListener("click", loadStorageFiles);
    if (storageUploadBtn && storageFileInput) storageUploadBtn.addEventListener("click", () => storageFileInput.click());
    if (composerUploadBtn && storageFileInput) composerUploadBtn.addEventListener("click", () => storageFileInput.click());
    if (storageFileInput) {
        storageFileInput.addEventListener("change", () => {
            const f = storageFileInput.files && storageFileInput.files[0];
            storageFileInput.value = "";
            if (f) uploadStorageFile(f);
        });
    }

    async function initialize() {
        setStatus("Menghubungkan...");
        await loadCommands();

        if (ending) return;

        input.disabled = false;
        sendButton.disabled = false;
        backButton.disabled = false;
        if (composerUploadBtn) composerUploadBtn.disabled = false;

        setStatus("Siap");
        input.focus();

        pollEvents();
    }

    initialize();
})();
