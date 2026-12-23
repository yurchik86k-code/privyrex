"""Discovery Core P1 regression tests, using synthetic and documentation IP values."""
import json
import pandas as pd
import pytest
from privyrex import Detector, PIIScanner
from privyrex.detectors import ip_address


@pytest.mark.parametrize("value", [
    "192.0.2.1", "0.0.0.0", "255.255.255.255", "198.51.100.17",
    "::", "::1", "2001:db8::1", "2001:0DB8:0000:0000:0000:0000:0000:0001",
    "::ffff:192.0.2.1", "2001:db8:0:1::5",
])
def test_ip_valid(value):
    assert ip_address(value) is True


@pytest.mark.parametrize("value", [
    "", "123456789", "192.0.2", "192.0.2.256", "192.000.2.1",
    "192.0.2.1:443", "192.0.2.1/24", "https://192.0.2.1",
    "prefix 192.0.2.1", "192.0.2.1 suffix", "１９２.０.２.１",
    "2001:db8:0:0:0:0:1", "2001:db8::1::2", "2001:db8::gg", "2001:db8::1/64",
    "[2001:db8::1]", "[2001:db8::1]:443", "fe80::1%eth0",
    "ab:cd:ef:01:23:45", "2001:db8::1,192.0.2.1",
])
def test_ip_invalid(value):
    assert ip_address(value) is False


def by_kind(column):
    return {f.kind: f for f in column.findings}


def test_opaque_ip_detection_and_counts_without_value_leak():
    data = pd.DataFrame({"field_08": ["192.0.2.1", "2001:db8::1", "bad", None, " "]})
    report = PIIScanner().scan_pandas(data)
    col = report.columns[0]
    f = by_kind(col)["IP_ADDRESS"]
    assert (col.eligible_values, col.null_values, col.skipped_values) == (3, 1, 1)
    assert (f.matches, f.header_hint, f.match_rate) == (2, False, 0.6667)
    assert set(by_kind(col)) == {"IP_ADDRESS"}
    for output in (repr(report), json.dumps(report.to_dict()), report.generate_yaml()):
        assert "192.0.2.1" not in output and "2001:db8::1" not in output
    assert report.generate_policy()["columns"]["field_08"]["method"] == "suppress"
    assert data.iloc[0, 0] == "192.0.2.1"


@pytest.mark.parametrize("name", [
    "ip_address", "IPAddress", "clientIPAddress", "ipaddress", "client_ipv6_address",
    "IPv4Address", "sourceIPv6Address", "ip__address", "ip адрес", "адрес_ip",
    "client_ip", "IP", "IPV4", "ipv6", "ip_address_ip_address",
])
def test_network_headers_do_not_imply_physical_address(name):
    col = PIIScanner().scan_records([{name: None}]).columns[0]
    f = by_kind(col)
    assert set(f) == {"IP_ADDRESS"}
    assert (f["IP_ADDRESS"].matches, f["IP_ADDRESS"].header_hint,
            f["IP_ADDRESS"].match_rate) == (0, True, None)


@pytest.mark.parametrize("name", [
    "home_address", "shippingAddress", "billing_address",
    "ip_address_home_address", "home_address_ip_address", "адрес",
])
def test_physical_address_hint_preserved(name):
    col = PIIScanner().scan_records([{name: None}]).columns[0]
    assert "ADDRESS" in by_kind(col)


@pytest.mark.parametrize("name", [
    "email_status", "customer_email_status", "emailStatus", "EMAILStatus",
    "email_delivery_status", "email_verified", "phone_verification_status",
    "phone_count", "mobile_opt_in", "e_mail_status", "phone_number_status",
    "email_address_status", "e_mail_address_status",
])
def test_metadata_header_does_not_imply_contact(name):
    report = PIIScanner().scan_records([{name: "pending"}])
    assert report.columns[0].status == "unknown"
    assert report.generate_policy()["columns"][name]["method"] == "suppress"


@pytest.mark.parametrize("name,value,kind", [
    ("email_status", "test@example.invalid", "EMAIL"),
    ("phone_status", "+77000000000", "PHONE"),
    ("customer_email_status", "test@example.invalid", "EMAIL"),
])
def test_real_values_override_metadata_header_exclusion(name, value, kind):
    col = PIIScanner().scan_records([{name: "pending"}, {name: value}]).columns[0]
    f = by_kind(col)[kind]
    assert (f.matches, f.header_hint, f.match_rate) == (1, False, 0.5)


@pytest.mark.parametrize("name,kind", [
    ("email", "EMAIL"), ("customerEmail", "EMAIL"), ("EMAIL", "EMAIL"),
    ("email_status_email", "EMAIL"), ("email_address", "EMAIL"),
    ("phoneNumber", "PHONE"), ("customerMobile", "PHONE"),
    ("email_status_history", "EMAIL"), ("телефон", "PHONE"),
])
def test_other_header_hints_retained(name, kind):
    col = PIIScanner().scan_records([{name: None}]).columns[0]
    assert by_kind(col)[kind].header_hint


def test_custom_detector_hint_semantics_unchanged():
    detector = Detector("EMAIL", lambda s: False, ("email",))
    col = PIIScanner(detectors=[detector]).scan_records([{"email_status": "pending"}]).columns[0]
    assert by_kind(col)["EMAIL"].header_hint


def test_unrelated_ip_abbreviation_is_not_automatically_sensitive():
    col = PIIScanner().scan_records([{"ip_license": "active"}]).columns[0]
    assert col.status == "unknown"


@pytest.mark.parametrize("name", ["email_address", "e_mail_address", "emailAddress"])
def test_email_header_does_not_imply_postal_address(name):
    col = PIIScanner().scan_records([{name: None}]).columns[0]
    assert set(by_kind(col)) == {"EMAIL"}
