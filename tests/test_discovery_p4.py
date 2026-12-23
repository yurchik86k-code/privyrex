"""Additive trusted custom detectors, compatibility, and bounded validation."""
from contextlib import contextmanager
import itertools
import json
import re
from unittest.mock import MagicMock, patch

import pytest

from privyrex import (
    ClickHouseAdapter, ClickHouseTableRef, DataError, Detector, PIIScanner,
    PostgresAdapter, TableRef,
)
from privyrex.detectors import DEFAULT_DETECTORS, HEADER_ONLY


def detector(kind='ORG_PATIENT_CODE', aliases=('patient_code',)):
    return Detector(kind, lambda s: re.fullmatch(r'PT-[0-9]{6}', s) is not None, aliases)


def by_name(report, *, context=False):
    return {c['name']: c for c in report.summary(include_context=context)['columns']}


def kinds(column):
    return [f['kind'] for f in column['findings']]


def test_additive_preserves_builtins_and_reports_only_counts():
    records = [
        {'email': 'a@example.invalid', 'opaque': 'PT-000001', 'patient_code': 'unknown', 'amount': 42},
        {'email': None, 'opaque': 'PT-000002', 'patient_code': 'PT-000003', 'amount': 10},
    ]
    baseline = PIIScanner().scan_records(records)
    scan = PIIScanner(extra_detectors=[detector()])
    assert scan.detectors[:-1] == DEFAULT_DETECTORS
    report = scan.scan_records(records)
    data = by_name(report, context=True)
    for name, old in by_name(baseline).items():
        assert all(f in data[name]['findings'] for f in old['findings'])
    assert kinds(data['email']) == ['EMAIL']
    assert data['opaque']['findings'] == [
        {'kind':'ORG_PATIENT_CODE', 'matches':2,'header_hint':False,'match_rate':1.0}]
    f = next(f for f in data['patient_code']['findings'] if f['kind']=='ORG_PATIENT_CODE')
    assert f == {'kind':'ORG_PATIENT_CODE','matches':1,'header_hint':True,'match_rate':0.5}
    assert data['opaque']['context']['standard_kinds'] == ['ORG_PATIENT_CODE']
    assert data['opaque']['context']['review_required']
    assert all(c['method']=='suppress' for c in report.generate_policy()['columns'].values())
    for payload in (repr(report), json.dumps(report.summary(include_context=True)), report.generate_yaml()):
        for raw in ('a@example.invalid','PT-000001','PT-000002','PT-000003'):
            assert raw not in payload


def test_header_only_custom_hint_and_unknown():
    data = by_name(PIIScanner(extra_detectors=[detector()]).scan_records([
        {'customerPatientCode': None, 'unrelated': 'ordinary'}]))
    assert data['customerPatientCode']['status']=='candidate'
    assert data['customerPatientCode']['findings'][0] == {
        'kind':'ORG_PATIENT_CODE','matches':0,'header_hint':True,'match_rate':None}
    assert data['unrelated']['status']=='unknown'


def test_multiple_custom_kinds_and_overlap_with_builtin():
    extras = [
        Detector('ORG_CONTACT', lambda s: s.endswith('@example.invalid')),
        Detector('ORG_SECONDARY_CONTACT', lambda s: s.endswith('@example.invalid')),
    ]
    col = by_name(PIIScanner(extra_detectors=extras).scan_records(
        [{'x':'a@example.invalid'}]),context=True)['x']
    assert kinds(col) == ['EMAIL','ORG_CONTACT','ORG_SECONDARY_CONTACT']
    assert col['context']['multiple_candidates']
    assert col['context']['standard_kinds'] == kinds(col)


@pytest.mark.parametrize('container', [list,tuple,iter])
def test_iterable_registration_is_local_and_snapshotted(container):
    items=[detector()]
    scanner=PIIScanner(extra_detectors=container(items))
    items.clear()
    assert len(scanner.detectors)==len(DEFAULT_DETECTORS)+1
    assert PIIScanner().detectors == DEFAULT_DETECTORS


@pytest.mark.parametrize('extras', [None,[],()])
def test_empty_extensions_preserve_default(extras):
    rows=[{'email':'a@example.invalid','x':'PT-000001'}]
    assert PIIScanner(extra_detectors=extras).scan_records(rows).summary(include_context=True) == (
        PIIScanner().scan_records(rows).summary(include_context=True))


def test_legacy_replacement_can_still_override_builtin_kind_and_alias_limits():
    d=Detector('EMAIL',lambda s:False,('email',))
    s=PIIScanner(detectors=[d])
    assert s.detectors==(d,)
    assert by_name(s.scan_records([{'email_status':'pending'}]))['email_status']['findings'][0]['header_hint']
    assert by_name(s.scan_records([{'opaque':'a@example.invalid'}]))['opaque']['status']=='unknown'
    odd=detector('ORG_LEGACY',('x','X',' '*4,'x'*129))
    assert PIIScanner(detectors=[odd]).detectors == (odd,)
    assert PIIScanner(detectors=[]).detectors == ()


@pytest.mark.parametrize('kwargs', [
    {'detectors': [], 'extra_detectors': []},
    {'detectors': (), 'extra_detectors': [detector()]},
    {'detectors': [detector()], 'extra_detectors': ()},
])
def test_modes_mutually_exclusive(kwargs):
    with pytest.raises(DataError,match='either detectors or extra_detectors'):
        PIIScanner(**kwargs)


@pytest.mark.parametrize('kind',sorted({d.kind for d in DEFAULT_DETECTORS}|set(HEADER_ONLY)))
def test_builtin_and_schema_only_kinds_reserved_for_additive(kind):
    with pytest.raises(DataError,match='Invalid discovery detector'):
        PIIScanner(extra_detectors=[detector(kind)])


@pytest.mark.parametrize('kind',['','a','ORG-ID','ORG ID','1ORG','A'*65,'КОД',None,7])
def test_invalid_kind(kind):
    with pytest.raises(DataError):
        PIIScanner(extra_detectors=[detector(kind)])


@pytest.mark.parametrize('aliases',[
    [], ('',), (' ',), ('---',), ('x','X'), ('patientCode','patient_code'),
    ('a'*129,), tuple(f'a{i}' for i in range(65)), (1,), (None,), 'patient_code',
])
def test_invalid_aliases(aliases):
    with pytest.raises(DataError):
        PIIScanner(extra_detectors=[detector(aliases=aliases)])


def test_alias_boundary_and_multilingual():
    aliases=tuple(f'а{i}' for i in range(63))+('x'*128,)
    assert PIIScanner(extra_detectors=[detector(aliases=aliases)])
    assert 'ORG_PATIENT_CODE' in kinds(by_name(
        PIIScanner(extra_detectors=[detector(aliases=('код_пациента',))]).scan_records(
            [{'код_пациента':'not-matched'}]))['код_пациента'])


@pytest.mark.parametrize('bad',[None,1,{},'',b'',bytearray(),[None],[object()],['detector']])
def test_invalid_collection(bad):
    if bad is None:  # None means no extras
        assert PIIScanner(extra_detectors=bad).detectors == DEFAULT_DETECTORS
    else:
        with pytest.raises(DataError):
            PIIScanner(extra_detectors=bad)


def test_duplicate_custom_kind_rejected_even_distinct_aliases():
    with pytest.raises(DataError):
        PIIScanner(extra_detectors=[detector(),detector(aliases=('different',))])


def test_builtin_object_cannot_be_added_twice():
    with pytest.raises(DataError):
        PIIScanner(extra_detectors=[DEFAULT_DETECTORS[0]])


def test_detector_count_caps_iterators():
    limit=64-len(DEFAULT_DETECTORS)
    assert len(PIIScanner(extra_detectors=(detector(f'ORG_{i}') for i in range(limit))).detectors)==64
    calls=[]
    def unbounded():
        for i in itertools.count():
            calls.append(i)
            yield detector(f'ORG_{i}')
    with pytest.raises(DataError,match='Too many'):
        PIIScanner(extra_detectors=unbounded())
    assert len(calls)==limit+1
    calls.clear()
    with pytest.raises(DataError,match='Too many'):
        PIIScanner(detectors=unbounded())
    assert len(calls)==65


def test_iterator_exception_sanitized():
    def broken():
        yield detector()
        raise RuntimeError('secret-configuration')
    with pytest.raises(DataError) as e:
        PIIScanner(extra_detectors=broken())
    assert 'secret-configuration' not in str(e.value)
    assert e.value.__context__ is None


@pytest.mark.parametrize('bad',[None,0,1,'truth',[],{},object()])
def test_non_bool_callback_fails_closed(bad):
    s=PIIScanner(extra_detectors=[Detector('ORG_BAD',lambda v:bad)])
    with pytest.raises(DataError,match='Discovery detector failed'):
        s.scan_records([{'x':'PT-000001'}])


def test_callback_error_sanitized_for_both_modes():
    def fail(value):
        raise RuntimeError(value)
    for mode in ('detectors','extra_detectors'):
        scanner=PIIScanner(**{mode:[Detector('ORG_FAIL',fail)]})
        with pytest.raises(DataError,match='Discovery detector failed') as e:
            scanner.scan_records([{'x':'private-value'}])
        assert 'private-value' not in str(e.value)
        assert e.value.__context__ is None


async def async_pred(s):
    return True


async def async_generator_pred(s):
    yield True


def generator_pred(s):
    yield True


class AsyncCallable:
    async def __call__(self,s):
        return True


@pytest.mark.parametrize('fn',[async_pred,async_generator_pred,generator_pred,AsyncCallable(),None,42])
def test_invalid_predicate_at_configuration(fn):
    with pytest.raises(DataError):
        PIIScanner(extra_detectors=[Detector('ORG_CUSTOM',fn)])


def test_sync_callable_object():
    class Matcher:
        def __call__(self, value):
            return value=='PT-000001'
    assert 'ORG_CUSTOM' in kinds(by_name(
        PIIScanner(extra_detectors=[Detector('ORG_CUSTOM',Matcher())]).scan_records(
            [{'x':'PT-000001'}]))['x'])


def test_max_rows_max_chars_and_eligible_values_bound_callback():
    seen=[]
    def observe(s):
        seen.append(s)
        return s.startswith('PT-')
    s=PIIScanner(max_rows=2,max_chars=32,extra_detectors=[Detector('ORG_OBSERVE',observe)])
    report=s.scan_records([
        {'a':'  PT-000001  ','b':None,'c':'x'*33,'d':42,'e':False},
        {'a':'PT-000002','b':' ','c':1.5,'d':-5,'e':None},
        {'a':'PT-000003','b':'beyond','c':'beyond','d':999,'e':'beyond'},
    ])
    assert seen==['PT-000001','42','PT-000002','-5']
    assert report.sampled_rows==2 and report.total_rows==3


def test_pandas_matches_records():
    pd=pytest.importorskip('pandas')
    data=[{'email':'a@example.invalid','patient_code':'PT-000001'},
          {'email':None,'patient_code':None}]
    s=PIIScanner(extra_detectors=[detector()])
    assert s.scan_records(data).summary(include_context=True)==s.scan_pandas(
        pd.DataFrame(data,dtype=object)).summary(include_context=True)


def test_postgresql_adapter_forwards_extra_detectors_and_keeps_sample_metadata():
    conn=MagicMock()
    conn.cursor.return_value.__enter__.return_value.fetchmany.return_value=[('a@example.invalid','PT-000001')]
    @contextmanager
    def session(*args):
        yield conn,MagicMock(),'table',(('email',25),('opaque',25))
    with patch('privyrex.postgres._read_session',session):
        r=PostgresAdapter('PRX_SOURCE').scan(TableRef('raw','t'),max_rows=2,extra_detectors=[detector()])
    d=by_name(r,context=True)
    assert kinds(d['email'])==['EMAIL'] and kinds(d['opaque'])==['ORG_PATIENT_CODE']
    assert r.summary()['total_rows'] is None and r.summary()['sampling']=='unordered_sample'
    assert r.generate_policy()['columns']['opaque']['method']=='suppress'


def test_clickhouse_adapter_forwards_extra_detectors_and_keeps_sample_metadata():
    @contextmanager
    def client(*args):
        yield object()
    @contextmanager
    def stream(*args,**kwargs):
        assert kwargs['limit']==2
        yield iter([(b'a@example.invalid',b'PT-000001')])
    schema=('uuid',(('email','String'),('opaque','String')))
    with patch('privyrex.clickhouse._client',client),patch('privyrex.clickhouse._require_read_only'),patch(
            'privyrex.clickhouse._schema',return_value=schema),patch('privyrex.clickhouse._stream',stream):
        r=ClickHouseAdapter('PRX_SOURCE').scan(ClickHouseTableRef('raw','t'),max_rows=2,extra_detectors=[detector()])
    d=by_name(r,context=True)
    assert kinds(d['email'])==['EMAIL'] and kinds(d['opaque'])==['ORG_PATIENT_CODE']
    assert r.summary()['total_rows'] is None and r.summary()['sampling']=='unordered_sample'
    assert r.generate_policy()['columns']['opaque']['method']=='suppress'


@pytest.mark.parametrize('adapter,ref,session', [
    (PostgresAdapter,TableRef('raw','t'),'privyrex.postgres._read_session'),
    (ClickHouseAdapter,ClickHouseTableRef('raw','t'),'privyrex.clickhouse._client'),
])
def test_adapter_validates_extras_before_opening_connection(adapter,ref,session):
    with patch(session) as connect:
        with pytest.raises(DataError):
            adapter('PRX_SOURCE').scan(ref,extra_detectors=[detector('EMAIL')])
        connect.assert_not_called()
