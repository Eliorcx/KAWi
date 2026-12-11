
(() => {
    "use strict";

    const $ = (id) => document.getElementById(id);

    const state = {
        user: null,
        dashboard: { configured: false, title: "", theme: "violet", sections: [] },
        messages: [],
        activeSectionId: null,
        selectedImage: null,
        busy: false
    };

    const el = {
        loader: $("loader"), authScreen: $("auth-screen"), workspace: $("workspace"),
        loginPanel: $("login-panel"), registerPanel: $("register-panel"),
        loginForm: $("login-form"), registerForm: $("register-form"),
        authMessage: $("auth-message"), chatPage: $("chat-page"), sectionPage: $("section-page"),
        chatMessages: $("chat-messages"), welcomeScreen: $("welcome-screen"),
        messageForm: $("message-form"), messageInput: $("message-input"),
        sendButton: $("send-button"), uploadButton: $("upload-button"),
        imageInput: $("image-input"), imagePreview: $("selected-image-preview"),
        previewImage: $("preview-image"), removeImage: $("remove-image"),
        sectionNavigation: $("section-navigation"), sectionHeading: $("section-heading"),
        sectionContent: $("section-content"), pageTitle: $("page-title"),
        toast: $("toast"), sidebar: $("sidebar"), accountName: $("account-name"),
        accountUsername: $("account-username"), accountAvatar: $("account-avatar")
    };

    async function api(url, options = {}) {
        const response = await fetch(url, {
            credentials: "same-origin",
            ...options,
            headers: {
                ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
                ...(options.headers || {})
            }
        });
        let data;
        try { data = await response.json(); }
        catch { throw new Error("The server returned an invalid response."); }
        if (!response.ok) throw new Error(data.error || "Something went wrong.");
        return data;
    }

    function toast(message) {
        el.toast.textContent = message;
        el.toast.classList.remove("hidden");
        clearTimeout(toast.timer);
        toast.timer = setTimeout(() => el.toast.classList.add("hidden"), 3000);
    }

    function showAuth() {
        el.loader.classList.add("hidden");
        el.workspace.classList.add("hidden");
        el.authScreen.classList.remove("hidden");
    }

    function showChat(clearActive = false) {
        if (clearActive) state.activeSectionId = null;
        el.chatPage.classList.remove("hidden");
        el.sectionPage.classList.add("hidden");
        el.pageTitle.textContent = "KAWI";
        document.querySelectorAll(".nav-button").forEach(b => b.classList.remove("active"));
        $("kawi-home").classList.add("active");
        el.sidebar.classList.remove("sidebar-open");
    }

    function showSection(sectionId) {
        const section = state.dashboard.sections.find(s => s.id === sectionId);
        if (!section) return showChat(true);
        state.activeSectionId = section.id;
        el.chatPage.classList.add("hidden");
        el.sectionPage.classList.remove("hidden");
        el.sectionHeading.textContent = section.name;
        el.pageTitle.textContent = section.name;
        renderSection(section);
        document.querySelectorAll(".nav-button").forEach(b => b.classList.remove("active"));
        const nav = [...el.sectionNavigation.querySelectorAll("[data-section-id]")].find(b => b.dataset.sectionId === section.id);
        if (nav) nav.classList.add("active");
        el.sidebar.classList.remove("sidebar-open");
    }

    function updateAccount() {
        if (!state.user) return;
        el.accountName.textContent = state.user.name || state.user.username;
        el.accountUsername.textContent = "@" + state.user.username;
        el.accountAvatar.textContent = (state.user.name || "K").charAt(0).toUpperCase();
    }

    function renderNavigation() {
        el.sectionNavigation.replaceChildren();
        for (const section of state.dashboard.sections || []) {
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
            button.addEventListener("click", () => showSection(section.id));
            el.sectionNavigation.appendChild(button);
        }

        if (state.activeSectionId && !state.dashboard.sections.some(s => s.id === state.activeSectionId)) {
            showChat(true);
        }
    }

    function renderSection(section) {
        el.sectionContent.replaceChildren();

        if (!Array.isArray(section.widgets) || section.widgets.length === 0) return;

        for (const widget of section.widgets) {
            const article = document.createElement("article");
            article.className = "dashboard-widget";

            if (widget.title) {
                const heading = document.createElement("h3");
                heading.textContent = widget.title;
                article.appendChild(heading);
            }

            if (widget.type === "image") {
                const image = document.createElement("img");
                image.className = "section-image";
                image.src = widget.content || "";
                image.alt = widget.title || "Section image";
                article.appendChild(image);
            } else {
                const content = document.createElement(widget.type === "link" ? "p" : "div");
                content.className = "widget-content";
                content.textContent = widget.type === "stat"
                    ? (widget.value || widget.content || "")
                    : (widget.content || "");

                if (["bold", "italic", "underline"].includes(widget.format)) {
                    content.classList.add(widget.format);
                }

                article.appendChild(content);

                if (widget.type === "link" && /^https?:\/\//i.test(widget.url || "")) {
                    const link = document.createElement("a");
                    link.href = widget.url;
                    link.target = "_blank";
                    link.rel = "noopener noreferrer";
                    link.textContent = "Open link";
                    article.appendChild(link);
                }
            }

            el.sectionContent.appendChild(article);
        }
    }

    function renderMessages() {
        el.chatMessages.replaceChildren();

        if (!state.messages.length) {
            el.chatMessages.appendChild(el.welcomeScreen);
            el.welcomeScreen.classList.remove("hidden");
            return;
        }

        for (const message of state.messages) {
            const row = document.createElement("div");
            row.className = "message-row " +
                (message.role === "user" ? "user-message" : "assistant-message");

            const bubble = document.createElement("div");
            bubble.className = "message-bubble";

            const content = document.createElement("div");
            content.className = "message-text";
            content.textContent = message.content || "";

            bubble.appendChild(content);
            row.appendChild(bubble);
            el.chatMessages.appendChild(row);
        }

        el.chatMessages.scrollTop = el.chatMessages.scrollHeight;
    }

    function updateDashboard(dashboard) {
        if (!dashboard) return;

        state.dashboard = {
            configured: Boolean(dashboard.configured),
            title: dashboard.title || "",
            theme: dashboard.theme || "violet",
            sections: Array.isArray(dashboard.sections) ? dashboard.sections : []
        };

        renderNavigation();

        if (state.activeSectionId) {
            const active = state.dashboard.sections.find(s => s.id === state.activeSectionId);
            if (active) {
                renderSection(active);
                el.sectionHeading.textContent = active.name;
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
        el.sendButton.disabled = value;
        el.messageInput.disabled = value;
        el.uploadButton.disabled = value;
    }

    function clearSelectedImage() {
        state.selectedImage = null;
        el.imageInput.value = "";
        el.previewImage.removeAttribute("src");
        el.imagePreview.classList.add("hidden");
    }

    async function sendMessage(event) {
        if (event) event.preventDefault();
        if (state.busy) return;

        const message = el.messageInput.value.trim();
        const image = state.selectedImage;

        if (!message && !image) return;

        addMessage("user", message || "Please inspect this image. [Image attached]");
        el.messageInput.value = "";
        el.messageInput.style.height = "auto";

        const requestMessages = state.messages.map(m => ({
            role: m.role,
            content: m.content
        }));

        clearSelectedImage();
        setBusy(true);

        try {
            const result = await api("/api/ai", {
                method: "POST",
                body: JSON.stringify({
                    messages: requestMessages,
                    active_section_id: state.activeSectionId,
                    image_data: image || null
                })
            });

            state.messages = Array.isArray(result.messages)
                ? result.messages
                : state.messages;

            renderMessages();

            if (result.dashboard) updateDashboard(result.dashboard);
        } catch (error) {
            addMessage("assistant", error.message || "I couldn't complete that request.");
        } finally {
            setBusy(false);
            el.messageInput.focus();
        }
    }

    function resizeImage(file) {
        return new Promise((resolve, reject) => {
            if (!file.type.match(/^image\/(jpeg|png|webp)$/)) {
                return reject(new Error("Choose a JPG, PNG or WEBP image."));
            }

            if (file.size > 8 * 1024 * 1024) {
                return reject(new Error("Please choose an image smaller than 8 MB."));
            }

            const reader = new FileReader();

            reader.onerror = () => reject(new Error("Could not open that image."));

            reader.onload = () => {
                const image = new Image();

                image.onerror = () => reject(new Error("Could not read that image."));

                image.onload = () => {
                    const max = 1200;
                    const scale = Math.min(1, max / Math.max(image.width, image.height));
                    const canvas = document.createElement("canvas");

                    canvas.width = Math.max(1, Math.round(image.width * scale));
                    canvas.height = Math.max(1, Math.round(image.height * scale));

                    canvas.getContext("2d").drawImage(
                        image, 0, 0, canvas.width, canvas.height
                    );

                    resolve(canvas.toDataURL("image/jpeg", 0.68));
                };

                image.src = reader.result;
            };

            reader.readAsDataURL(file);
        });
    }

    async function handleImageSelection(event) {
        const file = event.target.files && event.target.files[0];
        if (!file) return;

        try {
            state.selectedImage = await resizeImage(file);
            el.previewImage.src = state.selectedImage;
            el.imagePreview.classList.remove("hidden");
        } catch (error) {
            toast(error.message);
            clearSelectedImage();
        }
    }

    async function loadUser() {
        try {
            const result = await api("/api/me");

            if (!result.authenticated) return showAuth();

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

            state.messages = Array.isArray(result.messages) ? result.messages : [];

            el.loader.classList.add("hidden");
            el.authScreen.classList.add("hidden");
            el.workspace.classList.remove("hidden");

            showChat(true);
            renderNavigation();
            updateAccount();
            renderMessages();
        } catch (error) {
            showAuth();
            toast(error.message);
        }
    }

    function switchAuthPanel(panel) {
        const registering = panel === "register";
        el.loginPanel.classList.toggle("hidden", registering);
        el.registerPanel.classList.toggle("hidden", !registering);
        el.authMessage.textContent = "";
    }

    async function handleLogin(event) {
        event.preventDefault();

        const form = new FormData(el.loginForm);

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
            el.authMessage.textContent = error.message;
        }
    }

    async function handleRegister(event) {
        event.preventDefault();

        const form = new FormData(el.registerForm);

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
            el.authMessage.textContent = error.message;
        }
    }

    async function newChat() {
        if (state.busy) return;

        try {
            await api("/api/new-chat", {
                method: "POST",
                body: JSON.stringify({})
            });

            state.messages = [];
            state.activeSectionId = null;
            renderMessages();
            showChat(true);
            el.messageInput.focus();
        } catch (error) {
            toast(error.message);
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

    function bindEvents() {
        el.loginForm.addEventListener("submit", handleLogin);
        el.registerForm.addEventListener("submit", handleRegister);

        $("show-register").addEventListener("click", () => switchAuthPanel("register"));
        $("show-login").addEventListener("click", () => switchAuthPanel("login"));

        el.messageForm.addEventListener("submit", sendMessage);

        el.messageInput.addEventListener("keydown", event => {
            if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
                event.preventDefault();
                sendMessage();
            }
        });

        el.messageInput.addEventListener("input", () => {
            el.messageInput.style.height = "auto";
            el.messageInput.style.height =
                Math.min(el.messageInput.scrollHeight, 160) + "px";
        });

        el.uploadButton.addEventListener("click", () => el.imageInput.click());
        el.imageInput.addEventListener("change", handleImageSelection);
        el.removeImage.addEventListener("click", clearSelectedImage);

        $("kawi-home").addEventListener("click", () => showChat(true));
        $("brand-home").addEventListener("click", () => showChat(true));
        $("new-chat").addEventListener("click", newChat);
        $("logout-button").addEventListener("click", logout);

        $("open-sidebar").addEventListener("click", () =>
            el.sidebar.classList.add("sidebar-open")
        );

        $("close-sidebar").addEventListener("click", () =>
            el.sidebar.classList.remove("sidebar-open")
        );
    }

    async function initialize() {
        bindEvents();
        await loadUser();
    }

    initialize();
})();
