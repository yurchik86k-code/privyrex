"""Explainable post-scan context. Neither queue membership nor hints authorize release."""
from __future__ import annotations

# Deliberately narrow token-boundary phrases rather than general words such as
# "code", "number" or "id". A business-like name is only conflicting evidence.
_BUSINESS_IDENTIFIER_HEADERS = (
    'reference_code', 'order_id', 'order_number', 'invoice_id', 'invoice_number',
    'transaction_id', 'transaction_reference', 'product_code', 'product_id',
    'sku', 'shipment_id', 'tracking_number', 'warehouse_id',
    'код_заказа', 'номер_заказа', 'номер_счета', 'код_товара', 'артикул',
    'тапсырыс_нөмірі', 'тауар_коды',
)
_BUSINESS_NAME_HEADERS = (
    'company_name', 'organization_name', 'product_name', 'brand_name',
    'project_name', 'vendor_name', 'название_компании', 'наименование_товара',
    'компания_атауы', 'тауар_атауы',
)
_PERSON_SUBJECTS = frozenset({
    'person', 'personal', 'customer', 'client', 'user', 'patient', 'employee',
    'student', 'member', 'subscriber', 'driver', 'contact', 'individual',
    'клиент', 'пользователь', 'пациент', 'сотрудник', 'ученик', 'адам', 'клиенттің',
    'қызметкер', 'пайдаланушы',
})
_IDENTIFIER_KINDS = frozenset({
    'KZ_IIN', 'KZ_BIN', 'RU_INN', 'RU_SNILS', 'KZ_IBAN', 'PAYMENT_CARD', 'PHONE',
})
_METADATA_SUFFIXES = (
    'status', 'delivery_status', 'verification_status', 'verified', 'is_verified',
    'verification_flag', 'verified_flag', 'opt_in', 'opt_out', 'count', 'cnt',
)


def _terminal_phrase(header: str, phrases: tuple[str, ...]) -> bool:
    return any(header == p or header.endswith('_' + p) for p in phrases)


def explain_context(header: str, findings) -> dict:
    """Use only normalized header and aggregate findings. No raw cell inspection.

    A conflicting candidate is not rejected or classified as non-PII. The
    caller must review both queues, including unknowns for release decisions.
    """
    person_context = bool(_PERSON_SUBJECTS.intersection(header.split('_')))
    identifier_context = not person_context and _terminal_phrase(header, _BUSINESS_IDENTIFIER_HEADERS)
    name_context = not person_context and _terminal_phrase(header, _BUSINESS_NAME_HEADERS)
    standard, conflicts, evidence = [], [], []
    for f in findings:
        signals = []
        if f.header_hint:
            signals.append('header_hint')
        if f.matches:
            signals.append('value_matches')
        if person_context:
            signals.append('personal_subject_header')
        conflict = False
        # Direct hints for this kind override business-like conflicting hints.
        # A real card can be stored in an order_id; retain the original Finding.
        if f.matches and not f.header_hint:
            if identifier_context and f.kind in _IDENTIFIER_KINDS:
                signals.append('business_identifier_header')
                conflict = True
            elif name_context and f.kind == 'PERSON_NAME':
                signals.append('business_name_header')
                conflict = True
        # Header-only person identifiers might be metadata. No value test
        # exists for these IDs, and the original schema candidate stays visible.
        if f.kind == 'PERSON_ID' and f.header_hint and not f.matches and _terminal_phrase(header, _METADATA_SUFFIXES):
            signals.append('metadata_suffix')
            conflict = True
        if len(findings) > 1:
            signals.append('multiple_column_candidates')
        queue = 'context_conflict' if conflict else 'standard'
        (conflicts if conflict else standard).append(f.kind)
        evidence.append({'kind': f.kind, 'review_queue': queue, 'signals': signals})
    return {
        'review_required': True,
        'standard_kinds': standard,
        'conflict_kinds': conflicts,
        'findings': evidence,
        'multiple_candidates': len(findings) > 1,
    }
