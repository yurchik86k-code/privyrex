"""Local, bounded discovery. Reports contain schema metadata and aggregate counts only."""
from __future__ import annotations
from dataclasses import dataclass
from collections.abc import Mapping
from itertools import islice
import inspect
import math
from datetime import date, datetime
import re
import sys
import yaml
from .detectors import Detector, DEFAULT_DETECTORS, HEADER_ONLY, IP_ADDRESS_PHRASES, SEMANTIC_DETECTORS
from .context import explain_context
from .errors import DataError, PolicyError
from .policy import Policy


def _header(name):
    # Split camelCase and acronym boundaries (emailStatus, IPAddress).
    name = re.sub(r'(?<=[A-Z])(?=[A-Z][a-z])','_',name)
    name = re.sub(r'(?<=[a-z0-9])(?=[A-Z])','_',name)
    return re.sub(r'_+','_',re.sub(r'[^\w]+','_',name.casefold())).strip('_')


def _hint(name, aliases, *, metadata_suffixes=()):
    header = _header(name).split('_')
    patterns = [_header(alias).split('_') for alias in aliases]
    for i in range(len(header)):
        # Prefer a longer alias at the same starting position (phone_number
        # rather than phone), so phone_number_status is also metadata.
        size = max((len(a) for a in patterns if header[i:i+len(a)] == a),default=0)
        if size and '_'.join(header[i+size:]) not in metadata_suffixes:
            return True
    return False


_CONTACT_METADATA_SUFFIXES = (
    'status','delivery_status','verification_status','verified','is_verified',
    'verification_flag','verified_flag','opt_in','opt_out','count','cnt',
)
_NON_POSTAL_PHRASES = tuple(sorted({_header(a) for a in IP_ADDRESS_PHRASES +
                                  ('email_address','e_mail_address')},
                                key=len,reverse=True))


def _address_hint(name, aliases, *, metadata_suffixes=()):
    # Remove explicit network/electronic-address phrases, not independent physical-address
    # cues elsewhere in the same header (e.g. ip_address_home_address).
    header = '_'+_header(name)+'_'
    for phrase in _NON_POSTAL_PHRASES:
        pattern = '_'+phrase+'_'
        while pattern in header:
            header = header.replace(pattern,'_')
    return _hint(header,aliases,metadata_suffixes=metadata_suffixes)


def _detector_hint(name, detector):
    # Metadata disambiguation applies only to built-in rules.
    if any(detector is d for d in DEFAULT_DETECTORS):
        if detector.kind in ('EMAIL','PHONE'):
            return _hint(name,detector.aliases,metadata_suffixes=_CONTACT_METADATA_SUFFIXES)
        if detector.kind == 'ADDRESS':
            return _address_hint(name,detector.aliases,metadata_suffixes=_CONTACT_METADATA_SUFFIXES)
        if detector.kind in ('PERSON_NAME','BIRTH_DATE'):
            return _hint(name,detector.aliases,metadata_suffixes=_CONTACT_METADATA_SUFFIXES)
        if detector.kind == 'IP_ADDRESS':
            return _header(name) == 'ip' or _hint(name,detector.aliases)
    return _hint(name,detector.aliases)


@dataclass(frozen=True, slots=True)
class Finding:
    kind: str
    matches: int
    header_hint: bool
    match_rate: float | None


@dataclass(frozen=True, slots=True)
class ColumnScan:
    name: str
    scanned_values: int
    eligible_values: int
    skipped_values: int
    null_values: int
    findings: tuple[Finding,...]

    @property
    def status(self):
        return 'candidate' if self.findings else 'unknown'


@dataclass(frozen=True, slots=True)
class ScanReport:
    total_rows: int
    sampled_rows: int
    columns: tuple[ColumnScan,...]

    def to_dict(self, *, include_context=False):
        result = {'total_rows':self.total_rows,'sampled_rows':self.sampled_rows,
                'sampling':'first_rows','review_required':True,
                'columns':[{'name':c.name,'status':c.status,'scanned_values':c.scanned_values,
                            'eligible_values':c.eligible_values,'skipped_values':c.skipped_values,
                            'null_values':c.null_values,
                            'findings':[{'kind':f.kind,'matches':f.matches,'header_hint':f.header_hint,
                                         'match_rate':f.match_rate} for f in c.findings]} for c in self.columns]}

        if include_context:
            for entry, column in zip(result['columns'], self.columns, strict=True):
                entry['context'] = explain_context(_header(column.name), column.findings)
        return result

    def summary(self, *, include_context=False):
        return self.to_dict(include_context=include_context)

    def generate_policy(self, policy_id='discovery.draft', version='1'):
        """Conservative draft: all fields suppressed, even unknown ones. No auto keep."""
        result = {'policy_id':policy_id,'version':version,
                  'columns':{c.name:{'classification':'pii','method':'suppress'} for c in self.columns}}
        Policy.from_dict(result)  # validate against existing core schema; never silently rename
        return result

    def generate_yaml(self, policy_id='discovery.draft', version='1'):
        return '# REVIEW REQUIRED: conservative draft; no automatic release authorization.\n'+yaml.safe_dump(self.generate_policy(policy_id,version),sort_keys=False,allow_unicode=True)


_MAX_DETECTORS = 64
_MAX_CUSTOM_ALIASES = 64
_MAX_ALIAS_CHARS = 128


def _bounded_detectors(items, limit):
    # Consume at most one beyond the limit, even for an infinite iterable.
    try:
        values = tuple(islice(iter(items), limit + 1))
    except Exception:
        values = None
    if values is None:
        raise DataError('Invalid discovery detector collection.')
    if len(values) > limit:
        raise DataError('Too many discovery detectors.')
    return values


def _validate_additive_detector(detector):
    # Stronger limits for the new extension API, without narrowing the
    # previously supported explicit replacement API.
    if any(len(alias) > _MAX_ALIAS_CHARS or not _header(alias)
           for alias in detector.aliases):
        raise DataError('Invalid custom detector alias.')
    if len({_header(alias) for alias in detector.aliases}) != len(detector.aliases):
        raise DataError('Duplicate custom detector alias.')
    predicate = detector.matches
    # Reject ordinary async/generator functions and callable objects with
    # such methods at configuration time. All results are still checked.
    try:
        nonsynchronous = any(
            inspect.iscoroutinefunction(fn) or inspect.isasyncgenfunction(fn)
            or inspect.isgeneratorfunction(fn)
            for fn in (predicate, getattr(type(predicate), '__call__', None))
        )
    except Exception:
        nonsynchronous = None
    if nonsynchronous is None:
        raise DataError('Invalid discovery detector.')
    if nonsynchronous:
        raise DataError('Custom detector must be synchronous.')


class PIIScanner:
    def __init__(self, *, max_rows=1000, max_chars=512, detectors=None,
                 extra_detectors=None):
        """Defaults plus trusted extras, or the legacy explicit replacement.

        Supply extra_detectors to preserve all default detectors. Passing both
        collection arguments is ambiguous and rejected. No code is discovered
        or loaded automatically.
        """
        if type(max_rows) is not int or not 1<=max_rows<=100000 or type(max_chars) is not int or not 32<=max_chars<=4096:
            raise DataError('Invalid discovery limits.')
        if detectors is not None and extra_detectors is not None:
            raise DataError('Use either detectors or extra_detectors, not both.')
        self.max_rows,self.max_chars = max_rows,max_chars
        extra = ()
        if extra_detectors is not None:
            if isinstance(extra_detectors, (str, bytes, bytearray, Mapping)):
                raise DataError('Invalid discovery detector collection.')
            extra = _bounded_detectors(extra_detectors, _MAX_DETECTORS - len(DEFAULT_DETECTORS))
            self.detectors = DEFAULT_DETECTORS + extra
        elif detectors is None:
            self.detectors = DEFAULT_DETECTORS
        else:
            self.detectors = _bounded_detectors(detectors, _MAX_DETECTORS)
        kinds = set(HEADER_ONLY) - {d.kind for d in self.detectors
                                    if any(d is builtin for builtin in SEMANTIC_DETECTORS)}
        for index,d in enumerate(self.detectors):
            if (not isinstance(d,Detector) or type(d.kind) is not str
                    or not re.fullmatch(r'[A-Z][A-Z0-9_]{0,63}',d.kind)
                    or d.kind in kinds or not callable(d.matches)
                    or type(d.aliases) is not tuple):
                raise DataError('Invalid discovery detector.')
            additive = extra_detectors is not None and index >= len(DEFAULT_DETECTORS)
            if additive and len(d.aliases) > _MAX_CUSTOM_ALIASES:
                raise DataError('Too many custom detector aliases.')
            if any(type(a) is not str or not a for a in d.aliases):
                raise DataError('Invalid discovery detector.')
            if additive:
                _validate_additive_detector(d)
            kinds.add(d.kind)

    def _scan(self, columns, rows, total, pd=None):
        if not columns or len(columns)>1024 or any(type(n) is not str or not n or len(n)>128 for n in columns) or len(set(columns))!=len(columns):
            raise DataError('Invalid discovery schema.')
        counts = [[0,0,0,[0]*len(self.detectors)] for _ in columns] # eligible, skipped, null, hits
        # Compute header evidence once; birth dates require context, never infer
        # DOB from calendar values in arbitrary columns.
        hints = [[_detector_hint(name,d) for d in self.detectors] for name in columns]
        date_idx = next((j for j,d in enumerate(self.detectors)
                         if d is SEMANTIC_DETECTORS[2]),None)
        birth_context = [date_idx is not None and h[date_idx] for h in hints]
        plans = [tuple((j,d) for j,d in enumerate(self.detectors)
                       if j != date_idx or birth_context[i])
                 for i in range(len(columns))]
        present_kinds = {d.kind for d in self.detectors}
        # Accept an already-loaded pandas Timestamp even in Python records,
        # without importing an optional dependency for record scans.
        timestamp_type = getattr(pd if pd is not None else sys.modules.get("pandas"),
                                 "Timestamp", None)
        sampled=0
        for row in rows:
            if len(row)!=len(columns):
                raise DataError('Input schema mismatch.')
            sampled+=1
            for i,value in enumerate(row):
                stats=counts[i]
                if pd is not None and (value is pd.NA or value is pd.NaT):
                    value=None
                if type(value).__module__.startswith('numpy') and getattr(getattr(value,'dtype',None),'kind',None) in ('i','u','f','U','b') and getattr(value,'ndim',None)==0:
                    value=value.item()
                if value is None or (type(value) is float and math.isnan(value)):
                    stats[2]+=1; continue
                # Native SQL/Pandas date values are eligible only in explicitly
                # recognized DOB columns. Datetimes with a time component are not.
                if birth_context[i]:
                    if type(value) is date:
                        value=value.isoformat()
                    elif type(value) is datetime or type(value) is timestamp_type:
                        if not (value.hour or value.minute or value.second or value.microsecond or
                                getattr(value,'nanosecond',0)):
                            value=value.date().isoformat()
                if type(value) is int and -10**self.max_chars < value < 10**self.max_chars:
                    value=str(value)
                if type(value) is not str or len(value)>self.max_chars:
                    stats[1]+=1; continue
                s=value.strip()
                if not s:
                    stats[1]+=1; continue
                stats[0]+=1
                for j,d in plans[i]:
                    try:
                        hit=d.matches(s)
                    except Exception:
                        hit=None
                    # Raise outside the handler to avoid retaining a predicate
                    # exception (which might contain a raw cell value) as context.
                    if type(hit) is not bool:
                        raise DataError('Discovery detector failed.') from None
                    stats[3][j]+=int(hit)
        results=[]
        for name,(eligible,skipped,nulls,hits),column_hints in zip(columns,counts,hints,strict=True):
            found=[]
            for d,n,hint in zip(self.detectors,hits,column_hints,strict=True):
                if n or hint:
                    found.append(Finding(d.kind,n,hint,round(n/eligible,4) if eligible else None))
            for kind,aliases in HEADER_ONLY.items():
                if kind in present_kinds:
                    continue
                hint = _address_hint(name,aliases) if kind == 'ADDRESS' else _hint(name,aliases)
                if hint:
                    found.append(Finding(kind,0,True,None))
            results.append(ColumnScan(name,eligible+skipped+nulls,eligible,skipped,nulls,tuple(found)))
        return ScanReport(total,sampled,tuple(results))

    def scan_pandas(self, frame):
        try:
            import pandas as pd
        except ImportError:
            raise DataError('Install privyrex[pandas] for DataFrame support.') from None
        if not isinstance(frame,pd.DataFrame):
            raise DataError('Expected a pandas DataFrame.')
        return self._scan(list(frame.columns),frame.iloc[:self.max_rows].itertuples(index=False,name=None),len(frame),pd)

    def scan_records(self, records):
        if type(records) not in (list,tuple) or not records or not isinstance(records[0],Mapping):
            raise DataError('Expected nonempty records list or tuple.')
        columns=list(records[0])
        # All schemas validated even beyond the sample; no values inspected there.
        if any(type(n) is not str for n in columns):
            raise DataError('Invalid discovery schema.')
        expected=set(columns)
        for row in records:
            if not isinstance(row,Mapping) or set(row)!=expected:
                raise DataError('Input schema mismatch.')
        return self._scan(columns,(tuple(row[n] for n in columns) for row in records[:self.max_rows]),len(records))
