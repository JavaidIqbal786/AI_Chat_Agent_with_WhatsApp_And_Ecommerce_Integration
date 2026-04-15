/* Demo checkout interactions for premium plans. */

document.addEventListener('DOMContentLoaded', () => {
    const demoCheckoutSection = document.getElementById('demo-checkout');
    const form = document.getElementById('demo-payment-form');
    const resultEl = document.getElementById('checkout-result');
    const selectedPlanNameEl = document.getElementById('selected-plan-name');
    const selectedPlanPriceEl = document.getElementById('selected-plan-price');
    const payDemoBtn = document.getElementById('pay-demo-btn');

    const planButtons = Array.from(document.querySelectorAll('[data-plan-select]'));
    const paymentMethodInputs = Array.from(document.querySelectorAll('input[name="payment_method"]'));
    const paymentOptions = Array.from(document.querySelectorAll('.payment-option'));
    const methodFieldGroups = Array.from(document.querySelectorAll('[data-method-fields]'));

    if (!demoCheckoutSection || !form || !selectedPlanNameEl || !selectedPlanPriceEl || !payDemoBtn) {
        return;
    }

    const REQUIRED_BY_METHOD = {
        card: ['demo-card-name', 'demo-card-number', 'demo-card-expiry', 'demo-card-cvv'],
        paypal: ['demo-paypal-email'],
        upi: ['demo-upi-id'],
    };

    let selectedPlan = {
        key: 'pro',
        name: 'Pro',
        price: 9.99,
    };

    function formatCurrency(amount) {
        return `$${Number(amount).toFixed(2)}`;
    }

    function buildDemoTransactionId() {
        const now = new Date();
        const yyyy = now.getFullYear();
        const mm = String(now.getMonth() + 1).padStart(2, '0');
        const dd = String(now.getDate()).padStart(2, '0');
        const randomPart = String(Math.floor(100000 + Math.random() * 900000));
        return `DEMO-${yyyy}${mm}${dd}-${randomPart}`;
    }

    function setResult(message, type) {
        if (!resultEl) return;

        resultEl.textContent = message;
        resultEl.classList.remove('hidden', 'success', 'error', 'info');
        resultEl.classList.add(type || 'info');
    }

    function clearResult() {
        if (!resultEl) return;

        resultEl.textContent = '';
        resultEl.classList.add('hidden');
        resultEl.classList.remove('success', 'error', 'info');
    }

    function updatePlanSummary() {
        selectedPlanNameEl.textContent = selectedPlan.name;
        selectedPlanPriceEl.textContent = `${formatCurrency(selectedPlan.price)} / month`;
        payDemoBtn.textContent = `Pay ${formatCurrency(selectedPlan.price)} (Demo)`;
    }

    function markSelectedPlanCard() {
        planButtons.forEach((button) => {
            const isSelected = button.dataset.planSelect === selectedPlan.key;
            const card = button.closest('.pricing-card');
            if (!card) return;
            card.classList.toggle('selected', isSelected);
        });
    }

    function setPlanFromButton(button, shouldScroll) {
        selectedPlan = {
            key: button.dataset.planSelect || 'pro',
            name: button.dataset.planName || 'Pro',
            price: Number(button.dataset.planPrice || '9.99'),
        };

        updatePlanSummary();
        markSelectedPlanCard();
        clearResult();

        if (shouldScroll) {
            demoCheckoutSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
    }

    function setRequiredFields(method) {
        const allIds = Object.values(REQUIRED_BY_METHOD).flat();

        allIds.forEach((id) => {
            const field = document.getElementById(id);
            if (field) {
                field.required = false;
            }
        });

        (REQUIRED_BY_METHOD[method] || []).forEach((id) => {
            const field = document.getElementById(id);
            if (field) {
                field.required = true;
            }
        });
    }

    function updatePaymentMethodView(method) {
        paymentOptions.forEach((label) => {
            const input = label.querySelector('input[name="payment_method"]');
            label.classList.toggle('active', Boolean(input && input.value === method));
        });

        methodFieldGroups.forEach((group) => {
            const matches = group.dataset.methodFields === method;
            group.classList.toggle('hidden', !matches);
        });

        setRequiredFields(method);
        clearResult();
    }

    function normalizeCardNumberInput() {
        const field = document.getElementById('demo-card-number');
        if (!field) return;

        const raw = field.value.replace(/\D/g, '').slice(0, 16);
        field.value = raw.replace(/(\d{4})(?=\d)/g, '$1 ').trim();
    }

    function normalizeExpiryInput() {
        const field = document.getElementById('demo-card-expiry');
        if (!field) return;

        const raw = field.value.replace(/\D/g, '').slice(0, 4);
        if (raw.length >= 3) {
            field.value = `${raw.slice(0, 2)}/${raw.slice(2)}`;
            return;
        }

        field.value = raw;
    }

    function normalizeCvvInput() {
        const field = document.getElementById('demo-card-cvv');
        if (!field) return;

        field.value = field.value.replace(/\D/g, '').slice(0, 4);
    }

    function getActiveMethod() {
        const selected = paymentMethodInputs.find((input) => input.checked);
        return selected ? selected.value : 'card';
    }

    function clearSensitiveInputs(activeMethod) {
        const idsToClear = REQUIRED_BY_METHOD[activeMethod] || [];
        idsToClear.forEach((id) => {
            const field = document.getElementById(id);
            if (field) {
                field.value = '';
            }
        });
    }

    function validateMethodFields(method) {
        if (method === 'card') {
            const cardNumber = document.getElementById('demo-card-number');
            const expiry = document.getElementById('demo-card-expiry');
            const cvv = document.getElementById('demo-card-cvv');

            const cardDigits = cardNumber ? cardNumber.value.replace(/\D/g, '') : '';
            if (cardDigits.length !== 16) {
                setResult('Card number must contain exactly 16 digits for demo checkout.', 'error');
                if (cardNumber) cardNumber.focus();
                return false;
            }

            const expiryValue = expiry ? expiry.value.trim() : '';
            const expiryMatch = expiryValue.match(/^(\d{2})\/(\d{2})$/);
            const month = expiryMatch ? Number(expiryMatch[1]) : 0;
            if (!expiryMatch || month < 1 || month > 12) {
                setResult('Expiry must be in MM/YY format with a valid month.', 'error');
                if (expiry) expiry.focus();
                return false;
            }

            const cvvDigits = cvv ? cvv.value.replace(/\D/g, '') : '';
            if (cvvDigits.length < 3 || cvvDigits.length > 4) {
                setResult('CVV must be 3 or 4 digits.', 'error');
                if (cvv) cvv.focus();
                return false;
            }

            return true;
        }

        if (method === 'paypal') {
            const paypalEmail = document.getElementById('demo-paypal-email');
            const value = paypalEmail ? paypalEmail.value.trim() : '';
            if (!value || !value.includes('@')) {
                setResult('Please enter a valid PayPal email for demo checkout.', 'error');
                if (paypalEmail) paypalEmail.focus();
                return false;
            }

            return true;
        }

        if (method === 'upi') {
            const upiField = document.getElementById('demo-upi-id');
            const value = upiField ? upiField.value.trim() : '';
            const upiPattern = /^[a-zA-Z0-9._-]{2,}@[a-zA-Z]{2,}$/;
            if (!upiPattern.test(value)) {
                setResult('Please enter a valid UPI ID such as name@bank.', 'error');
                if (upiField) upiField.focus();
                return false;
            }

            return true;
        }

        return true;
    }

    planButtons.forEach((button) => {
        button.addEventListener('click', () => setPlanFromButton(button, true));
    });

    paymentMethodInputs.forEach((input) => {
        input.addEventListener('change', () => {
            if (input.checked) {
                updatePaymentMethodView(input.value);
            }
        });
    });

    const cardNumberField = document.getElementById('demo-card-number');
    if (cardNumberField) {
        cardNumberField.addEventListener('input', normalizeCardNumberInput);
    }

    const cardExpiryField = document.getElementById('demo-card-expiry');
    if (cardExpiryField) {
        cardExpiryField.addEventListener('input', normalizeExpiryInput);
    }

    const cardCvvField = document.getElementById('demo-card-cvv');
    if (cardCvvField) {
        cardCvvField.addEventListener('input', normalizeCvvInput);
    }

    form.addEventListener('submit', (event) => {
        event.preventDefault();
        clearResult();

        if (!form.checkValidity()) {
            form.reportValidity();
            return;
        }

        const method = getActiveMethod();
        if (!validateMethodFields(method)) {
            return;
        }

        const previousButtonText = payDemoBtn.textContent;
        payDemoBtn.disabled = true;
        payDemoBtn.textContent = 'Processing Demo Payment...';

        window.setTimeout(() => {
            payDemoBtn.disabled = false;
            payDemoBtn.textContent = previousButtonText;

            const txId = buildDemoTransactionId();
            const methodLabel = method.toUpperCase();
            setResult(
                `Demo payment approved for ${selectedPlan.name} (${formatCurrency(selectedPlan.price)}). Method: ${methodLabel}. Transaction ID: ${txId}.`,
                'success'
            );

            clearSensitiveInputs(method);
        }, 900);
    });

    const proButton = document.querySelector('[data-plan-select="pro"]') || planButtons[0];
    if (proButton) {
        setPlanFromButton(proButton, false);
    }

    updatePaymentMethodView(getActiveMethod());
});
