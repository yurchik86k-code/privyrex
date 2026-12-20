import base64
import copy
import json
from pathlib import Path
import pytest
from privyrex import PrivacyEngine, Policy, PolicyError, DataError, KeyError

ROOT = Path(__file__).resolve().parents[1]

def rule(method, classification="pii", **options):
    return {"method": method, "classification": classification, **options}

def config(method="hmac_sha256", **options):
    return {"policy_id":"test", "version":"1", "key":{"env":"PRX_TEST_KEY", "version":"1"}, "columns":{"id":rule(method, **options)}}

@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("PRX_TEST_KEY", base64.b64encode(bytes(range(32))).decode())
    monkeypatch.setenv("PRIVYREX_DEMO_KEY_V1", base64.b64encode(bytes(range(32))).decode())

def token(value="abc", domain="customer", version="1"):
    p = config(domain=domain)
    p["key"]["version"] = version
    return PrivacyEngine.from_dict(p).transform([{"id":value}])[0]["id"]

def test_hmac_repeat():
    assert token() == token()
    assert len(token()) == 69 and token().startswith("prx1_")

def test_hmac_known_vector():
    import hashlib, hmac
    expected = hmac.new(bytes(range(32)), b'["privyrex:hmac:v1","1","customer","str","abc"]', hashlib.sha256).hexdigest()
    assert token() == "prx1_" + expected

@pytest.mark.parametrize("other", ["ABC", " abc", "abc ", "def"])
def test_no_implicit_normalization(other):
    assert token() != token(other)

def test_domain_isolation():
    assert token() != token(domain="other")

def test_key_version_isolation():
    assert token() != token(version="2")

def test_type_isolation():
    assert token(1) != token("1")

def test_key_rotation(monkeypatch):
    before = token()
    monkeypatch.setenv("PRX_TEST_KEY", base64.b64encode(b"b"*32).decode())
    assert before != token()

@pytest.mark.parametrize("value", [None, "bad", "YQ==", ""])
def test_bad_key(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("PRX_TEST_KEY")
    else:
        monkeypatch.setenv("PRX_TEST_KEY", value)
    with pytest.raises(KeyError):
        token()

@pytest.mark.parametrize("method,options,value,expected", [
    ("mask", {"keep_first":2,"keep_last":2}, "12345678", "12****78"),
    ("mask", {"keep_first":2,"keep_last":2}, "1234", "****"),
    ("mask", {"keep_first":0,"keep_last":0}, "abc", "***"),
    ("mask", {"keep_first":1,"keep_last":0}, "abc", "a**"),
    ("redact", {}, "secret", "[REDACTED]"),
    ("suppress", {}, "secret", None),
    ("generalize_int", {"width":5}, 37, 35),
    ("generalize_int", {"width":5}, -1, -5),
    ("date_generalize", {"granularity":"year"}, "2024-02-29", "2024"),
    ("date_generalize", {"granularity":"month"}, "2024-02-29", "2024-02"),
    ("hmac_sha256", {"domain":"customer"}, None, None),
])
def test_transforms(method, options, value, expected):
    assert PrivacyEngine.from_dict(config(method, **options)).transform([{"id":value}]) == [{"id":expected}]

@pytest.mark.parametrize("method,options,value", [
    ("mask", {"keep_first":1,"keep_last":1}, 123),
    ("hmac_sha256", {"domain":"x"}, True),
    ("hmac_sha256", {"domain":"x"}, 1.0),
    ("generalize_int", {"width":5}, True),
    ("date_generalize", {"granularity":"year"}, "2023-02-29"),
    ("date_generalize", {"granularity":"year"}, "sensitive-invalid-date"),
    ("redact", {}, {"nested":"secret"}),
    ("redact", {}, float("inf")),
])
def test_unsupported_data(method,options,value):
    with pytest.raises(DataError) as err:
        PrivacyEngine.from_dict(config(method, **options)).transform([{"id":value}])
    assert "sensitive-invalid-date" not in str(err.value)

@pytest.mark.parametrize("row", [{"id":"abc","unexpected_secret":"secret"}, {}, {"other":"abc"}, None])
def test_schema_fail_closed(row):
    with pytest.raises(DataError) as err:
        PrivacyEngine.from_dict(config(domain="x")).transform([row])
    assert "unexpected_secret" not in str(err.value)

@pytest.mark.parametrize("bad_rule", [rule("keep"), rule("keep", "quasi"), rule("unknown"), rule("mask",keep_first=True,keep_last=1), rule("mask",keep_first=1), rule("hmac_sha256",domain=""), rule("suppress",extra=1), rule("generalize_int",width=0), rule("date_generalize",granularity="day")])
def test_policy_validation(bad_rule):
    p=config(domain="x")
    p["columns"]["id"] = bad_rule
    with pytest.raises(PolicyError):
        Policy.from_dict(p)

def test_missing_key_config():
    p=config(domain="x"); del p["key"]
    with pytest.raises(PolicyError):
        Policy.from_dict(p)

@pytest.mark.parametrize("suffix,content", [("yaml","policy_id: a\npolicy_id: b\n"),("json",'{"policy_id":"a","policy_id":"b"}'),("yaml","x: &a [1]\ny: *a"),("yaml","x: !!python/object:evil {}"),("yaml","["),("json","{")])
def test_strict_parser(tmp_path,suffix,content):
    path=tmp_path / ("policy."+suffix); path.write_text(content)
    with pytest.raises(PolicyError):
        Policy.from_file(path)

def test_json_file(tmp_path):
    p=tmp_path / "policy.json"; p.write_text(json.dumps(config(domain="x")))
    assert PrivacyEngine.from_file(p).transform([{"id":"abc"}])[0]["id"].startswith("prx1_")

def test_input_unchanged_audit_no_raw():
    rows=[{"id":"raw-secret-value"}]; original=copy.deepcopy(rows)
    result=PrivacyEngine.from_dict(config(domain="x")).transform_records(rows)
    assert rows==original and result.data != rows
    assert "raw-secret-value" not in repr(result) and "raw-secret-value" not in json.dumps(result.audit.to_dict())
    assert result.audit.rows_processed==1 and result.audit.method_counts=={"hmac_sha256":1}

def test_keep_non_pii():
    p=config(domain="x"); p["columns"]["id"]=rule("keep","non_pii")
    assert PrivacyEngine.from_dict(p).transform([{"id":7}])==[{"id":7}]

def test_policy_immutable():
    p=config(domain="x"); policy=Policy.from_dict(p)
    p["columns"]["id"]["domain"]="other"
    assert policy.columns["id"].options["domain"]=="x"
    with pytest.raises(TypeError):
        policy.columns["id"].options["domain"]="other"

def test_pandas_join():
    pd=pytest.importorskip("pandas")
    customers=pd.DataFrame([{"customer_id":"a","full_name":"secret name","phone":"0000000","iin":"secret iin","age":37,"birth_date":"1989-01-01","status":"active"}], index=["secret index"])
    orders=pd.DataFrame([{"customer_id":"a","order_id":"o1","amount":100},{"customer_id":"a","order_id":"o2","amount":200}])
    c=PrivacyEngine.from_yaml(ROOT/"examples/customers.yaml").transform_pandas(customers)
    o=PrivacyEngine.from_yaml(ROOT/"examples/orders.yaml").transform_pandas(orders)
    joined=o.data.merge(c.data,on="customer_id",validate="many_to_one")
    assert len(joined)==2 and joined.amount.sum()==300 and c.data.iin.isna().all()
    assert list(c.data.index)==[0] and customers.full_name.iloc[0]=="secret name"
    assert c.data.customer_id.iloc[0]==o.data.customer_id.iloc[0]

def test_pandas_duplicate_empty_schema_and_null():
    pd=pytest.importorskip("pandas")
    e=PrivacyEngine.from_dict(config(domain="x"))
    for frame in [pd.DataFrame(columns=["wrong"]),pd.DataFrame([[1,2]],columns=["id","id"])]:
        with pytest.raises(DataError): e.transform_pandas(frame)
    r=e.transform_pandas(pd.DataFrame({"id":[pd.NA,None,float("nan")]}))
    assert r.data.id.tolist()==[None,None,None]
    assert e.transform_pandas(pd.DataFrame(columns=["id"])).audit.rows_processed==0

def test_manual_policy_cannot_bypass_validation():
    from privyrex.policy import Rule
    policy = Policy("manual", "1", None, None, {"id": Rule("keep", "pii", {})})
    with pytest.raises(PolicyError):
        PrivacyEngine(policy)

def test_custom_provider_errors_are_sanitized():
    class BrokenProvider:
        def get_key(self, reference, version):
            raise RuntimeError("raw-secret-do-not-expose")
    with pytest.raises(KeyError) as err:
        PrivacyEngine.from_dict(config(domain="x"), BrokenProvider()).transform([{"id":"abc"}])
    assert "raw-secret" not in str(err.value)
    assert err.value.__suppress_context__
