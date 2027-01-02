"use strict";

// Pelapor error: berdiri sendiri agar tetap jalan saat UI utama gagal.
(() => {
    const src = document.currentScript ? document.currentScript.src : "";
    const token = src ? new URL(src).searchParams.get("token") : null;
    if (!token) return;
    const seen = new Set();
    const report = (kind, error, message, file, line) => {
        try {
            if (error && error.name === "AbortError") return;
            const data = {
                kind: (error && error.name) || kind,
                message: String(message || (error && error.message) || error).slice(0, 500),
                file: String(file || ""),
                line: line || 0,
                stack: String((error && error.stack) || "").slice(0, 2000)
            };
            const key = data.kind + data.message + data.file + data.line;
            if (seen.has(key) || seen.size >= 10) return;
            seen.add(key);
            fetch("/api/client-error?token=" + encodeURIComponent(token), {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(data),
                credentials: "same-origin",
                cache: "no-store"
            }).catch(() => {});
        } catch (_) {}
    };
    window.addEventListener("error", (e) => report("Error", e.error, e.message, e.filename, e.lineno));
    window.addEventListener("unhandledrejection", (e) => report("UnhandledRejection", e.reason));
})();

(() => {
    const status = document.getElementById("connection-status");
    const providerLabel = document.getElementById("provider-label");
    const messages = document.getElementById("messages");
    const form = document.getElementById("message-form");
    const input = document.getElementById("message-input");
    const sendButton = document.getElementById("send-button");
    const stopButton = document.getElementById("stop-button");
    let currentAbortController = null;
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
    const settingDeepAgent = document.getElementById("setting-deep-agent");
    const manageActivityBtn = document.getElementById("manage-activity");
    const settingMemory = document.getElementById("setting-memory");
    const settingStorage = document.getElementById("setting-storage");
    const settingSkillNudge = document.getElementById("setting-skill-nudge");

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

    let viewportTimer = null;

    const appContainer = document.querySelector(".app");
    const topbarContainer = document.querySelector(".topbar");
    const chatPanelContainer = document.querySelector(".chat-panel");
    let syncTurnSpace = null;

    function lockOuterScroll() {
        if (appContainer && appContainer.scrollTop !== 0) {
            appContainer.scrollTop = 0;
        }
        if (chatPanelContainer && chatPanelContainer.scrollTop !== 0) {
            chatPanelContainer.scrollTop = 0;
        }
        if (document.documentElement.scrollTop !== 0) {
            document.documentElement.scrollTop = 0;
        }
        if (document.body.scrollTop !== 0) {
            document.body.scrollTop = 0;
        }
        if (window.scrollY !== 0 || window.scrollX !== 0) {
            window.scrollTo(0, 0);
        }
    }

    if (appContainer) {
        appContainer.addEventListener("scroll", lockOuterScroll, { passive: true });
    }
    if (chatPanelContainer) {
        chatPanelContainer.addEventListener("scroll", lockOuterScroll, { passive: true });
    }

    function updateVisualViewport() {
        const viewport = window.visualViewport;
        const height = Math.max(1, Math.round(viewport ? viewport.height : window.innerHeight));
        const offsetTop = viewport ? Math.max(0, Math.round(viewport.offsetTop)) : 0;
        document.documentElement.style.setProperty("--app-height", `${height}px`);
        document.documentElement.style.setProperty("--app-top", `${offsetTop}px`);
        if (appContainer) {
            appContainer.style.top = `${offsetTop}px`;
            appContainer.style.height = `${height}px`;
        }
        if (appContainer && chatPanelContainer) {
            const cs = window.getComputedStyle(appContainer);
            const padY = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
            const topbarH = topbarContainer ? topbarContainer.getBoundingClientRect().height : 54;
            const panelH = Math.max(100, Math.floor(height - padY - topbarH));
            chatPanelContainer.style.height = `${panelH}px`;
            chatPanelContainer.style.maxHeight = `${panelH}px`;
            chatPanelContainer.style.flex = "0 0 auto";
        }
        if (syncTurnSpace) {
            syncTurnSpace();
        }
        lockOuterScroll();
    }

    function scheduleViewportSync() {
        updateVisualViewport();
        window.requestAnimationFrame(() => {
            updateVisualViewport();
        });
        if (viewportTimer !== null) {
            window.clearTimeout(viewportTimer);
        }
        viewportTimer = window.setTimeout(() => {
            viewportTimer = null;
            updateVisualViewport();
        }, 280);
    }

    updateVisualViewport();

    if (window.visualViewport) {
        window.visualViewport.addEventListener("resize", updateVisualViewport);
        window.visualViewport.addEventListener("scroll", updateVisualViewport);
    }
    window.addEventListener("resize", updateVisualViewport);
    input.addEventListener("focus", scheduleViewportSync);
    let kbClosingUntil = 0;
    input.addEventListener("blur", () => {
        kbClosingUntil = performance.now() + 450;
        scheduleViewportSync();
    });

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
        if (show) {
            ensureTurnSpacerAtEnd();
            if (thinkingIndicator.nextSibling !== turnSpacer) {
                messages.insertBefore(thinkingIndicator, turnSpacer);
            }
            thinkingIndicator.hidden = false;
            updateTurnBottomSpace();
        } else {
            thinkingIndicator.hidden = true;
            updateTurnBottomSpace();
        }
    }

    function appendStatusBanner(text, isError = false) {
        if (!text) return;
        removeWelcome();
        const banner = document.createElement("div");
        banner.className = "status-banner" + (isError ? " is-error" : "");
        banner.textContent = text.trim();
        insertBeforeSpacer(banner);
        updateTurnBottomSpace();
        scrollToBottom(false);
    }

    let activeToolBanner = null;

    function categorizeToolName(name) {
        const low = String(name || "").toLowerCase();
        if (/web_search|read_url|search|browse|http/.test(low)) return "riset web";
        if (/storage|file|read_|write_|list_|upload|trash|download/.test(low)) return "storage";
        if (/memory|mem_/.test(low)) return "memori";
        if (/history|conversation/.test(low)) return "riwayat";
        if (/image|img|generate_image/.test(low)) return "gambar";
        if (/schedule|cron|reminder/.test(low)) return "jadwal";
        if (/system|status|time|python|exec/.test(low)) return "sistem";
        return "tool";
    }

    function summarizeToolCategories(tools) {
        const seen = [];
        tools.forEach((t) => {
            const cat = categorizeToolName(t.name);
            if (!seen.includes(cat)) seen.push(cat);
        });
        if (seen.length === 0) return "";
        if (seen.length === 1) return seen[0];
        if (seen.length === 2) return `${seen[0]} & ${seen[1]}`;
        return `${seen[0]}, ${seen[1]} +${seen.length - 2}`;
    }

    function renderToolBanner(banner, done = false) {
        if (!banner || !banner.el) return;
        const count = banner.tools.length;
        const cats = summarizeToolCategories(banner.tools);
        const catSuffix = cats && cats !== "tool" ? ` (${cats})` : "";
        banner.el.classList.toggle("is-done", done);
        banner.el.classList.toggle("is-active", !done);
        banner.iconEl.textContent = done ? "✅" : "⚙";
        banner.iconEl.classList.toggle("tool-gear", !done);
        if (done) {
            banner.summaryEl.textContent = `${count} tool berhasil dieksekusi`;
            banner.actionEl.textContent = banner.expanded ? "Tutup ringkasan" : "Ketuk untuk ringkasan";
        } else {
            banner.summaryEl.textContent = `Menjalankan ${count} tool${catSuffix}...`;
            banner.actionEl.textContent = banner.expanded ? "Tutup Detail" : "Lihat Detail";
        }
        banner.headerBtn.setAttribute("aria-expanded", banner.expanded ? "true" : "false");
        banner.listEl.hidden = !banner.expanded;
        banner.listEl.replaceChildren();
        banner.tools.forEach((item, idx) => {
            const row = document.createElement("div");
            row.className = "tool-banner-item";
            const head = document.createElement("div");
            head.className = "tool-banner-item-head";
            const num = document.createElement("span");
            num.className = "tool-banner-idx";
            num.textContent = `${idx + 1}.`;
            const nameEl = document.createElement("span");
            nameEl.className = "tool-banner-name";
            nameEl.textContent = item.name || "tool";
            head.appendChild(num);
            head.appendChild(nameEl);
            if (item.ts) {
                const tsEl = document.createElement("span");
                tsEl.className = "tool-banner-ts";
                tsEl.textContent = item.ts;
                head.appendChild(tsEl);
            }
            row.appendChild(head);
            if (item.detail) {
                const detEl = document.createElement("div");
                detEl.className = "tool-banner-detail";
                detEl.textContent = item.detail;
                row.appendChild(detEl);
            }
            banner.listEl.appendChild(row);
        });
    }

    function recordToolInBanner(name, detail = "", ts = "") {
        removeWelcome();
        const cleanName = String(name || "").trim() || "tool";
        if (!activeToolBanner || !activeToolBanner.el || !activeToolBanner.el.isConnected) {
            const el = document.createElement("div");
            el.className = "tool-status-banner is-active";

            const headerBtn = document.createElement("button");
            headerBtn.type = "button";
            headerBtn.className = "tool-banner-toggle";
            headerBtn.setAttribute("aria-expanded", "false");

            const iconEl = document.createElement("span");
            iconEl.className = "tool-banner-icon tool-gear";
            iconEl.textContent = "⚙";

            const summaryEl = document.createElement("span");
            summaryEl.className = "tool-banner-summary";

            const actionEl = document.createElement("span");
            actionEl.className = "tool-banner-action";

            headerBtn.appendChild(iconEl);
            headerBtn.appendChild(summaryEl);
            headerBtn.appendChild(actionEl);

            const listEl = document.createElement("div");
            listEl.className = "tool-banner-list";
            listEl.hidden = true;

            el.appendChild(headerBtn);
            el.appendChild(listEl);

            const banner = {
                el,
                headerBtn,
                iconEl,
                summaryEl,
                actionEl,
                listEl,
                tools: [],
                expanded: false,
                done: false,
            };

            headerBtn.addEventListener("click", () => {
                banner.expanded = !banner.expanded;
                renderToolBanner(banner, banner.done);
                updateTurnBottomSpace();
            });

            ensureTurnSpacerAtEnd();
            if (thinkingIndicator && !thinkingIndicator.hidden && thinkingIndicator.parentElement === messages) {
                messages.insertBefore(el, thinkingIndicator);
            } else {
                messages.insertBefore(el, turnSpacer);
            }
            activeToolBanner = banner;
        }
        activeToolBanner.tools.push({
            name: cleanName,
            detail: String(detail || "").trim(),
            ts: String(ts || "").trim(),
        });
        renderToolBanner(activeToolBanner, false);
        updateTurnBottomSpace();
    }

    function finalizeActiveToolChips() {
        if (activeToolBanner && activeToolBanner.el && activeToolBanner.el.isConnected) {
            activeToolBanner.done = true;
            renderToolBanner(activeToolBanner, true);
        }
        activeToolBanner = null;
        messages.querySelectorAll(".tool-chip.tool-chip-active").forEach((el) => {
            el.className = "tool-chip";
        });
        messages.querySelectorAll(".status-banner.is-retry-live").forEach((el) => {
            el.classList.remove("is-retry-live");
        });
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

    if (stopButton) {
        stopButton.addEventListener("click", async () => {
            if (!busy) return;
            stopButton.disabled = true;
            if (currentAbortController) {
                currentAbortController.abort();
            }
            try {
                await fetch(endpoint("/api/stop"), {
                    method: "POST",
                    credentials: "same-origin",
                    cache: "no-store"
                });
            } catch (_) {}
            finalizeActiveToolChips();
            finishStream();
        });
    }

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

    function renderMarkdown(container, rawText, isInfo = false) {
        container.replaceChildren();
        const text = String(rawText || "");
        const lines = text.split("\n");
        let i = 0;

        while (i < lines.length) {
            const line = lines[i];
            const imgMatch = line.trim().match(/^\[\[IMAGE:([^\]]+)\]\]$/);
            if (imgMatch) {
                const relPath = imgMatch[1].trim().replace(/^\/+/, "");
                const encodedPath = relPath.split("/").map(encodeURIComponent).join("/");
                const imgUrl = endpoint(`/api/file/${encodedPath}`);
                const link = document.createElement("a");
                link.href = imgUrl;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                link.className = "generated-image-link";
                const img = document.createElement("img");
                img.src = imgUrl;
                img.alt = relPath;
                img.className = "generated-image-preview";
                link.appendChild(img);
                container.appendChild(link);
                i += 1;
                continue;
            }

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

            if (/^\s*(?:[-*_]\s*){3,}$/.test(line)) {
                const hr = document.createElement("hr");
                hr.className = "md-hr";
                container.appendChild(hr);
                i += 1;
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
                !/^\s*(?:[-*_]\s*){3,}$/.test(lines[i]) &&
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
                if (isInfo) { appendStatusLine(p, pLine); } else { appendInlineFormatted(p, pLine); }
            });
            container.appendChild(p);
        }
    }

    function appendStyledStatusValue(parent, valueText) {
        const valRegex = /(\b(?:ONLINE|UNLOCKED|TERBUKA|ACTIVE|ON|Tersedia|Aktif|OFFLINE|LOCKED|TERKUNCI|OFF|INACTIVE|CHECKING|Diperlukan|Tidak tersedia|Nonaktif)\b|\[bawaan\])/g;
        const posSet = new Set(["ONLINE", "UNLOCKED", "TERBUKA", "ACTIVE", "ON", "Tersedia", "Aktif"]);
        const negSet = new Set(["OFFLINE", "LOCKED", "TERKUNCI", "OFF", "INACTIVE", "Tidak tersedia", "Nonaktif"]);
        let last = 0;
        let m;
        while ((m = valRegex.exec(valueText)) !== null) {
            if (m.index > last) {
                appendInlineFormatted(parent, valueText.slice(last, m.index));
            }
            const tok = m[0];
            const span = document.createElement("span");
            if (tok === "[bawaan]") {
                span.className = "mnemos-bronze";
            } else if (posSet.has(tok)) {
                span.className = "mnemos-status-ok";
            } else if (negSet.has(tok)) {
                span.className = "mnemos-status-err";
            } else {
                span.className = "mnemos-gold";
            }
            span.textContent = tok;
            parent.appendChild(span);
            last = valRegex.lastIndex;
        }
        if (last < valueText.length) {
            appendInlineFormatted(parent, valueText.slice(last));
        }
    }

    function appendStatusLine(parent, line) {
        const raw = String(line || "");
        const trimmed = raw.trim();

        if (/^\[[^\]]+\]$/.test(trimmed)) {
            const span = document.createElement("span");
            span.className = "mnemos-gold";
            span.textContent = raw;
            parent.appendChild(span);
            return;
        }

        const brMatch = raw.match(/^(\s*\[\d+\])([\s\S]*)$/);
        if (brMatch) {
            const numSpan = document.createElement("span");
            numSpan.className = "mnemos-gold";
            numSpan.textContent = brMatch[1];
            parent.appendChild(numSpan);
            appendStyledStatusValue(parent, brMatch[2]);
            return;
        }

        if (/^[^:]{2,48}:$/.test(trimmed)) {
            const span = document.createElement("span");
            span.className = "mnemos-gold";
            span.textContent = raw;
            parent.appendChild(span);
            return;
        }

        const kvMatch = raw.match(/^(\s*[^:\n]{1,36}?\s*)(:)(\s*[\s\S]*)$/);
        if (kvMatch && !/^https?$/i.test(kvMatch[1].trim())) {
            const keySpan = document.createElement("span");
            keySpan.className = "mnemos-gold";
            keySpan.textContent = kvMatch[1];
            parent.appendChild(keySpan);

            const colonSpan = document.createElement("span");
            colonSpan.className = "mnemos-colon";
            colonSpan.textContent = kvMatch[2];
            parent.appendChild(colonSpan);

            appendStyledStatusValue(parent, kvMatch[3]);
            return;
        }

        appendStyledStatusValue(parent, raw);
    }

    let lastUserEl = null;
    let lastAssistantEl = null;
    let activePinTimer = null;
    let userInterruptedPin = false;
    function cancelActivePin() {
        userInterruptedPin = true;
        if (activePinTimer) {
            window.clearTimeout(activePinTimer);
            activePinTimer = null;
        }
    }
    messages.addEventListener("touchstart", cancelActivePin, { passive: true });
    messages.addEventListener("wheel", cancelActivePin, { passive: true });
    const turnSpacer = document.createElement("div");
    turnSpacer.id = "turn-spacer";
    turnSpacer.setAttribute("aria-hidden", "true");
    turnSpacer.style.cssText = "flex:0 0 auto;width:100%;height:0px;pointer-events:none;";

    function ensureTurnSpacerAtEnd() {
        if (messages.lastElementChild !== turnSpacer) {
            messages.appendChild(turnSpacer);
        }
    }

    function insertBeforeSpacer(el) {
        ensureTurnSpacerAtEnd();
        messages.insertBefore(el, turnSpacer);
    }

    let lastSpacerH = 0;
    function updateTurnBottomSpace(assistantEl = null, force = false) {
        if (assistantEl) {
            lastAssistantEl = assistantEl;
        }
        messages.style.paddingBottom = "";
        if (!lastUserEl || !messages.contains(lastUserEl)) {
            if (lastSpacerH !== 0) {
                lastSpacerH = 0;
                turnSpacer.style.height = "0px";
            }
            return 0;
        }
        ensureTurnSpacerAtEnd();
        const viewH = messages.clientHeight;
        const userTop = lastUserEl.offsetTop;
        const spacerTop = turnSpacer.offsetTop;
        const usedH = Math.max(lastUserEl.offsetHeight, spacerTop - userTop) + 24;
        const needed = Math.max(0, Math.floor(viewH - usedH));
        // Jangan pangkas turnSpacer saat keyboard terbuka atau sedang menutup (blur 450ms),
        // supaya scrollHeight tidak menyusut & teks pendek tidak ikut turun.
        const kbOpen = (document.activeElement && document.activeElement.id === "message-input") || performance.now() < kbClosingUntil;
        if (!force && kbOpen && needed < lastSpacerH) {
            return lastSpacerH;
        }
        if (force || needed > lastSpacerH || lastSpacerH - needed >= 32 || (needed === 0 && lastSpacerH !== 0)) {
            if (needed !== lastSpacerH) {
                lastSpacerH = needed;
                turnSpacer.style.height = `${needed}px`;
            }
        }
        return needed;
    }
    syncTurnSpace = () => updateTurnBottomSpace();

    // Sinkronisasi scroll saat keyboard buka/tutup (selaras perilaku SOLUS v2.2.2):
    // - Teks penuh/panjang saat keyboard naik: dorong ke bawah agar teks terakhir tepat di atas keyboard.
    // - Teks pendek saat keyboard naik/tutup: biarkan di posisi atas (tidak tertarik turun).
    let lastMsgViewH = messages.clientHeight;
    let kbResizeRafId = null;
    if (window.ResizeObserver) {
        new ResizeObserver(() => {
            if (kbResizeRafId !== null) return;
            kbResizeRafId = window.requestAnimationFrame(() => {
                kbResizeRafId = null;
                const viewH = messages.clientHeight;
                if (lastMsgViewH > 0 && viewH !== lastMsgViewH) {
                    const delta = lastMsgViewH - viewH;
                    const kbOpen = document.activeElement && document.activeElement.id === "message-input";
                    if (delta > 0 && kbOpen && !activePinTimer) {
                        const realBottom = Math.max(0, messages.scrollHeight - lastSpacerH);
                        const target = Math.max(0, realBottom - viewH);
                        if (target > messages.scrollTop + 1) {
                            messages.scrollTop = target;
                        }
                    }
                }
                lastMsgViewH = viewH;
            });
        }).observe(messages);
    }

    function pinUserBubbleToTop(el, assistantEl = null) {
        if (!el || !messages.contains(el)) return;
        updateTurnBottomSpace(assistantEl);
        const topTarget = Math.max(0, el.offsetTop - 12);
        messages.scrollTo({ top: topTarget, behavior: "smooth" });
    }

    function addUserMessage(text) {
        removeWelcome();
        const el = document.createElement("div");
        el.className = "user-message";
        el.textContent = text;
        insertBeforeSpacer(el);
        lastUserEl = el;
        lastAssistantEl = null;
        userInterruptedPin = false;
        if (activePinTimer) {
            window.clearTimeout(activePinTimer);
            activePinTimer = null;
        }
        window.requestAnimationFrame(() => {
            if (userInterruptedPin) return;
            try {
                pinUserBubbleToTop(el, activeStream ? activeStream.card : null);
            } catch (_) {}
        });
        activePinTimer = window.setTimeout(() => {
            activePinTimer = null;
            if (userInterruptedPin || (activeStream && activeStream.flushedLiveLines)) return;
            try {
                pinUserBubbleToTop(el, activeStream ? activeStream.card : null);
            } catch (_) {}
        }, 300);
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

    function createAssistantCard(text, compact = false, streaming = false, hideCopy = false) {
        removeWelcome();
        const notice = !streaming && isSystemNotice(text);
        const card = document.createElement("div");
        card.className = notice
            ? "assistant-card system-notice"
            : hideCopy
                ? "assistant-card info-output"
                : "assistant-card";

        const body = document.createElement("div");
        body.className = "assistant-message";
        if (streaming) {
            body.textContent = text;
        } else {
            renderMarkdown(body, text, hideCopy);
        }
        card.appendChild(body);

        if (!streaming && text && /^Folder kerja storage:/m.test(text)) {
            const folderMatches = [];
            const linesArr = String(text).split("\n");
            let currentLoc = "";
            for (const ln of linesArr) {
                const locM = ln.match(/^Lokasi:\s*(.+?)\/\s*$/);
                if (locM) currentLoc = locM[1].trim();
                const dirM = ln.match(/^\s*\[folder\]\s+(.+?)\/\s+\((.+)\)\s*$/);
                if (dirM) folderMatches.push({ path: dirM[1].trim(), meta: dirM[2].trim() });
            }
            if (folderMatches.length > 0 || currentLoc) {
                const navWrap = document.createElement("div");
                navWrap.className = "storage-bubble-nav";
                for (const f of folderMatches) {
                    const btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "storage-folder-btn";
                    const parts = f.path.split("/");
                    btn.textContent = `📁 ${parts[parts.length - 1]}/ (${f.meta})`;
                    btn.addEventListener("click", () => {
                        if (busy || ending) return;
                        input.value = `/storage list ${f.path}`;
                        sendMessage();
                    });
                    navWrap.appendChild(btn);
                }
                const ctrlRow = document.createElement("div");
                ctrlRow.className = "storage-bubble-controls";
                if (currentLoc) {
                    const backBtn = document.createElement("button");
                    backBtn.type = "button";
                    backBtn.className = "storage-ctrl-btn";
                    const parent = currentLoc.includes("/")
                        ? currentLoc.slice(0, currentLoc.lastIndexOf("/"))
                        : "";
                    backBtn.textContent = parent ? `⬆ ${parent}/` : "⬆ Root";
                    backBtn.addEventListener("click", () => {
                        if (busy || ending) return;
                        input.value = parent ? `/storage list ${parent}` : "/storage list";
                        sendMessage();
                    });
                    ctrlRow.appendChild(backBtn);
                }
                const allBtn = document.createElement("button");
                allBtn.type = "button";
                allBtn.className = "storage-ctrl-btn";
                allBtn.textContent = "Semua file";
                allBtn.addEventListener("click", () => {
                    if (busy || ending) return;
                    input.value = "/storage list all";
                    sendMessage();
                });
                ctrlRow.appendChild(allBtn);
                navWrap.appendChild(ctrlRow);
                card.appendChild(navWrap);
            }
        }

                if (!compact && !streaming && !notice && !hideCopy && text && text.trim()) {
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

        insertBeforeSpacer(card);
        updateTurnBottomSpace(card);
        return { card, body, rawText: text || "", compact };
    }

    function appendAssistant(text, compact = false) {
        if (!text) return;

        const trimmedStart = text.trimStart();
        if (trimmedStart.startsWith("⚙ ")) {
            const rawTool = trimmedStart.slice(2).trim();
            const colonIdx = rawTool.indexOf(":");
            const toolName = colonIdx >= 0 ? rawTool.slice(colonIdx + 1).trim() : rawTool;
            recordToolInBanner(toolName);
            return;
        }

        if (trimmedStart.startsWith("↻ ") ||
            /^\[(?:Retry|Fallback|Dihentikan|Error|Rate Limit)/i.test(trimmedStart) ||
            /^(?:Mencoba model|Beralih ke model|Rate limit|Gagal menghubungi|HTTP\s*(?:429|500|502|503|504)|Error\b|503\b)/i.test(trimmedStart) ||
            /\b(?:503|service unavailable|unavailable|overloaded)\b/i.test(trimmedStart)) {
            const isErr = /error|gagal|rate limit|429|500|502|503|504|unavailable|overloaded|timeout|dihentikan/i.test(trimmedStart);
            const isSwitch = trimmedStart.startsWith("↻ ") || /melanjutkan dengan|beralih ke|mencoba ulang dengan/i.test(trimmedStart);
            if (isSwitch) {
                const existing = messages.querySelector(".status-banner.is-retry-live");
                ensureTurnSpacerAtEnd();
                if (existing) {
                    existing.className = "status-banner is-retry-live" + (isErr ? " is-error" : "");
                    existing.textContent = text.trim();
                    if (thinkingIndicator && !thinkingIndicator.hidden && thinkingIndicator.parentElement === messages) {
                        messages.insertBefore(existing, thinkingIndicator);
                    }
                    updateTurnBottomSpace();
                    return;
                }
                removeWelcome();
                const banner = document.createElement("div");
                banner.className = "status-banner is-retry-live" + (isErr ? " is-error" : "");
                banner.textContent = text.trim();
                if (thinkingIndicator && !thinkingIndicator.hidden && thinkingIndicator.parentElement === messages) {
                    messages.insertBefore(banner, thinkingIndicator);
                } else {
                    messages.insertBefore(banner, turnSpacer);
                }
                updateTurnBottomSpace();
                return;
            }
            appendStatusBanner(text, isErr);
            return;
        }

        finalizeActiveToolChips();

        if (activeStream) {
            activeStream.rawText += text;
            scheduleStreamTick();
            return;
        }

        const created = createAssistantCard(text, compact, false, true);
        if (created && created.body) highlightModelBadges(created.body);
    }

    function highlightModelBadges(rootEl) {
        if (!rootEl || typeof rootEl.nodeType !== "number") return;
        const badgeClassMap = {
            "[terverifikasi]": "badge-ok",
            "[utama]": "badge-ok",
            "[promoted]": "badge-ok",
            "[baru]": "badge-new",
            "[chat-only]": "badge-chat",
            "[gagal]": "badge-fail",
        };
        const badgeRegex = /(\[(?:terverifikasi|utama|promoted|baru|chat-only|gagal)\])/g;
        const walker = document.createTreeWalker(rootEl, NodeFilter.SHOW_TEXT);
        const nodes = [];
        while (walker.nextNode()) {
            const node = walker.currentNode;
            if (node.nodeValue && badgeRegex.test(node.nodeValue)) {
                nodes.push(node);
            }
            badgeRegex.lastIndex = 0;
        }
        nodes.forEach((node) => {
            const frag = document.createDocumentFragment();
            const parts = node.nodeValue.split(badgeRegex);
            parts.forEach((part) => {
                const cls = badgeClassMap[part];
                if (cls) {
                    const span = document.createElement("span");
                    span.className = "model-badge " + cls;
                    span.textContent = part;
                    frag.appendChild(span);
                } else if (part) {
                    frag.appendChild(document.createTextNode(part));
                }
            });
            node.replaceWith(frag);
        });
    }

    function applyCascadeWave(container) {
        const blocks = container.querySelectorAll(":scope > p, :scope > h1, :scope > h2, :scope > h3, :scope > ul > li, :scope > ol > li, :scope > .code-block");
        blocks.forEach((el, idx) => {
            el.classList.add("cascade-line");
            const delayMs = Math.min(idx * 60, 1200);
            el.style.animationDelay = `${delayMs}ms`;
        });
    }

    function finalizeStream(stream) {
        if (!stream) return;
        if (stream.rafId !== null) {
            window.cancelAnimationFrame(stream.rafId);
            stream.rafId = null;
        }
        if (activeStream === stream) {
            activeStream = null;
        }
        const { card, body, rawText } = stream;
        body.classList.remove("is-streaming");
        const needsFullMarkdown = /(^|\n)\s*(\|.*\||```|>\s)/.test(rawText);
        if (stream.flushedLiveLines && !needsFullMarkdown) {
            const tail = rawText.slice(stream.shownLen);
            if (tail) {
                for (const lineText of tail.split("\n")) {
                    appendLiveMarkdownLine(body, lineText);
                }
                stream.shownLen = rawText.length;
            }
        } else {
            const prevH = body.offsetHeight;
            if (prevH > 0) {
                body.style.minHeight = `${prevH}px`;
            }
            renderMarkdown(body, rawText);
            if (!stream.flushedLiveLines) {
                applyCascadeWave(body);
            }
            if (prevH > 0) {
                window.requestAnimationFrame(() => {
                    body.style.minHeight = "";
                });
            }
        }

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
        if (thinkingIndicator) {
            thinkingIndicator.hidden = true;
        }
        updateTurnBottomSpace(card);

    }

    function appendLiveMarkdownLine(container, lineText) {
        const trimmed = lineText.trim();
        if (!trimmed) {
            return;
        }
        const headingMatch = lineText.match(/^(#{1,3})\s+(.+)$/);
        if (headingMatch) {
            const h = document.createElement(`h${headingMatch[1].length}`);
            h.className = "cascade-line";
            appendInlineFormatted(h, headingMatch[2]);
            container.appendChild(h);
            return;
        }
        if (/^\s*[-*]\s+/.test(lineText)) {
            let ul = container.lastElementChild;
            if (!ul || ul.tagName !== "UL") {
                ul = document.createElement("ul");
                container.appendChild(ul);
            }
            const li = document.createElement("li");
            li.className = "cascade-line";
            appendInlineFormatted(li, lineText.replace(/^\s*[-*]\s+/, ""));
            ul.appendChild(li);
            return;
        }
        const olMatch = lineText.match(/^\s*(\d+)\.\s+([\s\S]*)$/);
        if (olMatch) {
            let ol = container.lastElementChild;
            if (!ol || ol.tagName !== "OL") {
                ol = document.createElement("ol");
                const startVal = parseInt(olMatch[1], 10);
                if (startVal > 1) ol.start = startVal;
                container.appendChild(ol);
            }
            const li = document.createElement("li");
            li.className = "cascade-line";
            appendInlineFormatted(li, olMatch[2]);
            ol.appendChild(li);
            return;
        }
        const p = document.createElement("p");
        p.className = "cascade-line";
        appendInlineFormatted(p, lineText);
        container.appendChild(p);
    }

    function scheduleStreamTick() {
        const stream = activeStream;
        if (!stream || stream.rafId !== null) return;
        const tick = (now = performance.now()) => {
            if (activeStream !== stream) return;
            stream.rafId = null;
            if (stream.lastTickAt && now - stream.lastTickAt < 60) {
                stream.rafId = window.requestAnimationFrame(tick);
                return;
            }
            stream.lastTickAt = now;
            const target = stream.rawText;
            const nlIdx = target.indexOf("\n", stream.shownLen);
            if (nlIdx !== -1) {
                const lineText = target.slice(stream.shownLen, nlIdx);
                stream.shownLen = nlIdx + 1;
                const isFence = lineText.trimStart().startsWith("```");
                if (isFence) {
                    stream.inCodeFence = !stream.inCodeFence;
                    if (stream.inCodeFence) {
                        const pre = document.createElement("pre");
                        pre.className = "code-block live-code cascade-line";
                        stream.body.appendChild(pre);
                    }
                } else if (stream.inCodeFence) {
                    let pre = stream.body.lastElementChild;
                    if (!pre || !pre.classList.contains("live-code")) {
                        pre = document.createElement("pre");
                        pre.className = "code-block live-code cascade-line";
                        stream.body.appendChild(pre);
                    }
                    pre.textContent += (pre.textContent ? "\n" : "") + lineText;
                } else {
                    appendLiveMarkdownLine(stream.body, lineText);
                }
                stream.flushedLiveLines = true;
                if (activePinTimer) {
                    window.clearTimeout(activePinTimer);
                    activePinTimer = null;
                }
                updateTurnBottomSpace(stream.card);
                if (scrollBottomButton) {
                    scrollBottomButton.hidden = isNearBottom();
                }

            }
            if (target.indexOf("\n", stream.shownLen) !== -1) {
                stream.rafId = window.requestAnimationFrame(tick);
            } else if (stream.endingStream) {
                finalizeStream(stream);
            }
        };
        stream.rafId = window.requestAnimationFrame(tick);
    }

    function startStream(text) {
        const initial = text || "";
        const stream = createAssistantCard(initial, false, true);
        stream.shownLen = initial.length;
        stream.rafId = null;
        stream.endingStream = false;
        stream.lastScrollHeight = 0;
        stream.lastTickAt = 0;
        stream.flushedLiveLines = false;
        stream.inCodeFence = false;
        stream.scrolledToTop = false;
        stream.body.textContent = "";
        stream.body.classList.add("is-streaming");
        activeStream = stream;
        updateThinking();
    }

    function finishStream(immediate = false) {
        if (!activeStream) return;
        const stream = activeStream;
        if (immediate || stream.shownLen >= stream.rawText.length) {
            finalizeStream(stream);
            return;
        }
        stream.endingStream = true;
        scheduleStreamTick();
    }

    function clearMessagesView() {
        finishStream(true);
        if (thinkingIndicator && thinkingIndicator.parentElement === messages && chatPanelContainer) {
            thinkingIndicator.hidden = true;
            chatPanelContainer.appendChild(thinkingIndicator);
        }
        lastUserEl = null;
        lastSpacerH = 0;
        lastAssistantEl = null;
        messages.style.paddingBottom = "";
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

            case "activity_start":
                activeToolBanner = null;
                updateThinking();
                break;

            case "activity_update":
                updateThinking();
                break;

            case "tool_call":
                recordToolInBanner(
                    typeof event.name === "string" ? event.name : "tool",
                    typeof event.detail === "string" ? event.detail : "",
                    typeof event.ts === "string" ? event.ts : ""
                );
                updateThinking();
                break;

            case "activity_end":
                finalizeActiveToolChips();
                updateThinking();
                break;

            case "stream_start":
                finalizeActiveToolChips();
                finishStream();
                startStream(typeof event.text === "string" ? event.text : "");
                break;

            case "stream_chunk":
                if (activeStream && typeof event.text === "string") {
                    activeStream.rawText += event.text;
                    scheduleStreamTick();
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

            case "confirm_request":
                showConfirmDialog(event);
                break;

            case "confirm_resolved":
                closeConfirmDialog(event.confirm_id);
                break;

            case "undo_available":
                appendStatusBanner(
                    "Tersimpan: " + (event.path || "") + " · bisa dibatalkan lewat tombol Undo atau /undo"
                );
                break;

            case "event_gap":
                finishStream();
                appendAssistant("Pemberitahuan: sebagian pembaruan percakapan terlewat.", true);
                break;
        }
    }

    const activeConfirmDialogs = new Map();

    function closeConfirmDialog(confirmId, statusText = "") {
        const key = String(confirmId || "");
        const rec = activeConfirmDialogs.get(key);
        if (!rec) return;
        if (rec.timer) {
            clearInterval(rec.timer);
            rec.timer = null;
        }
        if (rec.actions) {
            rec.actions.hidden = true;
            rec.actions.style.display = "none";
        }
        if (rec.statusEl && !rec.resolved) {
            rec.statusEl.textContent = statusText || "Selesai";
            rec.statusEl.hidden = false;
        }
        rec.resolved = true;
        activeConfirmDialogs.delete(key);
    }

    function showConfirmDialog(event) {
        const confirmId = String(event.confirm_id || "");
        if (!confirmId) return;
        closeConfirmDialog(confirmId);

        const timeoutSec = Math.max(1, Number(event.timeout) || 60);
        let remaining = timeoutSec;

        const bubble = document.createElement("div");
        bubble.className = "confirm-bubble";

        const header = document.createElement("div");
        header.className = "confirm-bubble-header";

        const title = document.createElement("span");
        title.className = "confirm-bubble-title";
        title.textContent = "⚠ Konfirmasi: " + (event.tool || "tool");

        const timerEl = document.createElement("span");
        timerEl.className = "confirm-bubble-timer";
        timerEl.textContent = `${remaining}d`;

        header.appendChild(title);
        header.appendChild(timerEl);
        bubble.appendChild(header);

        const previewText = typeof event.preview === "string" ? event.preview.trim() : "";
        if (previewText) {
            const pre = document.createElement("pre");
            pre.className = "confirm-bubble-preview";
            pre.textContent = previewText;
            bubble.appendChild(pre);
        }

        const actions = document.createElement("div");
        actions.className = "confirm-bubble-actions";

        const allowBtn = document.createElement("button");
        allowBtn.type = "button";
        allowBtn.className = "confirm-btn-yes";
        allowBtn.textContent = "Ya";

        const denyBtn = document.createElement("button");
        denyBtn.type = "button";
        denyBtn.className = "confirm-btn-no";
        denyBtn.textContent = "Tidak";

        const statusEl = document.createElement("div");
        statusEl.className = "confirm-bubble-status";
        statusEl.hidden = true;

        const rec = { el: bubble, actions, statusEl, timer: null, resolved: false };

        async function sendChoice(allow) {
            if (rec.resolved) return;
            allowBtn.disabled = true;
            denyBtn.disabled = true;
            if (rec.timer) {
                clearInterval(rec.timer);
                rec.timer = null;
            }
            try {
                await fetch(endpoint("/api/confirm"), {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ confirm_id: confirmId, allow: allow }),
                });
                closeConfirmDialog(confirmId, allow ? "✅ Diizinkan" : "❌ Ditolak");
            } catch (_err) {
                closeConfirmDialog(confirmId, "⚠ Gagal mengirim konfirmasi");
            }
        }

        allowBtn.addEventListener("click", () => sendChoice(true));
        denyBtn.addEventListener("click", () => sendChoice(false));

        actions.appendChild(allowBtn);
        actions.appendChild(denyBtn);
        bubble.appendChild(actions);
        bubble.appendChild(statusEl);

        if (messages) {
            ensureTurnSpacerAtEnd();
            if (thinkingIndicator && !thinkingIndicator.hidden && thinkingIndicator.parentElement === messages) {
                messages.insertBefore(bubble, thinkingIndicator);
            } else {
                messages.insertBefore(bubble, turnSpacer);
            }
        }

        rec.timer = setInterval(() => {
            remaining -= 1;
            if (remaining <= 0) {
                timerEl.textContent = "0d";
                closeConfirmDialog(confirmId, "⏱ Waktu habis (ditolak otomatis)");
            } else {
                timerEl.textContent = `${remaining}d`;
            }
        }, 1000);

        activeConfirmDialogs.set(confirmId, rec);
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

    let lastWebState = null;

    function syncModelOptionsForProvider(providerId, selectedModel) {
        if (!modelSelect || !lastWebState || !Array.isArray(lastWebState.providers)) return;
        modelSelect.replaceChildren();
        const activeProv = lastWebState.providers.find(p => p.id === providerId);
        const models = activeProv && Array.isArray(activeProv.models) ? activeProv.models : [];
        if (!models.length && selectedModel) {
            const opt = document.createElement("option");
            opt.value = selectedModel;
            opt.textContent = selectedModel;
            opt.selected = true;
            modelSelect.appendChild(opt);
        } else if (!models.length) {
            const opt = document.createElement("option");
            opt.value = "";
            opt.textContent = "(default provider)";
            modelSelect.appendChild(opt);
        } else {
            const badges = (activeProv && activeProv.model_badges && typeof activeProv.model_badges === "object") ? activeProv.model_badges : {};
            models.forEach((m, idx) => {
                const opt = document.createElement("option");
                opt.value = m;
                opt.textContent = formatModelOptionLabel(m, badges);
                if (m === selectedModel || (!models.includes(selectedModel) && idx === 0)) {
                    opt.selected = true;
                }
                modelSelect.appendChild(opt);
            });
        }
    }

    function formatModelOptionLabel(modelId, badges) {
        const badge = badges && badges[modelId];
        if (!badge) return modelId;
        const iconMap = {
            "[terverifikasi]": "🟢",
            "[utama]": "🟢",
            "[baru]": "🟠",
            "[chat saja]": "🟡",
            "[gagal]": "🔴",
        };
        const icon = iconMap[badge] || "";
        return icon ? `${icon} ${modelId} ${badge}` : `${modelId} ${badge}`;
    }

    function renderState(state) {
        lastWebState = state;
        if (!state || typeof state !== "object") return;
        cachedState = state;

        if (providerLabel && typeof state.provider_label === "string") {
            providerLabel.textContent = state.provider_label;
        }
        const _smEl = document.getElementById("setting-safety-mode");
        if (_smEl && state.settings) {
            _smEl.value = state.settings.safety_mode === "balanced" ? "balanced" : "safe";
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
                            clearPendingUpload();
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
                            clearPendingUpload();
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
                const badges = (activeProv && activeProv.model_badges && typeof activeProv.model_badges === "object") ? activeProv.model_badges : {};
                models.forEach(m => {
                    const opt = document.createElement("option");
                    opt.value = m;
                    opt.textContent = formatModelOptionLabel(m, badges);
                    if (m === state.model) opt.selected = true;
                    modelSelect.appendChild(opt);
                });
            }
        }

        if (state.settings) {
            if (settingAgent) settingAgent.checked = Boolean(state.settings.agent);
            if (settingDeepAgent) settingDeepAgent.checked = Boolean(state.settings.deep_agent);
            if (settingMemory) settingMemory.checked = Boolean(state.settings.smart_memory);
            if (settingStorage) settingStorage.checked = Boolean(state.settings.storage);
            if (settingSkillNudge) settingSkillNudge.checked = Boolean(state.settings.skill_nudge);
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
            clearPendingUpload();
            closeSidebar();
        });
    }

    if (providerSelect) {
        providerSelect.addEventListener("change", async () => {
            const nextProvider = providerSelect.value;
            syncModelOptionsForProvider(nextProvider, "");
            const res = await runAction({ action: "select_provider", provider: nextProvider });
            if (!res && lastWebState) {
                renderState(lastWebState);
            }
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

    if (settingSkillNudge) {
        settingSkillNudge.addEventListener("change", () => {
            runAction({ action: "toggle_setting", key: "skill_nudge", value: settingSkillNudge.checked });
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
        sendButton.hidden = Boolean(value && !ending);
        if (stopButton) {
            stopButton.hidden = !(value && !ending);
            stopButton.disabled = false;
        }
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

        currentAbortController = new AbortController();
        try {
            const response = await fetch(endpoint("/api/message"), {
                method: "POST",
                credentials: "same-origin",
                cache: "no-store",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ message }),
                signal: currentAbortController.signal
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
        } catch (err) {
            if (err && err.name === "AbortError") {
                appendStatusBanner("[Dihentikan] Proses menjawab dibatalkan.", true);
            } else {
                appendStatusBanner("Koneksi ke server percakapan terputus.", true);
                setStatus("Koneksi terputus");
            }
        } finally {
            currentAbortController = null;
            finalizeActiveToolChips();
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
            appendAssistant("Percakapan selesai. Tab ini aman ditutup atau gunakan kembali dari Termux.", true);
            window.setTimeout(() => { try { window.close(); } catch (_) {} }, 250);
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
            const pollDelay = document.hidden ? 1000 : ((activeStream || busy) ? 80 : 250);
            if (!ending) window.setTimeout(pollEvents, pollDelay);
        }
    }

    const attachButton = document.getElementById("attach-button");
    const fileInput = document.getElementById("file-input");
    const attachmentBar = document.getElementById("attachment-bar");
    let pendingUpload = null;

    function clearPendingUpload() {
        pendingUpload = null;
        if (fileInput) fileInput.value = "";
        if (attachmentBar) {
            attachmentBar.replaceChildren();
            attachmentBar.hidden = true;
        }
    }

    function renderAttachmentBar() {
        if (!attachmentBar) return;
        attachmentBar.replaceChildren();
        if (!pendingUpload) {
            attachmentBar.hidden = true;
            return;
        }
        if (pendingUpload.isImage && pendingUpload.dataUrl) {
            const thumb = document.createElement("img");
            thumb.src = pendingUpload.dataUrl;
            thumb.alt = pendingUpload.filename;
            thumb.className = "attachment-thumb";
            attachmentBar.appendChild(thumb);
        }
        const label = document.createElement("span");
        label.className = "attachment-name";
        const kb = Math.max(1, Math.round(pendingUpload.size / 1024));
        label.textContent = `${pendingUpload.isImage ? "🖼" : "📄"} ${pendingUpload.filename} (${kb} KB)`;
        attachmentBar.appendChild(label);

        const removeBtn = document.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "attachment-remove";
        removeBtn.textContent = "×";
        removeBtn.title = "Hapus lampiran";
        removeBtn.addEventListener("click", clearPendingUpload);
        attachmentBar.appendChild(removeBtn);
        attachmentBar.hidden = false;
    }

    if (attachButton && fileInput) {
        attachButton.addEventListener("click", () => fileInput.click());
        fileInput.addEventListener("change", () => {
            const file = fileInput.files && fileInput.files[0];
            if (!file) return;
            if (file.size > 15 * 1024 * 1024) {
                alert("Ukuran file maksimal 15 MB.");
                clearPendingUpload();
                return;
            }
            const reader = new FileReader();
            reader.onload = () => {
                const dataUrl = String(reader.result || "");
                const b64 = dataUrl.includes(",") ? dataUrl.split(",", 2)[1] : dataUrl;
                const isImage = /^image\/(png|jpeg|jpg|webp|gif)$/i.test(file.type)
                    || /\.(png|jpe?g|webp|gif)$/i.test(file.name);
                pendingUpload = {
                    filename: file.name,
                    mime_type: file.type || "application/octet-stream",
                    data_b64: b64,
                    dataUrl: isImage ? dataUrl : "",
                    size: file.size,
                    isImage,
                };
                renderAttachmentBar();
            };
            reader.readAsDataURL(file);
        });
    }

    async function flushPendingUpload() {
        if (!pendingUpload) return true;
        const item = pendingUpload;
        try {
            const response = await fetch(endpoint("/api/upload"), {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    filename: item.filename,
                    mime_type: item.mime_type,
                    data_b64: item.data_b64,
                }),
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok || !data.ok) {
                alert(`Gagal mengunggah file: ${data.error || response.status}`);
                return false;
            }
            const kb = Math.max(1, Math.round(item.size / 1024));
            const chatBox = document.getElementById("messages") || document.querySelector(".messages") || document.getElementById("chat-log");
            if (chatBox) {
                const notice = document.createElement("div");
                notice.className = "upload-notice";
                if (item.isImage && item.dataUrl) {
                    const thumb = document.createElement("img");
                    thumb.src = item.dataUrl;
                    thumb.alt = item.filename;
                    thumb.className = "upload-notice-thumb";
                    notice.appendChild(thumb);
                }
                const textNode = document.createElement("span");
                textNode.textContent = data.kind === "image"
                    ? `Gambar terkirim: ${item.filename} (${kb} KB)`
                    : `File tersimpan: ${data.name} (${kb} KB)`;
                notice.appendChild(textNode);
                chatBox.appendChild(notice);
                chatBox.scrollTop = chatBox.scrollHeight;
            }
            clearPendingUpload();
            if (!input.value.trim()) {
                if (data.kind === "image") {
                    input.value = "Jelaskan singkat isi gambar ini.";
                } else {
                    input.value = `Baca dan ringkas file berikut:\n[File terlampir di storage: ${data.name}]`;
                }
                resizeInput();
            } else if (data.kind === "file") {
                input.value = `${input.value.trim()}\n[File terlampir di storage: ${data.name}]`;
                resizeInput();
            }
            return true;
        } catch (err) {
            alert(`Gagal mengunggah file: ${err}`);
            return false;
        }
    }

    form.addEventListener("submit", async event => {
        event.preventDefault();
        const selected = suggestions.querySelector(".suggestion-item[aria-selected='true']");
        if (selected) {
            chooseSuggestion(selected.textContent);
            return;
        }
        if (pendingUpload) {
            const ok = await flushPendingUpload();
            if (!ok) return;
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


    const manageAgentBtn = document.getElementById("manage-agent");
    const manageMemoryBtn = document.getElementById("manage-memory");
    const manageStorageBtn = document.getElementById("manage-storage");
    const manageIzinBtn = document.getElementById("manage-izin");
    const settingSafetyMode = document.getElementById("setting-safety-mode");
    const undoButton = document.getElementById("undo-button");
    const manageModal = document.getElementById("manage-modal");
    const manageBackdrop = document.getElementById("manage-backdrop");
    const manageClose = document.getElementById("manage-close");
    const manageTitle = document.getElementById("manage-title");
    const manageStatus = document.getElementById("manage-status");
    const manageBody = document.getElementById("manage-body");

    async function runModalAction(payload) {
        try {
            const response = await fetch(endpoint("/api/action"), {
                method: "POST",
                credentials: "same-origin",
                cache: "no-store",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) {
                return { ok: false, error: data.error || "Permintaan gagal." };
            }
            if (data && data.state) {
                renderState(data.state);
            }
            return data;
        } catch (_) {
            return { ok: false, error: "Gagal terhubung ke server." };
        }
    }

    function setManageNotice(text, isError = false) {
        if (!manageStatus) return;
        if (!text) {
            manageStatus.hidden = true;
            manageStatus.textContent = "";
            manageStatus.classList.remove("is-error");
            return;
        }
        manageStatus.textContent = text;
        manageStatus.classList.toggle("is-error", isError);
        manageStatus.hidden = false;
    }

    function closeManageModal() {
        if (!manageModal) return;
        manageModal.hidden = true;
        manageModal.setAttribute("aria-hidden", "true");
        setManageNotice("");
        if (manageBody) manageBody.replaceChildren();
    }

    function openManageModalShell(title) {
        if (!manageModal || !manageTitle || !manageBody) return false;
        manageTitle.textContent = title;
        setManageNotice("");
        manageBody.replaceChildren();
        manageModal.hidden = false;
        manageModal.setAttribute("aria-hidden", "false");
        return true;
    }

    async function renderSkillsPanel() {
        if (!openManageModalShell("Skill Agent")) return;
        const loading = document.createElement("p");
        loading.className = "manage-empty";
        loading.textContent = "Memuat daftar skill...";
        manageBody.appendChild(loading);

        const res = await runModalAction({ action: "list_skills" });
        manageBody.replaceChildren();
        if (!res.ok) {
            setManageNotice(res.error || "Gagal memuat skill.", true);
            return;
        }

        const note = document.createElement("p");
        note.className = "manage-hint";
        note.textContent = "Semua tool agent tetap aktif saat Agent Mode ON. Pilih skill untuk mengarahkan cara kerja agent.";
        manageBody.appendChild(note);

        const toolbar = document.createElement("div");
        toolbar.className = "manage-toolbar";

        const addBtn = document.createElement("button");
        addBtn.type = "button";
        addBtn.className = "manage-btn manage-btn-primary";
        addBtn.textContent = "+ Skill Baru";
        toolbar.appendChild(addBtn);

        if (res.active_skill) {
            const clearBtn = document.createElement("button");
            clearBtn.type = "button";
            clearBtn.className = "manage-btn";
            clearBtn.textContent = "Nonaktifkan Skill Aktif";
            clearBtn.addEventListener("click", async () => {
                const r = await runModalAction({ action: "select_skill", name: "" });
                if (!r.ok) {
                    setManageNotice(r.error, true);
                    return;
                }
                await renderSkillsPanel();
            });
            toolbar.appendChild(clearBtn);
        }
        manageBody.appendChild(toolbar);

        const formHost = document.createElement("div");
        manageBody.appendChild(formHost);

        function showSkillForm(existing) {
            formHost.replaceChildren();
            const form = document.createElement("form");
            form.className = "manage-form";

            const nameInput = document.createElement("input");
            nameInput.type = "text";
            nameInput.className = "manage-input";
            nameInput.placeholder = "nama-skill (huruf kecil, angka, -)";
            nameInput.value = existing ? existing.name : "";
            if (existing) nameInput.readOnly = true;

            const descInput = document.createElement("input");
            descInput.type = "text";
            descInput.className = "manage-input";
            descInput.placeholder = "Deskripsi singkat skill";
            descInput.value = existing ? existing.description : "";

            const bodyInput = document.createElement("textarea");
            bodyInput.className = "manage-textarea";
            bodyInput.rows = 5;
            bodyInput.placeholder = "Instruksi lengkap skill...";
            bodyInput.value = existing ? existing.body : "";

            const actions = document.createElement("div");
            actions.className = "manage-card-actions";

            const saveBtn = document.createElement("button");
            saveBtn.type = "submit";
            saveBtn.className = "manage-btn manage-btn-primary";
            saveBtn.textContent = existing ? "Simpan Perubahan" : "Buat Skill";

            const cancelBtn = document.createElement("button");
            cancelBtn.type = "button";
            cancelBtn.className = "manage-btn";
            cancelBtn.textContent = "Batal";
            cancelBtn.addEventListener("click", () => formHost.replaceChildren());

            actions.appendChild(saveBtn);
            actions.appendChild(cancelBtn);

            form.appendChild(nameInput);
            form.appendChild(descInput);
            form.appendChild(bodyInput);
            form.appendChild(actions);

            form.addEventListener("submit", async (ev) => {
                ev.preventDefault();
                const r = await runModalAction({
                    action: "save_skill",
                    name: nameInput.value.trim(),
                    description: descInput.value.trim(),
                    body: bodyInput.value.trim(),
                    overwrite: Boolean(existing),
                });
                if (!r.ok) {
                    setManageNotice(r.error || "Gagal menyimpan skill.", true);
                    return;
                }
                await renderSkillsPanel();
                setManageNotice(existing ? "Skill diperbarui." : "Skill baru dibuat.");
            });

            formHost.appendChild(form);
            (existing ? descInput : nameInput).focus();
        }

        addBtn.addEventListener("click", () => showSkillForm(null));

        const list = document.createElement("div");
        list.className = "manage-list";
        const skills = Array.isArray(res.skills) ? res.skills : [];
        if (!skills.length) {
            const empty = document.createElement("p");
            empty.className = "manage-empty";
            empty.textContent = "Belum ada skill tersedia.";
            list.appendChild(empty);
        } else {
            skills.forEach((sk) => {
                const card = document.createElement("div");
                card.className = "manage-card" + (sk.active ? " is-active" : "");

                const top = document.createElement("div");
                top.className = "manage-card-top";

                const title = document.createElement("strong");
                title.textContent = sk.name;
                top.appendChild(title);

                const badges = document.createElement("div");
                badges.className = "manage-badges";
                if (sk.builtin) {
                    const b = document.createElement("span");
                    b.className = "manage-badge";
                    b.textContent = "bawaan";
                    badges.appendChild(b);
                }
                if (sk.active) {
                    const a = document.createElement("span");
                    a.className = "manage-badge is-gold";
                    a.textContent = "aktif";
                    badges.appendChild(a);
                }
                top.appendChild(badges);
                card.appendChild(top);

                const desc = document.createElement("p");
                desc.className = "manage-card-desc";
                desc.textContent = sk.description;
                card.appendChild(desc);

                const rowActions = document.createElement("div");
                rowActions.className = "manage-card-actions";

                const useBtn = document.createElement("button");
                useBtn.type = "button";
                useBtn.className = "manage-btn" + (sk.active ? "" : " manage-btn-primary");
                useBtn.textContent = sk.active ? "Nonaktifkan" : "Pakai";
                useBtn.addEventListener("click", async () => {
                    const r = await runModalAction({
                        action: "select_skill",
                        name: sk.active ? "" : sk.name,
                    });
                    if (!r.ok) {
                        setManageNotice(r.error, true);
                        return;
                    }
                    await renderSkillsPanel();
                });
                rowActions.appendChild(useBtn);

                const editBtn = document.createElement("button");
                editBtn.type = "button";
                editBtn.className = "manage-btn";
                editBtn.textContent = "Edit";
                editBtn.addEventListener("click", () => showSkillForm(sk));
                rowActions.appendChild(editBtn);

                if (sk.builtin) {
                    const resetBtn = document.createElement("button");
                    resetBtn.type = "button";
                    resetBtn.className = "manage-btn";
                    resetBtn.textContent = "Reset";
                    resetBtn.addEventListener("click", async () => {
                        const r = await runModalAction({ action: "reset_skill", name: sk.name });
                        if (!r.ok) {
                            setManageNotice(r.error, true);
                            return;
                        }
                        await renderSkillsPanel();
                        setManageNotice(`Skill '${sk.name}' dikembalikan ke default.`);
                    });
                    rowActions.appendChild(resetBtn);
                } else {
                    const delBtn = document.createElement("button");
                    delBtn.type = "button";
                    delBtn.className = "manage-btn manage-btn-danger";
                    delBtn.textContent = "Hapus";
                    delBtn.addEventListener("click", () => {
                        if (delBtn.dataset.confirm === "1") {
                            runModalAction({ action: "delete_skill", name: sk.name }).then(async (r) => {
                                if (!r.ok) {
                                    setManageNotice(r.error, true);
                                    return;
                                }
                                await renderSkillsPanel();
                                setManageNotice(`Skill '${sk.name}' dihapus.`);
                            });
                        } else {
                            delBtn.dataset.confirm = "1";
                            delBtn.textContent = "Yakin Hapus?";
                        }
                    });
                    rowActions.appendChild(delBtn);
                }

                card.appendChild(rowActions);
                list.appendChild(card);
            });
        }
        manageBody.appendChild(list);
    }

    async function renderMemoryPanel(searchQuery = "") {
        if (!openManageModalShell("Smart Memory")) return;

        const searchBar = document.createElement("form");
        searchBar.className = "manage-toolbar";
        const searchInput = document.createElement("input");
        searchInput.type = "search";
        searchInput.className = "manage-input";
        searchInput.placeholder = "Cari memori...";
        searchInput.value = searchQuery;
        const searchBtn = document.createElement("button");
        searchBtn.type = "submit";
        searchBtn.className = "manage-btn";
        searchBtn.textContent = "Cari";
        searchBar.appendChild(searchInput);
        searchBar.appendChild(searchBtn);
        searchBar.addEventListener("submit", (ev) => {
            ev.preventDefault();
            renderMemoryPanel(searchInput.value.trim());
        });
        manageBody.appendChild(searchBar);

        const res = await runModalAction({ action: "list_memories", query: searchQuery });
        if (!res.ok) {
            setManageNotice(res.error || "Gagal memuat memori.", true);
            return;
        }
        if (res.enabled === false) {
            const msg = document.createElement("p");
            msg.className = "manage-empty";
            msg.textContent = "Smart Memory sedang nonaktif. Aktifkan saklar Smart Memory untuk melihat dan mengelola memori.";
            manageBody.appendChild(msg);
            return;
        }

        const mems = Array.isArray(res.memories) ? res.memories : [];
        const ctrlBar = document.createElement("div");
        ctrlBar.className = "manage-toolbar";

        const autoBtn = document.createElement("button");
        autoBtn.type = "button";
        const autoOn = res.auto_save !== false;
        autoBtn.className = autoOn ? "manage-btn manage-btn-primary" : "manage-btn";
        autoBtn.textContent = autoOn ? "Simpan Otomatis: ON" : "Simpan Otomatis: OFF";
        autoBtn.addEventListener("click", async () => {
            const r = await runModalAction({ action: "set_memory_auto_save", enabled: !autoOn });
            if (!r.ok) { setManageNotice(r.error, true); return; }
            await renderMemoryPanel(searchQuery);
            setManageNotice(!autoOn ? "Simpan otomatis diaktifkan." : "Simpan otomatis dimatikan.");
        });
        ctrlBar.appendChild(autoBtn);

        if (mems.length) {
            const clearAllBtn = document.createElement("button");
            clearAllBtn.type = "button";
            clearAllBtn.className = "manage-btn manage-btn-danger";
            clearAllBtn.textContent = "Hapus Semua";
            clearAllBtn.addEventListener("click", async () => {
                if (clearAllBtn.dataset.confirm !== "1") {
                    clearAllBtn.dataset.confirm = "1";
                    clearAllBtn.textContent = "Yakin Hapus?";
                    return;
                }
                const r = await runModalAction({ action: "delete_all_memories" });
                if (!r.ok) { setManageNotice(r.error, true); return; }
                await renderMemoryPanel(searchQuery);
                setManageNotice("Semua memori dihapus.");
            });
            ctrlBar.appendChild(clearAllBtn);
        }
        manageBody.appendChild(ctrlBar);

        const mTitle = document.createElement("div");
        mTitle.className = "manage-section-label";
        mTitle.textContent = "MEMORI TERSIMPAN";
        manageBody.appendChild(mTitle);
        if (!mems.length) {
            const empty = document.createElement("p");
            empty.className = "manage-empty";
            empty.textContent = searchQuery ? "Tidak ada memori yang cocok." : "Belum ada memori tersimpan.";
            manageBody.appendChild(empty);
            return;
        }

        const list = document.createElement("div");
        list.className = "manage-list";
        mems.forEach((m) => {
            const card = document.createElement("div");
            card.className = "manage-card";

            const renderRead = () => {
                card.replaceChildren();
                const top = document.createElement("div");
                top.className = "manage-card-top";
                const cat = document.createElement("span");
                cat.className = "manage-badge";
                cat.textContent = m.category || "general";
                top.appendChild(cat);
                card.appendChild(top);

                const txt = document.createElement("p");
                txt.className = "manage-card-desc";
                txt.textContent = m.content;
                card.appendChild(txt);

                const acts = document.createElement("div");
                acts.className = "manage-card-actions";

                const editBtn = document.createElement("button");
                editBtn.type = "button";
                editBtn.className = "manage-btn";
                editBtn.textContent = "Edit";
                editBtn.addEventListener("click", () => {
                    card.replaceChildren();
                    const form = document.createElement("form");
                    form.className = "manage-form";
                    const catIn = document.createElement("input");
                    catIn.type = "text";
                    catIn.className = "manage-input";
                    catIn.value = m.category || "general";
                    catIn.placeholder = "Kategori";
                    const txtIn = document.createElement("textarea");
                    txtIn.className = "manage-textarea";
                    txtIn.rows = 3;
                    txtIn.value = m.content;

                    const fActs = document.createElement("div");
                    fActs.className = "manage-card-actions";
                    const saveBtn = document.createElement("button");
                    saveBtn.type = "submit";
                    saveBtn.className = "manage-btn manage-btn-primary";
                    saveBtn.textContent = "Simpan";
                    const cancelBtn = document.createElement("button");
                    cancelBtn.type = "button";
                    cancelBtn.className = "manage-btn";
                    cancelBtn.textContent = "Batal";
                    cancelBtn.addEventListener("click", renderRead);
                    fActs.appendChild(saveBtn);
                    fActs.appendChild(cancelBtn);

                    form.appendChild(catIn);
                    form.appendChild(txtIn);
                    form.appendChild(fActs);
                    form.addEventListener("submit", async (ev) => {
                        ev.preventDefault();
                        const r = await runModalAction({
                            action: "update_memory",
                            memory_id: m.id,
                            category: catIn.value.trim(),
                            content: txtIn.value.trim(),
                        });
                        if (!r.ok) { setManageNotice(r.error, true); return; }
                        await renderMemoryPanel(searchQuery);
                        setManageNotice("Memori diperbarui.");
                    });
                    card.appendChild(form);
                    txtIn.focus();
                });

                const delBtn = document.createElement("button");
                delBtn.type = "button";
                delBtn.className = "manage-btn manage-btn-danger";
                delBtn.textContent = "Hapus";
                delBtn.addEventListener("click", async () => {
                    if (delBtn.dataset.confirm !== "1") {
                        delBtn.dataset.confirm = "1";
                        delBtn.textContent = "Yakin Hapus?";
                        return;
                    }
                    const r = await runModalAction({ action: "delete_memory", memory_id: m.id });
                    if (!r.ok) { setManageNotice(r.error, true); return; }
                    await renderMemoryPanel(searchQuery);
                    setManageNotice("Memori dihapus.");
                });

                acts.appendChild(editBtn);
                if (m.has_history) {
                    const restoreBtn = document.createElement("button");
                    restoreBtn.type = "button";
                    restoreBtn.className = "manage-btn";
                    restoreBtn.textContent = "Pulihkan";
                    restoreBtn.addEventListener("click", async () => {
                        const r = await runModalAction({ action: "restore_memory", memory_id: m.id });
                        if (!r.ok) { setManageNotice(r.error, true); return; }
                        await renderMemoryPanel(searchQuery);
                        setManageNotice("Memori dipulihkan ke versi sebelumnya.");
                    });
                    acts.appendChild(restoreBtn);
                }
                acts.appendChild(delBtn);
                card.appendChild(acts);
            };

            renderRead();
            list.appendChild(card);
        });
        manageBody.appendChild(list);
    }

    async function renderStoragePanel() {
        if (!openManageModalShell("Isi Storage")) return;
        const res = await runModalAction({ action: "list_storage" });
        if (!res.ok) {
            setManageNotice(res.error || "Gagal membaca storage.", true);
            return;
        }

        const pathNote = document.createElement("p");
        pathNote.className = "manage-hint";
        pathNote.textContent = `Folder: ${res.root_dir || "cyhoedduss-storage"}`;
        manageBody.appendChild(pathNote);

        const previewBox = document.createElement("div");
        manageBody.appendChild(previewBox);

        const dirs = Array.isArray(res.dirs) ? res.dirs : [];
        if (dirs.length) {
            const dWrap = document.createElement("div");
            dWrap.className = "manage-toolbar";
            dirs.forEach((d) => {
                const b = document.createElement("span");
                b.className = "manage-badge is-gold";
                b.textContent = `📁 ${d}`;
                dWrap.appendChild(b);
            });
            manageBody.appendChild(dWrap);
        }

        const files = Array.isArray(res.files) ? res.files : [];
        if (!files.length) {
            const empty = document.createElement("p");
            empty.className = "manage-empty";
            empty.textContent = "Folder storage masih kosong.";
            manageBody.appendChild(empty);
            return;
        }

        const list = document.createElement("div");
        list.className = "manage-list";
        files.forEach((f) => {
            const card = document.createElement("div");
            card.className = "manage-card";

            const top = document.createElement("div");
            top.className = "manage-card-top";
            const nameEl = document.createElement("strong");
            nameEl.textContent = `${f.index}. ${f.name}`;
            const meta = document.createElement("span");
            meta.className = "manage-badge";
            meta.textContent = `${f.size_human || ""} · ${f.kind || "file"}`;
            top.appendChild(nameEl);
            top.appendChild(meta);
            card.appendChild(top);

            const acts = document.createElement("div");
            acts.className = "manage-card-actions";
            const viewBtn = document.createElement("button");
            viewBtn.type = "button";
            viewBtn.className = "manage-btn";
            viewBtn.textContent = "Lihat Isi";
            viewBtn.addEventListener("click", async () => {
                setManageNotice("");
                const r = await runModalAction({ action: "read_storage", name: f.name });
                if (!r.ok) {
                    setManageNotice(r.error || "File tidak dapat dipratinjau.", true);
                    return;
                }
                previewBox.replaceChildren();
                const wrap = document.createElement("div");
                wrap.className = "manage-preview-wrap";
                const hdr = document.createElement("div");
                hdr.className = "manage-card-top";
                const lbl = document.createElement("strong");
                lbl.textContent = r.name;
                const closePrev = document.createElement("button");
                closePrev.type = "button";
                closePrev.className = "manage-btn";
                closePrev.textContent = "Tutup Preview";
                closePrev.addEventListener("click", () => previewBox.replaceChildren());
                hdr.appendChild(lbl);
                hdr.appendChild(closePrev);
                const pre = document.createElement("pre");
                pre.className = "manage-preview";
                pre.textContent = r.content || "";
                wrap.appendChild(hdr);
                wrap.appendChild(pre);
                previewBox.appendChild(wrap);
            });
            acts.appendChild(viewBtn);
            card.appendChild(acts);
            list.appendChild(card);
        });
        manageBody.appendChild(list);

        const trashItems = Array.isArray(res.trash) ? res.trash : [];
        if (trashItems.length) {
            const tHead = document.createElement("div");
            tHead.className = "manage-toolbar";
            const tLabel = document.createElement("div");
            tLabel.className = "manage-section-label";
            tLabel.textContent = `SAMPAH (.trash) · ${trashItems.length}`;
            const emptyBtn = document.createElement("button");
            emptyBtn.type = "button";
            emptyBtn.className = "manage-btn manage-btn-danger";
            emptyBtn.textContent = "Kosongkan Sampah";
            emptyBtn.addEventListener("click", async () => {
                if (emptyBtn.dataset.confirm !== "1") {
                    emptyBtn.dataset.confirm = "1";
                    emptyBtn.textContent = "Yakin Kosongkan?";
                    return;
                }
                const r = await runModalAction({ action: "empty_storage_trash" });
                if (!r.ok) { setManageNotice(r.error, true); return; }
                await renderStoragePanel();
                setManageNotice("Folder sampah dikosongkan.");
            });
            tHead.appendChild(tLabel);
            tHead.appendChild(emptyBtn);
            manageBody.appendChild(tHead);

            const tList = document.createElement("div");
            tList.className = "manage-list";
            trashItems.forEach((tr) => {
                const card = document.createElement("div");
                card.className = "manage-card";
                const top = document.createElement("div");
                top.className = "manage-card-top";
                const nm = document.createElement("strong");
                nm.textContent = tr.name;
                const sz = document.createElement("span");
                sz.className = "manage-badge";
                sz.textContent = tr.size_human || "";
                top.appendChild(nm);
                top.appendChild(sz);
                card.appendChild(top);

                const acts = document.createElement("div");
                acts.className = "manage-card-actions";
                const restBtn = document.createElement("button");
                restBtn.type = "button";
                restBtn.className = "manage-btn manage-btn-primary";
                restBtn.textContent = "Pulihkan";
                restBtn.addEventListener("click", async () => {
                    const r = await runModalAction({ action: "restore_storage_trash", trash_id: tr.trash_id });
                    if (!r.ok) { setManageNotice(r.error, true); return; }
                    await renderStoragePanel();
                    setManageNotice(`'${tr.name}' dipulihkan.`);
                });
                acts.appendChild(restBtn);
                card.appendChild(acts);
                tList.appendChild(card);
            });
            manageBody.appendChild(tList);
        }
    }

    if (settingDeepAgent) {
        settingDeepAgent.addEventListener("change", () => {
            runAction({ action: "toggle_setting", key: "deep_agent", value: settingDeepAgent.checked });
        });
    }

    async function renderActivityPanel() {
        if (!openManageModalShell("Log Aktivitas Agent")) return;
        const res = await runModalAction({ action: "get_agent_activity" });
        if (!res.ok) { setManageNotice(res.error || "Gagal memuat log.", true); return; }
        const toolbar = document.createElement("div");
        toolbar.className = "manage-toolbar";
        const refBtn = document.createElement("button");
        refBtn.type = "button"; refBtn.className = "manage-btn"; refBtn.textContent = "Refresh";
        refBtn.addEventListener("click", renderActivityPanel);
        const clrBtn = document.createElement("button");
        clrBtn.type = "button"; clrBtn.className = "manage-btn manage-btn-danger"; clrBtn.textContent = "Bersihkan";
        clrBtn.addEventListener("click", async () => {
            await runModalAction({ action: "clear_agent_activity" });
            await renderActivityPanel();
        });
        toolbar.appendChild(refBtn); toolbar.appendChild(clrBtn);
        manageBody.appendChild(toolbar);

        const items = Array.isArray(res.activity) ? res.activity.slice().reverse() : [];
        if (!items.length) {
            const empty = document.createElement("p");
            empty.className = "manage-empty";
            empty.textContent = "Belum ada aktivitas tool agent di sesi ini.";
            manageBody.appendChild(empty);
            return;
        }
        const list = document.createElement("div");
        list.className = "manage-list";
        items.forEach((it) => {
            const card = document.createElement("div");
            card.className = "manage-card";
            const top = document.createElement("div");
            top.className = "manage-card-top";
            const nm = document.createElement("strong"); nm.textContent = it.tool || "tool";
            const tm = document.createElement("span"); tm.className = "manage-badge"; tm.textContent = it.time || "";
            top.appendChild(nm); top.appendChild(tm);
            card.appendChild(top);
            if (it.detail) {
                const d = document.createElement("p"); d.className = "manage-card-desc"; d.textContent = it.detail;
                card.appendChild(d);
            }
            list.appendChild(card);
        });
        manageBody.appendChild(list);
    }

    if (manageActivityBtn) manageActivityBtn.addEventListener("click", renderActivityPanel);
    if (manageAgentBtn) manageAgentBtn.addEventListener("click", renderSkillsPanel);
    if (manageMemoryBtn) manageMemoryBtn.addEventListener("click", () => renderMemoryPanel(""));
    async function renderIzinPanel() {
        if (!openManageModalShell("Mode Keamanan & Izin")) return;
        setManageNotice("Memuat informasi izin...");
        if (manageBody) manageBody.replaceChildren();
        const data = await runModalAction({ action: "get_permissions" });
        if (!data || !data.ok) {
            setManageNotice((data && data.error) || "Gagal memuat izin.", true);
            return;
        }
        setManageNotice("");
        if (!manageBody) return;
        const summary = document.createElement("div");
        summary.className = "manage-card";
        const taintText = (data.taint_flags && data.taint_flags.length)
            ? data.taint_flags.join(", ")
            : "bersih";
        const grantCount = Object.keys(data.grants || {}).length;
        const safeLabel = data.safety_mode === "balanced" ? "2. Seimbang" : "1. Aman";
        summary.textContent = `Mode aktif: ${safeLabel} · Izin tersimpan: ${grantCount} provider · Taint: ${taintText} · Python & aksi RISKY tetap wajib konfirmasi.`;
        manageBody.appendChild(summary);

        const grants = data.grants || {};
        const providers = Object.keys(grants);
        if (!providers.length) {
            const empty = document.createElement("div");
            empty.className = "manage-empty";
            empty.textContent = "Belum ada izin khusus (sesi atau permanen) yang tersimpan.";
            manageBody.appendChild(empty);
        } else {
            providers.forEach((pid) => {
                const info = grants[pid] || {};
                const row = document.createElement("div");
                row.className = "manage-row";
                const meta = document.createElement("div");
                meta.className = "manage-meta";
                const title = document.createElement("strong");
                title.textContent = pid;
                const detail = document.createElement("div");
                const sess = (info.session && info.session.length) ? info.session.join(", ") : "-";
                const prov = (info.provider && info.provider.length) ? info.provider.join(", ") : "-";
                detail.textContent = `Sesi: ${sess} | Selalu: ${prov}`;
                meta.appendChild(title);
                meta.appendChild(detail);

                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "manage-btn manage-btn-danger";
                btn.textContent = "Cabut";
                btn.addEventListener("click", async () => {
                    const res = await runModalAction({ action: "revoke_permission", provider: pid });
                    if (res && res.ok) {
                        await renderIzinPanel();
                    } else {
                        setManageNotice((res && res.error) || "Gagal mencabut izin.", true);
                    }
                });
                row.appendChild(meta);
                row.appendChild(btn);
                manageBody.appendChild(row);
            });
        }
    }

    if (settingSafetyMode) {
        settingSafetyMode.addEventListener("change", async () => {
            const prev = settingSafetyMode.value === "balanced" ? "safe" : "balanced";
            const mode = settingSafetyMode.value === "balanced" ? "balanced" : "safe";
            const res = await runModalAction({ action: "set_safety_mode", mode });
            if (!res || !res.ok) {
                settingSafetyMode.value = prev;
            }
        });
    }
    if (undoButton) {
        undoButton.addEventListener("click", async () => {
            if (undoButton.disabled) return;
            undoButton.disabled = true;
            setStatus("Menjalankan undo...");
            try {
                const res = await fetch(endpoint("/api/undo"), {
                    method: "POST",
                    credentials: "same-origin",
                    cache: "no-store",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({})
                });
                const data = await res.json().catch(() => ({}));
                if (res.ok && (data.undone || data.ok)) {
                    const detail = data.message || data.label || data.path || "Aksi file terakhir dibatalkan.";
                    appendStatusBanner(`↩ Undo berhasil: ${detail}`, false);
                    setStatus("Undo berhasil");
                } else if (data.status === "empty") {
                    appendStatusBanner("↩ Tidak ada aksi file yang bisa di-undo.", false);
                    setStatus("Tidak ada aksi untuk undo");
                } else if (data.status === "stale") {
                    appendStatusBanner("↩ Undo dibatalkan: riwayat sudah berubah.", true);
                    setStatus("Undo kadaluarsa");
                } else {
                    const err = data.error || data.message || "Gagal menjalankan undo.";
                    appendStatusBanner(`↩ Undo gagal: ${err}`, true);
                    setStatus("Undo gagal");
                }
            } catch (_err) {
                appendStatusBanner("↩ Undo gagal: tidak dapat terhubung ke server.", true);
                setStatus("Koneksi terputus");
            } finally {
                undoButton.disabled = false;
            }
        });
    }
    if (manageIzinBtn) manageIzinBtn.addEventListener("click", renderIzinPanel);
    if (manageStorageBtn) manageStorageBtn.addEventListener("click", renderStoragePanel);
    if (manageClose) manageClose.addEventListener("click", closeManageModal);
    if (manageBackdrop) manageBackdrop.addEventListener("click", closeManageModal);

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
