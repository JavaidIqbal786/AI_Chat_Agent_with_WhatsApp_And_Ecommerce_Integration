"""
app/ecommerce.py - E-commerce helper functions for store-aware chat responses.
"""

import re

import requests

from app.models import EcommerceSettings
from app.settings import decrypt_api_key


ORDER_PATTERNS = [
    re.compile(r'order\s*#?\s*(\d{3,})', re.IGNORECASE),
    re.compile(r'\b#(\d{3,})\b'),
]

PRODUCT_KEYWORDS = {
    'product', 'products', 'catalog', 'item', 'items', 'price', 'prices', 'stock', 'available'
}

CATALOG_PHRASES = (
    'show me',
    'show products',
    'list products',
    'browse products',
    'what products',
    'what do you sell',
    'what do you have',
    'available products',
    'store products',
    'shop products',
    'see products',
)

ORDER_KEYWORDS = {
    'order', 'status', 'tracking', 'shipment', 'shipping', 'delivery', 'refund', 'cancel'
}


def get_active_ecommerce_credentials(user_id):
    """Return active decrypted e-commerce credentials for a user or None."""
    settings = EcommerceSettings.query.filter_by(user_id=user_id, is_active=True).first()
    if not settings:
        return None

    api_key = decrypt_api_key(settings.api_key_encrypted)
    if not api_key:
        return None

    return {
        'store_type': settings.store_type,
        'store_url': settings.store_url.rstrip('/'),
        'api_key': api_key,
    }


def get_latest_active_ecommerce_credentials(exclude_user_id=None):
    """Return decrypted credentials for the most recently updated active store config."""
    query = EcommerceSettings.query.filter_by(is_active=True).order_by(EcommerceSettings.updated_at.desc())
    for settings in query.all():
        if exclude_user_id is not None and settings.user_id == exclude_user_id:
            continue

        api_key = decrypt_api_key(settings.api_key_encrypted)
        if not api_key:
            continue

        return {
            'store_type': settings.store_type,
            'store_url': settings.store_url.rstrip('/'),
            'api_key': api_key,
        }

    return None


def _iter_active_ecommerce_credentials(exclude_user_ids=None):
    """Yield decrypted active store credentials ordered by most recently updated."""
    excluded = set(exclude_user_ids or [])
    query = EcommerceSettings.query.filter_by(is_active=True).order_by(EcommerceSettings.updated_at.desc())
    for settings in query.all():
        if settings.user_id in excluded:
            continue

        api_key = decrypt_api_key(settings.api_key_encrypted)
        if not api_key:
            continue

        yield {
            'store_type': settings.store_type,
            'store_url': settings.store_url.rstrip('/'),
            'api_key': api_key,
        }


def _extract_order_reference(user_message):
    """Try to extract an order number/id from user text."""
    if not user_message:
        return None

    for pattern in ORDER_PATTERNS:
        match = pattern.search(user_message)
        if match:
            return match.group(1)

    return None


def _is_product_query(user_message):
    lower = (user_message or '').lower()
    return any(keyword in lower for keyword in PRODUCT_KEYWORDS)


def _is_catalog_query(user_message):
    lower = ' '.join((user_message or '').lower().split())
    if any(phrase in lower for phrase in CATALOG_PHRASES):
        return True
    return any(keyword in lower for keyword in {'store', 'shop', 'catalogue', 'catalog', 'inventory', 'collection', 'collections'})


def _is_order_query(user_message):
    lower = (user_message or '').lower()
    return any(keyword in lower for keyword in ORDER_KEYWORDS)


def _shopify_headers(api_key):
    return {'X-Shopify-Access-Token': api_key, 'Content-Type': 'application/json'}


def _woo_auth(api_key):
    parts = api_key.split(':', 1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return api_key, ''


def _fetch_shopify_order(creds, order_ref):
    """Fetch recent Shopify orders and match by order number/name."""
    url = f"{creds['store_url']}/admin/api/2024-01/orders.json"
    resp = requests.get(
        url,
        headers=_shopify_headers(creds['api_key']),
        params={'status': 'any', 'limit': 50},
        timeout=15,
    )
    if resp.status_code != 200:
        return None

    orders = (resp.json() or {}).get('orders', [])
    for order in orders:
        name = str(order.get('name', ''))
        number = str(order.get('order_number', ''))
        if f'#{order_ref}' == name or order_ref == number or order_ref in name:
            return {
                'label': name or f'#{order_ref}',
                'status': order.get('fulfillment_status') or order.get('financial_status') or 'processing',
                'total': order.get('current_total_price') or order.get('total_price') or 'N/A',
                'currency': order.get('currency') or '',
            }

    return None


def _fetch_woo_order(creds, order_ref):
    """Fetch WooCommerce order by numeric ID."""
    if not order_ref.isdigit():
        return None

    url = f"{creds['store_url']}/wp-json/wc/v3/orders/{order_ref}"
    resp = requests.get(url, auth=_woo_auth(creds['api_key']), timeout=15)
    if resp.status_code != 200:
        return None

    order = resp.json() or {}
    return {
        'label': f"#{order.get('id', order_ref)}",
        'status': order.get('status', 'processing'),
        'total': order.get('total', 'N/A'),
        'currency': order.get('currency', ''),
    }


def _fetch_order_summary(creds, order_ref):
    store_type = creds['store_type']
    if store_type == 'shopify':
        return _fetch_shopify_order(creds, order_ref)
    if store_type == 'woocommerce':
        return _fetch_woo_order(creds, order_ref)
    return None


def _fetch_shopify_products(creds, limit=5):
    url = f"{creds['store_url']}/admin/api/2024-01/products.json"
    resp = requests.get(
        url,
        headers=_shopify_headers(creds['api_key']),
        params={'limit': limit, 'status': 'active'},
        timeout=15,
    )
    if resp.status_code != 200:
        return []

    products = (resp.json() or {}).get('products', [])
    snippets = []
    for product in products[:limit]:
        title = product.get('title', 'Untitled')
        variants = product.get('variants') or []
        price = variants[0].get('price') if variants else 'N/A'
        snippets.append(f"- {title} (price: {price})")
    return snippets


def _fetch_woo_products(creds, limit=5):
    url = f"{creds['store_url']}/wp-json/wc/v3/products"
    resp = requests.get(
        url,
        auth=_woo_auth(creds['api_key']),
        params={'per_page': limit, 'status': 'publish'},
        timeout=15,
    )
    if resp.status_code != 200:
        return []

    products = resp.json() or []
    snippets = []
    for product in products[:limit]:
        title = product.get('name', 'Untitled')
        price = product.get('price', 'N/A')
        snippets.append(f"- {title} (price: {price})")
    return snippets


def _fetch_product_snippets(creds, limit=5):
    store_type = creds['store_type']
    if store_type == 'shopify':
        return _fetch_shopify_products(creds, limit=limit)
    if store_type == 'woocommerce':
        return _fetch_woo_products(creds, limit=limit)
    return []


def build_store_assistant_support(user_id, user_message, fallback_user_id=None, allow_global_fallback=False):
    """
    Build e-commerce support payload for the assistant.

    Returns:
        dict: {
            'enabled': bool,
            'direct_reply': str,
            'system_context': str,
        }
    """
    support = {'enabled': False, 'direct_reply': '', 'system_context': ''}

    creds = get_active_ecommerce_credentials(user_id)
    if not creds and fallback_user_id is not None:
        creds = get_active_ecommerce_credentials(fallback_user_id)
    if not creds and allow_global_fallback:
        creds = get_latest_active_ecommerce_credentials(exclude_user_id=user_id)

    catalog_query = _is_product_query(user_message) or _is_catalog_query(user_message)

    if not creds:
        if catalog_query:
            support['enabled'] = True
            support['system_context'] = (
                "Store context is not configured for this account. "
                "Do not invent products or prices. Tell the user to connect a Shopify or WooCommerce store in Settings before asking for product details."
            )
            support['direct_reply'] = (
                "I can't show store products yet because no active store is connected. "
                "Please add your Shopify or WooCommerce store in Settings, then ask again."
            )
        return support

    support['enabled'] = True
    store_type = creds['store_type']
    store_url = creds['store_url']

    order_ref = _extract_order_reference(user_message)
    is_order_query = _is_order_query(user_message)
    if order_ref:
        order = _fetch_order_summary(creds, order_ref)
        if order:
            amount = f"{order['total']} {order['currency']}".strip()
            support['direct_reply'] = (
                f"Order {order['label']} status: {order['status']}. "
                f"Total: {amount}."
            )
            return support

        support['direct_reply'] = (
            f"I could not find order #{order_ref} in your {store_type} store. "
            "Please verify the order number and try again."
        )
        return support

    if is_order_query and not order_ref:
        support['direct_reply'] = 'Please share your order number so I can check the status.'
        return support

    if catalog_query:
        candidate_creds = [creds]
        if allow_global_fallback:
            excluded_ids = {user_id}
            if fallback_user_id is not None:
                excluded_ids.add(fallback_user_id)
            candidate_creds.extend(list(_iter_active_ecommerce_credentials(exclude_user_ids=excluded_ids)))

        for candidate in candidate_creds:
            if not candidate:
                continue

            products = _fetch_product_snippets(candidate, limit=5)
            if not products:
                continue

            support['system_context'] = (
                f"Store context ({candidate['store_type']} - {candidate['store_url']}):\n"
                "Latest products:\n"
                + '\n'.join(products)
                + "\nUse this store data when answering product/price questions."
            )
            support['direct_reply'] = (
                f"Here are some products from our {candidate['store_type']} store:\n"
                + '\n'.join(products)
            )
            return support

        support['system_context'] = (
            f"Store context ({store_type} - {store_url}):\n"
            "Product data could not be loaded.\n"
            "Do not invent products or prices. Explain that the store catalog is temporarily unavailable."
        )
        support['direct_reply'] = (
            f"I found your {store_type} store connection, but I couldn't load products right now. "
            "Please verify the store URL, API key, and that products are published."
        )
        return support

    return support
