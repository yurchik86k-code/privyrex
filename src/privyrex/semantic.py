"""Conservative local whole-cell semantic hints, not NER or identity verification."""
from datetime import date
import re
import unicodedata


# Deliberately small, reviewed starter lexicon of given names (not a registry).
# Include common RU, KZ, EN spellings and some Latin transliterations.
_GIVEN_NAMES = frozenset("""
    alexander alexandra alexey alexei anna anastasia andrei andrey anton
    artem boris dmitry dmitriy ekaterina elena evgeny evgenia igor ilya irina ivan
    kirill maria maxim mikhail natalia natalya nikita nikolai olga oleg
    pavel petr sergey sofia svetlana tatiana viktor vladimir yulia yuriy
    александр александра алексей анна анастасия андрей антон артём артем борис
    вера виктор владимир галина дарья дмитрий екатерина елена евгений евгения
    иван игорь илья ирина кирилл ксения максим мария михаил надежда наталья
    никита николай ольга олег павел пётр петр роман сергей софия светлана
    татьяна фёдор федор юлия юрий
    абай абзал азамат айбек айгерим айгерім айдана айжан айна айсулу айсұлу
    алихан әлихан алмас алтынай анар аружан асель әсел аскар асқар
    бахыт бақыт бекзат берик берік даулет дәулет данияр диас динара
    ержан ерлан ермек ернар ербол жандос жансая жанар жулдыз жұлдыз
    кайрат қайрат камшат қамшат камила ляззат мәдина мадина мирас
    мурат мұрат нурлан нұрлан нурсултан нұрсұлтан нуржан нұржан
    олжас рауан рахат руслан сабина салтанат сауле сәуле
    тимур толеген төлеген шолпан
    abai abzal azamat aibek aigerim aidana aizhan aisulu alikhan almas
    altynai anar aruzhan asel askar bakyt bekzat berik daulet daniyar dias
    dinara erlan erzhan ermek ernar zhandos zhansaya zhanar zhuldyz
    kairat kamila madina miras murat nurlan nursultan nurzhan olzhas
    rauan ruslan sabina saltanat saule timur sholpan
    alice amanda amy andrew anthony benjamin brian caroline catherine charles
    christopher daniel david edward elizabeth emily emma ethan george grace
    hannah isabella jack james jane jennifer jessica john jonathan joseph
    julia justin katherine kevin laura lily linda lucas margaret mark mary
    matthew michael michelle nathan nicholas olivia patrick paul peter
    rachel rebecca robert sarah sophia stephen steven susan thomas victoria
    william
""".split())

# Do not interpret obvious business/metadata phrases as personal names.
_NAME_STOP = frozenset("""
    account accounts analytics bank business city company corporation corp
    customer department district engineering finance group hospital inc
    industry institute international limited llc ltd manager market office
    order payment product project reference service services status street
    systems team technology technologies university verified verification
    адрес банк город группа директор заказ компания корпорация отдел офис
    район статус улица университет школа
    аудан банк қала компания көше көшесі мекеме мәртебе
""".split())
_CYR_SURNAME = ('ов','ова','ев','ева','ёв','ёва','ин','ина','ский','ская','енко',
                'ұлы','қызы')
_PATRONYMIC = ('ович','евич','овна','евна','ұлы','қызы')
# Common Latin/Cyrillic alphabet characters, apostrophes and hyphen components.
_NAME_WORD = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*\Z")


def _script(word):
    scripts = set()
    for c in word:
        if c in "-'’":
            continue
        name = unicodedata.name(c, '')
        if name.startswith('LATIN '):
            scripts.add('latin')
        elif name.startswith('CYRILLIC '):
            scripts.add('cyrillic')
        else:
            return None
    return next(iter(scripts)) if len(scripts) == 1 else None


def person_name(s: str) -> bool:
    """Candidate full name from shape + given-name/patronymic evidence."""
    if not 5 <= len(s) <= 120 or not s[0].isupper() or any(c in '\r\n\t' for c in s):
        return False
    words = s.split()
    if not 2 <= len(words) <= 4:
        return False
    # Avoid a per-character Unicode pass for most non-name cells.
    if any(not 2 <= len(w) <= 36 or not w[0].isupper() or not _NAME_WORD.fullmatch(w)
           for w in words):
        return False
    folded = [w.casefold().replace('’', "'") for w in words]
    if any(w in _NAME_STOP for w in folded):
        return False
    given = any(w in _GIVEN_NAMES or any(part in _GIVEN_NAMES for part in w.split('-'))
                for w in folded[:2])
    patronymic = (len(words) == 3 and folded[-1].endswith(_PATRONYMIC)
                  and folded[0].endswith(_CYR_SURNAME))
    if not (given or patronymic):
        return False
    scripts = {_script(w) for w in words}
    return len(scripts) == 1 and None not in scripts and (given or scripts == {'cyrillic'})


# Structured street+house number forms. Restrict lengths/grammar rather than scan
# for substrings anywhere in a document. This is not postal-address validation.
_WORD = r"[^\W\d_]+(?:[-'’][^\W\d_]+)*"
_STREET_NAME = rf"{_WORD}(?: +{_WORD}){{0,5}}"
_HOUSE = r"[0-9]{1,6}(?:[A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]|[/\-][0-9]{1,6})?"
_TRAILING = r"(?: *, *[^,\r\n;]{1,45}){0,4}"
_CITY_PREFIX = rf"(?:(?:г\. +|қ\. +)?{_STREET_NAME} *, *)?"
_EN_SUFFIX = r"(?:street|st\.?|road|rd\.?|avenue|ave\.?|lane|ln\.?|drive|dr\.?|boulevard|blvd\.?|court|ct\.?|way|place|pl\.?)"
_RU_PREFIX = r"(?:улица|ул\.?|проспект|пр-т|пр\.?|переулок|пер\.?|бульвар|бул\.?|шоссе|набережная|наб\.?)"
_KZ_SUFFIX = r"(?:көшесі|көше|даңғылы|даңғыл|тұйығы|шағынауданы|ықшамауданы)"
_ADDRESS_PATTERNS = tuple(re.compile(p, re.IGNORECASE) for p in (
    rf"{_HOUSE} +(?P<name>{_STREET_NAME}) +{_EN_SUFFIX}(?: +(?:apt|suite|unit)\.? +{_HOUSE})?{_TRAILING}",
    rf"{_CITY_PREFIX}{_RU_PREFIX} +(?P<name>{_STREET_NAME})(?: *, *| +)(?:(?:д\.?|дом) +)?{_HOUSE}{_TRAILING}",
    rf"{_CITY_PREFIX}(?P<name>{_STREET_NAME}) +{_KZ_SUFFIX}(?: *, *| +)(?:үй +)?{_HOUSE}(?: +үй)?{_TRAILING}",
))
_ADDRESS_STOP = frozenset("""
    account amount code count customer delivery error order payment product
    reference status verified verification
    адрес доставка заказ код количество ошибка статус
    қате код мәртебе тапсырыс
""".split())


def postal_address(s: str) -> bool:
    if not 6 <= len(s) <= 180 or " " not in s or not re.search(r"[0-9]",s):
        return False
    if any(c in s for c in ('\r','\n','\t','@',';',':','=', '://')):
        return False
    for rule in _ADDRESS_PATTERNS:
        m = rule.fullmatch(s)
        if m and not set(m.group('name').casefold().split()) & _ADDRESS_STOP:
            return True
    return False


_YMD = re.compile(r"([0-9]{4})([-/])([0-9]{2})\2([0-9]{2})\Z")
_DMY = re.compile(r"([0-9]{2})([./-])([0-9]{2})\2([0-9]{4})\Z")


def birth_date_value(s: str) -> bool:
    """Calendar evidence only; caller must require an explicit DOB header."""
    if len(s) != 10:
        return False
    m = _YMD.fullmatch(s)
    if m:
        choices = [(int(m[1]), int(m[3]), int(m[4]))]
    else:
        m = _DMY.fullmatch(s)
        if not m:
            return False
        first, second, year = int(m[1]), int(m[3]), int(m[4])
        # Dotted/hyphenated day-first; slash supports day-first or month-first.
        # No choice of one interpretation is made or exposed.
        choices = [(year, second, first)]
        if m[2] == '/':
            choices.append((year, first, second))
    today = date.today()
    for year, month, day in choices:
        try:
            parsed = date(year, month, day)
        except ValueError:
            continue
        if parsed <= today:
            return True
    return False
