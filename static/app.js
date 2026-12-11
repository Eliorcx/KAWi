
(() => {
    "use strict";

    const $ = (id) => document.getElementById(id);

    const state = {
        user: null,
        dashboard: null,
        messages: [],
        busy: false,
        recorder: null,
        recordingChunks: [],
        recordedBlob: null,
        recordingUrl: null,
        voices: [],
        selectedVoice: localStorage.getItem("kawi-voice") || "",
        speakReplies: localStorage.getItem("kawi-speak-replies") === "true",
        lastSpokenText: ""
    };

    const authScreen = $("auth-screen");
    const workspace = $("workspace");
    const loginPanel = $("login-panel");
    const registerPanel = $("register-panel");
    const authMessage = $("auth-message");
    const chatMessages = $("chat-messages");
    const toast = $("toast");

    function showToast(message) {
        if (!toast) return;
        toast.textContent = message;
        toast.classList.add("visible");
        setTimeout(() => toast.classList.remove("visible"), 3200);
    }

    function setAuthMessage(message, isError = true) {
        authMessage.textContent = message;
        authMessage.className = `message ${isError ? "error" : "success"}`;
    }

    async function api(url, options = {}) {
        const response = await fetch(url, {
            credentials: "same-origin",
            ...options,
            headers: {
                ...(options.body instanceof FormData
                    ? {}
                    : options.body
                        ? { "Content-Type": "application/json" }
                        : {}),
                ...(options.headers || {})
            }
        });

        let data = {};

        try {
            data = await response.json();
        } catch (_) {
            data = {};
        }

        if (!response.ok) {
            throw new Error(data.error || data.message || "Something went wrong.");
        }

        return data;
    }

    function showAuth(mode = "login") {
        authScreen.classList.remove("hidden");
        workspace.classList.add("hidden");

        loginPanel.classList.toggle("hidden", mode !== "login");
        registerPanel.classList.toggle("hidden", mode !== "register");

        $("show-login").classList.toggle("active", mode === "login");
        $("show-register").classList.toggle("active", mode === "register");

        setAuthMessage("");
    }

    function showWorkspace() {
        authScreen.classList.add("hidden");
        workspace.classList.remove("hidden");

        $("header-user").textContent = state.user.name;
        $("profile-name").textContent = state.user.name;
        $("profile-username").textContent = `@${state.user.username}`;
        $("profile-mark").textContent = (state.user.name || "K").trim().charAt(0).toUpperCase();
        $("welcome-title").textContent = `Welcome, ${state.user.name}`;
        $("logout-btn").classList.remove("hidden");

        renderDashboard();
        showPage("chat");
    }

    function showPage(page) {
        const isDashboard = page === "dashboard";

        $("chat-page").classList.toggle("hidden", isDashboard);
        $("dashboard-page").classList.toggle("hidden", !isDashboard);

        document.querySelectorAll(".nav-button").forEach((button) => {
            button.classList.toggle("active", button.dataset.page === page);
        });
    }

    function addChatMessage(role, text) {
        const row = document.createElement("div");

        row.className = `message-row ${role === "user" ? "user-row" : "assistant-row"}`;

        if (role !== "user") {
            const avatar = document.createElement("div");
            avatar.className = "chat-avatar";
            avatar.textContent = "K";
            row.appendChild(avatar);
        }

        const bubble = document.createElement("div");
        bubble.className = "chat-bubble";

        const paragraph = document.createElement("p");
        paragraph.textContent = text;

        bubble.appendChild(paragraph);
        row.appendChild(bubble);
        chatMessages.appendChild(row);

        chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    // Dashboard only displays content KAWI actually created.
    function renderDashboard() {
        const container = $("dashboard-content");
        container.replaceChildren();

        const dashboard = state.dashboard || {};

        container.className = `dashboard-content theme-${dashboard.theme || "violet"}`;

        if (!dashboard.configured) return;

        if (dashboard.title) {
            const heading = document.createElement("div");
            heading.className = "dashboard-title-card";

            const title = document.createElement("h2");
            title.textContent = dashboard.title;

            heading.appendChild(title);
            container.appendChild(heading);
        }

        if (Array.isArray(dashboard.menu) && dashboard.menu.length) {
            const menu = document.createElement("nav");
            menu.className = "dashboard-menu";

            dashboard.menu.forEach((item) => {
                const menuItem = document.createElement("span");
                menuItem.className = "dashboard-menu-item";
                menuItem.textContent = item;
                menu.appendChild(menuItem);
            });

            container.appendChild(menu);
        }

        const grid = document.createElement("div");
        grid.className = "widget-grid";

        (Array.isArray(dashboard.widgets) ? dashboard.widgets : []).forEach((widget) => {
            const card = document.createElement("article");
            card.className = `dashboard-widget widget-${widget.type || "text"}`;

            if (widget.title) {
                const heading = document.createElement("h3");
                heading.textContent = widget.title;
                card.appendChild(heading);
            }

            if (widget.type === "stat") {
                if (widget.value !== undefined) {
                    const value = document.createElement("strong");
                    value.className = "widget-stat-value";
                    value.textContent = widget.value;
                    card.appendChild(value);
                }

                if (widget.content) {
                    const description = document.createElement("p");
                    description.textContent = widget.content;
                    card.appendChild(description);
                }
            } else if (widget.type === "link" && widget.url) {
                const link = document.createElement("a");
                link.href = widget.url;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                link.textContent = widget.content || widget.url;
                card.appendChild(link);
            } else if (widget.content) {
                const content = document.createElement("p");
                content.textContent = widget.content;
                card.appendChild(content);
            }

            if (card.childElementCount) grid.appendChild(card);
        });

        if (grid.childElementCount) container.appendChild(grid);
    }

    async function loadAccount() {
        const data = await api("/api/me", { method: "GET" });

        if (!data.authenticated) {
            showAuth("login");
            return;
        }

        state.user = data;
        state.dashboard = data.dashboard;
        showWorkspace();
    }

    // -------------------------------
    // VOICE RECORDING INTERFACE
    // -------------------------------

    function createVoiceControls() {
        const form = $("chat-form");
        if (!form || $("kawi-voice-controls")) return;

        const controls = document.createElement("div");
        controls.id = "kawi-voice-controls";
        controls.style.cssText = `
            display:flex;
            flex-wrap:wrap;
            align-items:center;
            gap:9px;
            padding:12px 0;
            width:100%;
        `;

        const style = `
            border:0;
            border-radius:12px;
            padding:12px 15px;
            color:white;
            cursor:pointer;
            font-size:14px;
            font-weight:600;
        `;

        const mic = document.createElement("button");
        mic.type = "button";
        mic.id = "kawi-record";
        mic.textContent = "🎙️";
        mic.title = "Start voice recording";
        mic.style.cssText = style + "background:#333;";

        const stop = document.createElement("button");
        stop.type = "button";
        stop.id = "kawi-stop";
        stop.textContent = "■";
        stop.title = "Stop recording";
        stop.style.cssText = style + `
            background:#2864ee;
            width:54px;
            height:48px;
            border-radius:50%;
            font-size:20px;
            display:none;
        `;

        const send = document.createElement("button");
        send.type = "button";
        send.id = "kawi-send-voice";
        send.textContent = "Send voice";
        send.disabled = true;
        send.style.cssText = style + "background:#6b42d9;opacity:.5;";

        const discard = document.createElement("button");
        discard.type = "button";
        discard.id = "kawi-discard-voice";
        discard.textContent = "Discard";
        discard.style.cssText = style + "background:#555;display:none;";

        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.id = "kawi-speech-toggle";
        toggle.style.cssText = style + "background:#333;";

        const voiceSelect = document.createElement("select");
        voiceSelect.id = "kawi-voice-select";
        voiceSelect.setAttribute("aria-label", "Choose KAWI voice");
        voiceSelect.style.cssText = `
            max-width:170px;
            padding:10px;
            border-radius:10px;
            background:#211a32;
            color:white;
            border:1px solid rgba(150,120,255,.4);
        `;

        const preview = document.createElement("audio");
        preview.id = "kawi-recording-preview";
        preview.controls = true;
        preview.style.cssText = "display:none;width:100%;max-width:300px;";

        const status = document.createElement("span");
        status.id = "kawi-voice-status";
        status.style.cssText = "font-size:12px;opacity:.8;width:100%;";

        controls.append(
            mic,
            stop,
            send,
            discard,
            toggle,
            voiceSelect,
            preview,
            status
        );

        form.appendChild(controls);

        mic.addEventListener("click", startRecording);
        stop.addEventListener("click", stopRecording);
        send.addEventListener("click", sendVoiceRecording);
        discard.addEventListener("click", discardRecording);

        toggle.addEventListener("click", () => {
            state.speakReplies = !state.speakReplies;

            localStorage.setItem(
                "kawi-speak-replies",
                String(state.speakReplies)
            );

            updateSpeechToggle();
            showToast(state.speakReplies ? "Spoken replies enabled." : "Text replies enabled.");
        });

        voiceSelect.addEventListener("change", () => {
            state.selectedVoice = voiceSelect.value;
            localStorage.setItem("kawi-voice", state.selectedVoice);
        });

        updateSpeechToggle();
        loadVoices();
    }

    function updateSpeechToggle() {
        const button = $("kawi-speech-toggle");
        if (!button) return;

        button.textContent = state.speakReplies
            ? "🔊 Spoken replies ON"
            : "🔇 Spoken replies OFF";
    }

    function setVoiceStatus(message) {
        const status = $("kawi-voice-status");
        if (status) status.textContent = message;
    }

    async function startRecording() {
        if (state.busy) {
            showToast("Wait for KAWI to finish responding.");
            return;
        }

        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
            showToast("Voice recording is not supported in this browser.");
            return;
        }

        try {
            const stream = await navigator.mediaDevices.getUserMedia({
                audio: true
            });

            const mimeType = [
                "audio/webm;codecs=opus",
                "audio/webm",
                "audio/mp4"
            ].find((type) => MediaRecorder.isTypeSupported(type));

            state.recordingChunks = [];

            state.recorder = mimeType
                ? new MediaRecorder(stream, { mimeType })
                : new MediaRecorder(stream);

            state.recorder.ondataavailable = (event) => {
                if (event.data && event.data.size > 0) {
                    state.recordingChunks.push(event.data);
                }
            };

            state.recorder.onstop = () => {
                const type = state.recorder.mimeType || "audio/webm";

                state.recordedBlob = new Blob(
                    state.recordingChunks,
                    { type }
                );

                stream.getTracks().forEach((track) => track.stop());

                if (state.recordingUrl) {
                    URL.revokeObjectURL(state.recordingUrl);
                }

                state.recordingUrl = URL.createObjectURL(state.recordedBlob);

                const preview = $("kawi-recording-preview");
                preview.src = state.recordingUrl;
                preview.style.display = "block";

                $("kawi-send-voice").disabled = false;
                $("kawi-send-voice").style.opacity = "1";
                $("kawi-discard-voice").style.display = "inline-block";
                $("kawi-record").style.display = "none";
                $("kawi-stop").style.display = "none";

                setVoiceStatus("Recording ready. Listen to it, then press Send voice.");
            };

            state.recorder.start();

            $("kawi-record").style.display = "none";
            $("kawi-stop").style.display = "inline-block";
            $("kawi-send-voice").disabled = true;
            $("kawi-send-voice").style.opacity = ".5";
            $("kawi-discard-voice").style.display = "none";

            const preview = $("kawi-recording-preview");
            preview.pause();
            preview.removeAttribute("src");
            preview.style.display = "none";

            setVoiceStatus("Recording... Press the blue button to stop.");
        } catch (error) {
            showToast("Microphone permission is required to record.");
            setVoiceStatus("Could not access the microphone.");
        }
    }

    function stopRecording() {
        if (state.recorder && state.recorder.state === "recording") {
            state.recorder.stop();
        }
    }

    function discardRecording() {
        state.recordedBlob = null;

        if (state.recordingUrl) {
            URL.revokeObjectURL(state.recordingUrl);
            state.recordingUrl = null;
        }

        const preview = $("kawi-recording-preview");
        preview.pause();
        preview.removeAttribute("src");
        preview.style.display = "none";

        $("kawi-record").style.display = "inline-block";
        $("kawi-stop").style.display = "none";
        $("kawi-send-voice").disabled = true;
        $("kawi-send-voice").style.opacity = ".5";
        $("kawi-discard-voice").style.display = "none";

        setVoiceStatus("Recording discarded.");
    }

    async function sendVoiceRecording() {
        if (!state.recordedBlob || state.busy) return;

        const sendButton = $("kawi-send-voice");
        sendButton.disabled = true;
        sendButton.textContent = "Transcribing...";

        setVoiceStatus("Sending your recording to KAWI...");

        try {
            const formData = new FormData();

            const extension = state.recordedBlob.type.includes("mp4")
                ? "m4a"
                : "webm";

            formData.append(
                "audio",
                state.recordedBlob,
                `kawi-recording.${extension}`
            );

            const result = await api("/api/transcribe", {
                method: "POST",
                body: formData
            });

            const transcript = String(result.transcript || "").trim();

            if (!transcript) {
                throw new Error("KAWI could not recognize the recording.");
            }

            discardRecording();
            $("chat-input").value = transcript;

            setVoiceStatus("Voice converted to text. KAWI is responding...");

            await sendChatMessage(transcript);
        } catch (error) {
            showToast(error.message);
            setVoiceStatus("The recording was not sent. You can try again.");
        } finally {
            sendButton.disabled = !state.recordedBlob;
            sendButton.textContent = "Send voice";
        }
    }

    function loadVoices() {
        if (!("speechSynthesis" in window)) {
            setVoiceStatus("Spoken replies are not supported by this browser.");
            return;
        }

        const select = $("kawi-voice-select");

        function refresh() {
            state.voices = window.speechSynthesis.getVoices();
            select.replaceChildren();

            state.voices.forEach((voice) => {
                const option = document.createElement("option");
                option.value = voice.name;
                option.textContent = `${voice.name} (${voice.lang})`;
                select.appendChild(option);
            });

            if (!state.voices.length) return;

            const selected = state.voices.find(
                (voice) => voice.name === state.selectedVoice
            );

            const chosen = selected || state.voices.find(
                (voice) => voice.default
            ) || state.voices[0];

            state.selectedVoice = chosen.name;
            select.value = chosen.name;

            localStorage.setItem("kawi-voice", chosen.name);
        }

        refresh();
        window.speechSynthesis.onvoiceschanged = refresh;
    }

    function speakText(text) {
        if (!("speechSynthesis" in window) || !text) return;

        window.speechSynthesis.cancel();

        const utterance = new SpeechSynthesisUtterance(text);

        const voice = state.voices.find(
            (item) => item.name === state.selectedVoice
        );

        if (voice) {
            utterance.voice = voice;
            utterance.lang = voice.lang;
        }

        utterance.rate = 1;
        utterance.pitch = 1;

        utterance.onstart = () => setVoiceStatus("KAWI is speaking...");
        utterance.onend = () => setVoiceStatus("Finished speaking.");
        utterance.onerror = () => setVoiceStatus("Voice playback failed.");

        window.speechSynthesis.speak(utterance);
    }

    // -------------------------------
    // CHAT
    // -------------------------------

    async function sendChatMessage(message) {
        if (state.busy || !message.trim()) return;

        state.messages.push({
            role: "user",
            content: message
        });

        if (state.messages.length > 40) {
            state.messages = state.messages.slice(-40);
        }

        addChatMessage("user", message);
        $("chat-input").value = "";

        state.busy = true;
        $("send-chat").disabled = true;

        const typing = document.createElement("div");
        typing.className = "message-row assistant-row typing-row";
        typing.textContent = "KAWI is thinking...";

        chatMessages.appendChild(typing);
        chatMessages.scrollTop = chatMessages.scrollHeight;

        try {
            const result = await api("/api/ai", {
                method: "POST",
                body: JSON.stringify({
                    messages: state.messages
                })
            });

            typing.remove();

            const reply = result.reply || "I'm here. What would you like to do?";

            state.messages.push({
                role: "assistant",
                content: reply
            });

            addChatMessage("assistant", reply);

            if (result.changed && result.dashboard) {
                state.dashboard = result.dashboard;
                renderDashboard();
                showToast("Your dashboard has been updated.");
            }

            state.lastSpokenText = reply;

            if (state.speakReplies) {
                speakText(reply);
            }
        } catch (error) {
            typing.remove();
            addChatMessage("assistant", `I couldn't complete that request: ${error.message}`);
        } finally {
            state.busy = false;
            $("send-chat").disabled = false;
        }
    }

    // -------------------------------
    // AUTHENTICATION
    // -------------------------------

    $("show-login").addEventListener("click", () => showAuth("login"));
    $("show-register").addEventListener("click", () => showAuth("register"));

    $("register-form").addEventListener("submit", async (event) => {
        event.preventDefault();

        const button = event.currentTarget.querySelector('button[type="submit"]');

        const payload = {
            username: $("register-username").value.trim().toLowerCase(),
            email: $("register-email").value.trim().toLowerCase(),
            password: $("register-password").value,
            confirm: $("register-confirm").value
        };

        button.disabled = true;
        button.textContent = "Creating account...";

        try {
            await api("/api/register", {
                method: "POST",
                body: JSON.stringify(payload)
            });

            await loadAccount();
            showToast("Welcome to KAWI!");
        } catch (error) {
            setAuthMessage(error.message);
        } finally {
            button.disabled = false;
            button.textContent = "Create my KAWI account";
        }
    });

    $("login-form").addEventListener("submit", async (event) => {
        event.preventDefault();

        const button = event.currentTarget.querySelector('button[type="submit"]');

        const payload = {
            username: $("login-username").value.trim().toLowerCase(),
            password: $("login-password").value
        };

        button.disabled = true;
        button.textContent = "Logging in...";

        try {
            await api("/api/login", {
                method: "POST",
                body: JSON.stringify(payload)
            });

            await loadAccount();
            showToast("Welcome back!");
        } catch (error) {
            setAuthMessage(error.message);
        } finally {
            button.disabled = false;
            button.textContent = "Log in";
        }
    });

    $("logout-btn").addEventListener("click", async () => {
        try {
            if (state.recorder && state.recorder.state === "recording") {
                state.recorder.stop();
            }

            if ("speechSynthesis" in window) {
                window.speechSynthesis.cancel();
            }

            await api("/api/logout", {
                method: "POST",
                body: "{}"
            });

            state.user = null;
            state.dashboard = null;
            state.messages = [];

            chatMessages.replaceChildren();
            $("logout-btn").classList.add("hidden");

            showAuth("login");
            showToast("You have logged out.");
        } catch (error) {
            showToast(error.message);
        }
    });

    // -------------------------------
    // NAVIGATION AND CHAT EVENTS
    // -------------------------------

    document.querySelectorAll(".nav-button").forEach((button) => {
        button.addEventListener("click", () => showPage(button.dataset.page));
    });

    $("back-to-chat").addEventListener("click", () => showPage("chat"));

    $("configure-dashboard").addEventListener("click", () => {
        showPage("chat");
        $("chat-input").value = "Help me create my personal dashboard.";
        $("chat-input").focus();
    });

    document.querySelectorAll("[data-prompt]").forEach((button) => {
        button.addEventListener("click", () => {
            $("chat-input").value = button.dataset.prompt;
            $("chat-input").focus();
        });
    });

    $("chat-form").addEventListener("submit", async (event) => {
        event.preventDefault();

        const message = $("chat-input").value.trim();
        if (!message || state.busy) return;

        await sendChatMessage(message);
    });

    // -------------------------------
    // START
    // -------------------------------

    async function start() {
        createVoiceControls();

        await new Promise((resolve) => setTimeout(resolve, 3000));

        $("loader").classList.add("hidden");
        $("app").classList.remove("hidden");

        try {
            await loadAccount();
        } catch (error) {
            showAuth("login");
            setAuthMessage(error.message);
        }
    }

    start();
})();
