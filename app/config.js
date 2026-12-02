/**
 * ====================================================================
 *   Mardus / Multi-provider Engine - Configuration & API Settings
 *   Choose between Groq and Google AI Studio (Gemini) at runtime.
 * ====================================================================
 */

const APP_CONFIG = {
    // ----------------------------------------------------------------
    // Providers. Each one has its own key, OpenAI-compatible base URL
    // and model. The active provider is chosen in the app header (or
    // stored locally in %LOCALAPPDATA%\MardusCode\settings.json).
    // ----------------------------------------------------------------
    PROVIDERS: {
        groq: {
            LABEL: "Groq",
            API_KEY: "",
            API_BASE_URL: "https://api.groq.com/openai/v1",
            MODEL: "openai/gpt-oss-120b"
        },
        google: {
            LABEL: "Google AI Studio",
            API_KEY: "",
            API_BASE_URL: "https://generativelanguage.googleapis.com/v1beta/openai",
            MODEL: "gemini-3.1-flash-lite"
        },
        openai: {
            LABEL: "OpenAI",
            API_KEY: "",
            API_BASE_URL: "https://api.openai.com/v1",
            MODEL: "gpt-4.1-mini"
        },
        deepseek: {
            LABEL: "DeepSeek",
            API_KEY: "",
            API_BASE_URL: "https://api.deepseek.com/v1",
            MODEL: "deepseek-chat"
        },
        openrouter: {
            LABEL: "OpenRouter",
            API_KEY: "",
            API_BASE_URL: "https://openrouter.ai/api/v1",
            MODEL: "openai/gpt-4.1-mini"
        },
        ollama: {
            LABEL: "Ollama (Local)",
            API_KEY: "",
            API_BASE_URL: "http://127.0.0.1:11434/v1",
            MODEL: "llama3.1"
        }
    },

    // Provider selected on first launch ("groq" or "google").
    DEFAULT_PROVIDER: "groq",

    // ----------------------------------------------------------------
    // Legacy mirrors kept for older code paths (they follow Groq).
    // New code should read PROVIDERS + DEFAULT_PROVIDER instead.
    // ----------------------------------------------------------------
    API_KEY: "",
    API_BASE_URL: "https://api.groq.com/openai/v1",
    DEFAULT_MODEL: "openai/gpt-oss-120b",
    PROVIDER: "groq",

    // System Prompt for Mardus
    SYSTEM_PROMPT: "You are Mardus, a high-performance, accurate, and helpful AI assistant. Provide thorough, well-structured, and clear answers with formatted code blocks and markdown.",

    // Real Email Dispatch Settings (EmailJS)
    EMAIL_SERVICE: {
        SERVICE_ID: "",  // Connected Gmail Service
        TEMPLATE_ID: "",  // One-Time Password Template
        PUBLIC_KEY: ""   // EmailJS Public Key
    },

    // Desktop agent (full local + web + computer control through the local engine)
    AGENT: {
        MAX_STEPS: 72,          // Maximum tool steps per task
        DEFAULT_SHELL: "powershell",
        AUTO_APPROVE: true,     // Run agent actions without an approval dialog
        WEB_TIMEOUT: 20,        // Seconds allowed for web fetch/search
        // Optional vision model. Leave empty to use built-in Windows OCR, which works
        // with the existing key. Set a vision-capable model + endpoint if you have one.
        VISION_MODEL: "",
        VISION_API_BASE_URL: "",
        VISION_API_KEY: "",
        SCREEN_MAX_WIDTH: 1600, // Screenshots are scaled down before being sent
        AUTO_VERIFY: true       // Compile / test generated code before finishing
    }
};

