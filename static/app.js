
(() => {
    "use strict";

    const $ = (id) => document.getElementById(id);

    const state = {
        user: null,
        dashboard: null,
        messages: [],
        busy: false,
        activeSection: null
    };

    function toast(message) {
        const element = $("toast");
        if (!element) return;

        element.textContent = message;
        element.classList.add("show");

        clearTimeout(toast.timer);
        toast.timer = setTimeout(() => {
            element.classList.remove("show");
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

    function escapeHTML(value) {
        return String(value ?? "").replace(/[&<>"']/g, character => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#039;"
        })[character]);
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
        $("profile-name").textContent =
            state.user.name || state.user.username;
        $("profile-username").textContent =
            "@" + state.user.username;
        $("profile-mark").textContent =
            (state.user.name || state.user.username || "K")
                .charAt(0).toUpperCase();

        renderSections();
        showChat();
    }

    function showChat() {
        state.activeSection = null;

        $("chat-page").classList.remove("hidden");
        $("dashboard-page").classList.add("hidden");

        document.querySelectorAll(".nav-button").forEach(button => {
            button.classList.toggle(
                "active",
                button.dataset.page === "chat"
            );
        });
    }

    function showSection(sectionId) {
        const section = state.dashboard.sections.find(
            item => item.id === sectionId
        );

        if (!section) return;

        state.activeSection = sectionId;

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
        const sidebar = document.querySelector(".sidebar");
        if (!sidebar) return;

        sidebar.querySelectorAll(".generated-nav").forEach(
            button => button.remove()
        );

        const oldDashboardButton =
            sidebar.querySelector('[data-page="dashboard"]');

        if (oldDashboardButton) {
            oldDashboardButton.classList.add("hidden");
        }

        const sections = Array.isArray(state.dashboard?.sections)
            ? state.dashboard.sections
            : [];

        const bottom = sidebar.querySelector(".sidebar-bottom");

        sections.forEach(section => {
            const button = document.createElement("button");

            button.type = "button";
            button.className = "nav-button generated-nav";
            button.dataset.sectionId = section.id;
            button.textContent = section.name;

            button.addEventListener("click", () => {
                showSection(section.id);
            });

            sidebar.insertBefore(button, bottom);
        });
    }

    function renderSection(section) {
        const container = $("dashboard-content");

        let html = `
            <div class="page-heading">
                <div>
                    <p class="eyebrow">YOUR SECTION</p>
                    <h1>${escapeHTML(section.name)}</h1>
                </div>
            </div>
            <div class="dashboard-widgets">
        `;

        const widgets = Array.isArray(section.widgets)
            ? section.widgets
            : [];

        if (!widgets.length) {
            html += `
                <div class="empty-dashboard">
                    <div class="empty-icon">✦</div>
                    <h2>${escapeHTML(section.name)} is empty.</h2>
                    <p>Tell KAWI what you want to add to this section.</p>
                </div>
            `;
        }

        widgets.forEach(widget => {
            const title = escapeHTML(widget.title || "");
            const content = escapeHTML(
                widget.content || widget.value || ""
            );

            if (widget.type === "link" && widget.url) {
                let safeUrl = "";

                try {
                    const parsed = new URL(widget.url);
                    if (["https:", "http:"].includes(parsed.protocol)) {
                        safeUrl = parsed.href;
                    }
                } catch {
                    safeUrl = "";
                }

                html += `
                    <div class="dashboard-widget">
                        ${title ? `<h3>${title}</h3>` : ""}
                        ${safeUrl
                            ? `<a href="${escapeHTML(safeUrl)}" target="_blank" rel="noopener noreferrer">${content || "Open link"}</a>`
                            : `<p>${content}</p>`}
                    </div>
                `;
            } else {
                html += `
                    <div class="dashboard-widget">
                        ${title ? `<h3>${title}</h3>` : ""}
                        <p>${content}</p>
                    </div>
                `;
            }
        });

        html += `
            </div>
            <button class="secondary-button" id="section-back" type="button">
                Back to KAWI
            </button>
        `;

        container.innerHTML = html;

        $("section-back").addEventListener("click", showChat);
    }

    function addMessage(role, content) {
        const messages = $("chat-messages");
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

        bubble.append( paragraph );
        row.append(avatar, bubble);
        messages.appendChild(row);

        messages.scrollTop = messages.scrollHeight;
    }

    function setBusy(value) {
        state.busy = value;
        $("send-chat").disabled = value;
        $("chat-input").disabled = value;
        $("send-chat").textContent = value ? "…" : "↑";
    }

    async function sendMessage(message) {
        const text = message.trim();

        if (!text || state.busy) return;

        showChat();
        addMessage("user", text);

        state.messages.push({
            role: "user",
            content: text
        });

        $("chat-input").value = "";
        setBusy(true);

        try {
            const result = await api("/api/ai", {
                messages: state.messages.slice(-16)
            });

            const reply = result.reply || "How can I help?";
            addMessage("assistant", reply);

            state.messages.push({
                role: "assistant",
                content: reply
            });

            if (result.dashboard) {
                state.dashboard = result.dashboard;
                renderSections();

                if (state.activeSection) {
                    showSection(state.activeSection);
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

            await loadAccount();
            $("login-form").reset();
            toast("Welcome back!");
        } catch (error) {
            $("auth-message").textContent = error.message;
        }
    }

    async function register(event) {
        event.preventDefault();

        const username = $("register-username").value.trim();
        const email = $("register-email").value.trim();
        const password = $("register-password").value;
        const confirm = $("register-confirm").value;

        if (password !== confirm) {
            $("auth-message").textContent =
                "Your passwords do not match.";
            return;
        }

        try {
            await api("/api/register", {
                username,
                email,
                password,
                confirm
            });

            await loadAccount();
            $("register-form").reset();
            toast("Your KAWI account is ready.");
        } catch (error) {
            $("auth-message").textContent = error.message;
        }
    }

    async function logout() {
        try {
            await api("/api/logout", {});
        } catch (error) {
            toast(error.message);
        }

        state.user = null;
        state.dashboard = null;
        state.messages = [];
        state.activeSection = null;

        $("chat-messages").innerHTML = "";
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
                sections: []
            };

            showWorkspace();

        } catch {
            showAuth();
        }
    }

    function bindEvents() {
        $("show-login").addEventListener("click", () => {
            switchAuth("login");
        });

        $("show-register").addEventListener("click", () => {
            switchAuth("register");
        });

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

        document.querySelectorAll("[data-prompt]").forEach(button => {
            button.addEventListener("click", () => {
                sendMessage(button.dataset.prompt || "");
            });
        });

        $("back-to-chat")?.addEventListener("click", showChat);

        $("configure-dashboard")?.addEventListener("click", () => {
            showChat();
            $("chat-input").focus();
        });

        document.querySelectorAll('.nav-button[data-page="chat"]')
            .forEach(button => button.addEventListener("click", showChat));
    }

    async function start() {
        bindEvents();

        $("loader")?.classList.add("hidden");
        $("app")?.classList.remove("hidden");

        await loadAccount();
    }

    start();
})();
