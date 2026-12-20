import json
import pytest
import pandas as pd
from privyrex import PIIScanner, Detector, PrivacyEngine, Policy, DataError, PolicyError
from privyrex.detectors import kz_checksum, kz_iin, kz_bin, ru_inn, ru_snils, card, kz_iban, email, phone

# Arithmetic fixtures only; no registry lookup or real customer records.
@pytest.mark.parametrize('fn,value,expected',[
    (kz_checksum,'123456789013',True),
    (kz_checksum,'123456789014',False),
    (kz_checksum,'000000000000',False),
    (kz_checksum,'12345678901',False),
    (kz_checksum,'１２３４５６７８９０１４',False),
    (ru_inn,'1234567894',True),
    (ru_inn,'1234567895',False),
    (ru_inn,'123456789047',True),
    (ru_inn,'123456789048',False),
    (ru_snils,'112-233-445 95',True),
    (ru_snils,'11223344595',True),
    (ru_snils,'11223344596',False),
    (ru_snils,'00100199800',False),
    (card,'4242 4242 4242 4242',True),
    (card,'4242424242424243',False),
    (card,'0000000000000000',False),
    (card,'4242x424242424242',False),
    (email,'test@example.invalid',True),
    (email,'test..user@example.invalid',False),
    (email,'test@example',False),
    (email,'text test@example.invalid',False),
    (phone,'+7 (700) 000-00-00',True),
    (phone,'+77000000000',True),
    (phone,'+7700000000',False),
    (phone,'1234567890',False),
    (kz_iban,'KZ86125KZT5004100100',True),
    (kz_iban,'KZ87125KZT5004100100',False),
    (kz_iban,'KZ86 125K ZT50 0410 0100',True),
    (kz_iban,'GB82WEST12345698765432',False),
])
def test_detectors(fn,value,expected):
    assert fn(value) is expected


def test_kz_cycles_and_bin():
    # Construct synthetic fixtures for both branches including rejected second remainder 10.
    cases={}
    for i in range(10000):
        s=f'241240{i:05d}'
        first=sum(int(x)*w for x,w in zip(s,range(1,12)))%11
        second=sum(int(x)*w for x,w in zip(s,(3,4,5,6,7,8,9,10,11,1,2)))%11
        branch='first' if first!=10 else 'second' if second!=10 else 'reject'
        if branch not in cases:
            cases[branch]=s+str(first if first!=10 else second if second!=10 else 0)
        if len(cases)==3: break
    assert len(cases)==3
    assert kz_bin(cases['first']) and kz_bin(cases['second'])
    assert kz_iin(cases['first']) # overlap retained, not proof of IIN
    assert not kz_checksum(cases['reject'])


def test_reports_and_draft():
    df=pd.DataFrame({'email':['test@example.invalid',None,'no match'], 'amount':[10,20,30], 'full_name':['TEST A','TEST B','TEST C']})
    report=PIIScanner().scan_pandas(df)
    data=report.to_dict()
    assert report.total_rows==3 and report.sampled_rows==3
    assert data['review_required'] is True
    assert data['columns'][0]['findings'][0]['matches']==1
    assert data['columns'][0]['findings'][0]['match_rate']==0.5
    assert data['columns'][1]['status']=='unknown'
    assert data['columns'][2]['findings'][0]['kind']=='PERSON_NAME'
    assert 'test@example.invalid' not in repr(report)+json.dumps(data)+report.generate_yaml()
    assert 'TEST A' not in repr(report)
    policy=report.generate_policy()
    assert all(r['method']=='suppress' for r in policy['columns'].values())
    result=PrivacyEngine.from_dict(policy).transform_pandas(df)
    assert result.data.isna().all().all()
    assert df.iloc[0,0]=='test@example.invalid'


def test_sampling_and_coverage():
    df=pd.DataFrame({'x':[None, float('nan'), pd.NA, ['nested'], 'x'*600, ' ', 'test@example.invalid']})
    report=PIIScanner(max_rows=6).scan_pandas(df)
    col=report.columns[0]
    assert (report.total_rows,report.sampled_rows)==(7,6)
    assert (col.eligible_values,col.skipped_values,col.null_values)==(0,3,3)
    assert col.status=='unknown'
    assert report.generate_policy()['columns']['x']['method']=='suppress'


def test_empty_frame():
    report=PIIScanner().scan_pandas(pd.DataFrame(columns=['phone','unknown']))
    assert report.sampled_rows==0 and report.columns[0].findings[0].match_rate is None
    assert report.columns[0].status=='candidate'


def test_records_schema_order_and_sample():
    report=PIIScanner(max_rows=1).scan_records([{'a':'test@example.invalid','b':2},{'b':3,'a':None}])
    assert report.sampled_rows==1 and report.columns[0].findings[0].kind=='EMAIL'
    with pytest.raises(DataError):
        PIIScanner(max_rows=1).scan_records([{'a':1},{'b':2}])


@pytest.mark.parametrize('frame',[pd.DataFrame(),pd.DataFrame([[1,2]],columns=['x','x']),pd.DataFrame([[1]],columns=[1])])
def test_invalid_frame(frame):
    with pytest.raises(DataError): PIIScanner().scan_pandas(frame)


def test_unicode_schema_draft_rejected_not_renamed():
    report=PIIScanner().scan_records([{'телефон':None}])
    assert report.columns[0].findings[0].kind=='PHONE'
    with pytest.raises(PolicyError): report.generate_policy()


def test_plugin_and_error_sanitization():
    d=Detector('CUSTOM',lambda s:s=='secret',('custom',))
    report=PIIScanner(detectors=[d]).scan_records([{'custom':'secret'}])
    assert report.columns[0].findings[0].matches==1
    assert 'secret' not in repr(report)
    def fail(s): raise ValueError(s)
    with pytest.raises(DataError, match='Discovery detector failed') as e:
        PIIScanner(detectors=[Detector('CUSTOM',fail)]).scan_records([{'x':'secret'}])
    assert 'secret' not in str(e.value)


@pytest.mark.parametrize('kwargs',[{'max_rows':0},{'max_rows':True},{'max_chars':1},{'max_chars':5000},{'detectors':[Detector('bad',lambda s:True)]}])
def test_invalid_config(kwargs):
    with pytest.raises(DataError): PIIScanner(**kwargs)


def test_draft_roundtrip(tmp_path):
    report=PIIScanner().scan_records([{'phone':'bad','unknown':'secret'}])
    p=tmp_path/'draft.yaml'; p.write_text(report.generate_yaml(),encoding='utf-8')
    policy=Policy.from_file(p)
    assert all(r.method=='suppress' for r in policy.columns.values())
