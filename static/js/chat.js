/* Chat page client logic. */

// ============================================================
// DOM ELEMENT REFERENCES
// ============================================================

const chatMessages = document.getElementById('chat-messages');
const messageInput = document.getElementById('message-input');
const sendButton = document.getElementById('send-btn');
const messageCountEl = document.getElementById('message-count');
const messageLimitEl = document.getElementById('message-limit');
const messageCounterBar = document.getElementById('message-counter');
const typingIndicator = document.getElementById('typing-indicator');
const upgradeBanner = document.getElementById('upgrade-banner');
const loadMoreBtn = document.getElementById('load-more-btn');
const newChatBtn = document.getElementById('new-chat-btn');
const warningBanner = document.getElementById('warning-banner');
const limitModal = document.getElementById('limit-modal');
const limitModalClose = document.getElementById('limit-modal-close');
const limitModalDismiss = document.getElementById('limit-modal-dismiss');
const sessionListEl = document.getElementById('session-list');
const profileMenuBtn = document.getElementById('profile-menu-btn');
const profileDropdown = document.getElementById('profile-dropdown');

const WELCOME_MESSAGE = 'Welcome to AI Chat Agent. I am your professional assistant for product guidance, order support, and smart answers. How can I assist you today?';

// ============================================================
// STATE VARIABLES
// ============================================================

let messageCount = 0;            // Current daily message count
let messageLimit = 100;          // Daily message limit (-1 = unlimited)
let isLoading = false;           // Prevents duplicate requests while AI is responding
let historyOffset = 0;           // Pagination offset for loading older messages
const HISTORY_PAGE_SIZE = 50;    // Number of messages to load per page
let activeSessionId = null;


// ============================================================
// INITIALIZATION — Run on page load
// ============================================================

document.addEventListener('DOMContentLoaded', () => {
    loadHistory(true);     // Load conversation history from /api/history
    loadSessions();        // Load previous sessions for sidebar
    loadUsage();           // Load current usage from /api/usage
    setupEventListeners(); // Bind all event handlers
});


// ============================================================
// EVENT LISTENERS
// ============================================================

function setupEventListeners() {
    // Send button click
    if (sendButton) {
        sendButton.addEventListener('click', sendMessage);
    }

    // Enter key to send (Shift+Enter for new line in future textarea upgrade)
    if (messageInput) {
        messageInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
            }
        });
    }

    // Load More button for older messages
    if (loadMoreBtn) {
        loadMoreBtn.addEventListener('click', loadMoreHistory);
    }

    // New Chat button — start a fresh session
    if (newChatBtn) {
        newChatBtn.addEventListener('click', startNewSession);
    }

    // Close limit modal (X button and Maybe Later button)
    if (limitModalClose) {
        limitModalClose.addEventListener('click', () => {
            if (limitModal) limitModal.classList.add('hidden');
        });
    }
    if (limitModalDismiss) {
        limitModalDismiss.addEventListener('click', () => {
            if (limitModal) limitModal.classList.add('hidden');
        });
    }

    if (profileMenuBtn && profileDropdown) {
        profileMenuBtn.addEventListener('click', (event) => {
            event.stopPropagation();
            profileDropdown.classList.toggle('hidden');
        });

        document.addEventListener('click', (event) => {
            const clickedInsideMenu = profileDropdown.contains(event.target);
            const clickedToggle = profileMenuBtn.contains(event.target);
            if (!clickedInsideMenu && !clickedToggle) {
                profileDropdown.classList.add('hidden');
            }
        });
    }

}


// ============================================================
// SEND MESSAGE
// ============================================================

async function sendMessage() {
    const message = messageInput.value.trim();

    // Validate: no empty messages, no double-sends while loading
    if (!message || isLoading) return;

    // Clear input immediately for fast UX
    messageInput.value = '';
    messageInput.focus();

    // Display user's message in the chat area
    displayMessage('user', message);

    // Show typing indicator and disable input
    showTypingIndicator();
    setInputState(false);
    isLoading = true;

    try {
        // POST the message to the backend API
        const response = await fetch('/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message: message }),
        });

        const result = await response.json();

        // Hide typing indicator
        hideTypingIndicator();

        if (response.ok && result.success) {
            // Display AI response
            displayMessage('assistant', result.data.response);
            // Update the usage counter
            updateMessageCount(result.data.count, result.data.limit);

        } else if (response.status === 429) {
            // Daily limit reached
            displayMessage('system', result.error || 'Daily message limit reached.');
            showLimitModal();
            if (result.data) {
                updateMessageCount(result.data.count, result.data.limit);
            }

        } else if (response.status === 401) {
            // Not authenticated — redirect to login
            window.location.href = '/';

        } else {
            // Other error — show in chat
            displayMessage('system', result.error || 'An error occurred. Please try again.');
        }

    } catch (error) {
        console.error('Chat error:', error);
        hideTypingIndicator();
        displayMessage('system', 'Failed to send message. Please check your connection.');
    } finally {
        isLoading = false;
        setInputState(true);
    }
}


// ============================================================
// DISPLAY MESSAGE
// ============================================================

function displayMessage(role, content, timestamp = null) {
    /**
     * Add a message bubble to the chat area.
     *
     * @param {string} role — 'user', 'assistant', or 'system'
     * @param {string} content — The message text
     * @param {string} timestamp — Optional ISO timestamp string
     */
    const messageDiv = document.createElement('div');
    messageDiv.classList.add('message', role);

    // Choose avatar
    let avatar = '';
    if (role === 'user') avatar = '👤';
    else if (role === 'assistant') avatar = '🤖';
    else avatar = 'ℹ️';

    // Format timestamp as HH:MM
    const timeStr = timestamp
        ? new Date(timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
        : new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

    // Format content: apply markdown-like formatting for assistant messages
    const formattedContent = (role === 'assistant')
        ? formatMarkdown(content)
        : escapeHtml(content);

    // Build the message HTML
    messageDiv.innerHTML = `
        <div class="message-avatar">${avatar}</div>
        <div class="message-content-wrapper">
            <div class="message-bubble">${formattedContent}</div>
            <div class="message-time">${timeStr}</div>
        </div>
    `;

    // Insert before the typing indicator (if it exists) so messages always appear above it
    if (typingIndicator && typingIndicator.parentNode === chatMessages) {
        chatMessages.insertBefore(messageDiv, typingIndicator);
    } else {
        chatMessages.appendChild(messageDiv);
    }

    // Auto-scroll to the newest message
    scrollToBottom();
}


// ============================================================
// MARKDOWN-LIKE FORMATTING
// ============================================================

function formatMarkdown(text) {
    /**
     * Apply basic markdown-like formatting to AI responses.
     * Supports: bold (**text**), inline code (`code`), code blocks (```code```)
     *
     * @param {string} text — Raw text
     * @returns {string} — HTML-formatted text
     */
    // First escape HTML to prevent XSS
    let html = escapeHtml(text);

    // Code blocks: ```code``` → <pre><code>code</code></pre>
    html = html.replace(/```([\s\S]*?)```/g, '<pre><code>$1</code></pre>');

    // Inline code: `code` → <code>code</code>
    html = html.replace(/`([^`]+)`/g, '<code>$1</code>');

    // Bold: **text** → <strong>text</strong>
    html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');

    // Italic: *text* → <em>text</em> (but not inside **)
    html = html.replace(/(?<!\*)\*([^*]+)\*(?!\*)/g, '<em>$1</em>');

    // Line breaks: newlines → <br>
    html = html.replace(/\n/g, '<br>');

    return html;
}


// ============================================================
// LOAD CONVERSATION HISTORY
// ============================================================

async function loadHistory(reset = false) {
    if (reset) {
        clearChatArea();
        historyOffset = 0;
        if (loadMoreBtn) loadMoreBtn.classList.add('hidden');
    }

    try {
        const response = await fetch(`/api/history?limit=${HISTORY_PAGE_SIZE}&offset=0`);
        if (!response.ok) return;

        const result = await response.json();
        if (!result.success || !result.data) return;

        const { messages, total } = result.data;

        if (messages && messages.length > 0) {
            // Display each historical message
            messages.forEach((msg) => {
                displayMessage(msg.role, msg.content, msg.timestamp);
            });
            historyOffset = messages.length;

            // Show "Load More" if there are older messages
            if (total > messages.length && loadMoreBtn) {
                loadMoreBtn.classList.remove('hidden');
            }
        } else if (reset) {
            displayMessage('system', WELCOME_MESSAGE);
        }

        scrollToBottom();
    } catch (error) {
        console.error('Failed to load history:', error);
    }
}


async function loadSessions() {
    if (!sessionListEl) return;

    try {
        const response = await fetch('/api/history/sessions?limit=20');
        if (!response.ok) return;

        const result = await response.json();
        if (!result.success || !result.data) return;

        activeSessionId = result.data.active_session_id || null;
        renderSessionList(result.data.sessions || []);
    } catch (error) {
        console.error('Failed to load sessions:', error);
    }
}


function renderSessionList(sessions) {
    if (!sessionListEl) return;

    if (!sessions.length) {
        sessionListEl.innerHTML = '<p class="session-empty">No previous chats yet.</p>';
        return;
    }

    sessionListEl.innerHTML = sessions.map((item) => {
        const previewSafe = escapeHtml(item.preview || 'Conversation');
        const lastSeen = item.last_message_at ? formatRelativeTime(item.last_message_at) : '';
        const activeClass = item.is_active ? 'active' : '';

        return `
            <div class="session-item ${activeClass}" data-session-id="${item.session_id}">
                <button
                    class="session-item-content"
                    type="button"
                    onclick="switchSession('${item.session_id}')"
                >
                    <span class="session-preview">${previewSafe || 'Conversation'}</span>
                    <span class="session-meta">${item.message_count} msgs · ${escapeHtml(lastSeen)}</span>
                </button>
                <button
                    class="session-delete-btn"
                    type="button"
                    title="Delete chat"
                    aria-label="Delete chat"
                    onclick="deleteSession(event, '${item.session_id}')"
                    tabindex="-1"
                >🗑</button>
            </div>
        `;
    }).join('');
}





async function deleteSession(event, sessionId) {
    event.stopPropagation();

    if (!sessionId || isLoading) return;

    const confirmDelete = window.confirm('Delete this chat permanently? This removes it from history.');
    if (!confirmDelete) return;

    const deletingActiveSession = sessionId === activeSessionId;

    try {
        const response = await fetch('/api/history/session/delete', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ session_id: sessionId }),
        });

        const result = await response.json();
        if (!response.ok || !result.success) {
            showToast(result.error || 'Could not delete conversation.', 'error');
            return;
        }

        if (deletingActiveSession) {
            activeSessionId = (result.data && result.data.new_active_session_id) || null;
            await loadHistory(true);
        }

        await loadSessions();
        showToast('Chat deleted successfully.', 'success');

    } catch (error) {
        console.error('Failed to delete session:', error);
        showToast('Network error while deleting chat.', 'error');
    }
}


async function switchSession(sessionId) {
    if (!sessionId || sessionId === activeSessionId || isLoading) return;

    try {
        const response = await fetch('/api/history/session', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ session_id: sessionId }),
        });

        const result = await response.json();
        if (!response.ok || !result.success) {
            showToast(result.error || 'Could not switch conversation.', 'error');
            return;
        }

        activeSessionId = sessionId;
        await loadHistory(true);
        await loadSessions();
    } catch (error) {
        console.error('Failed to switch session:', error);
        showToast('Network error while switching chat.', 'error');
    }
}


function formatRelativeTime(iso) {
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return '';

    const now = new Date();
    const diffMs = now - dt;
    const diffMins = Math.floor(diffMs / 60000);

    if (diffMins < 1) return 'just now';
    if (diffMins < 60) return `${diffMins}m ago`;

    const diffHours = Math.floor(diffMins / 60);
    if (diffHours < 24) return `${diffHours}h ago`;

    const diffDays = Math.floor(diffHours / 24);
    if (diffDays < 7) return `${diffDays}d ago`;

    return dt.toLocaleDateString();
}


async function loadMoreHistory() {
    if (isLoading) return;
    isLoading = true;

    try {
        const response = await fetch(`/api/history?limit=${HISTORY_PAGE_SIZE}&offset=${historyOffset}`);
        if (!response.ok) return;

        const result = await response.json();
        if (!result.success || !result.data) return;

        const { messages, total } = result.data;

        if (messages && messages.length > 0) {
            // Remember scroll position before prepending
            const scrollHeightBefore = chatMessages.scrollHeight;
            const firstChild = chatMessages.firstChild;

            // Prepend older messages at the top
            messages.forEach((msg) => {
                const messageDiv = document.createElement('div');
                messageDiv.classList.add('message', msg.role);

                const avatar = msg.role === 'user' ? '👤' : '🤖';
                const timeStr = msg.timestamp
                    ? new Date(msg.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
                    : '';
                const formattedContent = (msg.role === 'assistant')
                    ? formatMarkdown(msg.content)
                    : escapeHtml(msg.content);

                messageDiv.innerHTML = `
                    <div class="message-avatar">${avatar}</div>
                    <div class="message-content-wrapper">
                        <div class="message-bubble">${formattedContent}</div>
                        <div class="message-time">${timeStr}</div>
                    </div>
                `;

                chatMessages.insertBefore(messageDiv, firstChild);
            });

            historyOffset += messages.length;

            // Maintain scroll position so the view doesn't jump
            chatMessages.scrollTop = chatMessages.scrollHeight - scrollHeightBefore;

            // Hide "Load More" if all messages are loaded
            if (historyOffset >= total && loadMoreBtn) {
                loadMoreBtn.classList.add('hidden');
            }
        } else {
            if (loadMoreBtn) loadMoreBtn.classList.add('hidden');
        }
    } catch (error) {
        console.error('Failed to load more history:', error);
    } finally {
        isLoading = false;
    }
}


// ============================================================
// LOAD USAGE / MESSAGE COUNTER
// ============================================================

async function loadUsage() {
    try {
        const response = await fetch('/api/usage');
        if (!response.ok) return;

        const result = await response.json();
        if (!result.success || !result.data) return;

        updateMessageCount(result.data.count, result.data.limit);
    } catch (error) {
        console.error('Failed to load usage:', error);
    }
}


function updateMessageCount(count, limit) {
    /**
     * Update the message counter display and check usage thresholds.
     *
     * @param {number} count — Messages sent today
     * @param {number} limit — Daily limit (-1 for unlimited)
     */
    messageCount = count;
    messageLimit = limit;

    // Update counter text
    if (messageCountEl) messageCountEl.textContent = count;
    if (messageLimitEl) messageLimitEl.textContent = (limit === -1) ? '∞' : limit;

    // Update counter bar styling based on usage percentage
    if (messageCounterBar && limit > 0) {
        const percentage = (count / limit) * 100;
        messageCounterBar.classList.remove('warning', 'danger');

        if (percentage >= 100) {
            messageCounterBar.classList.add('danger');
        } else if (percentage >= 80) {
            messageCounterBar.classList.add('warning');
        }
    }

    // Show/hide warning banner at 80% usage
    if (limit > 0) {
        const remaining = limit - count;
        const percentage = (count / limit) * 100;

        if (percentage >= 80 && percentage < 100 && warningBanner) {
            warningBanner.textContent = `⚠️ ${remaining} messages remaining today.`;
            warningBanner.classList.remove('hidden');
        } else if (warningBanner) {
            warningBanner.classList.add('hidden');
        }

        // Show limit modal when limit is hit
        if (count >= limit) {
            showLimitModal();
        }
    }
}


// ============================================================
// NEW CHAT SESSION
// ============================================================

async function startNewSession() {
    try {
        const response = await fetch('/api/new-session', { method: 'POST' });
        if (!response.ok) return;

        const result = await response.json();
        if (!result.success) return;

        // Clear chat messages from the UI (keep header and input)
        clearChatArea();

        // Reset pagination
        historyOffset = 0;
        if (loadMoreBtn) loadMoreBtn.classList.add('hidden');

        // Display a welcome message
        displayMessage('system', WELCOME_MESSAGE);
        await loadSessions();

    } catch (error) {
        console.error('Failed to start new session:', error);
        showToast('Failed to start new conversation.', 'error');
    }
}


function clearChatArea() {
    /**
     * Remove all message bubbles from the chat area,
     * but keep the typing indicator and load-more button.
     */
    if (!chatMessages) return;

    // Remove all .message elements
    const messages = chatMessages.querySelectorAll('.message');
    messages.forEach((msg) => msg.remove());
}


// ============================================================
// TYPING INDICATOR
// ============================================================

function showTypingIndicator() {
    if (typingIndicator) {
        typingIndicator.classList.remove('hidden');
        scrollToBottom();
    }
}

function hideTypingIndicator() {
    if (typingIndicator) {
        typingIndicator.classList.add('hidden');
    }
}


// ============================================================
// LIMIT MODAL
// ============================================================

function showLimitModal() {
    if (limitModal) {
        limitModal.classList.remove('hidden');
    }
    // Also show the upgrade banner
    if (upgradeBanner) {
        upgradeBanner.classList.add('show');
    }
    // Disable input
    setInputState(false);
    if (messageInput) {
        messageInput.placeholder = 'Daily message limit reached. Upgrade to Premium!';
    }
}


// ============================================================
// HELPER FUNCTIONS
// ============================================================

function setInputState(enabled) {
    /**
     * Enable or disable the message input and send button.
     */
    if (messageInput) messageInput.disabled = !enabled;
    if (sendButton) sendButton.disabled = !enabled;
}


function scrollToBottom() {
    /**
     * Auto-scroll the chat area to show the latest message.
     */
    if (chatMessages) {
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }
}


function escapeHtml(text) {
    /**
     * Escape HTML special characters to prevent XSS.
     */
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}


function showToast(message, type = 'info') {
    /**
     * Display a toast notification.
     *
     * @param {string} message — Toast text
     * @param {string} type — 'success', 'error', or 'info'
     */
    const toast = document.createElement('div');
    toast.classList.add('toast', type);
    toast.textContent = message;
    document.body.appendChild(toast);

    // Trigger animation
    requestAnimationFrame(() => toast.classList.add('show'));

    // Remove after 3 seconds
    setTimeout(() => {
        toast.classList.remove('show');
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}
