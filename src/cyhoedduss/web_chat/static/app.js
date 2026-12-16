"use strict";

(() => {
    const status = document.getElementById("connection-status");
    const providerLabel = document.getElementById("provider-label");
    const messages = document.getElementById("messages");
    const form = document.getElementById("message-form");
    const input = document.getElementById("message-input");
    const sendButton = document.getElementById("send-button");
    const backButton = document.getElementById("back-button");
    const fullscreenButton = document.getElementById("fullscreen-button");
    const suggestions = document.getElementById("suggestions");
    const thinkingIndicator = document.getElementById("thinking-indicator");
    const scrollBottomButton = document.getElementById("scroll-bottom-button");

    const menuButton = document.getElementById("menu-button");
    const sidebar = document.getElementById("sidebar");
    const sidebarBackdrop = document.getElementById("sidebar-backdrop");
    const sidebarClose = document.getElementById("sidebar-close");
    const newSessionButton = document.getElementById("new-session-button");
    const sessionList = document.getElementById("session-list");
    const providerSelect = document.getElementById("provider-select");
    const modelSelect = document.getElementById("model-select");
    const settingsToggle = document.getElementById("settings-toggle");
    const settingsBody = document.getElementById("settings-body");
    const settingAgent = document.getElementById("setting-agent");
    const settingMemory = document.getElementById("setting-memory");
    const settingStorage = document.getElementById("setting-storage");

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

    function updateVisualViewport() {
        const viewport = window.visualViewport;
        const height = viewport ? viewport.height : window.innerHeight;
        const top = viewport ? viewport.offsetTop : 0;

        document.documentElement.style.setProperty(
            "--app-height",
            `${Math.max(1, Math.round(height))}px` ); document.documentElement.style.setProperty( "--app-top", `${Math.max(0, Math.round(top))}px`
        );
    }

    updateVisualViewport();

    if (window.visualViewport) {
        window.visualViewport.addEventListener("resize", updateVisualViewport);
        window.visualViewport.addEventListener("scroll", updateVisualViewport);
    }
    window.addEventListener("resize", updateVisualViewport);

    let commands = [];
    let selectedSuggestion = -1;
    let busy = false;
    let ending = false;
    let polling = false;
    let activeStream = null;
    let cachedState = null;

    function setStatus(value) {
        status.textContent = value;
    }

    function updateThinking() {
        if (!thinkingIndicator) return;
        const show = busy && !ending && !activeStream;
        thinkingIndicator.hidden = !show;
    }

    function isNearBottom() {
        return messages.scrollHeight - messages.scrollTop - messages.clientHeight < 72;
    }

    function scrollToBottom(force = false) {
        if (force || isNearBottom()) {
            messages.scrollTop = messages.scrollHeight;
            if (scrollBottomButton) scrollBottomButton.hidden = true;
        } else if (scrollBottomButton) {
            scrollBottomButton.hidden = false;
        }
    }

    messages.addEventListener("scroll", () => {
        if (!scrollBottomButton) return;
        scrollBottomButton.hidden = isNearBottom();
    });

    if (scrollBottomButton) {
        scrollBottomButton.addEventListener("click", () => {
            scrollToBottom(true);
        });
    }

    function removeWelcome() {
        const welcomeEl = document.getElementById("welcome");
        if (welcomeEl && welcomeEl.isConnected) {
            welcomeEl.remove();
        }
    }

    function copyText(text, button) {
        if (!navigator.clipboard || !text) return;
        navigator.clipboard.writeText(text).then(() => {
            if (!button) return;
            const prev = button.textContent;
            button.textContent = "Tersalin";
            window.setTimeout(() => {
                button.textContent = prev;
            }, 1400);
        }).catch(() => {});
    }

    function appendInlineFormatted(parent, text) {
        const tokenRegex = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s)]+\))/g;
        let lastIndex = 0;
        let match;

        while ((match = tokenRegex.exec(text)) !== null) {
            if (match.index > lastIndex) {
                parent.appendChild(
                    document.createTextNode(text.slice(lastIndex, match.index))
                );
            }

            const tokenStr = match[0];
            if (tokenStr.startsWith("**") && tokenStr.endsWith("**")) {
                const strong = document.createElement("strong");
                strong.textContent = tokenStr.slice(2, -2);
                parent.appendChild(strong);
            } else if (tokenStr.startsWith("*") && tokenStr.endsWith("*")) {
                const em = document.createElement("em");
                em.textContent = tokenStr.slice(1, -1);
                parent.appendChild(em);
            } else if (tokenStr.startsWith("`") && tokenStr.endsWith("`")) {
                const code = document.createElement("code");
                code.className = "inline-code";
                code.textContent = tokenStr.slice(1, -1);
                parent.appendChild(code);
            } else if (tokenStr.startsWith("[")) {
                const splitIdx = tokenStr.indexOf("](");
                const label = tokenStr.slice(1, splitIdx);
                const url = tokenStr.slice(splitIdx + 2, -1);
                const link = document.createElement("a");
                link.href = url;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                link.textContent = label;
                parent.appendChild(link);
            }

            lastIndex = tokenRegex.lastIndex;
        }

        if (lastIndex < text.length) {
            parent.appendChild(document.createTextNode(text.slice(lastIndex)));
        }
    }

    function renderMarkdown(container, rawText) {
        container.replaceChildren();
        const text = String(rawText || "");
        const lines = text.split("\n");
        let i = 0;

        while (i < lines.length) {
            const line = lines[i];

            if (line.trimStart().startsWith("```")) {
                const lang = line.trimStart().slice(3).trim() || "kode";
                const codeLines = [];
                i += 1;
                while (i < lines.length && !lines[i].trimStart().startsWith("```")) {
                    codeLines.push(lines[i]);
                    i += 1;
                }
                if (i < lines.length) i += 1;

                const codeText = codeLines.join("\n");
                const block = document.createElement("div");
                block.className = "code-block";

                const header = document.createElement("div");
                header.className = "code-header";
                const langEl = document.createElement("span");
                langEl.textContent = lang;
                const copyBtn = document.createElement("button");
                copyBtn.type = "button";
                copyBtn.className = "copy-button";
                copyBtn.textContent = "Salin";
                copyBtn.addEventListener("click", () => copyText(codeText, copyBtn));
                header.appendChild(langEl);
                header.appendChild(copyBtn);

                const pre = document.createElement("pre");
                pre.textContent = codeText;

                block.appendChild(header);
                block.appendChild(pre);
                container.appendChild(block);
                continue;
            }

            const headingMatch = line.match(/^(#{1,3})\s+(.+)$/);
            if (headingMatch) {
                const level = headingMatch[1].length;
                const h = document.createElement(`h${level}`);
                appendInlineFormatted(h, headingMatch[2]);
                container.appendChild(h);
                i += 1;
                continue;
            }

            if (/^\s*[-*]\s+/.test(line)) {
                const ul = document.createElement("ul");
                while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
                    const li = document.createElement("li");
                    appendInlineFormatted(li, lines[i].replace(/^\s*[-*]\s+/, ""));
                    ul.appendChild(li);
                    i += 1;
                }
                container.appendChild(ul);
                continue;
            }

            if (/^\s*\d+\.\s+/.test(line)) {
                const firstNum = line.match(/^\s*(\d+)\.\s+/);
                const ol = document.createElement("ol");
                if (firstNum) {
                    const startVal = parseInt(firstNum[1], 10);
                    if (startVal > 1) ol.start = startVal;
                }
                while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
                    const li = document.createElement("li");
                    appendInlineFormatted(li, lines[i].replace(/^\s*\d+\.\s+/, ""));
                    ol.appendChild(li);
                    i += 1;
                }
                container.appendChild(ol);
                continue;
            }

            if (!line.trim()) {
                i += 1;
                continue;
            }

            const pLines = [];
            while (
                i < lines.length &&
                lines[i].trim() &&
                !lines[i].trimStart().startsWith("```") &&
                !/^(#{1,3})\s+/.test(lines[i]) &&
                !/^\s*[-*]\s+/.test(lines[i]) &&
                !/^\s*\d+\.\s+/.test(lines[i])
            ) {
                pLines.push(lines[i]);
                i += 1;
            }
            const p = document.createElement("p");
            pLines.forEach((pLine, idx) => {
                if (idx > 0) p.appendChild(document.createElement("br"));
                appendInlineFormatted(p, pLine);
            });
            container.appendChild(p);
        }
    }

    function addUserMessage(text) {
        removeWelcome();
        const el = document.createElement("div");
        el.className = "user-message";
        el.textContent = text;
        messages.appendChild(el);
        scrollToBottom(true);
        return el;
    }

    function isSystemNotice(text) {
        const trimmed = String(text || "").trim();
        return (
            trimmed.startsWith("Model dipilih:") ||
            trimmed.startsWith("Provider dipilih:") ||
            trimmed.startsWith("Error:") ||
            trimmed.startsWith("Sesi baru dimulai") ||
            trimmed.startsWith("Belum ada pesan") ||
            trimmed.startsWith("Pemberitahuan:") ||
            trimmed.startsWith("Percakapan selesai.")
        );
    }

    function createAssistantCard(text, compact = false, streaming = false) {
        removeWelcome();
        const notice = !streaming && isSystemNotice(text);
        const card = document.createElement("div");
        card.className = notice ? "assistant-card system-notice" : "assistant-card";

        const body = document.createElement("div");
        body.className = "assistant-message";
        if (streaming) {
            body.textContent = text;
        } else {
            renderMarkdown(body, text);
        }
        card.appendChild(body);

        if (!compact && !streaming && !notice && text && text.trim()) {
            const actions = document.createElement("div");
            actions.className = "assistant-actions";
            const copyBtn = document.createElement("button");
            copyBtn.type = "button";
            copyBtn.className = "copy-button";
            copyBtn.textContent = "Salin";
            copyBtn.addEventListener("click", () => copyText(text, copyBtn));
            actions.appendChild(copyBtn);
            card.appendChild(actions);
        }

        messages.appendChild(card);
        scrollToBottom(false);
        return { card, body, rawText: text || "", compact };
    }

    function appendAssistant(text, compact = false) {
        if (!text) return;

        if (text.trimStart().startsWith("⚙ ")) {
            removeWelcome();
            const chip = document.createElement("div");
            chip.className = "tool-chip";
            chip.textContent = text.trim();
            messages.appendChild(chip);
            scrollToBottom(false);
            return;
        }

        if (activeStream) {
            activeStream.rawText += text;
            activeStream.body.textContent = activeStream.rawText;
            scrollToBottom(false);
            return;
        }

        createAssistantCard(text, compact, false);
    }

    function startStream(text) {
        activeStream = createAssistantCard(text || "", false, true);
        updateThinking();
    }

    function finishStream() {
        if (!activeStream) return;
        const { card, body, rawText } = activeStream;
        activeStream = null;
        renderMarkdown(body, rawText);

        if (rawText.trim() && !card.querySelector(".assistant-actions")) {
            const actions = document.createElement("div");
            actions.className = "assistant-actions";
            const copyBtn = document.createElement("button");
            copyBtn.type = "button";
            copyBtn.className = "copy-button";
            copyBtn.textContent = "Salin";
            copyBtn.addEventListener("click", () => copyText(rawText, copyBtn));
            actions.appendChild(copyBtn);
            card.appendChild(actions);
        }
        updateThinking();
        scrollToBottom(false);
    }

    function clearMessagesView() {
        finishStream();
        messages.replaceChildren();
    }

    function handleEvent(event) {
        if (!event || typeof event.type !== "string") return;

        switch (event.type) {
            case "user_message":
                addUserMessage(typeof event.text === "string" ? event.text : "");
                break;

            case "output":
                appendAssistant(
                    typeof event.text === "string" ? event.text : "",
                    event.compact === true
                );
                break;

            case "stream_start":
                finishStream();
                startStream(typeof event.text === "string" ? event.text : "");
                break;

            case "stream_chunk":
                if (activeStream && typeof event.text === "string") {
                    activeStream.rawText += event.text;
                    activeStream.body.textContent = activeStream.rawText;
                    scrollToBottom(false);
                }
                break;

            case "stream_end":
                finishStream();
                break;

            case "clear_messages":
                clearMessagesView();
                break;

            case "provider_label":
                if (providerLabel && typeof event.text === "string") {
                    providerLabel.textContent = event.text;
                }
                break;

            case "status":
                if (typeof event.text === "string") {
                    setStatus(event.text);
                }
                break;

            case "vault_status":
            case "memory_status":
                break;

            case "event_gap":
                finishStream();
                appendAssistant("Pemberitahuan: sebagian pembaruan percakapan terlewat.", true);
                break;
        }
    }

    function openSidebar() {
        if (!sidebar || !sidebarBackdrop) return;
        sidebar.classList.add("open");
        sidebar.setAttribute("aria-hidden", "false");
        sidebarBackdrop.hidden = false;
        loadState();
    }

    function closeSidebar() {
        if (!sidebar || !sidebarBackdrop) return;
        sidebar.classList.remove("open");
        sidebar.setAttribute("aria-hidden", "true");
        sidebarBackdrop.hidden = true;
    }

    function renderState(state) {
        if (!state || typeof state !== "object") return;
        cachedState = state;

        if (providerLabel && typeof state.provider_label === "string") {
            providerLabel.textContent = state.provider_label;
        }

        if (sessionList) {
            sessionList.replaceChildren();
            const sessions = Array.isArray(state.sessions) ? state.sessions : [];
            if (!sessions.length) {
                const empty = document.createElement("div");
                empty.className = "session-empty";
                empty.textContent = "Belum ada riwayat sesi.";
                sessionList.appendChild(empty);
            } else {
                sessions.forEach(item => {
                    const row = document.createElement("div");
                    row.className = "session-row" + (item.active ? " active" : "");

                    const renderNormalRow = () => {
                        row.replaceChildren();
                        const btn = document.createElement("button");
                        btn.type = "button";
                        btn.className = "session-item";

                        const title = document.createElement("span");
                        title.className = "session-title";
                        title.textContent = item.title || "Sesi";
                        btn.appendChild(title);

                        if (item.active) {
                            const dot = document.createElement("span");
                            dot.className = "session-dot";
                            btn.appendChild(dot);
                        }

                        btn.addEventListener("click", async () => {
                            await runAction({ action: "select_session", session_id: item.id });
                            closeSidebar();
                        });

                        const editBtn = document.createElement("button");
                        editBtn.type = "button";
                        editBtn.className = "session-edit-btn";
                        editBtn.title = "Ubah nama sesi";
                        editBtn.setAttribute("aria-label", "Ubah nama sesi");
                        editBtn.textContent = "✎";
                        editBtn.addEventListener("click", (ev) => {
                            ev.stopPropagation();
                            renderRenameRow();
                        });

                        const deleteBtn = document.createElement("button");
                        deleteBtn.type = "button";
                        deleteBtn.className = "session-delete-btn";
                        deleteBtn.title = "Hapus sesi";
                        deleteBtn.setAttribute("aria-label", "Hapus sesi");
                        deleteBtn.textContent = "✕";
                        deleteBtn.addEventListener("click", (ev) => {
                            ev.stopPropagation();
                            renderDeleteConfirmRow();
                        });

                        row.appendChild(btn);
                        row.appendChild(editBtn);
                        row.appendChild(deleteBtn);
                    };

                    const renderDeleteConfirmRow = () => {
                        row.replaceChildren();
                        const box = document.createElement("div");
                        box.className = "session-delete-confirm";

                        const label = document.createElement("span");
                        label.className = "session-delete-label";
                        label.textContent = "Hapus sesi?";

                        const yesBtn = document.createElement("button");
                        yesBtn.type = "button";
                        yesBtn.className = "session-delete-confirm-btn";
                        yesBtn.title = "Konfirmasi hapus";
                        yesBtn.textContent = "✓";
                        yesBtn.addEventListener("click", async () => {
                            await runAction({
                                action: "delete_session",
                                session_id: item.id,
                            });
                        });

                        const noBtn = document.createElement("button");
                        noBtn.type = "button";
                        noBtn.className = "session-rename-btn";
                        noBtn.title = "Batal";
                        noBtn.textContent = "✕";
                        noBtn.addEventListener("click", renderNormalRow);

                        box.appendChild(label);
                        box.appendChild(yesBtn);
                        box.appendChild(noBtn);
                        row.appendChild(box);
                    };

                    const renderRenameRow = () => {
                        row.replaceChildren();
                        const renameForm = document.createElement("form");
                        renameForm.className = "session-rename-form";

                        const renameInput = document.createElement("input");
                        renameInput.type = "text";
                        renameInput.className = "session-rename-input";
                        renameInput.value = item.title || "";
                        renameInput.setAttribute("aria-label", "Judul sesi baru");

                        const saveBtn = document.createElement("button");
                        saveBtn.type = "submit";
                        saveBtn.className = "session-rename-btn";
                        saveBtn.title = "Simpan";
                        saveBtn.textContent = "✓";

                        const cancelBtn = document.createElement("button");
                        cancelBtn.type = "button";
                        cancelBtn.className = "session-rename-btn";
                        cancelBtn.title = "Batal";
                        cancelBtn.textContent = "✕";
                        cancelBtn.addEventListener("click", renderNormalRow);

                        renameInput.addEventListener("keydown", (ev) => {
                            if (ev.key === "Escape") {
                                ev.preventDefault();
                                renderNormalRow();
                            }
                        });

                        renameForm.addEventListener("submit", async (ev) => {
                            ev.preventDefault();
                            const newTitle = renameInput.value.trim();
                            if (!newTitle) return;
                            await runAction({
                                action: "rename_session",
                                session_id: item.id,
                                title: newTitle,
                            });
                        });

                        renameForm.appendChild(renameInput);
                        renameForm.appendChild(saveBtn);
                        renameForm.appendChild(cancelBtn);
                        row.appendChild(renameForm);
                        renameInput.focus();
                        renameInput.select();
                    };

                    renderNormalRow();
                    sessionList.appendChild(row);
                });
            }
        }

        if (providerSelect && Array.isArray(state.providers)) {
            providerSelect.replaceChildren();
            state.providers.forEach(p => {
                const opt = document.createElement("option");
                opt.value = p.id;
                opt.textContent = p.id;
                if (p.id === state.provider) opt.selected = true;
                providerSelect.appendChild(opt);
            });
        }

        if (modelSelect && Array.isArray(state.providers)) {
            modelSelect.replaceChildren();
            const activeProv = state.providers.find(p => p.id === state.provider);
            const models = activeProv && Array.isArray(activeProv.models)
                ? activeProv.models
                : [];
            if (!models.length && state.model) {
                const opt = document.createElement("option");
                opt.value = state.model;
                opt.textContent = state.model;
                opt.selected = true;
                modelSelect.appendChild(opt);
            } else if (!models.length) {
                const opt = document.createElement("option");
                opt.value = "";
                opt.textContent = "(default provider)";
                modelSelect.appendChild(opt);
            } else {
                models.forEach(m => {
                    const opt = document.createElement("option");
                    opt.value = m;
                    opt.textContent = m;
                    if (m === state.model) opt.selected = true;
                    modelSelect.appendChild(opt);
                });
            }
        }

        if (state.settings) {
            if (settingAgent) settingAgent.checked = Boolean(state.settings.agent);
            if (settingMemory) settingMemory.checked = Boolean(state.settings.smart_memory);
            if (settingStorage) settingStorage.checked = Boolean(state.settings.storage);
        }
    }

    async function loadState() {
        try {
            const response = await fetch(endpoint("/api/state"), {
                method: "GET",
                cache: "no-store",
                credentials: "same-origin"
            });
            if (!response.ok) return;
            const data = await response.json();
            renderState(data);
        } catch (_) {}
    }

    async function runAction(payload) {
        try {
            const response = await fetch(endpoint("/api/action"), {
                method: "POST",
                credentials: "same-origin",
                cache: "no-store",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            if (!response.ok) return null;
            const data = await response.json();
            if (data && data.state) {
                renderState(data.state);
            }
            return data;
        } catch (_) {
            return null;
        }
    }

    if (menuButton) menuButton.addEventListener("click", openSidebar);
    if (sidebarClose) sidebarClose.addEventListener("click", closeSidebar);
    if (sidebarBackdrop) sidebarBackdrop.addEventListener("click", closeSidebar);

    if (newSessionButton) {
        newSessionButton.addEventListener("click", async () => {
            await runAction({ action: "new_session" });
            closeSidebar();
        });
    }

    if (providerSelect) {
        providerSelect.addEventListener("change", () => {
            runAction({ action: "select_provider", provider: providerSelect.value });
        });
    }

    if (modelSelect) {
        modelSelect.addEventListener("change", () => {
            if (modelSelect.value) {
                runAction({ action: "select_model", model: modelSelect.value });
            }
        });
    }

    if (settingsToggle && settingsBody) {
        settingsToggle.addEventListener("click", () => {
            const expanded = settingsToggle.getAttribute("aria-expanded") === "true";
            settingsToggle.setAttribute("aria-expanded", expanded ? "false" : "true");
            settingsBody.hidden = expanded;
        });
    }

    if (settingAgent) {
        settingAgent.addEventListener("change", () => {
            runAction({ action: "toggle_setting", key: "agent", value: settingAgent.checked });
        });
    }

    if (settingMemory) {
        settingMemory.addEventListener("change", () => {
            runAction({ action: "toggle_setting", key: "smart_memory", value: settingMemory.checked });
        });
    }

    if (settingStorage) {
        settingStorage.addEventListener("change", () => {
            runAction({ action: "toggle_setting", key: "storage", value: settingStorage.checked });
        });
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
                data.commands.every(item => typeof item === "string" && item.startsWith("/"))
            ) {
                commands = data.commands;
            }
        } catch (_) {}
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

        matches.forEach(command => {
            const item = document.createElement("button");
            item.type = "button";
            item.className = "suggestion-item";
            item.textContent = command;
            item.setAttribute("aria-selected", "false");
            item.addEventListener("click", () => chooseSuggestion(command));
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
        items[selectedSuggestion].scrollIntoView({ block: "nearest" });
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
        updateThinking();
    }

    async function sendMessage() {
        const message = input.value.trim();
        if (!message || busy || ending) return;

        addUserMessage(message);
        input.value = "";
        resizeInput();
        setBusy(true);

        try {
            const response = await fetch(endpoint("/api/message"), {
                method: "POST",
                credentials: "same-origin",
                cache: "no-store",
                headers: { "Content-Type": "application/json" },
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
                } catch (_) {}
                appendAssistant(detail, true);
            } else {
                loadState();
            }
        } catch (_) {
            appendAssistant("Koneksi ke server percakapan terputus.", true);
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
        updateThinking();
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
                appendAssistant("Permintaan kembali ke menu gagal.", true);
                return;
            }

            finishStream();
            setStatus("Sesi berakhir · Kembali ke Termux");
            appendAssistant("Percakapan selesai. Kamu dapat melanjutkan dari menu utama CYHOEDDUSS-MNEMOS di Termux.", true);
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
            if (!response.ok) throw new Error("event_poll_failed");
            const data = await response.json();
            if (data && Array.isArray(data.events)) {
                data.events.forEach(handleEvent);
            }
        } catch (_) {
            if (!ending) setStatus("Menghubungkan kembali...");
        } finally {
            polling = false;
            if (!ending) window.setTimeout(pollEvents, 250);
        }
    }

    form.addEventListener("submit", event => {
        event.preventDefault();
        const selected = suggestions.querySelector(".suggestion-item[aria-selected='true']");
        if (selected) {
            chooseSuggestion(selected.textContent);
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
            closeSidebar();
        } else if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            const selected = suggestions.querySelector(".suggestion-item[aria-selected='true']");
            if (selected) {
                chooseSuggestion(selected.textContent);
                return;
            }
            sendMessage();
        }
    });

    backButton.addEventListener("click", returnToMenu);

    function updateFullscreenButton() {
        const isFullscreen = Boolean(document.fullscreenElement);
        fullscreenButton.textContent = isFullscreen ? "✕" : "⛶";
        fullscreenButton.title = isFullscreen ? "Keluar layar penuh" : "Masuk layar penuh";
        fullscreenButton.setAttribute("aria-label", fullscreenButton.title);
    }

    fullscreenButton.addEventListener("click", async () => {
        try {
            if (document.fullscreenElement) {
                await document.exitFullscreen();
            } else {
                await document.documentElement.requestFullscreen();
            }
        } catch (_) {}
    });

    document.addEventListener("fullscreenchange", updateFullscreenButton);
    updateFullscreenButton();

    input.disabled = false;
    sendButton.disabled = false;
    backButton.disabled = false;
    setStatus("Siap");
    loadCommands();
    loadState();
    pollEvents();
})();
