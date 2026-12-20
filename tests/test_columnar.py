import base64
import pytest
from privyrex import PrivacyEngine, DataError

pa = pytest.importorskip('pyarrow')
pl = pytest.importorskip('polars')
import pyarrow.parquet as pq


def engine(monkeypatch, **rules):
    monkeypatch.setenv('PRX_TEST_KEY', base64.b64encode(bytes(range(32))).decode())
    return PrivacyEngine.from_dict({'policy_id':'test','version':'1','key':{'env':'PRX_TEST_KEY','version':'1'},'columns':rules})


def rule(method, **kw):
    return {'method':method, 'classification':'non_pii' if method=='keep' else 'pii', **kw}


@pytest.mark.parametrize('method,opts,values', [
    ('keep',{},[1,None,-3]), ('suppress',{},['secret',None,'other']),
    ('redact',{},['secret',None,'other']), ('mask',{'keep_first':1,'keep_last':1},['абвг',None,'😀x']),
    ('hmac_sha256',{'domain':'customer'},['abc',None,'абв']),
    ('hmac_sha256',{'domain':'customer'},[1,None,-1]),
    ('generalize_int',{'width':5},[-1,None,37]),
    ('date_generalize',{'granularity':'month'},['2024-02-29',None,'2020-01-01']),
])
def test_cross_engine(monkeypatch, method, opts, values):
    e=engine(monkeypatch, x=rule(method,**opts))
    expected=e.transform_records([{'x':v} for v in values]).data
    a=e.transform_arrow(pa.table({'x':values}),chunk_size=1)
    b=e.transform_polars(pl.DataFrame({'x':values}),chunk_size=1)
    assert a.data.to_pylist()==b.data.to_dicts()==expected
    assert a.audit.to_dict()==b.audit.to_dict()


def test_nan_and_inf(monkeypatch):
    e=engine(monkeypatch,x=rule('keep'))
    assert e.transform_arrow(pa.table({'x':[1.0,float('nan'),None]})).data.to_pylist()==[{'x':1.0},{'x':None},{'x':None}]
    with pytest.raises(DataError): e.transform_arrow(pa.table({'x':[float('inf')]}))


@pytest.mark.parametrize('table',[pa.table({'y':[1]}),pa.Table.from_arrays([pa.array([1]),pa.array([2])],names=['x','x']),pa.table({'x':[[1]]})])
def test_bad_schema(monkeypatch,table):
    with pytest.raises(DataError): engine(monkeypatch,x=rule('suppress')).transform_arrow(table)


def test_empty_and_metadata(monkeypatch):
    e=engine(monkeypatch,x=rule('redact'))
    schema=pa.schema([pa.field('x',pa.string(),metadata={b'secret':b'raw'})],metadata={b'secret':b'raw'})
    t=pa.Table.from_batches([],schema=schema)
    r=e.transform_arrow(t)
    assert r.data.num_rows==0 and r.data.schema.metadata is None and r.data.schema.field('x').metadata is None
    assert r.data.schema.field('x').type==pa.large_string()


def test_chunks(monkeypatch):
    e=engine(monkeypatch,x=rule('mask',keep_first=1,keep_last=0))
    t=pa.table({'x':pa.chunked_array([['abc','def'],['ghi']])})
    assert e.transform_arrow(t,chunk_size=1).data.to_pylist()==[{'x':'a**'},{'x':'d**'},{'x':'g**'}]


def test_parquet_batch(monkeypatch,tmp_path):
    e=engine(monkeypatch,x=rule('hmac_sha256',domain='customer'),amount=rule('keep'))
    src,dst=tmp_path/'in.parquet',tmp_path/'out.parquet'
    t=pa.table({'x':['a','b','a',None],'amount':[1,2,3,4]})
    pq.write_table(t,src,row_group_size=2)
    audit=e.transform_parquet(src,dst,batch_size=1)
    assert audit.rows_processed==4
    assert pq.read_table(dst).to_pylist()==e.transform_arrow(t).data.to_pylist()
    assert pq.read_table(src).to_pylist()==t.to_pylist()
    with pytest.raises(DataError): e.transform_parquet(src,dst)
    assert not list(tmp_path.glob('.privyrex-*'))


def test_parquet_failure_no_output(monkeypatch,tmp_path):
    e=engine(monkeypatch,x=rule('date_generalize',granularity='year'))
    src,dst=tmp_path/'in.parquet',tmp_path/'out.parquet'
    pq.write_table(pa.table({'x':['2024-01-01','invalid-private-value']}),src,row_group_size=1)
    with pytest.raises(DataError) as err: e.transform_parquet(src,dst,batch_size=1)
    assert 'invalid-private-value' not in str(err.value)
    assert not dst.exists() and not list(tmp_path.glob('.privyrex-*'))


def test_parquet_empty(monkeypatch,tmp_path):
    e=engine(monkeypatch,x=rule('redact'))
    src,dst=tmp_path/'in.parquet',tmp_path/'out.parquet'
    pq.write_table(pa.table({'x':pa.array([],type=pa.string())}),src)
    assert e.transform_parquet(src,dst).rows_processed==0
    assert pq.read_table(dst).num_rows==0


def test_key_resolved_once(tmp_path):
    class Provider:
        calls=0
        def get_key(self, reference, version):
            self.calls+=1
            return bytes(range(32))
    p=Provider()
    e=PrivacyEngine.from_dict({'policy_id':'test','version':'1','key':{'env':'PRX_TEST_KEY','version':'1'},'columns':{'x':rule('hmac_sha256',domain='customer')}},key_provider=p)
    src,dst=tmp_path/'in.parquet',tmp_path/'out.parquet'
    pq.write_table(pa.table({'x':['a','a','a']}),src)
    e.transform_parquet(src,dst,batch_size=1)
    assert p.calls==1
    assert len(set(pq.read_table(dst)['x'].to_pylist()))==1
