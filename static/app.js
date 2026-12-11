
(() => {
    "use strict";

    const $ = (id) => document.getElementById(id);

    const state = {
        user: null,
        dashboard: null,
        messages: [],
        busy: false
    };

    const authScreen = $("auth-screen");
    const workspace = $("workspace");
    const loginPanel = $("login-panel");
    const registerPanel = $("register-panel");
    const authMessage = $("auth-message");
    const chatMessages = $("chat-messages");
    const toast = $("toast");

    function showToast(message) {
        toast.textContent = message;
        toast.classList.add("visible");
        window.setTimeout(
            () => toast.classList.remove("visible"),
            3200
        );
    }

    function setAuthMessage(message, isError = true) {
        authMessage.textContent = message;
        authMessage.className =
            `message ${isError ? "error" : "success"}`;
    }

    async function api(url, options = {}) {
        const response = await fetch(url, {
            credentials: "same-origin",
            headers: {
                "Content-Type": "application/json",
                ...(options.headers || {})
            },
            ...options
        });

        let data = {};

        try {
            data = await response.json();
        } catch (_) {
            data = {};
        }

        if (!response.ok) {
            throw new Error(
                data.error || data.message || "Something went wrong."
            );
        }

        return data;
    }

    function showAuth(mode = "login") {
        authScreen.classList.remove("hidden");
        workspace.classList.add("hidden");

        loginPanel.classList.toggle("hidden", mode !== "login");
        registerPanel.classList.toggle("hidden", mode !== "register");

        $("show-login").classList.toggle(
            "active",
            mode === "login"
        );

        $("show-register").classList.toggle(
            "active",
            mode === "register"
        );

        setAuthMessage("");
    }

    function showWorkspace() {
        authScreen.classList.add("hidden");
        workspace.classList.remove("hidden");

        $("header-user").textContent = state.user.name;
        $("profile-name").textContent = state.user.name;
        $("profile-username").textContent =
            `@${state.user.username}`;

        $("profile-mark").textContent =
            (state.user.name || "K")
                .trim()
                .charAt(0)
                .toUpperCase();

        $("welcome-title").textContent =
            `Welcome, ${state.user.name}`;

        $("logout-btn").classList.remove("hidden");

        renderDashboard();
        showPage("chat");
    }

    function showPage(page) {
        const isDashboard = page === "dashboard";

        $("chat-page").classList.toggle(
            "hidden",
            isDashboard
        );

        $("dashboard-page").classList.toggle(
            "hidden",
            !isDashboard
        );

        document.querySelectorAll(".nav-button").forEach(
            (button) => {
                button.classList.toggle(
                    "active",
                    button.dataset.page === page
                );
            }
        );
    }

    function addChatMessage(role, text) {
        const row = document.createElement("div");

        row.className =
            `message-row ${
                role === "user" ? "user-row" : "assistant-row"
            }`;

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

    function renderDashboard() {
        const container = $("dashboard-content");
        container.replaceChildren();

        const dashboard = state.dashboard || {};

        if (!dashboard.configured) {
            const empty = document.createElement("div");
            empty.className = "empty-dashboard";

            const icon = document.createElement("div");
            icon.className = "empty-icon";
            icon.textContent = "▦";

            const heading = document.createElement("h2");
            heading.textContent =
                "This space has not been created yet.";

            const paragraph = document.createElement("p");
            paragraph.textContent =
                "Kindly configure it. You have to go back to the main menu to configure it.";

            const button = document.createElement("button");
            button.className = "primary-button";
            button.type = "button";
            button.textContent = "Configure with KAWI";

            button.addEventListener(
                "click",
                () => showPage("chat")
            );

            empty.append(
                icon,
                heading,
                paragraph,
                button
            );

            container.appendChild(empty);
            return;
        }

        container.dataset.theme =
            dashboard.theme || "violet";

        container.className =
            `dashboard-content theme-${dashboard.theme || "violet"}`;

        const heading = document.createElement("div");
        heading.className = "dashboard-title-card";

        const title = document.createElement("h2");
        title.textContent =
            dashboard.title || "My dashboard";

        const subtitle = document.createElement("p");
        subtitle.textContent = "Your personal KAWI space";

        heading.append(title, subtitle);
        container.appendChild(heading);

        if (
            Array.isArray(dashboard.menu) &&
            dashboard.menu.length
        ) {
            const menu = document.createElement("nav");
            menu.className = "dashboard-menu";

            dashboard.menu.forEach((item) => {
                const menuItem =
                    document.createElement("span");

                menuItem.className = "dashboard-menu-item";
                menuItem.textContent = item;

                menu.appendChild(menuItem);
            });

            container.appendChild(menu);
        }

        const grid = document.createElement("div");
        grid.className = "widget-grid";

        (
            Array.isArray(dashboard.widgets)
                ? dashboard.widgets
                : []
        ).forEach((widget) => {
            const card = document.createElement("article");

            card.className =
                `dashboard-widget widget-${widget.type || "text"}`;

            const cardTitle = document.createElement("h3");
            cardTitle.textContent =
                widget.title || "Untitled";

            card.appendChild(cardTitle);

            if (widget.type === "stat") {
                const value =
                    document.createElement("strong");

                value.className = "widget-stat-value";
                value.textContent = widget.value || "";

                card.appendChild(value);

                if (widget.content) {
                    const description =
                        document.createElement("p");

                    description.textContent = widget.content;
                    card.appendChild(description);
                }
            } else if (
                widget.type === "link" &&
                widget.url
            ) {
                const link = document.createElement("a");

                link.href = widget.url;
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                link.textContent =
                    widget.content || widget.url;

                card.appendChild(link);
            } else {
                const content =
                    document.createElement("p");

                content.textContent =
                    widget.content ||
                    (
                        widget.type === "image"
                            ? "Image generation is not connected yet."
                            : ""
                    );

                card.appendChild(content);
            }

            grid.appendChild(card);
        });

        if (grid.childElementCount) {
            container.appendChild(grid);
        }
    }

    async function loadAccount() {
        const data = await api("/api/me", {
            method: "GET",
            headers: {}
        });

        if (!data.authenticated) {
            showAuth("login");
            return;
        }

        state.user = data;
        state.dashboard = data.dashboard;

        showWorkspace();
    }

    $("show-login").addEventListener(
        "click",
        () => showAuth("login")
    );

    $("show-register").addEventListener(
        "click",
        () => showAuth("register")
    );

    $("register-form").addEventListener(
        "submit",
        async (event) => {
            event.preventDefault();

            const button =
                event.currentTarget.querySelector(
                    'button[type="submit"]'
                );

            const payload = {
                username: $("register-username").value
                    .trim()
                    .toLowerCase(),

                email: $("register-email").value
                    .trim()
                    .toLowerCase(),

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
                button.textContent =
                    "Create my KAWI account";
            }
        }
    );

    $("login-form").addEventListener(
        "submit",
        async (event) => {
            event.preventDefault();

            const button =
                event.currentTarget.querySelector(
                    'button[type="submit"]'
                );

            const payload = {
                username: $("login-username").value
                    .trim()
                    .toLowerCase(),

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
        }
    );

    $("logout-btn").addEventListener(
        "click",
        async () => {
            try {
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
        }
    );

    document.querySelectorAll(".nav-button").forEach(
        (button) => {
            button.addEventListener("click", () => {
                showPage(button.dataset.page);
            });
        }
    );

    $("back-to-chat").addEventListener(
        "click",
        () => showPage("chat")
    );

    $("configure-dashboard").addEventListener(
        "click",
        () => {
            showPage("chat");

            $("chat-input").value =
                "Help me create my personal dashboard.";

            $("chat-input").focus();
        }
    );

    document.querySelectorAll("[data-prompt]").forEach(
        (button) => {
            button.addEventListener("click", () => {
                $("chat-input").value =
                    button.dataset.prompt;

                $("chat-input").focus();
            });
        }
    );

    $("chat-form").addEventListener(
        "submit",
        async (event) => {
            event.preventDefault();

            if (state.busy) return;

            const input = $("chat-input");
            const message = input.value.trim();

            if (!message) return;

            state.messages.push({
                role: "user",
                content: message
            });

            addChatMessage("user", message);
            input.value = "";

            state.busy = true;
            $("send-chat").disabled = true;

            const typing =
                document.createElement("div");

            typing.className =
                "message-row assistant-row typing-row";

            typing.textContent = "KAWI is thinking...";

            chatMessages.appendChild(typing);
            chatMessages.scrollTop =
                chatMessages.scrollHeight;

            try {
                const result = await api("/api/ai", {
                    method: "POST",
                    body: JSON.stringify({
                        messages: state.messages
                    })
                });

                typing.remove();

                state.messages.push({
                    role: "assistant",
                    content: result.reply
                });

                addChatMessage(
                    "assistant",
                    result.reply
                );

                if (result.changed && result.dashboard) {
                    state.dashboard = result.dashboard;
                    renderDashboard();

                    showToast(
                        "Your dashboard has been updated."
                    );
                }
            } catch (error) {
                typing.remove();

                addChatMessage(
                    "assistant",
                    `I couldn't complete that request: ${error.message}`
                );
            } finally {
                state.busy = false;
                $("send-chat").disabled = false;
                input.focus();
            }
        }
    );

    async function start() {
        await new Promise((resolve) => {
            window.setTimeout(resolve, 3000);
        });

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
