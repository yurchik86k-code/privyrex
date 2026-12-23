"""Regression cases for explainable context and preservation of candidates."""
import json
import pytest

from privyrex import PIIScanner, Detector

TEST_CARD = '4111111111111111'  # public test fixture, not a production account number


def scan(column, value, **kwargs):
    return PIIScanner(**kwargs).scan_records([{column: value}])


def contexts(report):
    return {c['name']: c['context'] for c in report.to_dict(include_context=True)['columns']}


def raw_kinds(report):
    return {f.kind for f in report.columns[0].findings}


@pytest.mark.parametrize('column', [
    'reference_code', 'order_id', 'orderNumber', 'invoice_id', 'invoiceNumber',
    'transaction_id', 'transaction_reference', 'product_code', 'product_id',
    'sku', 'shipment_id', 'tracking_number', 'warehouse_id', 'fact_order_id',
    'код_заказа', 'номер_заказа', 'номер_счета', 'код_товара', 'артикул',
    'тапсырыс_нөмірі', 'тауар_коды',
])
def test_business_identifier_conflict_preserves_value_evidence(column):
    r = scan(column, TEST_CARD)
    assert 'PAYMENT_CARD' in raw_kinds(r)
    c = contexts(r)[column]
    assert 'PAYMENT_CARD' in c['conflict_kinds']
    assert 'PAYMENT_CARD' not in c['standard_kinds']
    evidence = next(f for f in c['findings'] if f['kind']=='PAYMENT_CARD')
    assert evidence['signals'] == ['value_matches', 'business_identifier_header']
    assert r.columns[0].status == 'candidate'


@pytest.mark.parametrize('column', [
    'field_01', 'id', 'code', 'number', 'order_id_extra', 'myorder_id',
    'skuvalue', 'customer_order_id', 'person_reference_code', 'patient_invoice_id',
    'client_product_code', 'user_order_id', 'member_tracking_number', 'employee_sku',
    'card_number_order_id', 'pan_reference_code',
])
def test_no_unsupported_or_personal_conflict(column):
    c = contexts(scan(column, TEST_CARD))[column]
    assert 'PAYMENT_CARD' in c['standard_kinds']
    assert 'PAYMENT_CARD' not in c['conflict_kinds']


@pytest.mark.parametrize('column', [
    'company_name','organization_name','product_name','brand_name','project_name',
    'vendor_name','название_компании','наименование_товара','компания_атауы','тауар_атауы',
])
def test_name_conflict_is_not_rejection(column):
    r = scan(column, 'Alice Example')
    assert 'PERSON_NAME' in raw_kinds(r)
    assert 'PERSON_NAME' in contexts(r)[column]['conflict_kinds']
    assert r.columns[0].status == 'candidate'


@pytest.mark.parametrize('column', [
    'client_id','patient_id','employeeId','student_id','member_id','subscriber_id',
    'driver_id','contact_id','customer_key','person_key','идентификатор_клиента',
    'идентификатор_пациента','табельный_номер','клиент_идентификаторы','қызметкер_нөмірі',
])
def test_role_identifier_schema_candidates(column):
    r = scan(column, 'ID-SYNTH-0001')
    f = next(f for f in r.columns[0].findings if f.kind=='PERSON_ID')
    assert f.header_hint and f.matches == 0 and f.match_rate is None
    assert 'PERSON_ID' in contexts(r)[column]['standard_kinds']


@pytest.mark.parametrize('column', [
    'clientName','patient_name','employee_name','student_name',
    'member_name','subscriber_name','имя_клиента','фио_пациента','клиенттің_аты',
])
def test_role_name_schema_candidates(column):
    r = scan(column, '\u00c9lodie')  # mononym, no whole-cell P2 full name match
    f = next(f for f in r.columns[0].findings if f.kind=='PERSON_NAME')
    assert f.header_hint and f.matches == 0
    assert 'PERSON_NAME' in contexts(r)[column]['standard_kinds']


@pytest.mark.parametrize('column', [
    'employee_id_status','patient_id_count','customer_id_verified',
    'student_id_verification_flag','member_id_cnt',
])
def test_identifier_metadata_context(column):
    r = scan(column, 'pending')
    assert 'PERSON_ID' in raw_kinds(r)
    assert 'PERSON_ID' in contexts(r)[column]['conflict_kinds']


def test_personal_name_context_does_not_conflict():
    c = contexts(scan('customer_company_name', 'Alice Example'))['customer_company_name']
    assert 'PERSON_NAME' in c['standard_kinds']


def test_actual_email_found_in_business_id_is_not_moved():
    c = contexts(scan('order_id', 'synthetic@example.invalid'))['order_id']
    assert 'EMAIL' in c['standard_kinds']
    assert 'EMAIL' not in c['conflict_kinds']


def test_ip_not_assumed_safe_due_to_infrastructure_header():
    c = contexts(scan('server_ip', '192.0.2.20'))['server_ip']
    assert 'IP_ADDRESS' in c['standard_kinds']


def test_multiple_column_candidates_different_rows():
    r = PIIScanner().scan_records([{'reference_code': TEST_CARD},
                                   {'reference_code': 'synthetic@example.invalid'}])
    c = contexts(r)['reference_code']
    assert c['multiple_candidates']
    assert 'EMAIL' in c['standard_kinds'] and 'PAYMENT_CARD' in c['conflict_kinds']
    assert set(c['standard_kinds'] + c['conflict_kinds']) == raw_kinds(r)
    assert all('multiple_column_candidates' in f['signals'] for f in c['findings'])


def test_public_report_backward_compatible_and_no_values():
    row = {'reference_code': TEST_CARD, 'patient_id': 'ID-SYNTH-SECRET',
           'event_date': '1992-01-01', 'field_09': 'Alice Example', 'count': None}
    r = PIIScanner().scan_records([row])
    old = r.to_dict()
    extended = r.to_dict(include_context=True)
    assert r.summary() == old and r.summary(include_context=True) == extended
    for col in extended['columns']:
        c = col.pop('context')
        assert c['review_required']
        assert sorted(c['standard_kinds'] + c['conflict_kinds']) == sorted(f['kind'] for f in col['findings'])
    assert old == extended
    payload = json.dumps(r.to_dict(include_context=True), ensure_ascii=False)
    for value in row.values():
        if value is not None:
            assert value not in payload
    policy = r.generate_policy()
    assert all(v['method'] == 'suppress' for v in policy['columns'].values())
    assert 'BIRTH_DATE' not in {f.kind for col in r.columns for f in col.findings}


def test_null_empty_and_unknown_always_review():
    r = PIIScanner().scan_records([{'opaque': None, 'employee_id': None, 'amount': 1}])
    c = contexts(r)
    for name in ('opaque','amount'):
        assert c[name] == {'review_required': True,'standard_kinds': [],'conflict_kinds': [],
                           'findings': [],'multiple_candidates': False}
    assert 'PERSON_ID' in c['employee_id']['standard_kinds']


def test_caller_defined_detector_kind_not_modified():
    custom = Detector('CUSTOM_ID', lambda s: s.startswith('ID-'), ('custom',))
    r = scan('order_id', 'ID-SYNTH-0001', detectors=(custom,))
    c = contexts(r)['order_id']
    assert c['standard_kinds'] == ['CUSTOM_ID'] and not c['conflict_kinds']


def test_pandas_and_records_context_match():
    pd = pytest.importorskip('pandas')
    rows = [{'product_code': TEST_CARD, 'patient_id':'ID-SYNTH-0001'},
            {'product_code': None, 'patient_id': None}]
    scanner = PIIScanner()
    assert scanner.scan_records(rows).to_dict(include_context=True) == scanner.scan_pandas(
        pd.DataFrame(rows, dtype=object)).to_dict(include_context=True)


@pytest.mark.parametrize('adapter', ['PostgresDiscovery', 'ClickHouseDiscovery'])
def test_database_discovery_wrapper_forwards_optional_context(adapter):
    import privyrex
    report = scan('reference_code',TEST_CARD)
    wrapper = getattr(privyrex, adapter)(report, 1000)
    default = wrapper.summary()
    extended = wrapper.summary(include_context=True)
    assert default['total_rows'] is None and default['sampling']=='unordered_sample'
    assert default['sample_limit']==1000 and default['sampled_rows']==1
    assert extended['columns'][0].pop('context')['conflict_kinds']==['PAYMENT_CARD']
    assert extended == default
    assert wrapper.generate_policy()['columns']['reference_code']['method']=='suppress'
