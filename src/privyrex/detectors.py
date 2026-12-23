"""Bounded whole-cell format heuristics, not identity or registry verification."""
from dataclasses import dataclass
from collections.abc import Callable
import re
import ipaddress
from .semantic import person_name, postal_address, birth_date_value


def digits(s, n):
    return len(s) == n and s.isascii() and s.isdigit() and len(set(s)) > 1


def kz_checksum(s):
    if not digits(s, 12):
        return False
    a = list(map(int, s))
    check = sum(x*w for x,w in zip(a[:11], range(1,12))) % 11
    if check == 10:
        check = sum(x*w for x,w in zip(a[:11], (3,4,5,6,7,8,9,10,11,1,2))) % 11
    return check != 10 and check == a[-1]


def kz_iin(s):
    # Current IIN rule: checksum, not inferred date/sex validity.
    # Other 12-digit identifiers may match; retain competing candidates.
    return kz_checksum(s)


def kz_bin(s):
    return kz_checksum(s) and 1 <= int(s[2:4]) <= 12 and s[4] in '456789' and s[5] in '0124'


def ru_inn(s):
    def check(a, weights):
        return sum(int(x)*w for x,w in zip(a, weights)) % 11 % 10
    if digits(s,10):
        return check(s,(2,4,10,3,5,9,4,6,8)) == int(s[-1])
    if digits(s,12):
        return (check(s,(7,2,4,10,3,5,9,4,6,8)) == int(s[-2]) and
                check(s,(3,7,2,4,10,3,5,9,4,6,8)) == int(s[-1]))
    return False


def ru_snils(s):
    if not re.fullmatch(r'(?:[0-9]{11}|[0-9]{3}-[0-9]{3}-[0-9]{3} [0-9]{2})',s):
        return False
    a = s.replace('-','').replace(' ','')
    if not digits(a,11) or int(a[:9]) <= 1001998:
        return False  # legacy numbers not validated by this heuristic
    return sum(int(x)*w for x,w in zip(a[:9],range(9,0,-1))) % 101 % 100 == int(a[-2:])


def card(s):
    if not re.fullmatch(r'[0-9]+(?:[ -][0-9]+)*',s):
        return False
    a = s.replace(' ','').replace('-','')
    if not 13 <= len(a) <= 19 or len(set(a)) == 1 or a[0] == '0':
        return False
    return sum((int(x)*2-9 if int(x)>4 else int(x)*2) if i%2 else int(x)
               for i,x in enumerate(reversed(a))) % 10 == 0


def kz_iban(s):
    if not re.fullmatch(r'[A-Za-z0-9]+(?: [A-Za-z0-9]+)*',s):
        return False
    a = s.replace(' ','').upper()
    if not re.fullmatch(r'KZ[0-9]{5}[A-Z0-9]{13}',a) or not 2 <= int(a[2:4]) <= 98:
        return False
    remainder = 0
    for ch in a[4:]+a[:4]:
        remainder = (remainder*10+int(ch))%97 if ch.isdigit() else (remainder*100+ord(ch)-55)%97
    return remainder == 1


def email(s):
    return len(s)<=254 and bool(re.fullmatch(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}",s)) and len(s.split('@')[0])<=64


def phone(s):
    # International-looking E.164 or formatted +7 / 8 national format.
    if not re.fullmatch(r'\+?[0-9][0-9 ()-]*[0-9]',s):
        return False
    a = re.sub(r'[ ()-]','',s)
    if a.startswith('+'):
        return bool(re.fullmatch(r'\+[1-9][0-9]{7,14}',a)) and (not a.startswith('+7') or len(a)==12)
    return len(a)==11 and a[0] in '78' and (a[0]=='8' or ' ' in s or '-' in s or '(' in s)


def ip_address(s):
    """Strict standalone IPv4 or IPv6 literal, not a URL, CIDR or scoped host."""
    # Fast rejection for unrelated cells before invoking the stdlib parser.
    if not s or len(s)>45 or not s.isascii():
        return False
    if ':' not in s and (s.count('.') != 3 or not s.replace('.','').isdigit()):
        return False
    if '%' in s:
        return False
    try:
        ipaddress.ip_address(s)
    except ValueError:
        return False
    return True


IP_ADDRESS_PHRASES = (
    'ip_address','ipaddress','ipv4_address','ipv6_address','ipv4address','ipv6address',
    'IPv4Address','IPv6Address','ip_адрес','адрес_ip',
)
IP_HEADER_ALIASES = IP_ADDRESS_PHRASES + (
    'ipv4','ipv6','IPv4','IPv6','client_ip','customer_ip','user_ip','remote_ip',
    'source_ip','src_ip','destination_ip','dst_ip','server_ip','public_ip','private_ip',
    'last_ip','login_ip','request_ip','device_ip',
)


@dataclass(frozen=True, slots=True)
class Detector:
    kind: str
    matches: Callable[[str], bool]
    aliases: tuple[str,...] = ()


DEFAULT_DETECTORS = (
    Detector('KZ_IIN',kz_iin,('iin','kz_iin','иин','жсн')),
    Detector('KZ_BIN',kz_bin,('bin','kz_bin','бин','бсн')),
    Detector('RU_INN',ru_inn,('inn','ru_inn','инн')),
    Detector('RU_SNILS',ru_snils,('snils','ru_snils','снилс')),
    Detector('PAYMENT_CARD',card,('card_number','pan','номер_карты','credit_card')),
    Detector('KZ_IBAN',kz_iban,('iban','kz_iban','ибан')),
    Detector('EMAIL',email,('email','e_mail','email_address','e_mail_address','электронная_почта')),
    Detector('PHONE',phone,('phone','phone_number','mobile','телефон','ұялы_телефон')),
    Detector('IP_ADDRESS',ip_address,IP_HEADER_ALIASES),
)
# Schema hints alone never prove that values belong to this class.
HEADER_ONLY = {
    'PERSON_NAME': ('full_name','first_name','last_name','fio','фио','имя','фамилия','аты_жөні',
                    'person_name','customer_name','given_name','family_name','surname','middle_name',
                    'patronymic','отчество','тегі','есімі','әкесінің_аты',
                    'client_name','patient_name','employee_name','student_name','member_name',
                    'subscriber_name','имя_клиента','фио_пациента','клиенттің_аты'),
    'ADDRESS': ('address','home_address','адрес','мекенжай','почтовый_адрес','тұрғылықты_мекенжай'),
    'PERSON_ID': ('customer_id','user_id','person_id','passport','passport_number','паспорт',
                  'client_id','patient_id','employee_id','student_id','member_id',
                  'subscriber_id','driver_id','contact_id','customer_key','person_key',
                  'идентификатор_клиента','идентификатор_пациента','табельный_номер',
                  'клиент_идентификаторы','қызметкер_нөмірі'),
    'BIRTH_DATE': ('birth_date','date_of_birth','dob','дата_рождения','birthdate','dateofbirth',
                   'birthday','день_рождения','туған_күні','туған_күн'),
}

# Retain HEADER_ONLY as fallback when callers supply their own detector tuple.
SEMANTIC_DETECTORS = (
    Detector('PERSON_NAME',person_name,HEADER_ONLY['PERSON_NAME']),
    Detector('ADDRESS',postal_address,HEADER_ONLY['ADDRESS']),
    Detector('BIRTH_DATE',birth_date_value,HEADER_ONLY['BIRTH_DATE']),
)
DEFAULT_DETECTORS += SEMANTIC_DETECTORS
