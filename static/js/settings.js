function setButtonBusy(buttonId, isBusy, busyText) {
    const button = document.getElementById(buttonId);
    if (!button) return;

    if (isBusy) {
        button.dataset.originalText = button.textContent;
        button.textContent = busyText;
        button.disabled = true;
        return;
    }

    button.textContent = button.dataset.originalText || button.textContent;
    button.disabled = false;
}

function readApiError(result, fallbackMessage) {
    if (!result) return fallbackMessage;
    if (result.error) return result.error;
    if (result.data && result.data.message) return result.data.message;
    return fallbackMessage;
}

document.addEventListener('DOMContentLoaded', () => {
    // WhatsApp token smart focus/blur handling
    const waTokenInput = document.getElementById('wa-api-key');
    if (waTokenInput) {
        const waSavedMasked = (waTokenInput.dataset.savedMasked || '').trim();
        if (waSavedMasked) {
            waTokenInput.addEventListener('focus', () => {
                if (waTokenInput.value.trim() === waSavedMasked) {
                    waTokenInput.value = '';
                }
            });

            waTokenInput.addEventListener('blur', () => {
                if (!waTokenInput.value.trim()) {
                    waTokenInput.value = waSavedMasked;
                }
            });
        }
    }

    // E-commerce API key smart focus/blur handling
    const ecTokenInput = document.getElementById('ec-api-key');
    if (ecTokenInput) {
        const ecSavedMasked = (ecTokenInput.dataset.savedMasked || '').trim();
        if (ecSavedMasked) {
            ecTokenInput.addEventListener('focus', () => {
                if (ecTokenInput.value.trim() === ecSavedMasked) {
                    ecTokenInput.value = '';
                }
            });

            ecTokenInput.addEventListener('blur', () => {
                if (!ecTokenInput.value.trim()) {
                    ecTokenInput.value = ecSavedMasked;
                }
            });
        }
    }
});

async function saveWhatsAppSettings(event) {
    event.preventDefault();

    const phoneNumberId = document.getElementById('wa-phone').value.trim().replace(/\D/g, '');
    const tokenInput = document.getElementById('wa-api-key');
    const savedMasked = (tokenInput.dataset.savedMasked || '').trim();
    const enteredToken = tokenInput.value.trim();
    const apiKey = enteredToken === savedMasked ? '' : enteredToken;

    if (!phoneNumberId) {
        showToast('Phone Number ID is required.', 'error');
        return;
    }

    if (!apiKey && !savedMasked) {
        showToast('Access token is required for first-time setup.', 'error');
        return;
    }

    setButtonBusy('wa-save-btn', true, 'Saving...');
    try {
        const response = await fetch('/api/settings/whatsapp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                phone_number: phoneNumberId,
                api_key: apiKey,
            }),
        });

        const result = await response.json();
        if (response.ok && result.success) {
            showToast('WhatsApp settings saved successfully!', 'success');
            setTimeout(() => location.reload(), 1200);
            return;
        }

        showToast(readApiError(result, 'Failed to save settings.'), 'error');
    } catch (_error) {
        showToast('Network error. Please try again.', 'error');
    } finally {
        setButtonBusy('wa-save-btn', false);
    }
}

async function testWhatsApp() {
    const recipientInput = document.getElementById('wa-test-recipient');
    const rawRecipient = recipientInput ? recipientInput.value.trim() : '';
    const normalizedRecipient = rawRecipient.replace(/\D/g, '');

    if (rawRecipient && !/^\d{10,20}$/.test(normalizedRecipient)) {
        showToast('Test recipient must be 10-20 digits in international format.', 'error');
        return;
    }

    showToast('Testing WhatsApp connection...', 'info');
    setButtonBusy('wa-test-btn', true, 'Testing...');

    try {
        const response = await fetch('/api/settings/test-whatsapp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ recipient: normalizedRecipient }),
        });
        const result = await response.json();

        if (result.success) {
            showToast(result.data.message, 'success');
            return;
        }

        showToast(readApiError(result, 'WhatsApp test failed.'), 'error');
    } catch (_error) {
        showToast('Network error during connection test.', 'error');
    } finally {
        setButtonBusy('wa-test-btn', false);
    }
}

async function healthWhatsApp() {
    const recipientInput = document.getElementById('wa-test-recipient');
    const rawRecipient = recipientInput ? recipientInput.value.trim() : '';
    const normalizedRecipient = rawRecipient.replace(/\D/g, '');

    if (rawRecipient && !/^\d{10,20}$/.test(normalizedRecipient)) {
        showToast('Test recipient must be 10-20 digits in international format.', 'error');
        return;
    }

    showToast('Running WhatsApp health checks...', 'info');
    setButtonBusy('wa-health-btn', true, 'Checking...');

    try {
        const response = await fetch('/api/settings/health-whatsapp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ recipient: normalizedRecipient }),
        });
        const result = await response.json();

        if (!response.ok || !result.success || !result.data) {
            showToast(readApiError(result, 'WhatsApp health check failed.'), 'error');
            return;
        }

        const health = result.data;
        const checks = Array.isArray(health.checks) ? health.checks : [];
        const summary = health.summary || (health.healthy ? 'WhatsApp health check passed.' : 'WhatsApp health check found issues.');

        const failedRequired = checks.filter((check) => check.required && !check.ok);
        const warningOptional = checks.filter((check) => !check.required && !check.ok);

        if (health.healthy) {
            showToast(summary, warningOptional.length ? 'info' : 'success');
        } else {
            showToast(summary, 'error');
        }

        const printableChecks = checks.map((check) => ({
            Name: check.name,
            Status: check.ok ? 'OK' : (check.required ? 'FAIL' : 'WARN'),
            Detail: check.detail,
        }));
        if (printableChecks.length) {
            console.table(printableChecks);
        }

        if (failedRequired.length || warningOptional.length) {
            const lines = checks
                .filter((check) => !check.ok)
                .map((check) => `${check.required ? 'FAIL' : 'WARN'}: ${check.name} - ${check.detail}`);
            alert(lines.join('\n'));
        }
    } catch (_error) {
        showToast('Network error during health check.', 'error');
    } finally {
        setButtonBusy('wa-health-btn', false);
    }
}

async function saveEcommerceSettings(event) {
    event.preventDefault();

    const storeType = document.getElementById('ec-store-type').value;
    const storeUrl = document.getElementById('ec-store-url').value.trim();
    const apiKeyInput = document.getElementById('ec-api-key');
    const ecSavedMasked = (apiKeyInput.dataset.savedMasked || '').trim();
    const enteredApiKey = apiKeyInput.value.trim();
    
    // If the entered value equals the saved masked token, send empty string to preserve existing
    const apiKey = enteredApiKey === ecSavedMasked ? '' : enteredApiKey;

    if (!storeUrl) {
        showToast('Store URL is required.', 'error');
        return;
    }

    if (!apiKey && !ecSavedMasked) {
        showToast('API Key is required for first-time setup.', 'error');
        return;
    }

    setButtonBusy('ec-save-btn', true, 'Saving...');
    try {
        const response = await fetch('/api/settings/ecommerce', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                store_type: storeType,
                store_url: storeUrl,
                api_key: apiKey,
            }),
        });

        const result = await response.json();
        if (response.ok && result.success) {
            showToast('E-commerce settings saved successfully!', 'success');
            setTimeout(() => location.reload(), 1200);
            return;
        }

        showToast(readApiError(result, 'Failed to save settings.'), 'error');
    } catch (_error) {
        showToast('Network error. Please try again.', 'error');
    } finally {
        setButtonBusy('ec-save-btn', false);
    }
}

async function testEcommerce() {
    showToast('Testing e-commerce connection...', 'info');
    setButtonBusy('ec-test-btn', true, 'Testing...');

    try {
        const response = await fetch('/api/settings/test-ecommerce', { method: 'POST' });
        const result = await response.json();

        if (result.success) {
            showToast(result.data.message, 'success');
            return;
        }

        showToast(readApiError(result, 'Store test failed.'), 'error');
    } catch (_error) {
        showToast('Network error during connection test.', 'error');
    } finally {
        setButtonBusy('ec-test-btn', false);
    }
}

function showToast(message, type = 'info') {
    const toast = document.createElement('div');
    toast.classList.add('toast', type);
    toast.textContent = message;
    document.body.appendChild(toast);

    requestAnimationFrame(() => toast.classList.add('show'));
    setTimeout(() => {
        toast.classList.remove('show');
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}
