"""Bounded RU/KZ/EN semantic candidates, not identity proof."""
from datetime import date, datetime
import json

import pandas as pd
import pytest

from privyrex import DataError, Detector, PIIScanner
from privyrex.detectors import DEFAULT_DETECTORS, SEMANTIC_DETECTORS
from privyrex.semantic import person_name, postal_address, birth_date_value


@pytest.mark.parametrize("value", [
    "Alice Example", "William Example", "Elizabeth Example", "JOHN EXAMPLE",
    "Sarah O’Example", "O'Example Mary", "Anna-Marie Example",
    "Иван Примеров", "Примерова Анна Сергеевна", "София Тестовая",
    "Тестов Неизвестный Петрович", "Айгерім Мысал", "Мысал Айдана",
    "Ержан Мысалов", "Дәулет Мысалұлы", "Нұрлан Мысалов",
    "Aigerim Example", "Daniyar Example", "Nurlan Example",
    "Абай Мысал", "Әлихан Мысалұлы",
])
def test_full_name_candidates(value):
    assert person_name(value) is True


@pytest.mark.parametrize("value", [
    "", "John", "john smith", "тест пример", "Order Amount", "Product Code",
    "Mary Company", "Alice Project", "John Smith Ltd", "Иван Компания",
    "North West", "New York", "Алматы Казахстан", "Hello world",
    "John 123", "John_Smith", "John Smith@domain.invalid", "John\nExample",
    "Alice Примеров", "Jоhn Example", "Alice Example: hello", "Alice A",
    "Alice Example 123", "Мария Университет", "Айдана Мәртебе", "A"*121,
])
def test_not_full_name(value):
    assert person_name(value) is False


@pytest.mark.parametrize("value", [
    "10 Example Street, London", "20 Sample Avenue, New York",
    "42 Fictional Road", "17B Test Rd.", "7 Example Lane Apt 2, London",
    "ул. Учебная, 10, Алматы", "улица Тестовая 3", "г. Алматы, проспект Примерный, д. 12",
    "ул. Примерная 7/2, г. Астана, кв. 4", "переулок Учебный 8",
    "Мысал көшесі, 20, Астана", "Үлгі көшесі 15 үй", "Алматы, Мысал даңғылы 9",
    "Мысал даңғылы, үй 14", "Парасат ықшамауданы 12",
])
def test_address_candidates(value):
    assert postal_address(value) is True


@pytest.mark.parametrize("value", [
    "", "ул. Учебная", "Мысал көшесі", "10", "New York", "Алматы",
    "192.0.2.1", "https://example.invalid/10-main-street", "email@example.invalid",
    "10 order status", "20 Status Street", "Street 12", "Delivery address 10",
    "ул. 10", "ул. статус 10", "Мысал көшесі", "қала: Алматы, 10",
    "10 Example Street\nSQL", "20 Sample Avenue; DROP", "1234567891011",
    "please visit 10 Example Street tomorrow", "10 Example", "A"*500,
])
def test_not_postal_address(value):
    assert postal_address(value) is False


@pytest.mark.parametrize("value", [
    "1990-01-01", "2000-02-29", "1999/12/31", "31.12.1999",
    "31-12-1999", "31/12/1999", "12/31/1999", "03/04/1999",
])
def test_valid_calendar(value):
    assert birth_date_value(value) is True


@pytest.mark.parametrize("value", [
    "", "19900201", "1900-02-29", "2001-02-29", "2024-13-01", "2024-04-31",
    "0000-01-01", "9999-12-31", "1999-1-01", "1999/12-31", "31.13.1999",
    "12.31.1999", "1999-12-31T00:00:00", "01.01.99", "00/12/1999",
])
def test_invalid_calendar(value):
    assert birth_date_value(value) is False


def findings(col):
    return {f.kind: f for f in col.findings}


def test_opaque_semantic_fields_and_safe_policy():
    report = PIIScanner().scan_records([
        {"field_01":"Александр Примеров","field_02":"Үлгі көшесі 17 үй",
         "field_03":"1990-01-01", "field_04":"1980-01-01", "field_05":"Order Status"},
        {"field_01":"Mary Example","field_02":"12 Example Road","field_03":"2001-01-01",
         "field_04":"2005-01-01","field_05":"Product Code"},
    ])
    f = [findings(c) for c in report.columns]
    assert set(f[0]) == {"PERSON_NAME"} and f[0]["PERSON_NAME"].matches == 2
    assert set(f[1]) == {"ADDRESS"} and f[1]["ADDRESS"].matches == 2
    assert not f[0]["PERSON_NAME"].header_hint and not f[1]["ADDRESS"].header_hint
    assert not f[2] and not f[3] and not f[4]
    assert all(v["method"] == "suppress" for v in report.generate_policy()["columns"].values())
    for snapshot in (repr(report),json.dumps(report.to_dict(),ensure_ascii=False),report.generate_yaml()):
        assert "Александр Примеров" not in snapshot and "Үлгі көшесі 17" not in snapshot
        assert "1990-01-01" not in snapshot


@pytest.mark.parametrize("header", ["birth_date","dateOfBirth","customer_dob","дата рождения",
                                     "туған күні","birthdate","birthday"])
def test_birth_context_only(header):
    report = PIIScanner().scan_records([{header:"2000-02-29","event_date":"2000-02-29"},
                                       {header:"2001-02-29","event_date":"2001-02-29"}])
    f = findings(report.columns[0])["BIRTH_DATE"]
    assert (f.matches,f.header_hint,f.match_rate) == (1,True,0.5)
    assert "BIRTH_DATE" not in findings(report.columns[1])


@pytest.mark.parametrize("header", ["full_name_status","birth_date_status","address_count",
                                     "email_address_status","phone_number_status"])
def test_semantic_metadata_not_header_evidence(header):
    assert PIIScanner().scan_records([{header:"pending"}]).columns[0].status == "unknown"


def test_body_evidence_overrides_name_and_address_metadata():
    cols = PIIScanner().scan_records([{"full_name_status":"Mary Example",
                                     "address_count":"10 Example Road"}]).columns
    assert findings(cols[0])["PERSON_NAME"].matches == 1
    assert findings(cols[1])["ADDRESS"].matches == 1
    assert not findings(cols[0])["PERSON_NAME"].header_hint
    assert not findings(cols[1])["ADDRESS"].header_hint


def test_native_dates_and_timestamps_only_in_dob_context():
    records = [{"dob":v, "event_date":v} for v in (
        date(1991,1,1),datetime(1992,1,1),pd.Timestamp("1993-01-01"),
        datetime(1994,1,1,12),pd.Timestamp("1995-01-01T00:00:00.000000001"),None
    )]
    report = PIIScanner().scan_records(records)
    a,b = report.columns
    assert (a.eligible_values,a.skipped_values,a.null_values) == (3,2,1)
    assert findings(a)["BIRTH_DATE"].matches == 3
    assert (b.eligible_values,b.skipped_values,b.null_values) == (0,5,1)
    assert not b.findings


def test_pandas_datetime_and_null_behavior():
    frame = pd.DataFrame({"dob":pd.to_datetime(["2000-01-01",None,"2000-05-01"]),
                          "event_date":pd.to_datetime(["2000-01-01",None,"2000-05-01"])})
    a,b = PIIScanner().scan_pandas(frame).columns
    assert (a.eligible_values,a.null_values) == (2,1)
    assert findings(a)["BIRTH_DATE"].matches == 2
    assert (b.skipped_values,b.null_values) == (2,1)
    assert not b.findings


def test_schema_fallback_for_custom_detector_tuple():
    custom = Detector("CUSTOM",lambda s:s=="x",("code",))
    cols = PIIScanner(detectors=[custom]).scan_records([{"full_name":"Mary Example",
        "home_address":"10 Example Road","dob":"1999-01-01","code":"x","opaque":"Mary Example"}]).columns
    for c,kind in zip(cols[:3],["PERSON_NAME","ADDRESS","BIRTH_DATE"],strict=True):
        f = findings(c)[kind]
        assert (f.matches,f.header_hint,f.match_rate) == (0,True,None)
    assert findings(cols[3])["CUSTOM"].matches == 1
    assert not cols[4].findings


def test_reserved_kinds_and_default_detectors():
    with pytest.raises(DataError):
        PIIScanner(detectors=[Detector("PERSON_NAME",lambda s:True)])
    with pytest.raises(DataError):
        PIIScanner(detectors=[*DEFAULT_DETECTORS,SEMANTIC_DETECTORS[0]])
    assert len(DEFAULT_DETECTORS) == 12
    assert PIIScanner(detectors=DEFAULT_DETECTORS).scan_records([{"x":"Mary Example"}]).columns[0].status == "candidate"


def test_sampling_char_limits_and_zero_hits():
    report=PIIScanner(max_rows=2,max_chars=32).scan_records([
        {"full_name":"x"*40,"dob":"not a date"},
        {"full_name":None,"dob":None},
        {"full_name":"Mary Example","dob":"2000-01-01"},
    ])
    a,b=report.columns
    assert report.sampled_rows==2
    assert (a.skipped_values,a.null_values)==(1,1)
    assert findings(a)["PERSON_NAME"].matches==0
    assert findings(b)["BIRTH_DATE"].match_rate==0.0
    assert not findings(a)["PERSON_NAME"].match_rate
