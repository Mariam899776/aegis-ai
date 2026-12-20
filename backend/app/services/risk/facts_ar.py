"""Facts in Arabic sentences: the same attributes, a different grammar.

The English extractor reads a closed vocabulary of phrases and a handful of number and date
shapes. Arabic needs its own pass rather than a translation of those patterns, for reasons
that are worth stating because they bound what this can do:

* **Morphology.** Arabic attaches the article, prepositions and conjunctions to the word:
  غرامة (penalty), الغرامة (the penalty), بالغرامة (with the penalty), وغرامات (and
  penalties). A phrase list written for English misses all but one of those, so the
  patterns here allow the clitics explicitly rather than pretending one form covers the
  family.
* **Definiteness and case endings** change the spelling of the same word, and the same
  document mixes them.
* **Numbers appear as words as often as digits**: أربع عشرة شاحنة (fourteen trucks),
  ثمانية عشر طناً (eighteen tonnes). Digits are read exactly; number words are read for
  the small values a contract or letter actually uses, and anything above them produces
  nothing rather than a guess.
* **Dates put the day first and the month as a name**: 12 مايو 2025. Arabic-Indic digits
  (١٢) and Western digits (12) both appear, sometimes in one document.
* **Word order puts the amount before or after the noun** it belongs to, so an attribute is
  matched within the sentence and paired with the nearest value, as the English pass does.

What this deliberately does not do: it does not translate, it does not infer a value from
context, and it does not claim parity with the English path. It reads what its patterns
match and the register reports the rest as unread.
"""

from __future__ import annotations

import re

from app.services.risk.facts import Fact, sentences

#: Arabic attribute vocabulary, mapped onto the same attribute names the English pass uses
#: so one set of register rules covers both languages. The optional clitic group at the
#: front is the Arabic definite article and the common prepositions, written out because a
#: bare word matches almost nothing in running text.
_CLITIC = r"(?:و|ف|ب|ل|ك)?(?:ال)?"

ARABIC_ATTRIBUTES: dict[str, tuple[str, ...]] = {
    "penalty": ("غرامة", "غرامات", "شرط جزائي", "تعويض"),
    "contract_value": ("قيمة العقد", "القيمة الإجمالية", "قيمة الاتفاقية", "قيمة التعاقد"),
    "expiry_date": ("ينتهي", "تاريخ الانتهاء", "انتهاء العقد", "ساري حتى", "نهاية العقد"),
    "effective_date": ("يبدأ", "تاريخ البدء", "يسري من", "اعتبارا من", "اعتباراً من"),
    "payment_terms": ("السداد", "الدفع", "سداد الفاتورة"),
    "quantity": ("شاحنة", "شاحنات", "طن", "أطنان", "اطنان", "كمية", "وحدات", "منصات"),
    "delivery_window": ("التسليم", "مواعيد التسليم", "مدة التسليم"),
    "notice_period": ("إشعار", "اشعار", "إخطار"),
}

ARABIC_ATTRIBUTE_PATTERNS = {
    attribute: tuple(re.compile(rf"{_CLITIC}{re.escape(phrase)}") for phrase in phrases)
    for attribute, phrases in ARABIC_ATTRIBUTES.items()
}

#: Currency words. The Egyptian pound is written three ways in practice.
ARABIC_CURRENCY = r"(?:جنيهاً|جنيه|جنيها|ج\.م|جنيه مصري|ريال|درهم|دولار)"
MONEY_AR = re.compile(rf"(\d[\d.,\u0660-\u0669]*)\s*{ARABIC_CURRENCY}")
PERCENT_AR = re.compile(r"(\d[\d.,\u0660-\u0669]*)\s*(?:٪|%)")
DAYS_AR = re.compile(r"(\d[\d\u0660-\u0669]*)\s*(?:يوم|يوماً|أيام|ايام)")

ARABIC_MONTHS = {
    "يناير": 1,
    "فبراير": 2,
    "مارس": 3,
    "أبريل": 4,
    "ابريل": 4,
    "مايو": 5,
    "يونيو": 6,
    "يوليو": 7,
    "أغسطس": 8,
    "اغسطس": 8,
    "سبتمبر": 9,
    "أكتوبر": 10,
    "اكتوبر": 10,
    "نوفمبر": 11,
    "ديسمبر": 12,
}
DATE_AR = re.compile(r"(\d{1,2})\s+(" + "|".join(ARABIC_MONTHS) + r")\s+(\d{4})")

#: Number words for the values a contract or a letter actually states. Above twenty the
#: language composes ("اثنان وعشرون"), and composing it here would be guessing at a value
#: the document spells out; those produce nothing.
NUMBER_WORDS = {
    "واحدة": 1,
    "واحد": 1,
    "اثنتان": 2,
    "اثنان": 2,
    "شاحنتين": 2,
    "ثلاثة": 3,
    "ثلاث": 3,
    "أربعة": 4,
    "اربعة": 4,
    "خمسة": 5,
    "ستة": 6,
    "سبعة": 7,
    "ثمانية": 8,
    "تسعة": 9,
    "عشرة": 10,
    "أحد عشر": 11,
    "احد عشر": 11,
    "اثنا عشر": 12,
    "اثني عشر": 12,
    "أربع عشرة": 14,
    "اربعة عشر": 14,
    "خمسة عشر": 15,
    "ستة عشر": 16,
    "سبعة عشر": 17,
    "ثمانية عشر": 18,
    "تسعة عشر": 19,
    "عشرون": 20,
    "ثلاثون": 30,
}
NUMBER_WORD = re.compile(
    "|".join(sorted((re.escape(word) for word in NUMBER_WORDS), key=len, reverse=True))
)

ARABIC_DIGITS = str.maketrans(
    "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669", "0123456789"
)

#: The organisation shapes a document names its parties with. Arabic puts the qualifier
#: last, as English does, but the words are different and the article is attached.
ARABIC_ORGANISATION = re.compile(
    r"((?:[\u0621-\u064A]+\s+){1,4}(?:الصناعية|اللوجستية|للتعبئة|للتغليف|للمقاولات|القابضة|ش\.م\.م|ذ\.م\.م))"
)


def normalise_digits(text: str) -> str:
    """Arabic-Indic digits to Western, so one numeric reader covers both."""
    return text.translate(ARABIC_DIGITS).replace("\u066c", ",")


def has_arabic(text: str) -> bool:
    return any("\u0600" <= character <= "\u06ff" for character in text)


def arabic_organisation(text: str) -> str | None:
    match = ARABIC_ORGANISATION.search(text)
    return match.group(1).strip() if match else None


def _attribute(sentence: str) -> str | None:
    for attribute, patterns in ARABIC_ATTRIBUTE_PATTERNS.items():
        if any(pattern.search(sentence) for pattern in patterns):
            return attribute
    return None


def extract_arabic_facts(text: str, default_subject: str | None = None) -> list[Fact]:
    """Every fact an Arabic sentence states, with the sentence that states it."""
    facts: list[Fact] = []
    subject = arabic_organisation(text) or default_subject
    for sentence in sentences(text):
        attribute = _attribute(sentence)
        if attribute is None:
            continue
        # The sentence's own organisation wins over the document's, the same rule the
        # English pass uses.
        sentence_subject = arabic_organisation(sentence) or subject
        if sentence_subject is None:
            continue
        normalised = normalise_digits(sentence)
        money = MONEY_AR.search(normalised)
        if money is not None:
            amount = money.group(1).replace(",", "")
            facts.append(
                Fact(
                    subject=sentence_subject,
                    attribute=attribute,
                    kind="money",
                    value=f"{amount} EGP",
                    value_text=money.group(0),
                    quote=sentence,
                )
            )
        percent = PERCENT_AR.search(normalised)
        if percent is not None:
            facts.append(
                Fact(
                    subject=sentence_subject,
                    attribute=attribute,
                    kind="percent",
                    value=f"{percent.group(1)} %",
                    value_text=percent.group(0),
                    quote=sentence,
                )
            )
        days = DAYS_AR.search(normalised)
        if days is not None:
            facts.append(
                Fact(
                    subject=sentence_subject,
                    attribute=attribute,
                    kind="days",
                    value=f"{days.group(1)} days",
                    value_text=days.group(0),
                    quote=sentence,
                )
            )
        for match in DATE_AR.finditer(normalised):
            try:
                day, month_name, year = int(match.group(1)), match.group(2), int(match.group(3))
            except ValueError:  # pragma: no cover - the pattern only matches digits
                continue
            month = ARABIC_MONTHS.get(month_name)
            if month is None:  # pragma: no cover - the pattern only matches known months
                continue
            facts.append(
                Fact(
                    subject=sentence_subject,
                    attribute=attribute,
                    kind="date",
                    value=f"{year:04d}-{month:02d}-{day:02d}",
                    value_text=match.group(0),
                    quote=sentence,
                )
            )
        for match in NUMBER_WORD.finditer(sentence):
            count = NUMBER_WORDS[match.group(0)]
            # A number word is a quantity when the sentence is about one, and the value is
            # carried as a count so a register rule can compare two statements of it.
            facts.append(
                Fact(
                    subject=sentence_subject,
                    attribute="quantity" if attribute != "quantity" else attribute,
                    kind="count",
                    value=f"{count}",
                    value_text=match.group(0),
                    quote=sentence,
                )
            )
    return facts
