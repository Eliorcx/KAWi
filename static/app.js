
(() => {
    "use strict";

    const $ = (id) => document.getElementById(id);

    const state = {
        user: null,
        dashboard: {
            configured: false,
            title: "",
            theme: "violet",
            sections: []
        },
        messages: [],
        activeSectionId: null,
        selectedImage: null,
        busy: false
    };

    const elements = {
        loader: $("loader"),
        authScreen: $("auth-screen"),
        workspace: $("workspace"),
        loginPanel: $("login-panel"),
        registerPanel: $("register-panel"),
        loginForm: $("login-form"),
        registerForm: $("register-form"),
        authMessage: $("auth-message"),
        chatPage: $("chat-page"),
        sectionPage: $("section-page"),
        chatMessages: $("chat-messages"),
        welcomeScreen: $("welcome-screen"),
        messageForm: $("message-form"),
        messageInput: $("message-input"),
        sendButton: $("send-button"),
        uploadButton: $("upload-button"),
        imageInput: $("image-input"),
        imagePreview: $("selected-image-preview"),
        previewImage: $("preview-image"),
        removeImage: $("remove-image"),
        sectionNavigation: $("section-navigation"),
        sectionHeading: $("section-heading"),
        sectionContent: $("section-content"),
        pageTitle: $("page-title"),
        toast: $("toast"),
        sidebar: $("sidebar"),
        accountName: $("account-name"),
        accountUsername: $("account-username"),
        accountAvatar: $("account-avatar")
    };

    function escapeHTML(value) {
        return String(value ?? "").replace(
            /[&<>"']/g,
            (character) => ({
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#039;"
            })[character]
        );
    }

    async function api(url, options = {}) {
        const response = await fetch(url, {
            credentials: "same-origin",
            ...options,
            headers: {
                ...(options.body instanceof FormData
                    ? {}
                    : { "Content-Type": "application/json" }),
                ...(options.headers || {})
            }
        });

        let data;

        try {
            data = await response.json();
        } catch {
            throw new Error("The server returned an invalid response.");
        }

        if (!response.ok) {
            throw new Error(data.error || "Something went wrong.");
        }

        return data;
    }

    function toast(message) {
        elements.toast.textContent = message;
        elements.toast.classList.remove("hidden");

        clearTimeout(toast.timer);

        toast.timer = setTimeout(() => {
            elements.toast.classList.add("hidden");
        }, 3000);
    }

    function showAuth() {
        elements.loader.classList.add("hidden");
        elements.workspace.classList.add("hidden");
        elements.authScreen.classList.remove("hidden");
    }

    function showWorkspace() {
        elements.loader.classList.add("hidden");
        elements.authScreen.classList.add("hidden");
        elements.workspace.classList.remove("hidden");

        showChat(true);
        renderNavigation();
        updateAccount();
    }

    function showChat(clearActive = false) {
        if (clearActive) {
            state.activeSectionId = null;
        }

        elements.chatPage.classList.remove("hidden");
        elements.sectionPage.classList.add("hidden");
        elements.pageTitle.textContent = "KAWI";

        document.querySelectorAll(".nav-button").forEach(button => {
            button.classList.remove("active");
        });

        $("kawi-home").classList.add("active");

        elements.sidebar.classList.remove("sidebar-open");
    }

    function showSection(sectionId) {
        const section = state.dashboard.sections.find(
            item => item.id === sectionId
        );

        if (!section) {
            showChat(true);
            return;
        }

        state.activeSectionId = section.id;

        elements.chatPage.classList.add("hidden");
        elements.sectionPage.classList.remove("hidden");

        elements.sectionHeading.textContent = section.name;
        elements.pageTitle.textContent = section.name;

        renderSection(section);

        document.querySelectorAll(".nav-button").forEach(button => {
            button.classList.remove("active");
        });

        const navButton = document.querySelector(
            `[data-section-id="${CSS.escape(section.id)}"]`
        );

        if (navButton) {
            navButton.classList.add("active");
        }

        elements.sidebar.classList.remove("sidebar-open");
    }

    function updateAccount() {
        if (!state.user) return;

        elements.accountName.textContent =
            state.user.name || state.user.username;

        elements.accountUsername.textContent =
            "@" + state.user.username;

        elements.accountAvatar.textContent =
            (state.user.name || "K").charAt(0).toUpperCase();
    }

    function renderNavigation() {
        elements.sectionNavigation.innerHTML = "";

        const sections = state.dashboard.sections || [];

        sections.forEach(section => {
            const button = document.createElement("button");

            button.type = "button";
            button.className = "nav-button section-nav-button";
            button.dataset.sectionId = section.id;

            const icon = document.createElement("span");
            icon.className = "nav-icon";
            icon.textContent = "▧";

            const label = document.createElement("span");
            label.className = "section-nav-label";
            label.textContent = section.name;

            button.append(icon, label);

            button.addEventListener("click", () => {
                showSection(section.id);
            });

            elements.sectionNavigation.appendChild(button);
        });

        // If every section was deleted, return to KAWI.
        if (
            state.activeSectionId &&
            !sections.some(
                section => section.id === state.activeSectionId
            )
        ) {
            showChat(true);
        }
    }

    function renderSection(section) {
        const content = elements.sectionContent;

        // An empty section must be genuinely empty.
        if (!section.widgets || section.widgets.length === 0) {
            content.innerHTML = "";
            return;
        }

        content.innerHTML = section.widgets.map(widget => {
            const title = widget.title
                ? `<h3>${escapeHTML(widget.title)}</h3>`
                : "";

            const format = ["bold", "italic", "underline"].includes(
                widget.format
            ) ? widget.format : "";

            const formattedContent = escapeHTML(
                widget.content || widget.value || ""
            );

            const contentHTML = format
                ? `<div class="widget-content ${format}">${formattedContent}</div>`
                : `<div class="widget-content">${formattedContent}</div>`;

            if (widget.type === "link") {
                const url = String(widget.url || "");

                if (!/^https?:\/\//i.test(url)) {
                    return "";
                }

                return `
                    <article class="dashboard-widget">
                        ${title}
                        ${contentHTML}
                        <a href="${escapeHTML(url)}"
                           target="_blank"
                           rel="noopener noreferrer">
                           ${escapeHTML(widget.content || "Open link")}
                        </a>
                    </article>
                `;
            }

            if (widget.type === "image") {
                return `
                    <article class="dashboard-widget">
                        ${title}
                        <img src="${escapeHTML(widget.content)}"
                             alt="${escapeHTML(widget.title || "Section image")}"
                             class="section-image">
                    </article>
                `;
            }

            if (widget.type === "stat") {
                return `
                    <article class="dashboard-widget">
                        ${title}
                        <div class="widget-stat">
                            ${escapeHTML(widget.value || widget.content)}
                        </div>
                    </article>
                `;
            }

            return `
                <article class="dashboard-widget">
                    ${title}
                    ${contentHTML}
                </article>
            `;
        }).join("");
    }

    function renderMessages() {
        elements.chatMessages.innerHTML = "";

        const messages = state.messages || [];

        if (messages.length === 0) {
            elements.chatMessages.appendChild(
                elements.welcomeScreen
            );

            elements.welcomeScreen.classList.remove("hidden");
            return;
        }

        messages.forEach(message => {
            const row = document.createElement("div");

            row.className = `message-row ${
                message.role === "user"
                    ? "user-message"
                    : "assistant-message"
            }`;

            const bubble = document.createElement("div");
            bubble.className = "message-bubble";

            const content = document.createElement("div");
            content.className = "message-text";

            content.textContent = message.content || "";

            bubble.appendChild(content);
            row.appendChild(bubble);

            elements.chatMessages.appendChild(row);
        });

        elements.chatMessages.scrollTop =
            elements.chatMessages.scrollHeight;
    }

    function updateDashboard(dashboard) {
        if (!dashboard) return;

        state.dashboard = {
            configured: Boolean(dashboard.configured),
            title: dashboard.title || "",
            theme: dashboard.theme || "violet",
            sections: Array.isArray(dashboard.sections)
                ? dashboard.sections
                : []
        };

        renderNavigation();

        if (state.activeSectionId) {
            const active = state.dashboard.sections.find(
                section => section.id === state.activeSectionId
            );

            if (active) {
                renderSection(active);
                elements.sectionHeading.textContent = active.name;
            } else {
                showChat(true);
            }
        }
    }

    function addMessage(role, content) {
        state.messages.push({ role, content });
        renderMessages();
    }

    function setBusy(value) {
        state.busy = value;
        elements.sendButton.disabled = value;
        elements.messageInput.disabled = value;
        elements.uploadButton.disabled = value;
    }

    async function sendMessage(event) {
        if (event) event.preventDefault();

        if (state.busy) return;

        const message = elements.messageInput.value.trim();
        const image = state.selectedImage;

        if (!message && !image) return;

        if (image) {
            addMessage(
                "user",
                message || "Please inspect this image. [Image attached]"
            );
        } else {
            addMessage("user", message);
        }

        elements.messageInput.value = "";
        elements.messageInput.style.height = "auto";

        const requestMessages = state.messages.map(item => ({
            role: item.role,
            content: item.content
        }));

        const imageData = image || null;

        clearSelectedImage();
        setBusy(true);

        try {
            const result = await api("/api/ai", {
                method: "POST",
                body: JSON.stringify({
                    messages: requestMessages,
                    active_section_id: state.activeSectionId,
                    image_data: imageData
                })
            });

            if (result.reply) {
                addMessage("assistant", result.reply);
            }

            if (result.messages) {
                state.messages = result.messages;
                renderMessages();
            }

            if (result.dashboard) {
                updateDashboard(result.dashboard);
            }

        } catch (error) {
            addMessage(
                "assistant",
                error.message || "I couldn't complete that request."
            );
        } finally {
            setBusy(false);
            elements.messageInput.focus();
        }
    }

    function clearSelectedImage() {
        state.selectedImage = null;

        elements.imageInput.value = "";
        elements.previewImage.src = "";
        elements.imagePreview.classList.add("hidden");
    }

    function resizeImage(file) {
        return new Promise((resolve, reject) => {
            if (!file.type.match(/^image\/(jpeg|png|webp)$/)) {
                reject(
                    new Error("Choose a JPG, PNG or WEBP image.")
                );
                return;
            }

            if (file.size > 8 * 1024 * 1024) {
                reject(
                    new Error("Please choose an image smaller than 8 MB.")
                );
                return;
            }

            const reader = new FileReader();

            reader.onload = () => {
                const image = new Image();

                image.onload = () => {
                    const maxDimension = 1400;

                    let width = image.width;
                    let height = image.height;

                    if (width > maxDimension || height > maxDimension) {
                        const scale = Math.min(
                            maxDimension / width,
                            maxDimension / height
                        );

                        width = Math.round(width * scale);
                        height = Math.round(height * scale);
                    }

                    const canvas = document.createElement("canvas");

                    canvas.width = width;
                    canvas.height = height;

                    const context = canvas.getContext("2d");

                    context.drawImage(
                        image, 0, 0, width, height
                    );

                    resolve(
                        canvas.toDataURL("image/jpeg", 0.78)
                    );
                };

                image.onerror = () => {
                    reject(new Error("Could not read that image."));
                };

                image.src = reader.result;
            };

            reader.onerror = () => {
                reject(new Error("Could not open that image."));
            };

            reader.readAsDataURL(file);
        });
    }

    async function handleImageSelection(event) {
        const file = event.target.files?.[0];

        if (!file) return;

        try {
            const imageData = await resizeImage(file);

            state.selectedImage = imageData;

            elements.previewImage.src = imageData;
            elements.imagePreview.classList.remove("hidden");

        } catch (error) {
            toast(error.message);
            clearSelectedImage();
        }
    }

    async function loadUser() {
        try {
            const result = await api("/api/me");

            if (!result.authenticated) {
                showAuth();
                return;
            }

            state.user = {
                name: result.name,
                username: result.username,
                email: result.email
            };

            state.dashboard = result.dashboard || {
                configured: false,
                title: "",
                theme: "violet",
                sections: []
            };

            state.messages = Array.isArray(result.messages)
                ? result.messages
                : [];

            showWorkspace();
            renderMessages();

        } catch (error) {
            showAuth();
            toast(error.message);
        }
    }

    function switchAuthPanel(panel) {
        const registering = panel === "register";

        elements.loginPanel.classList.toggle(
            "hidden", registering
        );

        elements.registerPanel.classList.toggle(
            "hidden", !registering
        );

        elements.authMessage.textContent = "";
    }

    async function handleLogin(event) {
        event.preventDefault();

        const form = new FormData(elements.loginForm);

        try {
            const result = await api("/api/login", {
                method: "POST",
                body: JSON.stringify({
                    username: form.get("username"),
                    password: form.get("password")
                })
            });

            toast(result.message || "Welcome back.");
            await loadUser();

        } catch (error) {
            elements.authMessage.textContent = error.message;
        }
    }

    async function handleRegister(event) {
        event.preventDefault();

        const form = new FormData(elements.registerForm);

        try {
            const result = await api("/api/register", {
                method: "POST",
                body: JSON.stringify({
                    username: form.get("username"),
                    email: form.get("email"),
                    password: form.get("password"),
                    confirm: form.get("confirm")
                })
            });

            toast(result.message || "Account created.");
            await loadUser();

        } catch (error) {
            elements.authMessage.textContent = error.message;
        }
    }

    async function logout() {
        try {
            await api("/api/logout", {
                method: "POST",
                body: JSON.stringify({})
            });

            state.user = null;
            state.messages = [];
            state.activeSectionId = null;
            state.dashboard = {
                configured: false,
                title: "",
                theme: "violet",
                sections: []
            };

            clearSelectedImage();
            showAuth();

        } catch (error) {
            toast(error.message);
        }
    }

    function newChat() {
        state.activeSectionId = null;
        state.messages = [];

        renderMessages();
        showChat(true);

        elements.messageInput.focus();
    }

    function bindEvents() {
        elements.loginForm.addEventListener(
            "submit", handleLogin
        );

        elements.registerForm.addEventListener(
            "submit", handleRegister
        );

        $("show-register").addEventListener(
            "click", () => switchAuthPanel("register")
        );

        $("show-login").addEventListener(
            "click", () => switchAuthPanel("login")
        );

        elements.messageForm.addEventListener(
            "submit", sendMessage
        );

        elements.messageInput.addEventListener(
            "keydown", event => {
                if (
                    event.key === "Enter" &&
                    !event.shiftKey &&
                    !event.isComposing
                ) {
                    event.preventDefault();
                    sendMessage();
                }
            }
        );

        elements.messageInput.addEventListener(
            "input", () => {
                elements.messageInput.style.height = "auto";

                elements.messageInput.style.height =
                    Math.min(
                        elements.messageInput.scrollHeight,
                        160
                    ) + "px";
            }
        );

        elements.uploadButton.addEventListener(
            "click", () => elements.imageInput.click()
        );

        elements.imageInput.addEventListener(
            "change", handleImageSelection
        );

        elements.removeImage.addEventListener(
            "click", clearSelectedImage
        );

        $("kawi-home").addEventListener(
            "click", () => showChat(true)
        );

        $("brand-home").addEventListener(
            "click", () => showChat(true)
        );

        $("new-chat").addEventListener(
            "click", newChat
        );

        $("logout-button").addEventListener(
            "click", logout
        );

        $("open-sidebar").addEventListener(
            "click", () => {
                elements.sidebar.classList.add("sidebar-open");
            }
        );

        $("close-sidebar").addEventListener(
            "click", () => {
                elements.sidebar.classList.remove("sidebar-open");
            }
        );
    }

    async function initialize() {
        bindEvents();
        await loadUser();
    }

    initialize();

})();
