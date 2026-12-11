
(() => {
    "use strict";

    const $ = id => document.getElementById(id);

    const state = {
        user: null,
        dashboard: { sections: [], theme: "violet" },
        messages: [],
        busy: false,
        activeSectionId: null
    };

    function toast(message) {
        const element = $("toast");
        element.textContent = message;
        element.classList.add("visible");

        clearTimeout(toast.timer);
        toast.timer = setTimeout(() => {
            element.classList.remove("visible");
        }, 3000);
    }

    async function api(url, data) {
        const options = {
            method: data === undefined ? "GET" : "POST",
            credentials: "same-origin",
            headers: {}
        };

        if (data !== undefined) {
            options.headers["Content-Type"] = "application/json";
            options.body = JSON.stringify(data);
        }

        const response = await fetch(url, options);
        const result = await response.json().catch(() => ({}));

        if (!response.ok) {
            throw new Error(result.error || "Something went wrong.");
        }

        return result;
    }

    function showAuth() {
        $("auth-screen").classList.remove("hidden");
        $("workspace").classList.add("hidden");
        $("logout-btn").classList.add("hidden");
        $("header-user").textContent = "";
    }

    function showWorkspace() {
        $("auth-screen").classList.add("hidden");
        $("workspace").classList.remove("hidden");
        $("logout-btn").classList.remove("hidden");

        $("header-user").textContent = state.user.username;
        $("profile-name").textContent = state.user.name || state.user.username;
        $("profile-username").textContent = "@" + state.user.username;
        $("profile-mark").textContent =
            (state.user.name || state.user.username || "K").charAt(0).toUpperCase();

        renderSections();
        showChat(false);
    }

    function showChat(clearSection = true) {
        if (clearSection) state.activeSectionId = null;

        $("chat-page").classList.remove("hidden");
        $("dashboard-page").classList.add("hidden");

        document.querySelectorAll(".nav-button").forEach(button => {
            button.classList.toggle(
                "active",
                button.dataset.page === "chat" && !state.activeSectionId
            );
        });

        if (state.activeSectionId) {
            document.querySelectorAll("[data-section-id]").forEach(button => {
                button.classList.toggle(
                    "active",
                    button.dataset.sectionId === state.activeSectionId
                );
            });
        }
    }

    function showSection(sectionId) {
        const section = state.dashboard.sections.find(
            item => item.id === sectionId
        );
        if (!section) return;

        state.activeSectionId = sectionId;
        $("chat-page").classList.add("hidden");
        $("dashboard-page").classList.remove("hidden");

        document.querySelectorAll(".nav-button").forEach(button => {
            button.classList.toggle(
                "active",
                button.dataset.sectionId === sectionId
            );
        });

        renderSection(section);
    }

    function renderSections() {
        const navigation = $("section-navigation");
        navigation.innerHTML = "";

        const sections = Array.isArray(state.dashboard.sections)
            ? state.dashboard.sections
            : [];

        sections.forEach(section => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = "nav-button";
            button.dataset.sectionId = section.id;
            button.innerHTML = `<span>▦</span> ${escapeHTML(section.name)}`;
            button.addEventListener("click", () => showSection(section.id));
            navigation.appendChild(button);
        });
    }

    function escapeHTML(value) {
        return String(value ?? "").replace(/[&<>"']/g, character => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#039;"
        })[character]);
    }

    function renderSection(section) {
        $("section-title").textContent = section.name;

        const container = $("dashboard-content");
        const widgets = Array.isArray(section.widgets) ? section.widgets : [];

        if (!widgets.length) {
            container.innerHTML = `
                <div class="empty-dashboard">
                    <div class="empty-icon">✦</div>
                    <h2>${escapeHTML(section.name)} is empty.</h2>
                    <p>Tell KAWI what you want to put in this section.</p>
                    <button id="edit-section" class="primary-button" type="button">
                        Edit with KAWI
                    </button>
                </div>
            `;
        } else {
            let html = `<div class="widget-grid">`;

            widgets.forEach(widget => {
                const title = escapeHTML(widget.title || "");
                const content = escapeHTML(widget.content || widget.value || "");

                html += `<article class="dashboard-widget">`;
                if (title) html += `<h3>${title}</h3>`;

                if (widget.type === "link" && widget.url) {
                    let safeUrl = "";
                    try {
                        const parsed = new URL(widget.url);
                        if (["http:", "https:"].includes(parsed.protocol)) {
                            safeUrl = parsed.href;
                        }
                    } catch {
                        safeUrl = "";
                    }

                    html += safeUrl
                        ? `<a href="${escapeHTML(safeUrl)}" target="_blank" rel="noopener noreferrer">${content || "Open link"}</a>`
                        : `<p>${content}</p>`;
                } else if (widget.type === "stat") {
                    html += `<span class="widget-stat-value">${escapeHTML(widget.value || "")}</span>`;
                    if (content) html += `<p>${content}</p>`;
                } else {
                    html += `<p>${content}</p>`;
                }

                html += `</article>`;
            });

            html += `</div>
                <button id="edit-section" class="primary-button" type="button">
                    Edit with KAWI
                </button>`;

            container.innerHTML = html;
        }

        $("edit-section").addEventListener("click", () => {
            showChat(false);
            $("chat-input").focus();
        });
    }

    function addMessage(role, content) {
        const row = document.createElement("div");
        row.className = role === "user"
            ? "message-row user-row"
            : "message-row assistant-row";

        const avatar = document.createElement("div");
        avatar.className = "chat-avatar";
        avatar.textContent = role === "user" ? "Y" : "K";

        const bubble = document.createElement("div");
        bubble.className = "chat-bubble";

        const paragraph = document.createElement("p");
        paragraph.textContent = content;

        bubble.appendChild(paragraph);
        row.append(avatar, bubble);
        $("chat-messages").appendChild(row);
        $("chat-messages").scrollTop = $("chat-messages").scrollHeight;
    }

    function setBusy(busy) {
        state.busy = busy;
        $("send-chat").disabled = busy;
        $("chat-input").disabled = busy;
        $("send-chat").textContent = busy ? "…" : "↑";
    }

    async function sendMessage(message) {
        const content = message.trim();
        if (!content || state.busy) return;

        addMessage("user", content);
        state.messages.push({ role: "user", content });

        $("chat-input").value = "";
        setBusy(true);

        try {
            const result = await api("/api/ai", {
                messages: state.messages.slice(-16),
                active_section_id: state.activeSectionId
            });

            addMessage("assistant", result.reply || "How can I help?");
            state.messages.push({
                role: "assistant",
                content: result.reply || "How can I help?"
            });

            if (result.changed && result.dashboard) {
                state.dashboard = result.dashboard;
                renderSections();

                if (state.activeSectionId) {
                    const stillExists = state.dashboard.sections.some(
                        section => section.id === state.activeSectionId
                    );

                    if (stillExists) {
                        showSection(state.activeSectionId);
                    } else {
                        state.activeSectionId = null;
                        showChat(false);
                    }
                }
            }
        } catch (error) {
            addMessage("assistant", error.message);
            toast(error.message);
        } finally {
            setBusy(false);
            $("chat-input").focus();
        }
    }

    function switchAuth(panel) {
        const login = panel === "login";
        $("login-panel").classList.toggle("hidden", !login);
        $("register-panel").classList.toggle("hidden", login);
        $("show-login").classList.toggle("active", login);
        $("show-register").classList.toggle("active", !login);
        $("auth-message").textContent = "";
    }

    async function login(event) {
        event.preventDefault();

        try {
            await api("/api/login", {
                username: $("login-username").value.trim(),
                password: $("login-password").value
            });

            $("login-form").reset();
            await loadAccount();
            toast("Welcome back!");
        } catch (error) {
            $("auth-message").textContent = error.message;
            $("auth-message").className = "message error";
        }
    }

    async function register(event) {
        event.preventDefault();

        const password = $("register-password").value;
        const confirm = $("register-confirm").value;

        if (password !== confirm) {
            $("auth-message").textContent = "Your passwords do not match.";
            $("auth-message").className = "message error";
            return;
        }

        try {
            await api("/api/register", {
                username: $("register-username").value.trim(),
                email: $("register-email").value.trim(),
                password,
                confirm
            });

            $("register-form").reset();
            await loadAccount();
            toast("Your KAWI account is ready.");
        } catch (error) {
            $("auth-message").textContent = error.message;
            $("auth-message").className = "message error";
        }
    }

    async function logout() {
        try {
            await api("/api/logout", {});
        } catch (error) {
            toast(error.message);
        }

        state.user = null;
        state.dashboard = { sections: [], theme: "violet" };
        state.messages = [];
        state.activeSectionId = null;

        $("chat-messages").innerHTML = `
            <div class="message-row assistant-row">
                <div class="chat-avatar">K</div>
                <div class="chat-bubble"><p>Hi! I'm KAWI. What would you like to do today?</p></div>
            </div>
        `;

        showAuth();
    }

    async function loadAccount() {
        try {
            const result = await api("/api/me");

            if (!result.authenticated) {
                showAuth();
                return;
            }

            state.user = result;
            state.dashboard = result.dashboard || {
                sections: [],
                theme: "violet"
            };

            showWorkspace();
        } catch {
            showAuth();
        }
    }

    function bindEvents() {
        $("show-login").addEventListener("click", () => switchAuth("login"));
        $("show-register").addEventListener("click", () => switchAuth("register"));
        $("login-form").addEventListener("submit", login);
        $("register-form").addEventListener("submit", register);
        $("logout-btn").addEventListener("click", logout);

        $("chat-form").addEventListener("submit", event => {
            event.preventDefault();
            sendMessage($("chat-input").value);
        });

        $("chat-input").addEventListener("keydown", event => {
            if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                $("chat-form").requestSubmit();
            }
        });

        $("back-to-chat").addEventListener("click", () => showChat(true));

        document.querySelectorAll('[data-page="chat"]').forEach(button => {
            button.addEventListener("click", () => showChat(true));
        });

        document.querySelectorAll("[data-prompt]").forEach(button => {
            button.addEventListener("click", () => {
                sendMessage(button.dataset.prompt || "");
            });
        });
    }

    async function start() {
        bindEvents();

        // Brief loading screen before showing the app.
        setTimeout(() => {
            $("loader").classList.add("hidden");
            $("app").classList.remove("hidden");
            loadAccount();
        }, 700);
    }

    start();
})();
