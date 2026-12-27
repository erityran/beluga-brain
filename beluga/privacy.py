"""One conservative filter for text crossing the local review boundary."""

import re

BLOCK = re.compile(r"-----BEGIN [^-\r\n]*PRIVATE KEY-----.*?"
                   r"(?:-----END [^-\r\n]*PRIVATE KEY-----|\Z)", re.I | re.S)
KEY = re.compile(
    r"""(?ix)
    \beyJ[\w-]+\.[\w-]+\.[\w-]+|\b[a-z][a-z0-9+.-]{0,24}://[^\s/@]+:[^\s/@]*@[^\s]+
    |(?<![a-z])sk-[\w-]{6,}|gh[pousr]_[\w-]{8,}|github_pat_[\w-]{8,}
    |(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[\w-]{20,}|xox[a-z]-[\w-]{8,}
    |(?<![\w.+-])[\w.+-]+@[\w.-]+\.\w+
    |(?<!\w)[a-z]{2}\d{2}(?:[ -]?[a-z0-9]){11,30}(?!\w)
    """)
# Match the whole field name, including environment prefixes and possessive suffixes.
FIELD = re.compile(
    r"""(?ix)
    (?<!\w)[\w-]{0,64}?
    (?:api[-_ ]?key|password|passphrase|passwd|pwd|secret|token|bearer|pin\b|cv[vc]2?\b
       |şifre|sifre|parola|gizli[-_ ]?anahtar|anahtar[ıi]m|kimlik|tckn
       |passwort|kennwort|geheimnis|schlüssel|mot[-_ ]de[-_ ]passe|clé|jeton
       |contraseña|contrasena|clave|secreto|senha|iban|ssn|passport|identity[-_ ]?(?:no|number))
    [\w-]*["']?[ \t]*(?:[:=|][ \t]*(?:\r?\n[ \t]*)?|
        (?:is|ist|est|es)[ \t]+(?!(?:a|an|the)\s)|
        (?<=\s)(?:(?<=parolam\s)|(?<=şifrem\s)|(?<=bearer\s)|(?=\S*[\d!@$%&*+_])|(?=\S*(?-i:[a-z][A-Z]))))
    (?:“[^”\r\n]*”|‘[^’\r\n]*’|"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;|]+)
    """)
ATTACHED = re.compile(
    r"(?i)(?<!\w)[\w-]{0,64}?(?:password|passwort|kennwort|parola|şifre|sifre|contraseña|"
    r"mot de passe|api[_-]?key|access[_-]?key|access[_-]?token|pwd|passwd|github_token|token(?!s\b)|secret(?!s\b))"
    r"(?!s\b)[\w-]+[^\s,;|:='\".]*|(?<!\w)(?:token|secret|pin)[\w-]*\d[\w-]*")
# A date beside a card must not consume the card's first digits.
# Day-first dates, dotted clock ranges and amounts with a currency looked like phone
# numbers. Search hid them and undo refused the whole note.
NUMBER = re.compile(
    r"""(?ix)
    (?P<keep>
        (?<!\d)\d{4}-\d\d-\d\d(?!\d)
        |(?<![\d+])(?<!\d[.-])(?:
            (?:0?[1-9]|[12]\d|3[01])(?P<sep>[.-])(?:0?[1-9]|1[0-2])(?P=sep)(?:19|20)\d\d
            |(?:[01]?\d|2[0-3])\.[0-5]\d[ ]?[-–][ ]?(?:[01]?\d|2[0-3])\.[0-5]\d
        )(?![.-]?\d)
        |(?<![\d+])(?<!\d[.-])\d{1,3}(?:\.\d{3})+(?=[ ]?(?:TL|TRY|EUR|USD|₺|€|\$)(?!\w))
    )
    |(?<!\d)\+?\d(?:[ \t().-]*\d){6,}(?!\d)
    """)


def luhn(digits):
    total = 0
    for i, digit in enumerate(reversed(digits)):
        n = int(digit) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def number(match):
    value = match[0]
    if match["keep"]:
        return value
    digits = re.sub(r"\D", "", value)
    if len(digits) <= 12 or (len(digits) <= 15 and value.startswith("+")):
        return "[masked]"
    # A second number (e.g. a printed security code) can follow a card.
    if len(digits) > 19 or any(luhn(digits[:n]) for n in range(13, len(digits)+1)
                               if n == len(digits) or len(digits) - n in (3, 4)
                               and re.search(r"[ -]\d{3,4}$", value)):
        return "[masked]"
    return value


def mask(text):
    text = BLOCK.sub("[masked]", text)
    text = KEY.sub("[masked]", text)
    # Hide grouped numbers before a label can consume only the first group.
    text = NUMBER.sub(number, text)
    # A short password may wrap onto the next line without indentation.
    text = re.sub(r"(?im)\b(?:password|passwd|passphrase|şifre|parola)\s*[:=][^\r\n]*\r?\n[ \t]*[^\s]+[ \t]*(?=\r?$)",
                  "[masked]", text)
    text = FIELD.sub("[masked]", text)
    return ATTACHED.sub("[masked]", text)


def sensitive(text):
    return mask(text) != text


def plain(text):
    """Make imported Markdown inert, including reference links, HTML and autolinks."""
    text = mask(text)
    text = re.sub(r"!?\[([^]\n]*)\]\((?:[^()\n]|\([^()\n]*\))*\)", r"\1", text)
    text = re.sub(r"!?\[([^]\n]*)\]\[[^]\n]*\]", r"\1", text)
    text = re.sub(r"<[^>\n]+>|(?:\w+://|www\.|mailto:)\S+", "", text, flags=re.I)
    return mask(re.sub(r"(?<=\])(?=[(\[])", " ", text))
