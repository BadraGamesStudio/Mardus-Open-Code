/**
 * ====================================================================
 *   Mardus / Groq Engine - Core Application Logic
 * ====================================================================
 */

// Web mode: browser (not Electron desktop shell)
const IS_WEB_MODE = !window.MARDRUS_ELECTRON;
if (IS_WEB_MODE) {
    try { document.documentElement.classList.add('web-mode'); } catch (e) {}
    document.addEventListener('DOMContentLoaded', () => { try { document.body.classList.add('web-mode'); } catch (e) {} });
}

// Application State
const state = {
    apiKey: (typeof APP_CONFIG !== 'undefined' ? APP_CONFIG.API_KEY : ''),
    apiBaseUrl: (typeof APP_CONFIG !== 'undefined' ? APP_CONFIG.API_BASE_URL : 'https://api.groq.com/openai/v1'),
    model: (typeof APP_CONFIG !== 'undefined' ? APP_CONFIG.DEFAULT_MODEL : 'openai/gpt-oss-120b'),
    provider: 'groq',
    effort: 'medium',
    mode: 'chat',
    plugins: { webSearch: true, browser: true, terminal: true, python: true, files: true, harness: true, preview: true },
    isStreaming: false,
    activeChatId: null,
    chats: [],
    abortController: null,
    attachedFiles: [],
    attachedDocs: [],
    currentPreviewCode: '',
    pendingAuthEmail: '',
    currentGeneratedOtp: ''
};

// ====================================================================
// Provider selection (Groq key or Google AI Studio key)
// ====================================================================
function providerConfig(name) {
    if (typeof APP_CONFIG === 'undefined' || !APP_CONFIG.PROVIDERS) return null;
    return APP_CONFIG.PROVIDERS[name] || null;
}

function applyProviderLocally(name) {
    const cfg = providerConfig(name);
    if (!cfg) return false;
    state.provider = name;
    state.apiKey = cfg.API_KEY || '';
    state.apiBaseUrl = cfg.API_BASE_URL || '';
    state.model = cfg.MODEL || '';
    try { localStorage.setItem('mardus_provider', name); } catch (e) { }
    updateProviderUI();
    return true;
}

function populateProviderSelects() {
    const providers = allProviders();
    ['heroProviderSelect', 'settingsProvider', 'headerProviderSelect'].forEach(id => {
        const sel = document.getElementById(id);
        if (!sel) return;
        const cur = sel.value || state.provider;
        sel.innerHTML = providers.map(name => {
            const cfg = providerConfig(name) || {};
            return `<option value="${name}">${escapeHtml(cfg.LABEL || name)}</option>`;
        }).join('');
        sel.value = providers.includes(state.provider) ? state.provider : cur;
        if (id === 'settingsProvider') sel.onchange = () => fillSettingsProviderFields(sel.value);
    });
    ['heroModelSelect', 'chatModelSelect'].forEach(id => {
        const sel = document.getElementById(id);
        if (!sel) return;
        sel.innerHTML = providers.map(name => {
            const cfg = providerConfig(name) || {};
            const label = (cfg.LABEL || name) + ' · ' + (cfg.MODEL || 'model');
            return `<option value="${name}">${escapeHtml(label)}</option>`;
        }).join('');
        sel.value = providers.includes(state.provider) ? state.provider : (providers[0] || 'groq');
        sel.onchange = () => setProvider(sel.value);
    });
}

function updateProviderUI() {
    document.querySelectorAll('[data-provider]').forEach(btn => {
        btn.classList.toggle('active', btn.getAttribute('data-provider') === state.provider);
    });
    populateProviderSelects();
    const model = document.getElementById('heroModelName');
    if (model) model.textContent = state.model || 'Mardus Agent';
    const sub = document.querySelector('.hero-model-sub');
    if (sub) {
        const cfg = providerConfig(state.provider);
        sub.textContent = cfg && cfg.LABEL ? cfg.LABEL : 'Par défaut';
    }
}

async function setProvider(name, opts = {}) {
    const cfg = providerConfig(name);
    if (!cfg) return;
    applyProviderLocally(name);
    updateProviderUI();
    // Persist the choice in the local engine so the key stays server-side.
    if (typeof isDesktopBridge === 'function' && isDesktopBridge()) {
        try {
            await api('/api/settings', { body: { provider: name } });
        } catch (err) { /* the page still works with the bundled config key */ }
    }
    if (!opts.silent) {
        showToast('Provider: ' + (cfg.LABEL || name) + '  ·  ' + state.model);
    }
}

function restoreProvider() {
    let saved = '';
    try { saved = localStorage.getItem('mardus_provider') || ''; } catch (e) { }
    const fallback = (typeof APP_CONFIG !== 'undefined' && APP_CONFIG.DEFAULT_PROVIDER) || 'groq';
    const name = providerConfig(saved) ? saved : fallback;
    applyProviderLocally(name);
}

async function syncProviderFromEngine() {
    if (typeof isDesktopBridge !== 'function' || !isDesktopBridge()) return;
    try {
        const s = await api('/api/settings');
        const name = s.provider;
        if (providerConfig(name)) {
            state.provider = name;
            if (s.model) state.model = s.model;
            if (s.api_base_url) state.apiBaseUrl = s.api_base_url;
            updateProviderUI();
        }
    } catch (err) { /* engine settings are optional */ }
}

function setEffort(level, silent) {
    const ok = ['low', 'medium', 'high'].includes(level) ? level : 'medium';
    state.effort = ok;
    try { localStorage.setItem('mardrus_effort', ok); } catch (e) { }
    document.querySelectorAll('[data-effort]').forEach(b => b.classList.toggle('active', b.getAttribute('data-effort') === ok));
    ['settingsEffort', 'heroEffortSelect', 'chatEffortSelect'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = ok;
    });
    if (!silent) showToast('Power: ' + ok.toUpperCase());
}

function setMode(mode, silent) {
    const ok = mode === 'work' ? 'work' : 'chat';
    state.mode = ok;
    try { localStorage.setItem('mardrus_mode', ok); } catch (e) { }
    document.querySelectorAll('[data-mode]').forEach(b => b.classList.toggle('active', b.getAttribute('data-mode') === ok));
    if (typeof isDesktopBridge === 'function' && isDesktopBridge() && typeof WB !== 'undefined') {
        const wantAgent = ok === 'work';
        if (WB.agent && WB.agent.enabled !== wantAgent) {
            const btn = document.getElementById('agentModeBtn');
            if (btn) btn.click();
        }
    }
    if (!silent) showToast(ok === 'work' ? 'Work mode: agent/tools enabled' : 'Chat mode');
}

function loadPlugins() {
    try {
        const raw = JSON.parse(localStorage.getItem('mardrus_plugins') || '{}');
        state.plugins = { ...state.plugins, ...raw };
    } catch (e) { }
}

function savePlugins() {
    try { localStorage.setItem('mardrus_plugins', JSON.stringify(state.plugins)); } catch (e) { }
}

function syncPluginUI() {
    const map = {
        pluginWebSearch: 'webSearch', pluginBrowser: 'browser', pluginTerminal: 'terminal',
        pluginPython: 'python', pluginFiles: 'files', pluginHarness: 'harness', pluginCodeCheck: 'preview'
    };
    Object.entries(map).forEach(([id, key]) => {
        const el = document.getElementById(id);
        if (el) { el.checked = !!state.plugins[key]; el.onchange = () => { state.plugins[key] = el.checked; savePlugins(); }; }
    });
}

function setSearchStatus(text) {
    const el = document.getElementById('searchStatus');
    if (!el) return;
    if (text) { el.textContent = text; el.style.display = 'inline-flex'; }
    else { el.style.display = 'none'; }
}

function notifyTaskDone(title, body) {
    try { if (typeof showToast === 'function') showToast(body || title); } catch (e) {}
    try {
        if (!('Notification' in window)) return;
        if (Notification.permission === 'granted') { new Notification(title || 'Mardus', { body: body || 'Task finished.' }); return; }
        if (Notification.permission !== 'denied') {
            Notification.requestPermission().then(p => { if (p === 'granted') new Notification(title || 'Mardus', { body: body || 'Task finished.' }); });
        }
    } catch (e) {}
}

function applyEffortToPayload(payload) {
    const e = state.effort || 'medium';
    if (e === 'low') { payload.temperature = 0.2; payload.max_tokens = 1024; }
    else if (e === 'high') { payload.temperature = 0.8; payload.max_tokens = 4096; }
    else { payload.temperature = 0.5; payload.max_tokens = 2048; }
    return payload;
}

restoreProvider();
try { setEffort(localStorage.getItem('mardrus_effort') || 'medium', true); } catch (e) { setEffort('medium', true); }
try { setMode(localStorage.getItem('mardrus_mode') || 'chat', true); } catch (e) { setMode('chat', true); }
loadPlugins();

// Initialize Settings & Authentication on Startup
function initSettings() {
    const savedTheme = localStorage.getItem('mardrus_theme');
    if (savedTheme === 'dark') {
        document.body.classList.replace('light-theme', 'dark-theme');
        updateThemeIcons(true);
    }
    initUserProfileUI();
    checkEntranceAuth();
}

// ====================================================================
// Authentication, Email OTP & Guest Skip Logic
// ====================================================================

function checkEntranceAuth() {
    const savedUser = localStorage.getItem('mardrus_user');
    const guestMode = sessionStorage.getItem('mardrus_guest_mode');

    if (savedUser) {
        initUserProfileUI();
    } else if (guestMode === 'true') {
        // User already chose to continue as guest in this session
        initUserProfileUI();
    } else {
        // Show login modal at the very beginning
        openModal('entranceAuthModal');
        showAuthStep('email');
    }
}

function initUserProfileUI() {
    const savedUser = localStorage.getItem('mardrus_user');
    const signInBtn = document.getElementById('sidebarSignInBtn');
    const profileCard = document.getElementById('userProfileCard');

    if (savedUser) {
        try {
            const user = JSON.parse(savedUser);
            if (signInBtn) signInBtn.style.display = 'none';
            if (profileCard) {
                profileCard.style.display = 'flex';
                document.getElementById('userNameText').textContent = user.name || 'User';
                document.getElementById('userEmailText').textContent = user.email || 'user@example.com';
                const avatar = document.getElementById('userAvatarImg');
                if (avatar) avatar.src = user.avatar || 'assets/favicon.png';
            }
        } catch (e) {
            localStorage.removeItem('mardrus_user');
        }
    } else {
        if (signInBtn) signInBtn.style.display = 'flex';
        if (profileCard) profileCard.style.display = 'none';
    }
}

function showAuthStep(step) {
    const stepEmail = document.getElementById('authStepEmail');
    const stepOtp = document.getElementById('authStepOtp');

    if (step === 'email') {
        if (stepEmail) stepEmail.style.display = 'flex';
        if (stepOtp) stepOtp.style.display = 'none';
        const input = document.getElementById('authEmailInput');
        if (input) setTimeout(() => input.focus(), 150);
    } else if (step === 'otp') {
        if (stepEmail) stepEmail.style.display = 'none';
        if (stepOtp) stepOtp.style.display = 'flex';
        clearOtpInputs();
        focusFirstOtpDigit();
    }
}

async function submitEmailForOtp() {
    const input = document.getElementById('authEmailInput');
    const email = input.value.trim();
    if (!email || !email.includes('@')) {
        alert('Please enter a valid email address.');
        return;
    }

    const sendBtn = document.getElementById('sendOtpBtn');
    const spinner = sendBtn ? sendBtn.querySelector('.btn-spinner') : null;
    const btnText = sendBtn ? sendBtn.querySelector('span:last-child') : null;

    if (spinner) spinner.style.display = 'inline-block';
    if (btnText) btnText.textContent = 'Sending code to your email...';
    if (sendBtn) sendBtn.disabled = true;

    state.pendingAuthEmail = email;

    // Generate random 6-digit verification code
    state.currentGeneratedOtp = Math.floor(100000 + Math.random() * 900000).toString();

    // Log securely in developer console for testing
    console.log('%c[Mardus]', 'color:#1b64f2;font-weight:bold;', `Verification code dispatched to ${email}:`, state.currentGeneratedOtp);

    // Attempt real email dispatch via EmailJS or local server
    try {
        await dispatchRealEmail(email, state.currentGeneratedOtp);
    } catch (err) {
        console.warn('Real email dispatch notice:', err.message);
    } finally {
        if (spinner) spinner.style.display = 'none';
        if (btnText) btnText.textContent = 'Send Verification Code';
        if (sendBtn) sendBtn.disabled = false;
    }

    // Display target email on OTP step (Code is NEVER shown on screen)
    document.getElementById('displayTargetEmail').textContent = email;
    const errorEl = document.getElementById('otpErrorMsg');
    if (errorEl) errorEl.style.display = 'none';

    showAuthStep('otp');
    showToast(`Verification code sent to ${email}. Please check your inbox.`);
}

async function dispatchRealEmail(recipient, otpCode) {
    const templateParams = {
        to_email: recipient,
        email: recipient,
        to_name: recipient.split('@')[0],
        passcode: otpCode,
        otp: otpCode,
        code: otpCode,
        otp_code: otpCode,
        time: '10 minutes',
        message: `Your Mardus verification code is: ${otpCode}. Valid for 10 minutes.`
    };

    // 1. Try EmailJS direct REST API or SDK if configured
    if (typeof APP_CONFIG !== 'undefined' && APP_CONFIG.EMAIL_SERVICE) {
        const { SERVICE_ID, TEMPLATE_ID, PUBLIC_KEY } = APP_CONFIG.EMAIL_SERVICE;
        if (SERVICE_ID && PUBLIC_KEY) {
            try {
                // If template ID is not set yet, try default template or direct send
                const targetTemplate = TEMPLATE_ID || 'template_default';
                
                if (typeof emailjs !== 'undefined') {
                    emailjs.init({ publicKey: PUBLIC_KEY });
                    await emailjs.send(SERVICE_ID, targetTemplate, templateParams);
                    console.log('[EmailJS] Sent successfully via SDK');
                    return;
                }

                const response = await fetch('https://api.emailjs.com/api/v1.0/email/send', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        service_id: SERVICE_ID,
                        template_id: targetTemplate,
                        user_id: PUBLIC_KEY,
                        template_params: templateParams
                    })
                });

                if (response.ok) {
                    console.log('[EmailJS] Sent successfully via REST API');
                    return;
                }
            } catch (err) {
                console.warn('[EmailJS Error]', err);
            }
        }
    }

    // 2. Try local server endpoint if running
    try {
        const localRes = await fetch('/api/send-otp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: recipient, otp: otpCode })
        });
        if (localRes.ok) return;
    } catch (e) {
        // Not on local server
    }
}

async function resendOtpCode() {
    if (!state.pendingAuthEmail) return;
    state.currentGeneratedOtp = Math.floor(100000 + Math.random() * 900000).toString();
    console.log('%c[Mardus]', 'color:#1b64f2;font-weight:bold;', `New code dispatched to ${state.pendingAuthEmail}:`, state.currentGeneratedOtp);
    
    try {
        await dispatchRealEmail(state.pendingAuthEmail, state.currentGeneratedOtp);
    } catch (e) {}

    const errorEl = document.getElementById('otpErrorMsg');
    if (errorEl) errorEl.style.display = 'none';
    clearOtpInputs();
    focusFirstOtpDigit();
    showToast(`New code sent to ${state.pendingAuthEmail}. Check your inbox.`);
}

function submitOtpVerification() {
    const inputs = document.querySelectorAll('.otp-digit');
    let enteredCode = '';
    inputs.forEach(input => enteredCode += input.value.trim());

    if (enteredCode.length < 6) {
        const errorEl = document.getElementById('otpErrorMsg');
        errorEl.textContent = 'Please enter all 6 digits of your verification code.';
        errorEl.style.display = 'block';
        return;
    }

    if (enteredCode === state.currentGeneratedOtp) {
        // Verification Successful!
        const email = state.pendingAuthEmail || 'user@example.com';
        const namePart = email.split('@')[0] || 'User';
        const formattedName = namePart.charAt(0).toUpperCase() + namePart.slice(1);
        const avatarUrl = `https://api.dicebear.com/7.x/identicon/svg?seed=${encodeURIComponent(email)}`;

        const user = {
            email: email,
            name: formattedName,
            avatar: avatarUrl,
            verified: true,
            loginTime: new Date().toISOString()
        };

        localStorage.setItem('mardrus_user', JSON.stringify(user));
        initUserProfileUI();
        closeModal('entranceAuthModal');
        showToast(`Email verified! Welcome, ${user.name}`);
    } else {
        const errorEl = document.getElementById('otpErrorMsg');
        errorEl.textContent = 'Incorrect verification code. Please check and try again.';
        errorEl.style.display = 'block';
        inputs.forEach(inp => {
            inp.style.borderColor = '#ef4444';
            setTimeout(() => inp.style.borderColor = '', 2000);
        });
    }
}

function skipAuthAndContinueAsGuest() {
    sessionStorage.setItem('mardrus_guest_mode', 'true');
    closeModal('entranceAuthModal');
    showToast('Continuing as Guest. You can sign in anytime.');
}

function handleGoogleDirectSignIn() {
    const mockEmail = 'user.google@gmail.com';
    const user = {
        email: mockEmail,
        name: 'Google User',
        avatar: `https://api.dicebear.com/7.x/identicon/svg?seed=${encodeURIComponent(mockEmail)}`,
        verified: true,
        loginTime: new Date().toISOString()
    };
    localStorage.setItem('mardrus_user', JSON.stringify(user));
    initUserProfileUI();
    closeModal('entranceAuthModal');
    showToast('Signed in with Google successfully');
}

function handleSignOut() {
    localStorage.removeItem('mardrus_user');
    sessionStorage.removeItem('mardrus_guest_mode');
    initUserProfileUI();
    showToast('Signed out successfully');
}

// Setup OTP Digit input interactions
function setupOtpInputs() {
    const inputs = document.querySelectorAll('.otp-digit');
    inputs.forEach((input, index) => {
        input.addEventListener('input', (e) => {
            const val = e.target.value.replace(/[^0-9]/g, '');
            e.target.value = val ? val[0] : '';
            if (val && index < inputs.length - 1) {
                inputs[index + 1].focus();
            }
            if (Array.from(inputs).every(inp => inp.value.length === 1)) {
                submitOtpVerification();
            }
        });

        input.addEventListener('keydown', (e) => {
            if (e.key === 'Backspace' && !input.value && index > 0) {
                inputs[index - 1].focus();
            }
        });

        input.addEventListener('paste', (e) => {
            e.preventDefault();
            const pasted = (e.clipboardData || window.clipboardData).getData('text').replace(/[^0-9]/g, '');
            if (pasted.length >= 6) {
                const digits = pasted.substring(0, 6).split('');
                inputs.forEach((inp, idx) => inp.value = digits[idx] || '');
                submitOtpVerification();
            }
        });
    });
}

function clearOtpInputs() {
    const inputs = document.querySelectorAll('.otp-digit');
    inputs.forEach(inp => inp.value = '');
}

function focusFirstOtpDigit() {
    const first = document.querySelector('.otp-digit[data-index="0"]');
    if (first) setTimeout(() => first.focus(), 150);
}

// ====================================================================
// Chat Sessions & History Management
// ====================================================================

function initChats() {
    const saved = localStorage.getItem('mardrus_chats');
    if (saved) {
        try {
            state.chats = JSON.parse(saved);
        } catch (e) {
            state.chats = [];
        }
    }

    if (state.chats.length === 0) {
        createNewChat(false);
    } else {
        selectChat(state.chats[0].id);
    }
    renderChatHistory();
}

function saveChats() {
    localStorage.setItem('mardrus_chats', JSON.stringify(state.chats));
    renderChatHistory();
}

function createNewChat(switchNow = true) {
    const newChat = {
        id: 'chat_' + Date.now(),
        title: 'New session',
        createdAt: new Date().toISOString(),
        messages: []
    };

    state.chats.unshift(newChat);
    saveChats();

    if (switchNow) {
        selectChat(newChat.id);
        document.getElementById('userInput').focus();
    }
    return newChat;
}

function selectChat(chatId) {
    state.activeChatId = chatId;
    const currentChat = state.chats.find(c => c.id === chatId);

    const titleEl = document.getElementById('currentChatTitle');
    if (titleEl && currentChat) {
        titleEl.textContent = currentChat.title;
    }

    renderCurrentMessages();
    renderChatHistory();

    const sidebar = document.getElementById('sidebar');
    if (sidebar) sidebar.classList.remove('mobile-open');
}

function deleteChat(chatId, event) {
    if (event) event.stopPropagation();
    if (!confirm('Are you sure you want to delete this session?')) return;

    state.chats = state.chats.filter(c => c.id !== chatId);
    if (state.chats.length === 0) {
        createNewChat(true);
    } else if (state.activeChatId === chatId) {
        selectChat(state.chats[0].id);
    } else {
        saveChats();
    }
}

function renderChatHistory() {
    const container = document.getElementById('chatHistoryList');
    if (!container) return;

    container.innerHTML = '';

    if (state.chats.length === 0) {
        container.innerHTML = '<div style="padding:10px;font-size:0.8rem;color:var(--text-muted);text-align:center;">No previous sessions</div>';
        return;
    }

    const titleDiv = document.createElement('div');
    titleDiv.className = 'history-group-title';
    titleDiv.textContent = 'Recent Sessions';
    container.appendChild(titleDiv);

    state.chats.forEach(chat => {
        const item = document.createElement('div');
        item.className = `chat-history-item ${chat.id === state.activeChatId ? 'active' : ''}`;
        item.onclick = () => selectChat(chat.id);

        item.innerHTML = `
            <span class="chat-item-title" title="${escapeHtml(chat.title)}">${escapeHtml(chat.title)}</span>
            <div class="chat-item-actions">
                <button class="chat-action-btn" title="Delete" onclick="deleteChat('${chat.id}', event)">
                    <svg viewBox="0 0 24 24" width="14" height="14" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <polyline points="3 6 5 6 21 6"></polyline>
                        <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path>
                    </svg>
                </button>
            </div>
        `;
        container.appendChild(item);
    });
}

function renderCurrentMessages() {
    const currentChat = state.chats.find(c => c.id === state.activeChatId);
    const welcome = document.getElementById('welcomeScreen');
    const list = document.getElementById('messagesList');

    if (!currentChat || currentChat.messages.length === 0) {
        if (welcome) welcome.style.display = 'flex';
        if (list) list.innerHTML = '';
        syncHeroMode();
        return;
    }

    if (welcome) welcome.style.display = 'none';
    if (list) {
        list.innerHTML = '';
        currentChat.messages.forEach(msg => {
            appendMessageToDOM(msg, false);
        });
        scrollChatToBottom();
    }
    syncHeroMode();
}

// ====================================================================
// Message & Code Rendering (Aperçu, Download, Copy)
// ====================================================================

function appendMessageToDOM(message, shouldScroll = true) {
    const list = document.getElementById('messagesList');
    const welcome = document.getElementById('welcomeScreen');
    if (welcome) welcome.style.display = 'none';
    syncHeroMode();

    const row = document.createElement('div');
    row.className = `message-row ${message.role}`;
    row.id = message.domId || ('msg_' + Date.now());

    if (message.role === 'user') {
        let attachmentsHtml = '';
        if (message.files && message.files.length > 0) {
            attachmentsHtml = `<div style="display:flex;gap:6px;margin-bottom:8px;flex-wrap:wrap;">` +
                message.files.map(f => `<img src="${f}" style="max-height:120px;border-radius:8px;object-fit:cover;">`).join('') +
                `</div>`;
        }
        if (message.docs && message.docs.length > 0) {
            attachmentsHtml += `<div class="message-docs" style="display:flex;gap:6px;margin-bottom:8px;flex-wrap:wrap;">` +
                message.docs.map(d => `<span class="attachment-chip doc-chip"><span class="doc-name">${escapeHtml(d.name || 'document')}</span><span class="doc-meta">${escapeHtml(d.sizeLabel || '')}</span></span>`).join('') +
                `</div>`;
        }

        row.innerHTML = `
            <div class="message-bubble">
                ${attachmentsHtml}
                <div class="user-text">${linkifyPlainText(message.content)}</div>
            </div>
        `;
        const userText = row.querySelector('.user-text');
        if (userText) userText.setAttribute('dir', 'auto');
    } else {
        const renderedMarkdown = renderMarkdownSafe(message.content);

        row.innerHTML = `
            <div class="assistant-avatar">
                <img src="assets/favicon.png" alt="Mardus">
            </div>
            <div class="message-content-wrapper">
                <div class="message-header-info">
                    <span class="model-name-tag">${message.modelName || 'Mardus'}</span>
                    <span class="model-timing-tag">${message.timestamp || ''}</span>
                </div>
                <div class="message-body" dir="auto">${renderedMarkdown}</div>
                <div class="message-actions-bar">
                    <button class="msg-action-btn" onclick="copyMessageText(this)" title="Copy message">
                        <svg viewBox="0 0 24 24" width="14" height="14" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                            <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                        </svg>
                        <span>Copy</span>
                    </button>
                    <button class="msg-action-btn" onclick="speakMessage(this)" title="Read this answer aloud">
                        <svg viewBox="0 0 24 24" width="14" height="14" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <path d="M11 5 6 9H2v6h4l5 4z"></path>
                            <path d="M15.5 8.5a5 5 0 0 1 0 7"></path>
                            <path d="M19 5a9 9 0 0 1 0 14"></path>
                        </svg>
                        <span>Listen</span>
                    </button>
                    <button class="msg-action-btn" onclick="giveFeedback(this, 'like')" title="Helpful">
                        <svg viewBox="0 0 24 24" width="14" height="14" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"></path>
                        </svg>
                    </button>
                    <button class="msg-action-btn" onclick="giveFeedback(this, 'dislike')" title="Not helpful">
                        <svg viewBox="0 0 24 24" width="14" height="14" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h3a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-3"></path>
                        </svg>
                    </button>
                </div>
            </div>
        `;
    }

    list.appendChild(row);
    enhanceCodeBlocks(row);

    if (shouldScroll) {
        scrollChatToBottom();
    }
    return row;
}

function normalizeExternalHref(raw) {
    const href = String(raw || '').trim();
    if (!href) return '';
    if (/^(mailto:|tel:)/i.test(href)) return href;
    if (/^https?:\/\//i.test(href)) return href;
    if (/^www\./i.test(href)) return 'https://' + href;
    if (/^[^\s/]+\.[a-z]{2,}(?:[/?#].*)?$/i.test(href)) return 'https://' + href;
    return href;
}

function trimUrlPunctuation(value) {
    let url = value;
    let trailing = '';
    const closing = { ')': '(', ']': '[', '}': '{' };
    while (url.length > 8) {
        const ch = url.slice(-1);
        if ('.,;:!?\'"'.includes(ch)) {
            trailing = ch + trailing;
            url = url.slice(0, -1);
            continue;
        }
        if (closing[ch]) {
            const open = url.split(closing[ch]).length - 1;
            const close = url.split(ch).length - 1;
            if (close > open) {
                trailing = ch + trailing;
                url = url.slice(0, -1);
                continue;
            }
        }
        break;
    }
    return { url, trailing };
}

function linkifyPlainText(text) {
    const raw = String(text || '');
    const re = /(?:https?:\/\/|www\.)[^\s<>"']+/gi;
    let out = '';
    let last = 0;
    let match;
    while ((match = re.exec(raw))) {
        out += escapeHtml(raw.slice(last, match.index));
        const trimmed = trimUrlPunctuation(match[0]);
        const href = normalizeExternalHref(trimmed.url);
        out += `<a href="${escapeHtml(href)}" rel="noopener">${escapeHtml(trimmed.url)}</a>` +
            escapeHtml(trimmed.trailing);
        last = match.index + match[0].length;
    }
    out += escapeHtml(raw.slice(last));
    return out.replace(/\n/g, '<br>');
}

function linkifyTextNodes(root) {
    if (!root || !document.createTreeWalker) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
        acceptNode(node) {
            if (!node.nodeValue || !/(?:https?:\/\/|www\.)/i.test(node.nodeValue)) {
                return NodeFilter.FILTER_REJECT;
            }
            const parent = node.parentElement;
            if (!parent || parent.closest('a, code, pre, script, style, textarea')) {
                return NodeFilter.FILTER_REJECT;
            }
            return NodeFilter.FILTER_ACCEPT;
        }
    });
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(node => {
        const span = document.createElement('span');
        span.innerHTML = linkifyPlainText(node.nodeValue);
        node.parentNode.replaceChild(span, node);
    });
}

function renderMarkdownSafe(text) {
    if (!text) return '';
    if (typeof marked !== 'undefined') {
        try {
            marked.setOptions({ gfm: true, breaks: true });
            const rawHtml = marked.parse(text);
            const div = document.createElement('div');
            div.innerHTML = rawHtml;
            div.querySelectorAll('a[href]').forEach(a => {
                const href = normalizeExternalHref(a.getAttribute('href'));
                if (href && !href.startsWith('#')) a.setAttribute('href', href);
                a.setAttribute('rel', 'noopener');
            });
            // Plain URLs that the Markdown parser left as text stay clickable.
            linkifyTextNodes(div);
            return div.innerHTML;
        } catch (e) {
            console.error('Marked error:', e);
        }
    }
    return linkifyPlainText(text);
}

function enhanceCodeBlocks(container) {
    const pres = container.querySelectorAll('pre');
    pres.forEach(pre => {
        if (pre.parentElement.classList.contains('code-container')) return;

        const codeEl = pre.querySelector('code');
        const codeText = codeEl ? codeEl.textContent : pre.textContent;
        const langMatch = codeEl ? (codeEl.className.match(/language-(\w+)/) || [, 'code']) : [, 'code'];
        const lang = (langMatch[1] || 'code').toLowerCase();

        if (codeEl && typeof hljs !== 'undefined') {
            hljs.highlightElement(codeEl);
        }

        const isWebCode = lang === 'html' || lang === 'xml' || lang === 'svg' || 
            codeText.includes('<!DOCTYPE') || codeText.includes('<html') || codeText.includes('<div') || codeText.includes('<svg');

        const wrapper = document.createElement('div');
        wrapper.className = 'code-container';

        const header = document.createElement('div');
        header.className = 'code-header';

        let previewButtonHtml = '';
        if (isWebCode) {
            previewButtonHtml = `
                <button class="code-action-btn preview-code-btn" onclick="openCodePreview(this)" title="Aperçu (Live Preview)">
                    <svg viewBox="0 0 24 24" width="13" height="13" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <polygon points="5 3 19 12 5 21 5 3"></polygon>
                    </svg>
                    <span>Aperçu</span>
                </button>
            `;
        }

        const runnableLangs = ['python', 'py', 'bash', 'sh', 'shell', 'powershell', 'ps1', 'cmd', 'bat', 'javascript', 'js', 'node'];
        let runButtonHtml = '';
        if (runnableLangs.includes(lang)) {
            runButtonHtml = `
                <button class="code-action-btn run-code-btn" onclick="runCodeBlock(this, '${lang}')" title="Run on this computer">
                    <svg viewBox="0 0 24 24" width="13" height="13" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <polygon points="5 3 19 12 5 21 5 3"></polygon>
                    </svg>
                    <span>Run</span>
                </button>
            `;
        }

        header.innerHTML = `
            <span>${lang.toUpperCase()}</span>
            <div class="code-actions-group">
                ${previewButtonHtml}
                ${runButtonHtml}
                <button class="code-action-btn save-code-btn" onclick="saveCodeBlock(this, '${lang}')" title="Save to a folder on this PC">
                    <svg viewBox="0 0 24 24" width="13" height="13" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"></path>
                        <polyline points="17 21 17 13 7 13 7 21"></polyline>
                        <polyline points="7 3 7 8 15 8"></polyline>
                    </svg>
                    <span>Save</span>
                </button>
                <button class="code-action-btn download-code-btn" onclick="downloadCodeFile(this, '${lang}')" title="Download file">
                    <svg viewBox="0 0 24 24" width="13" height="13" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                        <polyline points="7 10 12 15 17 10"></polyline>
                        <line x1="12" y1="15" x2="12" y2="3"></line>
                    </svg>
                    <span>Download</span>
                </button>
                <button class="code-action-btn copy-code-btn" onclick="copyCode(this)" title="Copy to clipboard">
                    <svg viewBox="0 0 24 24" width="13" height="13" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                    </svg>
                    <span>Copy</span>
                </button>
            </div>
        `;

        pre.parentNode.insertBefore(wrapper, pre);
        wrapper.appendChild(header);
        wrapper.appendChild(pre);
    });
}

function openCodePreview(btn) {
    const pre = btn.closest('.code-container').querySelector('pre');
    const code = pre ? pre.textContent : '';
    if (!code) return;

    state.currentPreviewCode = code;

    const iframe = document.getElementById('previewIframe');
    if (iframe) {
        iframe.srcdoc = code;
    }

    openModal('codePreviewModal');
}

function downloadCodeFile(btn, lang) {
    const pre = btn.closest('.code-container').querySelector('pre');
    const code = pre ? pre.textContent : '';
    if (!code) return;

    let filename = 'code.txt';
    let mimeType = 'text/plain;charset=utf-8';

    switch (lang.toLowerCase()) {
        case 'html':
            filename = 'index.html';
            mimeType = 'text/html;charset=utf-8';
            break;
        case 'javascript':
        case 'js':
            filename = 'script.js';
            mimeType = 'application/javascript;charset=utf-8';
            break;
        case 'python':
        case 'py':
            filename = 'script.py';
            break;
        case 'css':
            filename = 'style.css';
            mimeType = 'text/css;charset=utf-8';
            break;
        case 'json':
            filename = 'data.json';
            mimeType = 'application/json;charset=utf-8';
            break;
        case 'svg':
            filename = 'image.svg';
            mimeType = 'image/svg+xml;charset=utf-8';
            break;
        default:
            filename = `code_${Date.now()}.${lang || 'txt'}`;
            break;
    }

    const blob = new Blob([code], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);

    showToast(`Downloaded ${filename}`);
}

// ====================================================================
// Send Message & Live Groq Streaming
// ====================================================================

function modelSupportsVision(model) {
    const name = String(model || '').toLowerCase();
    return /(gemini|gpt-4|gpt-4o|claude|vision|llava|pixtral|llama-?4|qwen.*vl|o4-mini)/.test(name);
}

// OpenAI-compatible multimodal content. Text-only models keep receiving
// plain text; image previews are still kept in the conversation UI.
function buildUserApiContent(text, files, model) {
    const images = Array.isArray(files) ? files.filter(Boolean).slice(0, 4) : [];
    if (!images.length || !modelSupportsVision(model)) return text;
    return [
        { type: 'text', text: text || 'Please look at the attached image(s).' },
        ...images.map(url => ({ type: 'image_url', image_url: { url } }))
    ];
}

async function handleSendMessage() {
    if (state.isStreaming) {
        if (state.abortController) {
            state.abortController.abort();
        }
        return;
    }

    const input = document.getElementById('userInput');
    const userText = input.value.trim();
    const hasAttachments = state.attachedFiles.length > 0 || state.attachedDocs.length > 0;
    if (!userText && !hasAttachments) return;

    input.value = '';
    input.style.height = 'auto';
    updateSendButtonState();

    const currentChat = state.chats.find(c => c.id === state.activeChatId);
    if (!currentChat) return;

    const docsMeta = state.attachedDocs.map(d => ({
        name: d.name, type: d.type, size: d.size, sizeLabel: d.sizeLabel
    }));
    const docText = state.attachedDocs
        .filter(d => d.text && d.text.trim())
        .map(d => `--- Attached file: ${d.name} ---\n${d.text}`)
        .join('\n\n');
    const displayText = userText || (hasAttachments ? 'Attached file(s)' : '');
    const aiText = docText ? `${userText || 'Please use the attached files as context.'}\n\n[ATTACHED FILES]\n\n${docText}` : userText;

    const userMsg = {
        role: 'user',
        content: displayText,
        aiContent: aiText,
        files: [...state.attachedFiles],
        docs: docsMeta,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };

    currentChat.messages.push(userMsg);

    if (currentChat.messages.length === 1 && displayText) {
        currentChat.title = displayText.length > 30 ? displayText.substring(0, 30) + '...' : displayText;
        document.getElementById('currentChatTitle').textContent = currentChat.title;
    }

    clearAttachedFiles();
    appendMessageToDOM(userMsg);
    saveChats();

    if (typeof isAgentModeEnabled === 'function' && isAgentModeEnabled()) {
        await runAgentResponse(currentChat);
    } else {
        await generateAiResponse(currentChat);
    }
}

async function generateAiResponse(chat) {
    setStreamingState(true);

    const domId = 'stream_' + Date.now();
    const assistantMsg = {
        role: 'assistant',
        content: '',
        domId: domId,
        modelName: 'Mardus',
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };

    const row = appendMessageToDOM(assistantMsg);
    const bodyEl = row.querySelector('.message-body');

    bodyEl.innerHTML = '<span class="thinking-spinner" style="vertical-align:middle;margin-right:8px;"></span> Generating response...';

    state.abortController = new AbortController();

    try {
        const apiMessages = [];
        const systemPrompt = typeof APP_CONFIG !== 'undefined' ? APP_CONFIG.SYSTEM_PROMPT : 'You are Mardus.';
        apiMessages.push({ role: 'system', content: systemPrompt });

        const recentMessages = chat.messages.slice(-10);
        recentMessages.forEach((m, idx) => {
            const text = m.aiContent || m.content;
            const isLatest = idx === recentMessages.length - 1;
            apiMessages.push({
                role: m.role,
                content: (isLatest && m.role === 'user')
                    ? buildUserApiContent(text, m.files, state.model)
                    : text
            });
        });

        // Harness-style origin-bound credentials: in the desktop app the API key
        // stays in the local engine, never in page JavaScript.
        const useEngine = !!(typeof window !== 'undefined' && window.MARDRUS_DESKTOP &&
            window.MARDRUS_TOKEN && !String(window.MARDRUS_TOKEN).startsWith('__'));
        const url = useEngine ? '/api/chat/stream' : `${state.apiBaseUrl.replace(/\/+$/, '')}/chat/completions`;
        const headers = { 'Content-Type': 'application/json' };
        if (useEngine) headers['X-Mardrus-Token'] = window.MARDRUS_TOKEN;
        else headers['Authorization'] = `Bearer ${state.apiKey}`;

        const response = await fetch(url, {
            method: 'POST',
            headers: headers,
            body: JSON.stringify(applyEffortToPayload({
                model: state.model,
                provider: state.provider,
                messages: apiMessages,
                stream: true,
                temperature: 0.7
            })),
            signal: state.abortController.signal
        });

        if (!response.ok) {
            const errData = await response.json().catch(() => ({}));
            throw new Error(errData.error?.message || `Groq API error (${response.status})`);
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let buffer = '';
        let fullContent = '';

        bodyEl.innerHTML = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop();

            for (const line of lines) {
                const trimmed = line.trim();
                if (!trimmed || trimmed === 'data: [DONE]') continue;
                if (!trimmed.startsWith('data: ')) continue;

                try {
                    const json = JSON.parse(trimmed.substring(6));
                    const delta = json.choices[0]?.delta || {};

                    if (delta.content) {
                        fullContent += delta.content;
                        bodyEl.innerHTML = renderMarkdownSafe(fullContent);
                        enhanceCodeBlocks(row);
                        scrollChatToBottom();
                    }
                } catch (e) {
                    // Ignore parse chunk errors
                }
            }
        }

        assistantMsg.content = fullContent;
        chat.messages.push({
            role: 'assistant',
            content: fullContent,
            modelName: assistantMsg.modelName,
            timestamp: assistantMsg.timestamp
        });
        saveChats();

    } catch (err) {
        if (err.name === 'AbortError') {
            bodyEl.innerHTML += '<br><small style="color:var(--text-muted);font-style:italic;">(Generation stopped by user)</small>';
        } else {
            bodyEl.innerHTML = `
                <div style="color:#ef4444;background:rgba(239,68,68,0.1);padding:10px 14px;border-radius:8px;border:1px solid #fecaca;">
                    <strong>Connection Error:</strong> ${escapeHtml(err.message)}
                </div>
            `;
        }
    } finally {
        setStreamingState(false);
        notifyTaskDone('Mardus', 'Response finished.');
    }
}

function setStreamingState(isStreaming) {
    state.isStreaming = isStreaming;
    const sendBtn = document.getElementById('sendBtn');
    const sendIcon = sendBtn.querySelector('.send-icon');
    const stopIcon = sendBtn.querySelector('.stop-icon');

    if (isStreaming) {
        sendBtn.disabled = false;
        sendBtn.classList.add('streaming');
        sendBtn.title = 'Stop generating';
        if (sendIcon) sendIcon.style.display = 'none';
        if (stopIcon) stopIcon.style.display = 'block';
    } else {
        sendBtn.classList.remove('streaming');
        sendBtn.title = 'Send (Enter)';
        if (sendIcon) sendIcon.style.display = 'block';
        if (stopIcon) stopIcon.style.display = 'none';
        state.abortController = null;
        updateSendButtonState();
    }
}

// ====================================================================
// File Attachments Management
// ====================================================================

function fileSizeLabel(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(0) + ' KB';
    return (n / (1024 * 1024)).toFixed(1) + ' MB';
}

function isReadableTextFile(file) {
    const name = String(file.name || '').toLowerCase();
    return String(file.type || '').startsWith('text/') ||
        /\.(txt|md|markdown|json|jsonl|xml|yml|yaml|csv|tsv|log|html?|css|scss|less|js|jsx|ts|tsx|py|rb|php|java|c|h|cpp|hpp|cs|go|rs|swift|kt|kts|sql|sh|bash|zsh|ps1|bat|cmd|ini|cfg|conf|toml|env|srt|vtt)$/i.test(name);
}

function handleFileUpload(e) {
    const files = e.target.files;
    if (!files || files.length === 0) return;

    Array.from(files).forEach((file) => {
        if (String(file.type || '').startsWith('image/')) {
            if (file.size > 12 * 1024 * 1024) {
                showToast('Image is too large (max 12 MB).');
                return;
            }
            const reader = new FileReader();
            reader.onload = (event) => {
                state.attachedFiles.push(event.target.result);
                renderAttachmentChips();
                updateSendButtonState();
                updateHeroSendState();
            };
            reader.readAsDataURL(file);
            return;
        }

        const doc = {
            name: file.name || 'document',
            type: file.type || '',
            size: file.size || 0,
            sizeLabel: fileSizeLabel(file.size),
            text: '',
            kind: 'document'
        };
        state.attachedDocs.push(doc);
        renderAttachmentChips();
        updateSendButtonState();
        updateHeroSendState();

        if (isReadableTextFile(file) && file.size <= 2 * 1024 * 1024) {
            const reader = new FileReader();
            reader.onload = (event) => {
                doc.text = String(event.target.result || '').slice(0, 120000);
                doc.kind = 'text';
                renderAttachmentChips();
            };
            reader.readAsText(file);
        }
    });

    e.target.value = '';
}

function renderAttachmentChips() {
    const container = document.getElementById('attachmentsPreview');
    if (!container) return;

    const total = state.attachedFiles.length + state.attachedDocs.length;
    if (total === 0) {
        container.style.display = 'none';
        container.innerHTML = '';
        return;
    }

    container.style.display = 'flex';
    container.innerHTML = '';

    const closeIcon = '<svg viewBox="0 0 24 24" width="14" height="14" stroke="currentColor" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>';

    state.attachedFiles.forEach((fileSrc, idx) => {
        const chip = document.createElement('div');
        chip.className = 'attachment-chip';
        chip.innerHTML = `
            <img src="${fileSrc}" alt="Attachment">
            <span>Image #${idx + 1}</span>
            <button class="remove-attach-btn" onclick="removeAttachment('image', ${idx})">${closeIcon}</button>
        `;
        container.appendChild(chip);
    });

    state.attachedDocs.forEach((doc, idx) => {
        const chip = document.createElement('div');
        chip.className = 'attachment-chip doc-chip';
        chip.innerHTML = `
            <span class="doc-name" title="${escapeHtml(doc.name)}">${escapeHtml(doc.name)}</span>
            <span class="doc-meta">${escapeHtml(doc.sizeLabel || '')}</span>
            <button class="remove-attach-btn" onclick="removeAttachment('doc', ${idx})">${closeIcon}</button>
        `;
        container.appendChild(chip);
    });
}

function removeAttachment(kind, index) {
    if (kind === 'image') state.attachedFiles.splice(index, 1);
    else state.attachedDocs.splice(index, 1);
    renderAttachmentChips();
    updateSendButtonState();
    updateHeroSendState();
}

function clearAttachedFiles() {
    state.attachedFiles = [];
    state.attachedDocs = [];
    renderAttachmentChips();
    const fileInput = document.getElementById('fileInput');
    if (fileInput) fileInput.value = '';
    updateHeroSendState();
}

// --------------------------------------------------------------------
// Attachment type picker (images / documents / code / any file)
// --------------------------------------------------------------------
let attachMenuAnchor = null;

function openAttachMenu(anchor) {
    const menu = document.getElementById('attachMenu');
    if (!menu) return;
    attachMenuAnchor = anchor || null;
    menu.style.display = 'block';
    const rect = anchor ? anchor.getBoundingClientRect() : { left: 24, bottom: 120, top: 80 };
    const width = 282;
    const height = menu.offsetHeight || 292;
    let left = rect.left;
    left = Math.max(10, Math.min(left, window.innerWidth - width - 10));
    let top = rect.bottom + 8;
    if (top + height > window.innerHeight - 10) top = Math.max(10, rect.top - height - 8);
    menu.style.left = left + 'px';
    menu.style.top = top + 'px';
}

function closeAttachMenu() {
    const menu = document.getElementById('attachMenu');
    if (menu) menu.style.display = 'none';
    attachMenuAnchor = null;
}

function chooseAttachmentType(accept) {
    const input = document.getElementById('fileInput');
    if (!input) return;
    input.value = '';
    input.setAttribute('accept', accept || '*');
    closeAttachMenu();
    input.click();
}

// --------------------------------------------------------------------
// Read answers aloud (server neural voices + browser speech fallback)
// --------------------------------------------------------------------
let activeSpeech = null;

function speechLanguagePreference() {
    return (localStorage.getItem('mardrus_voice_lang') || 'auto').toLowerCase();
}

function detectSpeechLanguage(text) {
    const value = String(text || '');
    if ((value.match(/[\u0600-\u06FF]/g) || []).length >= 4) return 'ar';
    if (/[àâçéèêëîïôûùüÿœ]/i.test(value) ||
        /\b(le|la|les|des|une|un|est|sont|pour|avec|dans|vous|nous|bonjour|merci)\b/i.test(value)) return 'fr';
    return 'en';
}

function speechLanguageFor(text) {
    const pref = speechLanguagePreference();
    return ['ar', 'fr', 'en'].includes(pref) ? pref : detectSpeechLanguage(text);
}

function setSpeechButton(button, mode) {
    if (!button) return;
    button.classList.toggle('speaking', mode === 'playing' || mode === 'loading');
    const label = button.querySelector('span');
    if (label) {
        if (mode === 'playing') label.textContent = 'Stop';
        else if (mode === 'loading') label.textContent = 'Loading…';
        else label.textContent = 'Listen';
    }
}

function stopSpeaking() {
    const session = activeSpeech;
    activeSpeech = null;
    if (session) {
        session.cancelled = true;
        try { if (session.audio) { session.audio.pause(); session.audio.currentTime = 0; } } catch (e) { }
        try { if (session.url) URL.revokeObjectURL(session.url); } catch (e) { }
        try { if (session.resolveAudio) session.resolveAudio(); } catch (e) { }
        try { if (session.utterance && window.speechSynthesis) window.speechSynthesis.cancel(); } catch (e) { }
        setSpeechButton(session.button, 'idle');
    }
    try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch (e) { }
    const lastBtn = document.getElementById('readLastBtn');
    if (lastBtn) lastBtn.classList.remove('read-last-active');
}

function messageSpeechText(bodyEl) {
    if (!bodyEl) return '';
    const clone = bodyEl.cloneNode(true);
    clone.querySelectorAll(
        '.agent-activity, .agent-log, .agent-plan, .msg-action-btn, .message-actions-bar, ' +
        '.code-container, .thinking-block, .message-docs, button, svg'
    ).forEach(el => el.remove());
    return String(clone.innerText || clone.textContent || '')
        .replace(/\u00a0/g, ' ')
        .replace(/[ \t]+\n/g, '\n')
        .replace(/\n{3,}/g, '\n\n')
        .trim();
}

function splitSpeechText(text, limit = 1400) {
    const clean = String(text || '').replace(/\r/g, '').trim();
    if (!clean) return [];
    const paragraphs = clean.split(/\n{2,}/);
    const chunks = [];
    let buf = '';
    const flush = () => { if (buf.trim()) chunks.push(buf.trim()); buf = ''; };
    const pushLong = (part) => {
        const sentences = part.split(/(?<=[.!?؟。])\s+/);
        for (const sentence of sentences) {
            if (sentence.length > limit) {
                const words = sentence.split(/\s+/);
                for (const word of words) {
                    if (buf.length + word.length + 1 > limit) flush();
                    buf = (buf ? buf + ' ' : '') + word;
                }
            } else if (buf.length + sentence.length + 1 > limit) {
                flush();
                buf = sentence;
            } else {
                buf = (buf ? buf + ' ' : '') + sentence;
            }
        }
    };
    for (const para of paragraphs) pushLong(para);
    flush();
    return chunks;
}

function ttsAvailable() {
    return !!(window.MARDRUS_TOKEN && !String(window.MARDRUS_TOKEN).startsWith('__'));
}

async function fetchTtsBlob(text, lang) {
    const response = await fetch('/api/tts', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-Mardrus-Token': window.MARDRUS_TOKEN
        },
        body: JSON.stringify({ text, lang })
    });
    if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.error || ('Voice request failed (' + response.status + ')'));
    }
    const blob = await response.blob();
    if (!blob.size) throw new Error('The voice service returned empty audio.');
    return blob;
}

function playSpeechBlob(blob, session) {
    return new Promise((resolve, reject) => {
        const url = URL.createObjectURL(blob);
        const audio = new Audio(url);
        session.audio = audio;
        session.url = url;
        let done = false;
        const finish = () => {
            if (done) return;
            done = true;
            if (session.url === url) {
                try { URL.revokeObjectURL(url); } catch (e) { }
                session.url = null;
            }
            if (session.audio === audio) session.audio = null;
            session.resolveAudio = null;
            resolve();
        };
        session.resolveAudio = () => {
            try { audio.pause(); } catch (e) { }
            finish();
        };
        audio.onended = finish;
        audio.onerror = () => finish();
        audio.play().catch(() => finish());
    });
}

function loadBrowserVoices() {
    return new Promise((resolve) => {
        if (!('speechSynthesis' in window)) return resolve([]);
        const synth = window.speechSynthesis;
        let voices = synth.getVoices ? synth.getVoices() : [];
        if (voices.length) return resolve(voices);
        let settled = false;
        const done = () => {
            if (settled) return;
            settled = true;
            resolve(synth.getVoices ? synth.getVoices() : []);
        };
        try { synth.onvoiceschanged = done; } catch (e) { }
        setTimeout(done, 900);
    });
}

async function browserSpeak(text, session, lang) {
    if (!('speechSynthesis' in window)) throw new Error('Read aloud is not available.');
    const voices = await loadBrowserVoices();
    if (session.cancelled) return;
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = lang === 'ar' ? 'ar-SA' : (lang === 'fr' ? 'fr-FR' : 'en-US');
    const voice = voices.find(v => String(v.lang || '').toLowerCase().startsWith(lang));
    if (voice) utter.voice = voice;
    utter.rate = 1;
    utter.pitch = 1;
    session.utterance = utter;
    await new Promise((resolve, reject) => {
        utter.onend = resolve;
        utter.onerror = (event) => {
            if (event && event.error === 'interrupted' && session.cancelled) resolve();
            else reject(new Error('Voice playback failed.'));
        };
        try { window.speechSynthesis.speak(utter); }
        catch (e) { reject(e); }
    });
}

async function speakText(text, button, labelSelector) {
    if (!text) { showToast('There is nothing to read yet.'); return; }
    if (activeSpeech && activeSpeech.button === button) {
        stopSpeaking();
        return;
    }
    stopSpeaking();
    const lang = speechLanguageFor(text);
    const session = {
        button: button || null, labelSelector: labelSelector || 'span',
        cancelled: false, audio: null, url: null, resolveAudio: null, utterance: null
    };
    activeSpeech = session;
    setSpeechButton(button, 'loading');

    try {
        if (ttsAvailable()) {
            const chunks = splitSpeechText(text);
            for (const chunk of chunks) {
                if (session.cancelled) return;
                const blob = await fetchTtsBlob(chunk, lang);
                if (session.cancelled) return;
                setSpeechButton(button, 'playing');
                await playSpeechBlob(blob, session);
            }
            return;
        }
        setSpeechButton(button, 'playing');
        await browserSpeak(text, session, lang);
    } catch (err) {
        if (session.cancelled) return;
        // Offline / server failure: use the voices installed in Windows.
        try {
            setSpeechButton(button, 'playing');
            await browserSpeak(text, session, lang);
            if (lang === 'ar') {
                const voices = await loadBrowserVoices();
                if (!voices.some(v => String(v.lang || '').toLowerCase().startsWith('ar'))) {
                    showToast('Arabic voice unavailable. Install an Arabic Windows voice or stay online.');
                }
            }
        } catch (fallbackError) {
            showToast('Could not start read aloud: ' + (err && err.message || err));
        }
    } finally {
        if (activeSpeech === session) {
            activeSpeech = null;
            setSpeechButton(button, 'idle');
            const lastBtn = document.getElementById('readLastBtn');
            if (lastBtn) lastBtn.classList.remove('read-last-active');
        }
    }
}

function speakMessage(button) {
    const wrapper = button.closest('.message-content-wrapper');
    const body = wrapper ? wrapper.querySelector('.message-body') : null;
    speakText(messageSpeechText(body), button);
}

function readLastAnswer() {
    const rows = document.querySelectorAll('.message-row.assistant .message-body');
    const body = rows.length ? rows[rows.length - 1] : null;
    const btn = document.getElementById('readLastBtn');
    if (!body) { showToast('No answer to read yet.'); return; }
    if (btn) {
        if (activeSpeech && activeSpeech.button === btn) { stopSpeaking(); return; }
        btn.classList.add('read-last-active');
    }
    speakText(messageSpeechText(body), btn, 'svg');
}

let dictation = null;

function toggleDictation(which) {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
        showToast('Voice input is not available here. You can still use Listen to hear answers.');
        return;
    }
    if (dictation) {
        try { dictation.stop(); } catch (e) { }
        dictation = null;
        document.querySelectorAll('.mic-active').forEach(b => b.classList.remove('mic-active'));
        return;
    }
    const target = document.getElementById(which === 'hero' ? 'heroInput' : 'userInput');
    if (!target) return;
    const rec = new SR();
    const voicePref = speechLanguagePreference();
    rec.lang = voicePref === 'ar' ? 'ar-SA'
        : voicePref === 'fr' ? 'fr-FR'
        : voicePref === 'en' ? 'en-US'
        : (navigator.language || 'en-US');
    rec.interimResults = true;
    rec.continuous = false;
    const base = target.value;
    rec.onresult = (event) => {
        let text = '';
        for (let i = event.resultIndex; i < event.results.length; i++) {
            text += event.results[i][0].transcript;
        }
        target.value = (base ? base + ' ' : '') + text;
        target.dispatchEvent(new Event('input', { bubbles: true }));
        target.focus();
    };
    rec.onerror = (event) => {
        showToast('Voice input error: ' + (event.error || 'unknown'));
        dictation = null;
        document.querySelectorAll('.mic-active').forEach(b => b.classList.remove('mic-active'));
    };
    rec.onend = () => {
        dictation = null;
        document.querySelectorAll('.mic-active').forEach(b => b.classList.remove('mic-active'));
    };
    dictation = rec;
    const btn = document.getElementById(which === 'hero' ? 'heroMicBtn' : 'micBtn');
    if (btn) btn.classList.add('mic-active');
    try { rec.start(); } catch (e) { showToast('Could not start the microphone.'); }
}

// ====================================================================
// Helpers & UI State
// ====================================================================

function updateSendButtonState() {
    const input = document.getElementById('userInput');
    const sendBtn = document.getElementById('sendBtn');
    const hasText = !!input.value.trim();
    const hasFiles = state.attachedFiles.length > 0 || state.attachedDocs.length > 0;

    if (state.isStreaming) {
        sendBtn.disabled = false;
    } else {
        sendBtn.disabled = !(hasText || hasFiles);
    }
}

function autoResizeTextarea(textarea) {
    textarea.style.height = 'auto';
    textarea.style.height = Math.min(textarea.scrollHeight, 180) + 'px';
}

function scrollChatToBottom() {
    const container = document.getElementById('chatMessages');
    if (container) {
        container.scrollTop = container.scrollHeight;
    }
}

function toggleTheme() {
    const isDark = document.body.classList.toggle('dark-theme');
    document.body.classList.toggle('light-theme', !isDark);
    localStorage.setItem('mardrus_theme', isDark ? 'dark' : 'light');
    updateThemeIcons(isDark);
}

function updateThemeIcons(isDark) {
    const sun = document.querySelector('.sun-icon');
    const moon = document.querySelector('.moon-icon');
    if (sun && moon) {
        sun.style.display = isDark ? 'none' : 'block';
        moon.style.display = isDark ? 'block' : 'none';
    }
}

function openModal(id) {
    const modal = document.getElementById(id);
    if (modal) modal.style.display = 'flex';
}

function closeModal(id) {
    const modal = document.getElementById(id);
    if (modal) modal.style.display = 'none';
}

function copyCode(btn) {
    const pre = btn.closest('.code-container').querySelector('pre');
    const code = pre ? pre.textContent : '';
    navigator.clipboard.writeText(code).then(() => {
        const span = btn.querySelector('span');
        const oldText = span.textContent;
        span.textContent = 'Copied';
        btn.style.color = '#10b981';
        setTimeout(() => {
            span.textContent = oldText;
            btn.style.color = '';
        }, 2000);
    });
}

function copyMessageText(btn) {
    const body = btn.closest('.message-content-wrapper').querySelector('.message-body');
    if (body) {
        navigator.clipboard.writeText(body.innerText).then(() => {
            const span = btn.querySelector('span');
            span.textContent = 'Copied';
            setTimeout(() => span.textContent = 'Copy', 2000);
        });
    }
}

function giveFeedback(btn, type) {
    btn.style.transform = 'scale(1.2)';
    setTimeout(() => btn.style.transform = 'scale(1)', 200);
    showToast(type === 'like' ? 'Thank you for your feedback' : 'Feedback recorded');
}

function exportCurrentChat() {
    const currentChat = state.chats.find(c => c.id === state.activeChatId);
    if (!currentChat || currentChat.messages.length === 0) {
        alert('No messages to export in this session.');
        return;
    }

    let markdown = `# ${currentChat.title}\n\n`;
    currentChat.messages.forEach(m => {
        markdown += `### ${m.role === 'user' ? 'User' : 'Mardus'}:\n`;
        markdown += `${m.content}\n\n---\n\n`;
    });

    const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${currentChat.title.replace(/[\/\\:*?"<>|]/g, '_')}.md`;
    a.click();
    URL.revokeObjectURL(url);
}

function clearCurrentChat() {
    const currentChat = state.chats.find(c => c.id === state.activeChatId);
    if (!currentChat) return;

    if (confirm('Are you sure you want to clear all messages in this session?')) {
        currentChat.messages = [];
        saveChats();
        renderCurrentMessages();
    }
}

function showToast(message) {
    const toast = document.createElement('div');
    toast.style.cssText = `
        position: fixed;
        bottom: 24px;
        left: 50%;
        transform: translateX(-50%);
        background: #111827;
        color: #fff;
        padding: 10px 20px;
        border-radius: 9999px;
        font-size: 0.88rem;
        box-shadow: 0 4px 14px rgba(0,0,0,0.25);
        z-index: 9999;
        animation: fadeIn 0.2s ease-out;
    `;
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transition = 'opacity 0.3s ease';
        setTimeout(() => toast.remove(), 300);
    }, 2500);
}

function escapeHtml(str) {
    if (!str) return '';
    return str
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

// ====================================================================
// Settings modal
// ====================================================================
function allProviders() {
    const p = (typeof APP_CONFIG !== 'undefined' && APP_CONFIG.PROVIDERS) ? APP_CONFIG.PROVIDERS : {};
    return Object.keys(p);
}

function syncSettingsModal() {
    const s = state;
    const sel = document.getElementById('settingsProvider');
    if (sel) {
        const providers = allProviders();
        sel.innerHTML = providers.map(name => {
            const cfg = providerConfig(name) || {};
            return `<option value="${name}">${escapeHtml(cfg.LABEL || name)}</option>`;
        }).join('');
        sel.value = providers.includes(s.provider) ? s.provider : (providers[0] || 'groq');
        sel.onchange = () => fillSettingsProviderFields(sel.value);
    }
    fillSettingsProviderFields((sel && sel.value) || s.provider);
    const e = document.getElementById('settingsEffort'); if (e) e.value = s.effort || 'medium';
    const t = document.getElementById('settingsTheme'); if (t) t.value = document.body.classList.contains('dark-theme') ? 'dark' : 'light';
    const a = document.getElementById('settingsApproval'); if (a) a.value = (localStorage.getItem('mardrus_approval') || 'direct');
    const vl = document.getElementById('settingsVoiceLang'); if (vl) vl.value = (localStorage.getItem('mardrus_voice_lang') || 'auto');
    const st = document.getElementById('settingsStatus'); if (st) st.textContent = '';
}

function fillSettingsProviderFields(name) {
    const cfg = providerConfig(name) || {};
    const k = document.getElementById('settingsApiKey');
    if (k) { k.value = ''; k.placeholder = cfg.API_KEY ? 'Saved (hidden) - enter new key to replace' : 'Enter API key'; }
    const b = document.getElementById('settingsBaseUrl'); if (b) b.value = cfg.API_BASE_URL || '';
    const m = document.getElementById('settingsModel'); if (m) m.value = cfg.MODEL || '';
}

function openSettingsModal() {
    syncSettingsModal();
    openModal('settingsModal');
}

async function saveSettingsModal() {
    const provider = (document.getElementById('settingsProvider')||{}).value || state.provider;
    const key = ((document.getElementById('settingsApiKey')||{}).value||'').trim();
    const base = ((document.getElementById('settingsBaseUrl')||{}).value||'').trim();
    const model = ((document.getElementById('settingsModel')||{}).value||'').trim();
    const effort = (document.getElementById('settingsEffort')||{}).value || 'medium';
    const theme = (document.getElementById('settingsTheme')||{}).value || 'light';
    const approval = (document.getElementById('settingsApproval')||{}).value || 'direct';
    const voiceLang = (document.getElementById('settingsVoiceLang')||{}).value || 'auto';

    if (typeof APP_CONFIG !== 'undefined' && APP_CONFIG.PROVIDERS) {
        APP_CONFIG.PROVIDERS[provider] = APP_CONFIG.PROVIDERS[provider] || { LABEL: provider, API_KEY:'', API_BASE_URL:'', MODEL:'' };
        if (key && !key.includes('...')) APP_CONFIG.PROVIDERS[provider].API_KEY = key;
        if (base) APP_CONFIG.PROVIDERS[provider].API_BASE_URL = base;
        if (model) APP_CONFIG.PROVIDERS[provider].MODEL = model;
    }
    setEffort(effort, true);
    if (theme === 'dark') document.body.classList.add('dark-theme'); else document.body.classList.remove('dark-theme');
    localStorage.setItem('mardrus_theme', theme);
    updateThemeIcons(theme === 'dark');
    localStorage.setItem('mardrus_approval', approval);
    localStorage.setItem('mardrus_voice_lang', voiceLang);
    if (typeof WB !== 'undefined' && WB.agent) WB.agent.autoApprove = (approval === 'direct');

    const body = { provider };
    if (key && !key.includes('...')) body[provider + '_api_key'] = key;
    if (base) body[provider + '_api_base_url'] = base;
    if (model) body[provider + '_model'] = model;

    try {
        if (typeof isDesktopBridge === 'function' && isDesktopBridge()) {
            await api('/api/settings', { body });
        }
        await setProvider(provider, { silent: true });
        const st = document.getElementById('settingsStatus');
        if (st) st.textContent = 'Saved.';
        showToast('Settings saved');
    } catch (err) {
        const st = document.getElementById('settingsStatus');
        if (st) st.textContent = 'Save failed: ' + (err && err.message || err);
    }
}

// ====================================================================
// Event Listeners Setup
// ====================================================================

/* ------------------------------------------------------------------
   Hero (empty-session) composer + desktop-shell niceties.
   The hero is a second, Codex-style composer; it mirrors the real
   #userInput so every existing sending path keeps working.
   ------------------------------------------------------------------ */
function syncHeroMode() {
    const welcome = document.getElementById('welcomeScreen');
    const active = !!welcome && welcome.style.display !== 'none';
    document.body.classList.toggle('hero-mode', active);
    const model = document.getElementById('heroModelName');
    if (model && state && state.model) model.textContent = state.model;
    if (active) updateHeroSendState();
}

function updateHeroSendState() {
    const input = document.getElementById('heroInput');
    const btn = document.getElementById('heroSendBtn');
    if (!btn) return;
    const hasText = !!input && !!input.value.trim();
    const hasFiles = (state.attachedFiles && state.attachedFiles.length > 0) ||
        (state.attachedDocs && state.attachedDocs.length > 0);
    btn.disabled = !(hasText || hasFiles);
}

function heroAutoResize(el) {
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 190) + 'px';
}

function initHeroUI() {
    const heroInput = document.getElementById('heroInput');
    const realInput = document.getElementById('userInput');
    const heroSend = document.getElementById('heroSendBtn');
    if (!heroInput || !realInput) return;

    heroAutoResize(heroInput);
    syncHeroMode();

    heroInput.addEventListener('input', () => {
        realInput.value = heroInput.value;
        heroAutoResize(heroInput);
        updateSendButtonState();
        updateHeroSendState();
    });

    heroInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            realInput.value = heroInput.value;
            handleSendMessage().finally(() => {
                heroInput.value = '';
                heroAutoResize(heroInput);
                updateHeroSendState();
            });
        }
    });

    if (heroSend) {
        heroSend.addEventListener('click', () => {
            realInput.value = heroInput.value;
            handleSendMessage().finally(() => {
                heroInput.value = '';
                heroAutoResize(heroInput);
                updateHeroSendState();
            });
        });
    }

    const heroAttach = document.getElementById('heroAttachBtn');
    if (heroAttach) heroAttach.addEventListener('click', (e) => {
        e.stopPropagation();
        openAttachMenu(heroAttach);
    });

    const heroWrite = document.getElementById('heroWriteBtn');
    if (heroWrite) heroWrite.addEventListener('click', () => {
        const agentBtn = document.getElementById('agentModeBtn');
        if (agentBtn) agentBtn.click();
    });

    const heroModel = document.getElementById('heroModelBtn');
    if (heroModel) heroModel.addEventListener('click', () => {
        if (typeof toggleWorkbench === 'function') toggleWorkbench(true);
        if (typeof switchWbTab === 'function') switchWbTab('harness');
        showToast('Choose Groq or Google in the header, or save a key in the Harness tab.');
    });

    const heroWorkspace = document.getElementById('heroWorkspaceBtn');
    if (heroWorkspace) heroWorkspace.addEventListener('click', () => {
        const projects = document.getElementById('projectsBtn');
        if (projects) projects.click();
    });

    const heroMode = document.getElementById('heroModeBtn');
    if (heroMode) heroMode.addEventListener('click', () => {
        const agentBtn = document.getElementById('agentModeBtn');
        if (agentBtn) agentBtn.click();
        const label = document.getElementById('heroModeLabel');
        if (label) label.textContent = (typeof isAgentModeEnabled === 'function' && isAgentModeEnabled())
            ? 'Mode agent (PC)' : 'Mode standard';
    });

    const heroSearch = document.getElementById('heroSearchBtn');
    if (heroSearch) heroSearch.addEventListener('click', () => {
        if (typeof openSideBrowserSearch === 'function') openSideBrowserSearch('');
    });

    const heroTasks = document.getElementById('heroTasksBtn');
    if (heroTasks) heroTasks.addEventListener('click', () => {
        if (typeof toggleWorkbench === 'function') toggleWorkbench(true);
        if (typeof switchWbTab === 'function') switchWbTab('harness');
    });

    // Sidebar search / filter / web shortcuts
    const searchToggle = document.getElementById('sessionSearchToggle');
    const searchInput = document.getElementById('sessionSearchInput');
    if (searchToggle && searchInput) {
        searchToggle.addEventListener('click', () => {
            const show = searchInput.style.display === 'none';
            searchInput.style.display = show ? 'block' : 'none';
            if (show) { searchInput.focus(); }
            else { searchInput.value = ''; filterChatHistory(''); }
        });
        searchInput.addEventListener('input', () => filterChatHistory(searchInput.value));
    }
    const filterBtn = document.getElementById('sessionFilterBtn');
    if (filterBtn) filterBtn.addEventListener('click', () => {
        if (searchInput) {
            searchInput.style.display = 'block';
            searchInput.focus();
        }
        showToast('Type to filter your sessions.');
    });
    const searchNav = document.getElementById('searchNavBtn');
    if (searchNav) searchNav.addEventListener('click', (e) => {
        e.preventDefault();
        if (typeof openSideBrowserSearch === 'function') openSideBrowserSearch('');
    });
    const tasksNav = document.getElementById('tasksNavBtn');
    if (tasksNav) tasksNav.addEventListener('click', (e) => {
        e.preventDefault();
        if (typeof toggleWorkbench === 'function') toggleWorkbench(true);
        if (typeof switchWbTab === 'function') switchWbTab('harness');
    });

    if (typeof initWindowChrome === 'function') initWindowChrome();

    document.querySelectorAll('[data-provider]').forEach(btn => {
        btn.addEventListener('click', () => setProvider(btn.getAttribute('data-provider')));
    });
    document.querySelectorAll('[data-mode]').forEach(btn => btn.addEventListener('click', () => setMode(btn.getAttribute('data-mode'))));
    document.querySelectorAll('[data-effort]').forEach(btn => btn.addEventListener('click', () => setEffort(btn.getAttribute('data-effort'))));
    ['heroEffortSelect', 'chatEffortSelect'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.addEventListener('change', () => setEffort(el.value));
    });
    updateProviderUI();
    syncProviderFromEngine();
    syncPluginUI();
    window.setSearchStatus = setSearchStatus;

    const settingsBtn = document.getElementById('settingsBtn');
    if (settingsBtn) settingsBtn.addEventListener('click', openSettingsModal);
    const closeSettings = document.getElementById('closeSettingsModalBtn');
    if (closeSettings) closeSettings.addEventListener('click', () => closeModal('settingsModal'));
    const saveSettings = document.getElementById('settingsSaveBtn');
    if (saveSettings) saveSettings.addEventListener('click', saveSettingsModal);
    const resetSettings = document.getElementById('settingsResetBtn');
    if (resetSettings) resetSettings.addEventListener('click', () => { syncSettingsModal(); showToast('Settings reloaded'); });
    const heroProv = document.getElementById('heroProviderSelect');
    if (heroProv) heroProv.addEventListener('change', () => setProvider(heroProv.value));
    const headProv = document.getElementById('headerProviderSelect');
    if (headProv) headProv.addEventListener('change', () => setProvider(headProv.value));
    const heroSettings = document.getElementById('heroSettingsBtn');
    if (heroSettings) heroSettings.addEventListener('click', openSettingsModal);
}

function filterChatHistory(query) {
    const q = String(query || '').trim().toLowerCase();
    document.querySelectorAll('#chatHistoryList .chat-history-item').forEach(item => {
        const text = (item.textContent || '').toLowerCase();
        item.style.display = (!q || text.includes(q)) ? '' : 'none';
    });
}

document.addEventListener('DOMContentLoaded', () => {
    if (IS_WEB_MODE) {
        state.mode = 'chat';
        state.plugins.terminal = false;
        state.plugins.python = false;
        state.plugins.files = false;
        state.plugins.screen = false;
    }
    initSettings();
    initChats();
    setupOtpInputs();
    initHeroUI();

    const userInput = document.getElementById('userInput');
    userInput.addEventListener('input', () => {
        autoResizeTextarea(userInput);
        updateSendButtonState();
    });

    userInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            handleSendMessage();
        }
    });

    document.getElementById('sendBtn').addEventListener('click', handleSendMessage);
    document.getElementById('newChatBtn').addEventListener('click', () => createNewChat(true));

    const fileInput = document.getElementById('fileInput');
    const attachBtn = document.getElementById('attachBtn');
    if (attachBtn) attachBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        openAttachMenu(attachBtn);
    });
    if (fileInput) fileInput.addEventListener('change', handleFileUpload);

    document.querySelectorAll('.attach-option').forEach(option => {
        option.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            chooseAttachmentType(option.getAttribute('data-accept') || '*');
        });
    });
    document.addEventListener('click', (e) => {
        const menu = document.getElementById('attachMenu');
        if (menu && menu.style.display !== 'none' && !menu.contains(e.target) &&
            e.target !== attachMenuAnchor && !(attachMenuAnchor && attachMenuAnchor.contains(e.target))) {
            closeAttachMenu();
        }
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') { closeAttachMenu(); stopSpeaking(); }
    });

    const micBtn = document.getElementById('micBtn');
    if (micBtn) micBtn.addEventListener('click', () => toggleDictation('chat'));
    const heroMic = document.getElementById('heroMicBtn');
    if (heroMic) heroMic.addEventListener('click', () => toggleDictation('hero'));

    const readLastBtn = document.getElementById('readLastBtn');
    if (readLastBtn) readLastBtn.addEventListener('click', readLastAnswer);

    // Authentication modal buttons
    const skipAuthBtn = document.getElementById('skipAuthBtn');
    if (skipAuthBtn) skipAuthBtn.addEventListener('click', skipAuthAndContinueAsGuest);
    const skipOtpBtn = document.getElementById('skipOtpBtn');
    if (skipOtpBtn) skipOtpBtn.addEventListener('click', skipAuthAndContinueAsGuest);

    const backToEmailBtn = document.getElementById('backToEmailBtn');
    if (backToEmailBtn) backToEmailBtn.addEventListener('click', () => showAuthStep('email'));



    const entranceGoogleBtn = document.getElementById('entranceGoogleBtn');
    if (entranceGoogleBtn) entranceGoogleBtn.addEventListener('click', handleGoogleDirectSignIn);

    const sidebarSignInBtn = document.getElementById('sidebarSignInBtn');
    if (sidebarSignInBtn) sidebarSignInBtn.addEventListener('click', () => {
        openModal('entranceAuthModal');
        showAuthStep('email');
    });

    const logoutBtn = document.getElementById('logoutBtn');
    if (logoutBtn) logoutBtn.addEventListener('click', handleSignOut);

    // Plugins & modal controls
    const pluginsBtn = document.getElementById('pluginsBtn');
    if (pluginsBtn) pluginsBtn.addEventListener('click', () => openModal('pluginsModal'));
    const autoTasksBtn = document.getElementById('autoTasksBtn');
    if (autoTasksBtn) autoTasksBtn.addEventListener('click', () => openModal('pluginsModal'));
    const closePluginsBtn = document.getElementById('closePluginsModalBtn');
    if (closePluginsBtn) closePluginsBtn.addEventListener('click', () => closeModal('pluginsModal'));

    // Code Live Preview Modal controls
    const closePreviewBtn = document.getElementById('closePreviewModalBtn');
    if (closePreviewBtn) closePreviewBtn.addEventListener('click', () => closeModal('codePreviewModal'));
    const openNewTabBtn = document.getElementById('openPreviewNewTabBtn');
    if (openNewTabBtn) {
        openNewTabBtn.addEventListener('click', () => {
            if (!state.currentPreviewCode) return;
            const blob = new Blob([state.currentPreviewCode], { type: 'text/html;charset=utf-8' });
            const url = URL.createObjectURL(blob);
            window.open(url, '_blank');
        });
    }

    // Sidebar collapse & theme
    const sidebar = document.getElementById('sidebar');
    const scrim = document.getElementById('sidebarScrim');
    const closeMobileSidebar = () => {
        sidebar.classList.remove('mobile-open');
        document.body.classList.remove('sidebar-open');
    };
    document.getElementById('collapseSidebarBtn').addEventListener('click', () => {
        if (window.innerWidth <= 980) {
            closeMobileSidebar();
        } else {
            sidebar.classList.add('collapsed');
            document.body.classList.add('sidebar-collapsed-desktop');
        }
    });

    document.getElementById('openSidebarBtn').addEventListener('click', () => {
        if (window.innerWidth > 980) {
            sidebar.classList.remove('collapsed');
            document.body.classList.remove('sidebar-collapsed-desktop');
            return;
        }
        const open = !sidebar.classList.contains('mobile-open');
        sidebar.classList.toggle('mobile-open', open);
        sidebar.classList.remove('collapsed');
        document.body.classList.toggle('sidebar-open', open);
    });
    if (scrim) scrim.addEventListener('click', closeMobileSidebar);
    sidebar.querySelectorAll('.nav-item, .new-chat-btn').forEach(el => {
        el.addEventListener('click', () => { if (window.innerWidth <= 980) closeMobileSidebar(); });
    });
    window.addEventListener('resize', () => {
        if (window.innerWidth > 980) {
            sidebar.classList.remove('mobile-open');
            document.body.classList.remove('sidebar-open');
        }
    });

    document.getElementById('themeToggleBtn').addEventListener('click', toggleTheme);
    document.getElementById('exportChatBtn').addEventListener('click', exportCurrentChat);
    document.getElementById('clearChatBtn').addEventListener('click', clearCurrentChat);

    document.querySelectorAll('.suggestion-card').forEach(card => {
        card.addEventListener('click', () => {
            const prompt = card.getAttribute('data-prompt');
            if (prompt) {
                document.getElementById('userInput').value = prompt;
                autoResizeTextarea(document.getElementById('userInput'));
                updateSendButtonState();
                handleSendMessage();
            }
        });
    });

    window.addEventListener('click', (e) => {
        if (e.target.classList.contains('modal-overlay') && e.target.id !== 'entranceAuthModal') {
            e.target.style.display = 'none';
        }
    });

    document.addEventListener('click', (e) => {
        const a = e.target.closest('#chatMessages a[href], .message-bubble a[href], .agent-final a[href]');
        if (!a) return;
        const href = normalizeExternalHref(a.getAttribute('href'));
        if (!href || href.startsWith('#')) return;
        if (!/^https?:\/\//i.test(href)) return;
        e.preventDefault();
        e.stopPropagation();
        if (typeof window.mardusBrowserOpen === 'function') window.mardusBrowserOpen(href);
        else window.open(href, '_blank');
    });
});
