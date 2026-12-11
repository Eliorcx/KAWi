
(() => {
    "use strict";

    const $ = (id) => document.getElementById(id);

    const state = {
        user: null,
        dashboard: null,
        messages: [],
        busy: false,
        activePage: "chat"
    };

    const authScreen = $("auth-screen");
    const workspace = $("workspace");
    const loader = $("loader");
    const app = $("app");

    function showToast(message) {
        const toast = $("toast");
        if (!toast) return;

        toast.textContent = message;
        toast.classList.add("show");

        clearTimeout(showToast.timer);
        showToast.timer = setTimeout(() => {
            toast.classList.remove("show");
        }, 3000);
    }

    async function api(url, data = null) {
        const options = {
            method: data === null ? "GET" : "POST",
            credentials: "same-origin",
            headers: {}
        };

        if (data !== null) {
            options.headers["Content-Type"] = "application/json";
            options.body = JSON.stringify(data);
        }

        const response = await fetch(url, options);
        let result = {};

        try {
            result = await response.json();
        } catch {
            throw new Error("The server returned an invalid response.");
        }

        if (!response.ok) {
            throw new Error(result.error || result.message || "Something went wrong.");
        }

        return result;
    }

    function showAuth() {
        authScreen.classList.remove("hidden");
        workspace.classList.add("hidden");
        $("logout-btn").classList.add("hidden");
        $("header-user").textContent = "";
    }

    function showWorkspace() {
        authScreen.classList.add("hidden");
        workspace.classList.remove("hidden");
        $("logout-btn").classList.remove("hidden");

        $("header-user").textContent = state.user.username;
        $("profile-name").textContent = state.user.name || state.user.username;
        $("profile-username").textContent = "@" + state.user.username;
        $("profile-mark").textContent =
            (state.user.name || state.user.username || "K").charAt(0).toUpperCase();

        renderDashboard();
        showPage("chat");
    }

    function showPage(page) {
        state.activePage = page;

        document.querySelectorAll(".page").forEach((element) => {
            element.classList.add("hidden");
        });

        const target = $(page + "-page");
        if (target) target.classList.remove("hidden");

        document.querySelectorAll(".nav-button").forEach((button) => {
            button.classList.toggle(
                "active",
                button.dataset.page === page
            );
        });
    }

    function escapeHTML(value) {
        return String(value ?? "").replace(/[&<>"']/g, (character) => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#039;"
        })[character]);
    }

    function renderDashboard() {
        const container = $("dashboard-content");
        if (!container) return;

        const dashboard = state.dashboard || {};
        const sections = Array.isArray(dashboard.sections)
            ? dashboard.sections
            : [];

        renderSectionNavigation(sections);

        if (!sections.length) {
            container.innerHTML = `
                <div class="empty-dashboard">
                    <div class="empty-icon">▦</div>
                    <h2>Your space is empty.</h2>
                    <p>Tell KAWI which section you want to create.</p>
                    <button class="primary-button" id="configure-dashboard" type="button">
                        Configure with KAWI
                    </button>
                </div>
            `;

            $("configure-dashboard")?.addEventListener("click", () => {
                showPage("chat");
                $("chat-input").focus();
            });

            return;
        }

        const activeSection = sections.find(
            (section) => section.id === state.activePage
        );

        if (activeSection) {
            renderSectionContent(activeSection);
        } else {
            container.innerHTML = `
                <div class="empty-dashboard">
                    <div class="empty-icon">▦</div>
                    <h2>${escapeHTML(dashboard.title || "Your space")}</h2>
                    <p>Select a section from the main menu.</p>
                </div>
            `;
        }
    }

    function renderSectionNavigation(sections) {
        const sidebar = document.querySelector(".sidebar");
        if (!sidebar) return;

        sidebar.querySelectorAll(".generated-nav").forEach((item) => item.remove());

        const dashboardButton = sidebar.querySelector('[data-page="dashboard"]');
        if (dashboardButton) dashboardButton.classList.add("hidden");

        sections.forEach((section) => {
            if (!section || !section.id || !section.name) return;

            const button = document.createElement("button");
            button.type = "button";
            button.className = "nav-button generated-nav";
            button.dataset.page = section.id;
            button.textContent = section.name;

            button.addEventListener("click", () => {
                showGeneratedSection(section);
            });

            const bottom = sidebar.querySelector(".sidebar-bottom");
            sidebar.insertBefore(button, bottom);
        });
    }

    function showGeneratedSection(section) {
        state.activePage = section.id;

        document.querySelectorAll(".page").forEach((page) => {
            page.classList.add("hidden");
        });

        const container = $("dashboard-page");
        container.classList.remove("hidden");

        document.querySelectorAll(".nav-button").forEach((button) => {
            button.classList.toggle(
                "active",
                button.dataset.page === section.id
            );
        });

        renderSectionContent(section);
    }

    function renderSectionContent(section) {
        const container = $("dashboard-content");
        if (!container) return;

        const items = Array.isArray(section.widgets)
            ? section.widgets
            : [];

        let content = `
            <div class="page-heading">
                <div>
                    <p class="eyebrow">YOUR SECTION</p>
                    <h1>${escapeHTML(section.name)}</h1>
                </div>
            </div>
            <div class="dashboard-widgets">
        `;

        if (!items.length) {
            content += `
                <div class="empty-dashboard">
                    <h2>This section is empty.</h2>
                    <p>Tell KAWI what you want to put inside ${escapeHTML(section.name)}.</p>
                </div>
            `;
        }

        items.forEach((widget) => {
            if (!widget || typeof widget !== "object") return;

            const title = escapeHTML(widget.title || "");
            const text = escapeHTML(widget.content || widget.value || "");

            if (widget.type === "link" && widget.url) {
                let safeURL = "#";

                try {
                    const parsed = new URL(widget.url, window.location.origin);
                    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
                        safeURL = parsed.href;
                    }
                } catch {
                    safeURL = "#";
                }

                content += `
                    <div class="dashboard-widget">
                        <h3>${title}</h3>
                        <a href="${escapeHTML(safeURL)}" target="_blank" rel="noopener noreferrer">
                            ${text || "Open link"}
                        </a>
                    </div>
                `;
            } else {
                content += `
                    <div class="dashboard-widget">
                        ${title ? `<h3>${title}</h3>` : ""}
                        <p>${text}</p>
                    </div>
                `;
            }
        });

        content += "</div>";
        container.innerHTML = content;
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

        bubble.appendChild(paragraph);
        row.appendChild(avatar);
        row.appendChild(bubble);
        messages.appendChild(row);

        messages.scrollTop = messages.scrollHeight;
    }

    function setBusy(busy) {
        state.busy = busy;
        $("send-chat").disabled = busy;
        $("chat-input").disabled = busy;
        $("send-chat").textContent = busy ? "…" : "↑";
    }

    async function sendChat(message) {
        if (state.busy || !message.trim()) return;

        const cleanMessage = message.trim();

        addMessage("user", cleanMessage);
        state.messages.push({
            role: "user",
            content: cleanMessage
        });

        $("chat-input").value = "";
        setBusy(true);

        try {
            const result = await api("/api/ai", {
                messages: state.messages.slice(-40)
            });

            const reply = result.reply || "I couldn't generate a response.";
            addMessage("assistant", reply);

            state.messages.push({
                role: "assistant",
                content: reply
            });

            if (state.messages.length > 40) {
                state.messages = state.messages.slice(-40);
            }

            if (result.dashboard) {
                state.dashboard = result.dashboard;
                renderDashboard();
            }
        } catch (error) {
            addMessage("assistant", error.message);
            showToast(error.message);
        } finally {
            setBusy(false);
            $("chat-input").focus();
        }
    }

    function switchAuthPanel(panel) {
        const login = panel === "login";

        $("login-panel").classList.toggle("hidden", !login);
        $("register-panel").classList.toggle("hidden", login);

        $("show-login").classList.toggle("active", login);
        $("show-register").classList.toggle("active", !login);

        $("auth-message").textContent = "";
    }

    async function login(event) {
        event.preventDefault();

        const username = $("login-username").value.trim();
        const password = $("login-password").value;

        try {
            await api("/api/login", { username, password });
            await loadAccount();
            $("login-form").reset();
            showToast("Welcome back!");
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
            $("auth-message").textContent = "Your passwords do not match.";
            return;
        }

        try {
            await api("/api/register", {
                username,
                email,
                password,
                confirm
            });

            await api("/api/login", { username, password });
            await loadAccount();

            $("register-form").reset();
            showToast("Your KAWI account is ready.");
        } catch (error) {
            $("auth-message").textContent = error.message;
        }
    }

    async function logout() {
        try {
            await api("/api/logout", {});
        } catch (error) {
            showToast(error.message);
        }

        state.user = null;
        state.dashboard = null;
        state.messages = [];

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
            state.dashboard = result.dashboard || {};
            showWorkspace();
        } catch {
            showAuth();
        }
    }

    function bindEvents() {
        $("show-login").addEventListener("click", () => {
            switchAuthPanel("login");
        });

        $("show-register").addEventListener("click", () => {
            switchAuthPanel("register");
        });

        $("login-form").addEventListener("submit", login);
        $("register-form").addEventListener("submit", register);

        $("logout-btn").addEventListener("click", logout);

        $("chat-form").addEventListener("submit", (event) => {
            event.preventDefault();
            sendChat($("chat-input").value);
        });

        $("chat-input").addEventListener("keydown", (event) => {
            if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                $("chat-form").requestSubmit();
            }
        });

        document.querySelectorAll(".nav-button").forEach((button) => {
            button.addEventListener("click", () => {
                if (button.dataset.page === "chat") {
                    showPage("chat");
                } else if (button.dataset.page === "dashboard") {
                    showPage("dashboard");
                }
            });
        });

        $("back-to-chat")?.addEventListener("click", () => {
            showPage("chat");
        });

        document.querySelectorAll("[data-prompt]").forEach((button) => {
            button.addEventListener("click", () => {
                sendChat(button.dataset.prompt || "");
            });
        });

        $("configure-dashboard")?.addEventListener("click", () => {
            showPage("chat");
            $("chat-input").focus();
        });
    }

    async function start() {
        bindEvents();

        if (loader) loader.classList.add("hidden");
        if (app) app.classList.remove("hidden");

        await loadAccount();
    }

    start();
})();
