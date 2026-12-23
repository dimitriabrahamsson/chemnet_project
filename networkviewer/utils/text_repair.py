"""Repair accents and encoding damage in names from CrossRef.

Two kinds of damage show up in the published metadata, mostly in the
journals added after ES&T:

* Decomposed accents: "São" stored as "Sa" + a combining tilde + "o", and
  "Química" as a dotless "ı" + a combining acute. They look broken in some
  fonts, and the same name spelt two ways never matches in a search.
  ``unicodedata`` NFC composes them; dotless i with a mark is composed here.
* Mojibake: UTF-8 read as Latin-1 ("FundaÃ§Ã£o" for "Fundação"), non-breaking
  spaces turned into "Â", smart quotes into "â??", and TeX escapes (\\"a).
"""

import re
import unicodedata

_DOTLESS_I = {'\u0301': 'í', '\u0300': 'ì', '\u0302': 'î', '\u0308': 'ï'}
_DOTLESS_I_MARK = re.compile('ı([\u0301\u0300\u0302\u0308])')
_MOJIBAKE = re.compile('Ã[\u0080-\u00bf]|Ã[ a-z?]|Â|â€|Å[\u0080-\u00bf]')
_BROKEN_QUOTES = re.compile('â\\?\\?|â\\?\u009d|â€[œ\u009d™˜"]')
_TEX_ACCENT = re.compile(r'\\(["\'`^~])\{?([aeiouyAEIOUYnNcC])\}?')
_TEX_ESCAPED_QUOTE = re.compile(r'\\(["\'])')
_TEX_MARKS = {'"': '\u0308', "'": '\u0301', '`': '\u0300', '^': '\u0302', '~': '\u0303'}


_MOJIBAKE_PAIR = re.compile('[ÂÃÄÅÆ][\u0080-\u00bf]|Ã ')


def _decode_pair(match):
    pair = match.group(0)
    if pair == 'Ã ':  # "à" whose second byte (a non-breaking space) became a space
        return 'à '
    try:
        return pair.encode('latin-1').decode('utf-8')
    except UnicodeDecodeError:
        return pair


def _undo_mojibake(text):
    for codec in ('cp1252', 'latin-1'):
        try:
            return text.encode(codec).decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    # Mixed text: decode each two-character sequence on its own.
    text = _MOJIBAKE_PAIR.sub(_decode_pair, text)
    # Second bytes that were dropped: "í" (C3 AD, a soft hyphen) and the "Ü"
    # of Turkish "Üniversitesi" (C3 9C).
    text = text.replace('Ã?niversite', 'Üniversite')
    return re.sub('Ã(?=[a-z])', 'í', text)


def repair_text(value):
    """``value`` with composed accents and encoding damage undone; non-text is returned as is."""
    if not isinstance(value, str) or not value:
        return value
    text = value
    if _MOJIBAKE.search(text):
        text = _undo_mojibake(text)
        # What is left after a partial decode: NBSP read as "Â " and stray quotes.
        text = text.replace('Â\u00a0', ' ').replace('Â ', ' ')
    text = _BROKEN_QUOTES.sub('"', text)
    if '\\' in text:
        text = _TEX_ACCENT.sub(lambda m: m.group(2) + _TEX_MARKS[m.group(1)], text)
        text = _TEX_ESCAPED_QUOTE.sub(r'\1', text)
    # A combining overline used for a macron ("Ma̅nuka").
    text = re.sub('([aeiouAEIOU])\u0305', '\\1\u0304', text)
    text = _DOTLESS_I_MARK.sub(lambda m: _DOTLESS_I[m.group(1)], text)
    text = text.replace('\u00a0', ' ')
    return unicodedata.normalize('NFC', text)
