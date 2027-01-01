"""Opt-in local secret redaction for user-authored V3 write commands."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3
import unicodedata


# A credential assignment name may carry an ASCII environment prefix (OPENAI_, DB_,
# MY_): OPENAI_API_KEY=... and export DB_PASSWORD=... are as secret as API_KEY=...
# The secret word must still end the name, so configuration names such as
# API_KEY_COUNT, PUBLIC_API_KEY_NAME or TOKENIZER_MODEL stay readable. The prefix is
# ASCII only (?a), so a non-ASCII letter cannot turn into an identifier character.
# SECRET_KEY, AWS_SECRET_ACCESS_KEY, SSH_PRIVATE_KEY and DB_PASS end in KEY or PASS rather than in
# the bare word, so those endings are listed too; the name must still end there (SECRET_KEY_ID stays).
# From AvenoxBeyin 3.19.0 (#1019) and 3.20.0 (#1023, #1025), MIT License, Copyright (c) 2026 Avenox.
# clientSecret, ENCRYPTION_KEY, SIGNING_KEY, masterKey and the Turkish parola, parolası, şifre and
# şifrem follow the same value rules; a longer word (şifreler, parolasız) is not the name, and the other
# possessives (şifresi, şifreniz) have the rules of _OTHER_NAME below. Azure
# connection strings hold AccountKey= and SharedAccessKey=; SharedAccessKeyName, which names the
# policy, stays text. A camelCase prefix needs no underscore: an upper-case letter marks the seam
# (authToken, dbPassword, stripeSecretKey). The seam is case-sensitive, so tokenizer, maxTokens and
# passwordHash stay text, as do glued upper-case names such as MYSECRET. The short word pass keeps
# its underscore prefix only: renderPass and firstPass in code are not credentials. Rails keeps its
# root secret in SECRET_KEY_BASE, so that suffix belongs to the name.
# From AvenoxBeyin 3.30.0 (#1694), MIT License, Copyright (c) 2026 Avenox.
_TURKISH_NAME = r"(?:parola(?:sı)?|(?:şifre|sifre)m?)"
_SECRET_WORD = (r"(?:api[_ -]?key|access[_ -]?token|token|secret[_ -]?(?:access[_ -]?)?key(?:[_ -]?base)?|"
                r"private[_ -]?key|(?:client|encryption|signing|master)[_ -]?(?:key|secret)|"
                r"(?:account|shared[_ -]?access)[_ -]?key|secret|password|passwd|" + _TURKISH_NAME + ")")
_SECRET_NAME = (r"(?:(?a:(?:[a-z_][a-z0-9_]*_|_)?)(?:" + _SECRET_WORD + r"|pass)"
                # DbPassword and JwtSecret too: a capital first letter, and the seam behind a small letter or a digit,
                # so MYSECRET stays text. After AvenoxBeyin 3.42.0, MIT License, Copyright (c) 2026 Avenox.
                # A field of a class may open with an underscore, _DbPassword (3.43.2).
                r"|(?-i:_{0,2}(?:[a-z][a-zA-Z0-9]*(?=[A-Z])|[A-Z][a-zA-Z0-9]*(?<=[a-z0-9])(?=[A-Z])))" + _SECRET_WORD + ")")
# A value that only names where the secret comes from is not the secret, whatever the name says: a
# dotted reference (tokenizer.eos_token, settings.SECRET) or a call or subscript that closes and ends
# the value (os.getenv(...), userdata.get(...), form.cleaned_data[...]). The reference starts with a
# lowercase letter and its identifier parts carry no digit, so PASSWORD=MySecret.Pass,
# PASSWORD=Secret(2024)!x and abcd.1234.efgh still mask. A tokenizer special token (<|eot_id|>,
# <extra_token_0>, [PAD]) is model vocabulary rather than a credential; the exception follows the value,
# so PAD_TOKEN=<a real key> masks, and so does a key written inside angle brackets (<abcd1234efgh...>).
# The value ends at a space, a separator, a closing bracket or a quote (also a JSON-escaped one, as
# Jev scans json.dumps output).
_VALUE_END = r"""(?:[\s,;)\]}"\'`\\]|$)"""
_SPECIAL_TOKEN = (r"""(?a:<\|?/?[a-z][a-z_./-]{0,60}(?:_?\d{1,4})?\|?>|\[(?-i:[A-Z][A-Z_]{0,30})\])""")
_CODE_REFERENCE = (r"""(?a:(?-i:[a-z_])[a-z_]*(?=[.(\[])(?:\.[a-z_]+|\([^()\n]*\)|\[[^\[\]\n]*\])+)""")
_NOT_A_SECRET = (r"""(?!\\{0,8}["\'`]?""" + _SPECIAL_TOKEN + r"""\\{0,8}["\'`]?""" + _VALUE_END +
                 # What was masked behind the marks that close a label: **Şifre:**[REDACTED].
                 r"""|[*_~=]{1,6}\[REDACTED\]""" + _VALUE_END +
                 r"""|""" + _CODE_REFERENCE + _VALUE_END + r""")""")
# The same rule for a whole value already cut out (an XML element's text).
_REFERENCE_VALUE = re.compile(r"(?i)" + _SPECIAL_TOKEN + r"|" + _CODE_REFERENCE)

# From AvenoxBeyin 3.18.0 (#907) and 3.19.0 (#919), MIT License, Copyright (c) 2026 Avenox.
# A value is masked whole or not at all: a mask that reports success but leaves the tail of the value
# in the note (TOKEN=`abcd`efgh` masked up to the inner backtick) is the worst outcome. A backtick
# therefore no longer quotes a value the way " and ' do; Markdown inline code has its own rules below.
_LINE_END = r"(?=[ \t]*(?:\r?\n|\Z))"
# What may follow a closing backtick run and stay outside the mask: up to three punctuation marks
# before a space or the end ("`value`.", "`value`, sonra"). Typographic marks count too: macOS
# replaces quotes and dots as the user types ("“`NAME=value`” dedi", "`NAME=value`… sonra").
_AFTER_VALUE = (r"""[.,;:!?)\]}'"*_~|\u2019\u201d\u00bb\u203a\u2026\u2014\u2013]{0,3}"""
                r"""(?:\s|\Z)""")
# A Turkish suffix after inline code ("`NAME=value`'yi ayarla", "`...`’nin") also follows a closing
# run. It is lower case and bounded, so it cannot take a long piece of a value with it, and the
# lookahead stays linear.
_TURKISH_SUFFIX = r"['\u2019](?-i:[a-zçğıöşü]){1,20}(?=" + _AFTER_VALUE + ")"
# A quoted value ends at its closing quote; a value that holds a quote after its closing quote
# ("Xy7#kL9a"mN2) has to be written otherwise (known limit, as before).
_QUOTED_VALUE = r"""\\{0,8}["\']\S{8,}\\{0,8}["\']"""


def _unquoted_value(start=""):
    """A value that no quote or backtick opens, kept inside one non-space token.

    A comma or a semicolon ends it, so "token=Xy7kL9am,mode=fast" and "Password=Xy7kL9am;Database=foo"
    keep the next setting. A backtick run that a value character follows belongs to the value
    ("Xy7#kL9a`mN2$pQ4!"); a run that a space, the end, up to three punctuation marks before them or a
    Turkish suffix follow closes the inline-code span around the assignment and stays outside
    ("- `NAME=value`", "`NAME=value`'yi ayarla"). The run is one step that needs a value character
    after it, so a long run cannot make the scan quadratic. The first eight characters are not
    backticks, so a JSON-escaped fence after a label ("Token:\\n```js") stays text.
    """
    character = r"[^\x60\s,;]"
    inner_run = r"\x60+(?=" + character + r")(?!" + _AFTER_VALUE + "|" + _TURKISH_SUFFIX + ")"
    return start + r"[^\"'\x60\s,;]" + character + "{7,}(?:" + character + "|" + inner_run + ")*"


def _backtick_value(opener, close, before_line_end, short_run=None):
    """A value opened by a run of backticks, kept inside one non-space token.

    Markdown writes a value that holds backticks with a longer opening run (``Xy7`mN2``), so a run
    shorter than the opener is part of the value. A run at least as long as the opener closes it; when
    only backticks and up to three punctuation marks follow before a space, they stay outside
    ("`value`."), otherwise the rest of the token goes with the value ("`Xy7kL9am`mN2"), so no tail
    is left visible. A span that closes before eight characters is short inline code and stays text.
    One or two backticks may also end at the line end, as an inline span may be unclosed or wrap;
    three or more open a fenced block whose info string ends the line ("API key:\\n```javascript"),
    so that run needs a closing run. Jev scans the JSON form of a note too, where a line break is the
    two characters \\n: the value never holds \\n, \\r or \\t, so a short span before a line break
    stays text there as it does in the note. A span with a space inside stays prose.
    """
    character = r"(?!\\[nrt])[^\x60\s]"
    step = "(?:" + character + ("" if short_run is None
                                else "|" + short_run + r"(?=[^\x60\s])") + ")"
    ending = close + r"(?:(?=\x60*" + _AFTER_VALUE + r")|\S*)"
    ending += "|" + r"""(?<!["\]}])""" + before_line_end + _LINE_END
    return opener + character + step + "{7,}?(?:" + ending + ")"


# A span holding only an upper-case snake_case name documents a variable ("API key: `OPENAI_API_KEY`
# okunur"), so it stays text; the check is case-sensitive under the pattern's (?i). The fence run is
# capped so a chain of ever shorter openers in one token cannot make the scan quadratic.
def _backtick_span():
    return (r"""(?!(?-i:\x60+[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\x60))(?:"""
            + _backtick_value(r"\x60", r"\x60", r"\x60*") + "|"
            + _backtick_value(r"\x60\x60", r"\x60\x60", r"\x60*", r"\x60") + "|"
            + _backtick_value(r"(?P<fence>\x60{3,16})", r"(?P=fence)", r"\x60+",
                              r"(?!(?P=fence))\x60+") + ")")


# The same name with = and no value, or an empty quoted value, documents the variable too
# ("Token: `OPENAI_API_KEY=` gerekli"). It stays text only when its closing run ends the token, so a
# value glued after the run ("`NAME=`Xy7kL9amN2pQ") is still masked with the span. Jev scans the note
# as JSON, and a card statement is a JSON string inside JSON, so a line break there is \n or \\n and
# a quote is \" or \\\"; the token end is read the same way in every form, or Jev would refuse every
# query that finds a note redact() kept as written.
_EMPTY_END = (r"""(?:\\{0,8}["']|[.,;:!?)\]}*_~|\u2019\u201d\u00bb\u203a\u2026\u2014\u2013]){0,8}"""
              r"""(?:\s|\Z|\\{1,8}[nrt])""")
_EMPTY_ASSIGNMENT = (r"""(?!(?-i:\x60+[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+="""
                     r"""(?:\\{0,8}"\\{0,8}"|\\{0,8}'\\{0,8}')?\x60+)(?="""
                     + _EMPTY_END + r"|['\u2019](?-i:[a-zçğıöşü]){1,20}(?=" + _EMPTY_END + ")))")
_SECRET_VALUE = (_NOT_A_SECRET + "(?:" + _QUOTED_VALUE + "|" + _EMPTY_ASSIGNMENT + _backtick_span()
                 + "|" + _unquoted_value() + ")")
_QUOTE = r"""\\{0,8}["\'`]"""
# A string literal in code: an optional prefix (f, b, r, rb), then any quote kind, triple and typographic
# quotes included. The value runs to the matching closing quote, so it may hold spaces or the other
# quote kind, and a following argument ('Machine') is kept. A typographic value stops at either quote
# of its pair. The value is at most 1024 characters, so a line of unclosed openings cannot make every
# opening scan the rest of the line (a longer literal is not masked; a PEM key has its own pattern).
_LITERAL_OPEN = r'(?:[rbuf]{1,2})?\\{0,8}(?:"""|' + r"'''" + r'|["\'`\u201c\u2018])'
_LITERAL_VALUE = (r'(?P<value>(?!\[REDACTED\])(?:'
                  r'(?<=""")(?:(?!""")[^\n]){8,1024}(?=""")|'
                  r"(?<=''')(?:(?!''')[^\n]){8,1024}(?=''')|"
                  r'(?<=\u201c)[^\u201c\u201d\n]{8,1024}(?=\u201d)|(?<=\u2018)[^\u2018\u2019\n]{8,1024}(?=\u2019)|'
                  r'(?<=")[^"\n]{8,1024}(?=")|' + r"(?<=')[^'\n]{8,1024}(?=')|" + r'(?<=`)[^`\n]{8,1024}(?=`)))')

# From AvenoxBeyin 3.29.0 (#1535), MIT License, Copyright (c) 2026 Avenox.
# "5,2 bin token: özetlemeden sonra" counts tokens and "is not a single token: {token_ids}" is an error
# message: a word and a placeholder follow the label, not a credential, and every edit of a note that
# holds them was refused. Only the bare word token (or Token) with a colon is read this way, and only
# when what follows is one word: in lower case and under 16 letters, or with a Turkish letter in it, as
# no generated token has one. A digit, mixed case, a longer run, a quoted label or value ("token": "..."),
# an assignment (token=), TOKEN: and every other name (access_token, GITHUB_TOKEN) mask as before.
# A count grouped with dots as Turkish writes it ("Toplam token: 12.500.000") is no token either (3.37.0).
_PROSE_TOKEN = (r"""(?!\\{0,8}["\']?(?-i:[Tt]oken)[ \t]*:(?:\s|\\{1,8}[nrt])*"""
                r"""(?-i:[0-9]{1,3}(?:\.[0-9]{3})+|[a-z]{1,15}|(?=[a-zA-Z]{0,60}[çğıöşüÇĞİÖŞÜ])[^\W\d_]{1,60}|\{[^\W\d][^{}\s\d]{0,60}\})"""
                + _EMPTY_END + ")")

# The left boundary is case-sensitive ASCII: under (?i) the class would also match İ, ı and the
# Kelvin sign, so OPENAİ_API_KEY=... (Caps Lock on a Turkish keyboard) slipped through.
# From AvenoxBeyin 3.21.0 (#1227), MIT License, Copyright (c) 2026 Avenox.
# Go short declarations (:=) and Ruby, PHP and Perl hash rockets (=>) follow the same name and value
# rules as : and =. A name never starts with a backslash, so the escapes before it are taken
# possessively: a long run of backslashes is read once, not once per escape count at every position.
_ASSIGNMENT = re.compile(r"""(?i)(?-i:(?<![a-zA-Z0-9_]))""" + _PROSE_TOKEN + r"""(?:\\{0,8}+["\']?""" + _SECRET_NAME +
                         r"""\\{0,8}["\']?)\s*(?::=|=>|[:=])\s*""" + _SECRET_VALUE)

# From AvenoxBeyin 3.31.0 (#1753) and 3.33.0, MIT License, Copyright (c) 2026 Avenox.
# A label written with Markdown markup: **şifre:** V, **şifre**: V, __password:__ V, `token`: `V`,
# ***parola***: V, ==api_key:== V. The marks that close the label stand before or after the separator,
# where the rule above reads no value. The names and the value rules are the ones above; only the value
# is masked, so the opening marks keep their closing ones. Marks after the separator need a space or a
# line break behind them: marks glued to the value belong to it (`şifre:**V**`), and that form is read
# above. A mark run is capped, so a line of stars cannot make the scan quadratic. A single * or ~ before
# = is an operator (token*=2), and == closes a highlight only when no third = stands beside it.
_BLANK = r"[^\S\r\n]"
_BREAK = r"(?:\r\n?|\n|(?-i:(?:\\{1,8}r)?\\{1,8}n))"
_VALUE_WORD = r"(?:[^\s\\]|\\(?!(?-i:[nrt])))"
# The value may stand on the next line when that holds a digit and is indented or the only word there; a
# label that ends its line ("**Token:**") keeps a next line of prose. JSON writes the break as \n.
_MARKED_GAP = (_BLANK + "*(?:" + _BREAK + "(?:" + _BLANK + "*" + _BREAK + ")*"
               + r"(?=(?:" + _BLANK + r"|(?-i:\\{1,8}t))*" + _VALUE_WORD + r"*\d)"
               + "(?:(?:" + _BLANK + r"|(?-i:\\{1,8}t))+|(?=" + _VALUE_WORD + "+" + _BLANK + "*(?:"
               + _BREAK + r"|\Z))))?(?!(?-i:\\{1,8}n|\\{1,8}r\\{1,8}n))")
_LABEL_MARKS = r"(?:[*_~\x60]{1,6}(?:==(?!=))?|==(?!=)[*_~\x60]{0,6})"
# After = a backtick opens or closes code ("`API_KEY=` gerekli"), so only emphasis closes a label there;
# after : it closes one that a backtick opened.
_EMPHASIS_MARKS = r"(?:[*_~]{1,3}(?:==(?!=))?|==(?!=)[*_~]{0,3})"
# The other labels people write in notes: a Turkish possessive (Wi-Fi şifresi, şifreniz, parolamız), API
# anahtarı and its kin, token'ı, passphrase. They describe a field as often as they fill it, so their
# value goes through the check of a marked label. A plural (şifreler) introduces a list and stays text.
# From AvenoxBeyin 3.19.0, MIT License, Copyright (c) 2026 Avenox.
_POSSESSIVE = r"(?:lar[ıi]|[ıi](?:m[ıi]z|n[ıi]z|m|n)?)"
_OTHER_NAME = (r"(?:(?:parola|şifre|sifre)(?:s[ıi]|m[ıi]z|n[ıi]z|n)|(?:api|erişim|erisim|gizli|özel|ozel)[ _-]?anahtar(?:"
               + _POSSESSIVE + r")?|token['\u2019]?" + _POSSESSIVE + r"|pass[_ -]?phrase)(?![^\W_])")
_LABEL_NAME = "(?:" + _SECRET_NAME + "|" + _OTHER_NAME + ")"
_SEPARATOR_MARKS = (r"(?:(?(tick):" + _LABEL_MARKS + "|:" + _EMPHASIS_MARKS + ")|=(?!=)" + _EMPHASIS_MARKS
                    # Or inline code glued to them: **Şifre:**`V`. From AvenoxBeyin 3.40.0.
                    + r")(?=\s|\x60|(?-i:\\{1,8}[nrt]))")
_MARKED_ASSIGNMENT = re.compile(
    r"""(?i)(?-i:(?<![a-zA-Z0-9_]))(?P<tick>(?<=\x60))?(?=\w)""" + _LABEL_NAME
    + r"""(?:(?![*~]=)""" + _LABEL_MARKS + _BLANK + r"""*(?:""" + _SEPARATOR_MARKS + r"""|:=|=>|[:=])|"""
    + _BLANK + "*" + _SEPARATOR_MARKS + ")" + _MARKED_GAP + r"""(?P<value>""" + _SECRET_VALUE + r""")""")
_OTHER_ASSIGNMENT = re.compile(
    # The name may carry a prefix as a name in code does: wifi_sifresi, modemSifresi.
    r"""(?i)(?-i:(?<![a-zA-Z0-9_]))(?=[a-zöş])(?:(?a:[a-z][a-z0-9_]{0,60}_)|(?-i:[a-z][a-zA-Z0-9]{0,60}(?=[A-ZŞÖ])))?""" + _OTHER_NAME + r"""(?:\\{0,8}["'])?""" + _BLANK + r"""*(?::=|=>|[:=])"""
    + _MARKED_GAP + r"""(?P<value>""" + _SECRET_VALUE + r""")""")
# A short qualifier may stand between the label and the separator ("Şifre (misafir): V", "Şifre 2: V"),
# and an Obsidian Dataview field has two colons ("şifre:: V"). name(args): and Token::Name are code, so a
# space stands before the qualifier and after the two colons. Such a label describes its field more often
# (_qualified_value_is_not_secret).
# From AvenoxBeyin 3.38.0, MIT License, Copyright (c) 2026 Avenox.
_FIELD_COLONS = "::(?=" + _BLANK + ")"
_QUALIFIER = _BLANK + r"+(?:\([^()\r\n]{1,40}\)|\[[^\[\]\r\n]{1,40}\]|#?[0-9]{1,2})"
_QUALIFIED_ASSIGNMENT = re.compile(
    r"""(?i)(?-i:(?<![a-zA-Z0-9_]))(?=\w)""" + _LABEL_NAME + "(?:" + _LABEL_MARKS + ")?(?:" + _FIELD_COLONS + "|" + _QUALIFIER
    + r"[*_~\x60]{0,6}" + _BLANK + r"*(?::=|=>|" + _FIELD_COLONS + r"|[:=][*_~\x60]{0,6}(?=\s|(?-i:\\{1,8}[nrt]))|[:=]))" + _MARKED_GAP
    + r"""(?P<value>""" + _SECRET_VALUE + r""")""")
# The label is a heading, or a line of its own in bold, and the value is the only word of the next line that holds
# something: "## Şifre", an empty line, "V". A value needs a digit there (_heading_value_is_not_secret).
# After AvenoxBeyin 3.42.0, MIT License, Copyright (c) 2026 Avenox.
_HEADING_ASSIGNMENT = re.compile(
    r"""(?im)(?:^|(?<=\\n)|(?<="))""" + _BLANK + r"""*(?:\#{1,6}""" + _BLANK + r"""+(?:[^\r\n\\#]{1,40}[ ])?""" + _LABEL_NAME
    + _BLANK + r"""*:?""" + _BLANK + r"""*\#{0,6}|(?P<bold>\*\*|__)(?:[^\r\n\\*_]{1,40}[ ])?""" + _LABEL_NAME + r"""(?P=bold))"""
    + _BLANK + "*(?:" + _BREAK + _BLANK + r"""*){1,3}(?:[-*+]""" + _BLANK + r"""+)?\x60{0,3}(?P<value>(?!\[\[|!\[|\#|\|)(?:"""
    + r"""(?!["\x60])""" + _VALUE_WORD + r"""){8,512})\x60{0,3}""" + _BLANK + r"""*(?=""" + _BREAK + r"""|\Z|\\{0,8}")""")
# The value stands alone in a code block under its heading or its label: "Şifre:", a fence, "V", the closing fence.
# After AvenoxBeyin 3.43.0, MIT License, Copyright (c) 2026 Avenox.
_FENCED_ASSIGNMENT = re.compile(
    r"""(?im)(?:^|(?<=\\n)|(?<="))[ \t>]{0,16}(?:\#{1,6}""" + _BLANK + r"""+(?:[^\r\n\\#]{1,40}[ ])?""" + _LABEL_NAME + _BLANK
    + r"""*:?""" + _BLANK + r"""*\#{0,6}|(?:[-*+]""" + _BLANK + r"""+)?(?P<bold>\*\*|__)(?:[^\r\n\\*_]{1,40}[ ])?""" + _LABEL_NAME
    + r""":?(?P=bold):?|(?:[-*+]""" + _BLANK + r"""+)?(?:[^\r\n\\:=]{1,40}[ ])?""" + _LABEL_NAME + _BLANK + r"""*:)""" + _BLANK
    + "*(?:" + _BREAK + r"""[ \t>]{0,16}){1,3}(?P<fence>\x60{3,16}|~{3,16})[a-z+.-]{0,20}""" + _BLANK + "*" + _BREAK
    + r"""[ \t>]{0,16}(?P<value>""" + _VALUE_WORD + r"""{8,512})""" + _BLANK + "*" + _BREAK + r"""[ \t>]{0,16}(?P=fence)""")
# One label for a user name and a password ("Kullanıcı adı / şifre: ahmet / V", "username and password:
# ahmet V"): the rules above take the first word behind it. Only the password is masked here.
_LOGIN_PAIR = re.compile(
    r"""(?i)(?-i:(?<![a-zA-Z0-9_]))(?:kullan[ıi]c[ıi]|user[ _-]?name|user|login|e-?(?:posta|mail)|mail|hesap)"""
    r"""(?:[ ]ad(?:[ıi]|res[ıi]))?(?:""" + _BLANK + "*[/&+,|\u2013-]" + _BLANK + "*|" + _BLANK + "+(?:ve|and|ile)" + _BLANK + "+)"
    r"""(?:(?:şifre|sifre|parola)(?:s[ıi]|n[ıi]z|m|n)?|pass(?:word|wd)?|pwd)[*_~\x60"'\\]{0,6}(?:""" + _QUALIFIER + r""")?"""
    r"""[*_~\x60"'\\]{0,6}""" + _BLANK + r"""*(?:::|:=|=>|:|=(?!=))[*_~]{0,3}""" + _BLANK + r"""*(?:(?:\r\n?|\n)""" + _BLANK
    + r"""*)?["'\x60*]{0,4}[^\s"'\x60,;|]{1,80}["'\x60*]{0,4}(?:""" + _BLANK + "*[,;|]" + _BLANK + "*|" + _BLANK
    + r"+(?:(?:[/&\u2013\u2014-]|ve|and|ile)" + _BLANK + "+|/)?|/" + _BLANK + "+)" + r"""(?P<value>""" + _SECRET_VALUE + r""")""")
# A Markdown table row: a cell that ends in a label, then a cell that is only a value (| api_key | V |,
# | **şifre** | `V` |, | Wi-Fi şifresi | V |). The label needs its leading pipe. A table often explains its fields instead of
# filling them, so the value cell has to look like a credential (_table_value_is_not_secret). A pipe
# inside the cell is escaped.
_TABLE_ROW = re.compile(
    r"""(?i)(?<!\\)\|""" + _BLANK + r"""*[*_~\x60]{0,6}(?:[^|\r\n\\]{1,40}[ ])?(?-i:(?<![a-zA-Z0-9_]))(?=\w)""" + _LABEL_NAME
    + r"""[*_~\x60]{0,6}:?[*_~\x60]{0,6}""" + _BLANK + r"""*\|""" + _BLANK
    + r"""*(?P<value>(?:\\{1,8}\||(?!\\{1,8}(?-i:[nrt]))[^|\s]){8,512})(?=""" + _BLANK
    + r"""*(?:\||\r|\n|\Z|(?-i:\\{1,8}[nr])))""")

# From AvenoxBeyin 3.21.0 (#1227), MIT License, Copyright (c) 2026 Avenox.
# An XML secret element (<password>, <api_key>, <passphrase>, <sec:password>, with attributes) closed
# by the same tag, in any case, on the same line. Only the text is masked, so the file still reads as
# XML. An empty, short, placeholder or template value (changeme, ${DB_PASS}, %DB_PASSWORD%) or a
# reference to where the secret is kept (settings.DB_PASSWORD) stays text. A special-token element
# such as <pad_token> is judged by its value, as an assignment is.
_XML_SECRET_NAME = (
    r"(?:(?a:[a-z_][a-z0-9_.-]{0,64}):)?"
    r"(?:(?a:(?:[a-z_][a-z0-9_.-]{0,64}[_.-]|[_.-])?)(?:" + _SECRET_WORD.replace('[_ -]', '[_-]')
    + r"|passphrase|pass)|(?-i:[a-z][a-zA-Z0-9]{0,64}(?=[A-Z]))(?:" + _SECRET_WORD.replace('[_ -]', '[_-]')
    + r"|passphrase))")
_XML_SECRET = re.compile(
    r"(?i)<(?P<xmltag>" + _XML_SECRET_NAME + r")(?:[ \t][^<>\r\n]{0,256})?(?<!/)>"
    r"[ \t]*(?P<value>[^<>\s]{8,})[ \t]*</(?P=xmltag)[ \t]*>")

# From AvenoxBeyin 3.21.0 (#1227) and 3.22.0 (#1277), MIT License, Copyright (c) 2026 Avenox.
# curl -u / --user credentials on one command line (user:password, quoted or not, after other
# arguments). Only the credential is masked. Other commands (git push -u origin:main), a value
# without a password (admin, admin:) and placeholders ($PASS, pass, [REDACTED]) stay text.
# An argument is read whole and the arguments are not given back, as a space must follow each one;
# an argument may not be curl itself, where the next command starts and finds the same credential.
# Each curl in a note then reads only up to the next one, so a line of "curl curl curl ..." stays
# linear instead of reading 24 arguments ahead from every curl.
_CURL_USER = re.compile(
    r"""(?i)(?a:(?<![a-z0-9_-]))curl(?:\.exe)?"""
    r"""(?:[ \t]+(?!(?:-u(?=[ \t])|--user(?=[ \t=])|&&|\|\||[;|&]|curl(?:\.exe)?(?![^ \t\r\n;|&])))"""
    r"""(?>"[^"\r\n]{0,512}"|'[^'\r\n]{0,512}'|"""
    r"""(?:(?!\\[rn])[^ \t\r\n;|&"'])(?:(?!\\[rn])[^ \t\r\n;|&]){0,255})){0,24}+"""
    r"""[ \t]+(?:-u[ \t]+|--user(?:[ \t]+|=))"""
    r"""(?P<value>\\{0,8}"[^"\r\n:]*:[^"\r\n]+"|"""
    r"""\\{0,8}'[^'\r\n:]*:[^'\r\n]+'|"""
    r"""(?!-)[^ \t\r\n"':;,\x60]*:(?:(?!\\[nrt])[^ \t\r\n"';,\x60])+)""")

# From AvenoxBeyin 3.30.0 (#1690), MIT License, Copyright (c) 2026 Avenox.
# A short password flag only names a password for its own tool: sshpass -p, the MySQL and MariaDB
# clients' attached -pSECRET (a bare -p prompts), docker login -p and redis-cli -a. Elsewhere -p is a
# port, a path or a profile, and a capital -P is the MySQL port. So only the tool's own arguments may
# stand between its name and the flag: options with their values and a database, server or command
# word. sshpass ends its options at the command it runs, so the -p of "sshpass -e ssh -p 2222" is a
# port; a prose sentence or another command ("mysql için mkdir -pv") does not reach the flag either.
# A line may go on after a backslash, in the JSON form too. Every argument is atomic and every count
# is bounded, so the scan stays linear. Only the value is masked, as for curl -u, and
# _flag_value_is_not_secret() tells it from a placeholder, a port mapping and a word of prose.
_ARG_GAP = r"(?>(?:[ \t]|\\\r?\n|(?-i:\\{3,6}(?:r\\{1,2})?n))+)"
_ARG = (r"""(?>(?:\\{0,8}"[^"\r\n]{0,512}"|'[^'\r\n]{0,512}'"""
        r"""|(?!\\\r?\n|\\{1,8}(?-i:[nr]))[^\s;|&"'\x60]){1,256})""")
_ARG_WORD = _ARG_GAP + "(?!-)" + _ARG


def _own_options(flag, words, most=24):
    """Options of the tool before its password flag, each with at most `words` plain words after it."""
    return ("(?:" + _ARG_GAP + "(?=-)(?!(?-i:" + flag + "))" + _ARG
            + "(?:" + _ARG_WORD + "){0,%d}){0,%d}?" % (words, most))


_SHORT_PASSWORD_FLAG = re.compile(
    r"(?i)(?a:(?<![a-z0-9_-]))(?:"
    r"sshpass(?:\.exe)?(?:" + _ARG_GAP + "(?-i:-v|-P(?:" + _ARG_GAP + ")?" + _ARG + ")){0,4}?"
    + _ARG_GAP + "(?-i:-p)(?:" + _ARG_GAP + ")?"
    r"|(?:mysql|mariadb)(?:-?(?:dump|admin|import|check|show|slap|pump|binlog|upgrade|sh)|_upgrade)?(?:\.exe)?"
    # Several words (mysqldump db table -u root) need a client option after them.
    r"(?:(?:" + _ARG_WORD + "){2,6}(?=" + _ARG_GAP + "(?-i:-[uh]|--user|--host))|" + _ARG_WORD + ")?"
    + _own_options("-p", 2) + _ARG_GAP + "(?-i:-p(?!assword|ort))"
    r"|(?:docker|podman)(?:\.exe)?" + _own_options("-p", 1, 6) + _ARG_GAP + "login(?:" + _ARG_WORD + ")?"
    + _own_options("-p", 2) + _ARG_GAP + "(?-i:-p(?!assword|ort))(?:" + _ARG_GAP + ")?"
    r"|(?:redis|valkey)-cli(?:\.exe)?" + _own_options("-a", 1) + _ARG_GAP + "(?-i:-a)" + _ARG_GAP + ")"
    # A quoted value ends where its shell word does; an unquoted one goes on over an escaped
    # separator or space and a quoted piece, so no tail is left visible.
    r"""(?P<value>(?:\\{0,8}"[^"\r\n]{1,512}"|'[^'\r\n]{1,512}')(?=[\s;|&<>)\]},.:"'\x60\\]|\Z)"""
    r"""|(?![-<>()$]|/-)(?:\\[;|& ]|[^\s"'\x60;|&]"""
    r"""|(?P<quote>["'])(?![\s,;:)\]}+.])[^\s"']{1,256}(?P=quote))+)""")


def _prefixed(prefix, rest):
    """A token that starts with a fixed prefix and no word character before it.

    The boundary is checked behind the prefix rather than as a leading \\b, so the pattern starts with
    a literal and re finds candidates with a fast prefix search instead of trying every position.
    From AvenoxBeyin 3.20.0 (#1027), MIT License, Copyright (c) 2026 Avenox.
    """
    return re.compile(prefix + r"(?<![A-Za-z0-9_]" + prefix + ")" + rest)


_MIXED = r"(?=[A-Za-z_-]*[0-9])(?=[a-z0-9_-]*[A-Z])"

BUILTIN_PATTERNS = (
    re.compile(r"(?i)(?<=[?&])" + _SECRET_NAME + r"=[^&\s]{8,}"),
    # From AvenoxBeyin 3.20.0 (#1025), MIT License, Copyright (c) 2026 Avenox.
    # An Azure SAS URL carries its HMAC as sig=; a signature is at least 16 characters, so sig=short
    # stays text. The mask stops at the end of the encoded signature, so a fragment or markup stays.
    re.compile(r"""(?i)(?<=[?&])sig=[^&\s#<>"'\x60)]{16,}"""),
    _LOGIN_PAIR,  # before the next one, which would take the user name and break the pair
    _ASSIGNMENT,
    _XML_SECRET,
    _CURL_USER,
    _SHORT_PASSWORD_FLAG,
    re.compile(r"(?<=://)[^/\s?#:]*:[^/\s?#]*(?=@[^/\s?#@]+)"),
    # GitHub App installation tokens since 2026 (also the GITHUB_TOKEN of Actions), ghs_APPID_JWT: before the short form,
    # which would leave the rest of it readable. From AvenoxBeyin 3.42.3, MIT License, Copyright (c) 2026 Avenox.
    _prefixed(r"ghs_", r"[A-Za-z0-9_-]{16,1000}(?:\.[A-Za-z0-9_-]{16,1000}){2}(?![A-Za-z0-9_-])"),
    re.compile(r"\bgh(?:p|o|u|s|r)_[A-Za-z0-9]{20,255}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,255}\b"),
    # Hugging Face access token: hf_ plus exactly 34 letters or digits. A fixed length
    # keeps identifiers such as hf_TransformersAutoModelLoader out.
    re.compile(r"\bhf_[A-Za-z0-9]{34}(?![A-Za-z0-9])"),
    # The key alphabet includes - and _, so only a key character may not follow; a period
    # or dash before the key, or a sentence-ending period after it, still redacts.
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,255}(?![A-Za-z0-9_-])"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    # A whole private key, also inside an escaped string (\\n) or with spaces in it: up to its own END line,
    # never past the next BEGIN or END, so a cut key cannot make the scan run on through the text.
    re.compile(r"-----BEGIN (?P<keytype>[A-Z0-9 ]*PRIVATE KEY)-----"
               r"(?:(?!-----(?:BEGIN|END) )[\s\S])*"
               r"-----END (?P=keytype)-----"),
    # A key without its END line (pasted cut short): the BEGIN line was masked and the base64 body, the key
    # itself, stayed. Its body lines go with it, line by line, up to the first line that is not base64:
    # a second key or a sentence after it is not taken.
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
               r"(?:[ \t]*\r?\n[ \t]*(?:Proc-Type:|DEK-Info:)[^\r\n]*){0,2}"
               r"(?:[ \t]*\r?\n(?=[ \t]*\r?\n))?"
               r"(?:[ \t]*\r?\n[ \t]*[A-Za-z0-9+/]{4,}={0,2}(?=[ \t]*(?:\r?\n|\Z)))*"
               r"(?:[ \t]*\r?\n[ \t]*-----END [A-Z0-9 ]*PRIVATE KEY-----)?"),
    # GitHub-style "Authorization: token …" (the bearer form below needs "bearer") and GitLab personal tokens.
    # From AvenoxBeyin 3.19.0 (#1019), MIT License, Copyright (c) 2026 Avenox.
    # A copied "Authorization: apikey …" header ends at the line end or its shell or Markdown quote,
    # so the prose "Authorization: API-Key credentials are required." stays text.
    re.compile(r"(?i)\bauthorization[ \t]*:[ \t]*(?:token[ \t]+[A-Za-z0-9._~+/=-]{8,}"
               r"|api-?key[ \t]+[A-Za-z0-9._~+/=-]{8,}"
               r"""(?=[ \t]*(?:\r?\n|\Z|["'\x60])))"""),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}(?![A-Za-z0-9_-])"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}"),
    # Provider formats with a fixed, distinctive prefix. Stripe keys use underscores,
    # so the dashed sk- pattern above never sees them (#151).
    # From AvenoxBeyin 3.21.0 (#1041), MIT License, Copyright (c) 2026 Avenox: sk_prod_ keys too.
    re.compile(r"\b[sr]k_(?:live|test|prod)_[A-Za-z0-9]{16,255}\b"),
    re.compile(r"\bxox[abeoprs]-[0-9]+-[A-Za-z0-9-]{8,255}\b"),
    re.compile(r"\bxapp-[0-9]+-[A-Za-z0-9-]{8,255}\b"),
    re.compile(r"(?<![A-Za-z0-9_-])AIza[0-9A-Za-z_-]{35}(?![A-Za-z0-9_-])"),
    re.compile(r"\bnpm_[A-Za-z0-9]{36}(?![A-Za-z0-9])"),
    re.compile(r"(?<![A-Za-z0-9_.-])SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])"),
    # A JWT header is base64url JSON, so it always opens with eyJ; three dot-separated
    # base64url segments are required (five for an encrypted JWE). Plain base64
    # (images, blobs) has no dots.
    re.compile(r"(?<![A-Za-z0-9_.-])eyJ[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]{10,}){2}(?:\.[A-Za-z0-9_-]+){0,2}(?![A-Za-z0-9_-])"),
    # Discord bot token: base64 of a numeric user id (so it starts with M, N or O),
    # a 6 character timestamp and an HMAC of at least 27 characters. Like SendGrid it
    # must stand alone: a segment of a longer dotted name is not a token.
    re.compile(r"(?<![A-Za-z0-9_.-])[MNO][A-Za-z0-9_-]{22,27}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,40}(?![A-Za-z0-9_-]|\.[A-Za-z0-9_-])"),
    # From AvenoxBeyin 3.20.0 (#1027), MIT License, Copyright (c) 2026 Avenox.
    # The formats below follow the gitleaks default rules. A webhook URL is its own credential: anyone
    # holding the path can post, so the path is masked whole. canary. and ptb. Discord hosts end in a
    # dot, so the prefix boundary holds.
    _prefixed(r"hooks\.slack\.com/", r"(?:services|workflows|triggers)/[A-Za-z0-9+/]{43,120}(?![A-Za-z0-9+/])"),
    _prefixed(r"discord", r"(?:app)?\.com/api(?:/v[0-9]{1,2})?/webhooks/[0-9]{17,20}/[A-Za-z0-9_-]{60,80}(?![A-Za-z0-9_-])"),
    # Telegram bot token: the bot id, a colon and 35 characters that start with A.
    re.compile(r"(?<![A-Za-z0-9_:])[0-9]{5,16}:A[A-Za-z0-9_-]{34}(?![A-Za-z0-9_-])"),
    _prefixed(r"shp", r"(?:at|ca|pa|ss)_[a-fA-F0-9]{32}(?![A-Za-z0-9_])"),
    _prefixed(r"do", r"[opr]_v1_[a-f0-9]{64}(?![A-Za-z0-9_])"),
    _prefixed(r"pypi-AgEIcHlwaS5vcmc", r"[A-Za-z0-9_-]{50,1000}(?![A-Za-z0-9_-])"),
    _prefixed(r"lin_api_", r"[A-Za-z0-9]{40}(?![A-Za-z0-9])"),
    # From AvenoxBeyin 3.30.0 (#1686), MIT License, Copyright (c) 2026 Avenox.
    # Doppler names the token type after dp.: personal, service, service account and its short-lived
    # identity, CLI, SCIM, audit. A service token also names its config (dp.st.prd.<key>), and the
    # documented key is 40 to 44 characters long.
    _prefixed(r"dp\.", r"(?:pt|st(?:\.[a-z0-9_-]{2,35})?|sa|said|ct|scim|audit)\.[A-Za-z0-9]{40,44}(?![A-Za-z0-9])"),
    _prefixed(r"ntn_", r"[0-9]{11}[A-Za-z0-9]{35}(?![A-Za-z0-9])"),
    # From AvenoxBeyin 3.21.0 (#1041), MIT License, Copyright (c) 2026 Avenox.
    # Perplexity, HashiCorp Vault and Terraform Cloud, GitLab tokens other than glpat-, Grafana, age,
    # Sentry, PlanetScale, Postman, Pulumi, Heroku, Databricks, 1Password, Prefect, Infracost, ReadMe,
    # Artifactory, Dynatrace and Scalingo. A shorter run or another alphabet stays text. A PlanetScale
    # token may hold dots but does not end in one, so a sentence's period stays outside.
    _prefixed(r"pplx-", r"[A-Za-z0-9]{48}(?![A-Za-z0-9])"),
    _prefixed(r"hv", r"(?:s\.[A-Za-z0-9_-]{90,120}|b\.[A-Za-z0-9_-]{138,300})(?![A-Za-z0-9_-])"),
    re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9]{14}\.atlasv1\.[A-Za-z0-9_=-]{60,70}(?![A-Za-z0-9_=-])"),
    _prefixed(r"gl", r"(?:(?:rt|dt|ft|soat|ffct|cbt|imt|agent)-[A-Za-z0-9_-]{20,}|ptt-[a-f0-9]{40}"
              r"|oas-[A-Za-z0-9_-]{64})(?![A-Za-z0-9_-])"),
    _prefixed(r"gl", r"(?:c_[A-Za-z0-9+/]{32,400}={0,3}|sa_[A-Za-z0-9]{32}_[A-Fa-f0-9]{8})(?![A-Za-z0-9+/=_])"),
    _prefixed(r"AGE-SECRET-KEY-1", r"[QPZRY9X8GF2TVDW0S3JN54KHCE6MUA7L]{58}(?![A-Za-z0-9])"),
    _prefixed(r"sntryu_", r"[a-f0-9]{64}(?![A-Za-z0-9_])"),
    # From AvenoxBeyin 3.30.0 (#1685), MIT License, Copyright (c) 2026 Avenox.
    # A Sentry organization token (the usual SENTRY_AUTH_TOKEN of a CI job) is sntrys_, a base64 JSON
    # claim, which opens with eyJ, an underscore and the 43-character secret.
    _prefixed(r"sntrys_", r"eyJ[A-Za-z0-9+/]{40,400}={0,2}_[A-Za-z0-9+/]{43}(?![A-Za-z0-9+/=_])"),
    _prefixed(r"pscale_", r"(?:tkn|pw|oauth)_[A-Za-z0-9_=.-]{31,63}[A-Za-z0-9_=-](?![A-Za-z0-9_=-]|\.+[A-Za-z0-9_=-])"),
    _prefixed(r"PMAK-", r"[a-fA-F0-9]{24}-[a-fA-F0-9]{34}(?![A-Za-z0-9])"),
    _prefixed(r"pul-", r"[a-f0-9]{40}(?![A-Za-z0-9])"),
    _prefixed(r"HRKU-AA", r"[A-Za-z0-9_-]{58}(?![A-Za-z0-9_-])"),
    _prefixed(r"dapi", r"[a-f0-9]{32}(?:-[0-9])?(?![A-Za-z0-9])"),
    _prefixed(r"ops_eyJ", r"[A-Za-z0-9+/]{250,}={0,3}"),
    _prefixed(r"pnu_", r"[A-Za-z0-9]{36}(?![A-Za-z0-9])"),
    _prefixed(r"ico-", r"[A-Za-z0-9]{32}(?![A-Za-z0-9])"),
    _prefixed(r"rdme_", r"[a-z0-9]{70}(?![A-Za-z0-9])"),
    _prefixed(r"AKCp", r"[A-Za-z0-9]{69}(?![A-Za-z0-9])"),
    _prefixed(r"dt0c01\.", r"[A-Za-z0-9]{24}\.[A-Za-z0-9]{64}(?![A-Za-z0-9])"),
    _prefixed(r"tk-us-", r"[A-Za-z0-9_-]{48}(?![A-Za-z0-9_-])"),
    # From AvenoxBeyin 3.21.0 (#1159), MIT License, Copyright (c) 2026 Avenox.
    # Twilio, Atlassian, Brevo, RubyGems, Alibaba, Fly.io, Clojars, Hugging Face org, OpenShift,
    # EasyPost, Duffel, Shippo, Frame.io, Square and Adobe, from the gitleaks default rules.
    _prefixed(r"SK", r"[0-9a-fA-F]{32}(?![A-Za-z0-9_])"),
    _prefixed(r"ATATT3", r"[A-Za-z0-9_=-]{186}(?![A-Za-z0-9_=-])"),
    _prefixed(r"xkeysib-", r"[a-f0-9]{64}-[A-Za-z0-9]{16}(?![A-Za-z0-9])"),
    _prefixed(r"rubygems_", r"[a-f0-9]{48}(?![A-Za-z0-9_])"),
    _prefixed(r"LTAI", r"[A-Za-z0-9]{20}(?![A-Za-z0-9])"),
    _prefixed(r"f", r"(?:o1_[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])|m(?:1[ar]|2)_[A-Za-z0-9+/]{100,}={0,3}(?![A-Za-z0-9+/=]))"),
    _prefixed(r"CLOJARS_", r"[A-Za-z0-9]{60}(?![A-Za-z0-9])"),
    _prefixed(r"api_org_", r"[A-Za-z]{34}(?![A-Za-z0-9])"),
    _prefixed(r"sha256~", r"[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])"),
    _prefixed(r"EZAK", r"[A-Za-z0-9]{54}(?![A-Za-z0-9])"),
    _prefixed(r"duffel_", r"(?:test|live)_[A-Za-z0-9_=-]{43}(?![A-Za-z0-9_=-])"),
    _prefixed(r"shippo_", r"(?:live|test)_[a-fA-F0-9]{40}(?![A-Za-z0-9_])"),
    _prefixed(r"fio-u-", r"[A-Za-z0-9_=-]{64}(?![A-Za-z0-9_=-])"),
    _prefixed(r"EAAA", r"[A-Za-z0-9_-]{22,60}(?![A-Za-z0-9_-])"),
    _prefixed(r"sq0atp-", r"[A-Za-z0-9_-]{22,60}(?![A-Za-z0-9_-])"),
    _prefixed(r"p8e-", r"[A-Za-z0-9]{32}(?![A-Za-z0-9])"),
    # Azure AD client secret: three characters, a digit, Q~ and 31 to 34 more. The match starts at Q~
    # so re can search for that literal; the four characters before it stay, and the first three are
    # the hint the Azure portal itself shows for every secret.
    re.compile(r"Q~(?<=(?<![A-Za-z0-9_~.-])[A-Za-z0-9_~.]{3}\dQ~)[A-Za-z0-9_~.-]{31,34}(?![A-Za-z0-9_~.-])"),
    # From AvenoxBeyin 3.21.0 (#1184), MIT License, Copyright (c) 2026 Avenox.
    # A Google OAuth client secret is GOCSPX- and 28 characters; a Stripe or Svix webhook signing
    # secret is whsec_ and base64; a Supabase secret key is sb_secret_. The prefix alone or a short
    # run stays text.
    _prefixed(r"GOCSPX-", r"[A-Za-z0-9_-]{28}(?![A-Za-z0-9_-])"),
    _prefixed(r"whsec_", r"[A-Za-z0-9+/]{24,100}={0,2}(?![A-Za-z0-9+/=])"),
    _prefixed(r"sb_secret_", r"[A-Za-z0-9_-]{20,100}(?![A-Za-z0-9_-])"),
    # From AvenoxBeyin 3.42.3, MIT License, Copyright (c) 2026 Avenox.
    # The keys that Google AI Studio creates instead of AIza ones since 2026.
    _prefixed(r"AQ\.Ab", r"[A-Za-z0-9_-]{40,}(?![A-Za-z0-9_-])"),
    # Cloudflare, Vercel, Tavily, Figma, ElevenLabs, Resend, Pinecone, Cerebras, Neon, PostHog, LangSmith, Airtable,
    # Tailscale and Amazon Bedrock. Where a key may hold _ and - it needs a digit and a capital too: vcr_, phx_ and
    # figd_ also open long names in code.
    _prefixed(r"cf", r"(?:ut|at|k|ast)_[A-Za-z0-9]{40}[a-f0-9]{8}(?![A-Za-z0-9])"),
    _prefixed(r"vc", r"[aikpr]_" + _MIXED + r"[A-Za-z0-9_-]{56}(?![A-Za-z0-9_-])"),
    _prefixed(r"tvly-", r"(?:[A-Za-z0-9]{3,6}-)?[A-Za-z0-9]{32,42}(?![A-Za-z0-9])"),
    _prefixed(r"figd_", _MIXED + r"[A-Za-z0-9_-]{38,42}(?![A-Za-z0-9_-])"),
    _prefixed(r"sk_", r"[a-f0-9]{48}(?![A-Za-z0-9_])"),
    _prefixed(r"re_", r"[1-9A-HJ-NP-Za-km-z]{8}_[1-9A-HJ-NP-Za-km-z]{24}(?![A-Za-z0-9_])"),
    _prefixed(r"pcsk_", r"[A-Za-z0-9]{5,6}_[A-Za-z0-9]{63}(?![A-Za-z0-9])"),
    _prefixed(r"csk-", r"[a-z0-9]{48}(?![A-Za-z0-9])"),
    _prefixed(r"napi_", r"[A-Za-z0-9]{64}(?![A-Za-z0-9])"),
    _prefixed(r"phx_", _MIXED + r"[A-Za-z0-9_-]{41,49}(?![A-Za-z0-9_-])"),
    _prefixed(r"lsv2_", r"(?:pt|sk)_[a-f0-9]{32}_[a-f0-9]{10}(?![A-Za-z0-9_])"),
    _prefixed(r"pat", r"[A-Za-z0-9]{14}\.[a-f0-9]{64}(?![A-Za-z0-9])"),
    _prefixed(r"tskey-", r"(?:[a-z]+-)?k[A-Za-z0-9]{4,16}CNTRL-[A-Za-z0-9]{20,40}(?![A-Za-z0-9])"),
    _prefixed(r"ABSK", r"[A-Za-z0-9+/]{109,269}={0,2}(?![A-Za-z0-9+/=])"),
    # Last: a value taken here must not hide the first word of a form above ("**secret**: x/Bearer ...").
    _MARKED_ASSIGNMENT,
    _OTHER_ASSIGNMENT,
    _QUALIFIED_ASSIGNMENT,
    _HEADING_ASSIGNMENT,
    _FENCED_ASSIGNMENT,
    _TABLE_ROW,
)

# From AvenoxBeyin 3.22.0 (#1294), MIT License, Copyright (c) 2026 Avenox.
# AI provider, registry and OAuth tokens, shaped as in the trufflehog detectors: Groq gsk_, xAI xai-,
# Replicate r8_, NVIDIA nvapi-, Docker Hub dckr_pat_, Supabase sbp_ and Google OAuth access tokens
# ya29. (at least 10 characters). The fixed length keeps model and package names such as xai-grok-4
# or xai-sdk out. These run on the original text before the other patterns, and their spans are
# joined with the others: a token can hold another one (nvapi-...-sk-...), and a sequential mask
# would leave the rest of the outer token visible.
_PROVIDER_TOKEN_PATTERNS = (
    _prefixed(r"gsk_", r"[A-Za-z0-9]{52}(?![A-Za-z0-9_])"),
    _prefixed(r"xai-", r"[A-Za-z0-9_]{80}(?![A-Za-z0-9_-])"),
    _prefixed(r"r8_", r"[A-Za-z0-9_-]{37}(?![A-Za-z0-9_-])"),
    _prefixed(r"nvapi-", r"[A-Za-z0-9_-]{64}(?![A-Za-z0-9_-])"),
    _prefixed(r"dckr_pat_", r"[A-Za-z0-9_-]{27}(?![A-Za-z0-9_-])"),
    _prefixed(r"sbp_", r"[a-z0-9]{40}(?![A-Za-z0-9_])"),
    _prefixed(r"ya29\.", r"[A-Za-z0-9_-]{10,}(?![A-Za-z0-9_-])"),
)


# A setx value with no quote: a value character, or a run of backticks or closing parentheses that a
# value character follows and that does not close inline code ("Xy7kL9am`N2pQ", "abc)def").
_SETX_CHARACTER = r"[^\s,;`)]"
_SETX_STEP = r"(?:" + _SETX_CHARACTER + r"|[`)]+(?=" + _SETX_CHARACTER + r")(?!" + _AFTER_VALUE + r"))"
_SETX_CLOSE = r"[`)]+(?:" + _AFTER_VALUE + "|" + _TURKISH_SUFFIX + ")"

# Forms where the name is not followed by = or a colon. These replace only the value and keep the
# name, its quotes and what follows, so the note still reads as code: os.environ["X"] = "[REDACTED]".
VALUE_PATTERNS = (
    # A quoted name closing a subscript: os.environ["NAME"] = "value", process.env[`NAME`] = `value`.
    # The value must be a literal; os.environ["NAME"] = getpass.getpass() reads it from elsewhere. The
    # quote around the name is required, so a Markdown reference link such as [token]: url stays text.
    re.compile(r"""(?i)(?P<head>\[\s*""" + _QUOTE + _SECRET_NAME + _QUOTE + r"""\s*\]\s*=\s*""" + _LITERAL_OPEN +
               r""")""" + _LITERAL_VALUE),
    # A call whose first argument is the name and second a literal value: os.environ.setdefault,
    # os.putenv, [Environment]::SetEnvironmentVariable (arguments may continue on the next line).
    re.compile(r"""(?i)(?P<head>(?-i:(?<![a-zA-Z0-9_]))(?:setdefault|putenv|setenvironmentvariable)\(\s*"""
               + _QUOTE + _SECRET_NAME + _QUOTE + r"""\s*,\s*""" + _LITERAL_OPEN + r""")""" + _LITERAL_VALUE),
    # Commands that separate the name from the value with a space: Windows setx and fish
    # set -x / --export (flags in any order). A space also separates prose words, so an unquoted value
    # must end the command and carry a digit or be 20 characters long, and may not be a variable or an
    # expression ($X, %X%, (...)): "setx API_KEY 2024-01-01 tarihinde değişti" stays text. The command
    # ends at a line end, a switch (/M, /S host), a redirection (>nul, 2>&1), ; & | # ( or a closing
    # backtick or parenthesis that a space, the end, punctuation before them or a Turkish suffix
    # follows ("`setx API_KEY value`'yi çalıştır"); that closing run is not part of the value.
    # From AvenoxBeyin 3.19.0 (#919), MIT License, Copyright (c) 2026 Avenox: a value is masked whole
    # or not at all. A backtick or parenthesis inside a value ("Xy7kL9am`N2pQ", "Xy7kL9am)N2pQ") no
    # longer cuts it and leaves the rest showing. A value in inline code (setx API_KEY `value`) is
    # masked inside its backticks. A PowerShell escape (`$, `0) belongs to the value, so it may start
    # one; such a value must end at a space or the line end, since the same backtick may open inline
    # code that holds a ; inside.
    re.compile(r"""(?i)(?P<head>(?-i:(?<![a-zA-Z0-9_-]))(?:setx(?:[ \t]+/m)?|set"""
               r"""(?=(?:[ \t]+-(?:-[a-z]{2,12}|[a-z]{1,4})){0,3}[ \t]+-(?:-export|[a-z]{0,3}x[a-z]{0,3})(?![a-z-]))"""
               r"""(?:[ \t]+-(?:-[a-z]{2,12}|[a-z]{1,4})){1,4})"""
               r"""[ \t]+["\']?""" + _SECRET_NAME + r"""["\']?[ \t]+"""
               r"""(?:(?P<q>`?["\'\u201c\u201d\u2018\u2019])|(?P<bt>`(?=[^\s`])))?)"""
               r"""(?P<value>(?!\[REDACTED\])(?(q)[^"\'`\s\u201c\u201d\u2018\u2019]{8,}(?=`?["\'\u201c\u201d\u2018\u2019])|"""
               r"""(?(bt)(?![$%(])(?=[^\s`]*\d|[^\s`]{20})[^\s`]{8,}(?=`(?:""" + _AFTER_VALUE + "|" + _TURKISH_SUFFIX
               + r"""))|"""
               r"""(?=[^\s,;]*\d|[^\s,;`)]{20})(?:`[^\s`]""" + _SETX_STEP + r"""{7,}"""
               r"""(?=[ \t]*(?:\r?\n|$)|[ \t]+(?:/[a-z]|\d?>|[;&|#(`])|""" + _SETX_CLOSE + r""")|"""
               r"""(?![$%(])[^"\'`\s,;)\\]""" + _SETX_STEP + r"""{7,}"""
               r"""(?=[ \t]*(?:\r?\n|$|/[a-z]|\d?>|[;&|#(])|[ \t]+`|""" + _SETX_CLOSE + r""")))))"""),
    # From AvenoxBeyin 3.20.0 (#1024), MIT License, Copyright (c) 2026 Avenox.
    # A long command-line flag also separates the value with a space: mysql --password X, gh auth
    # login --with-token X, cli --client-secret X. Only the value is masked, as after setx. The flag
    # name must end there, so --password-file, --password-stdin and --max-tokens stay text, as do
    # --no-password and a next flag in place of a value. An unquoted value needs a digit, so prose such
    # as "the --password flag" stays text, and a variable or an expression ($TOKEN, %TOKEN%, (...)) is
    # where the secret comes from, not the secret.
    re.compile(r"""(?i)(?P<head>(?a:(?<![a-z0-9_-]))--(?!no-)(?a:(?:[a-z][a-z0-9]*-){0,3})""" + _SECRET_NAME
               + r"""(?a:(?![a-z0-9_-]))[ \t]+)(?P<value>(?!\[REDACTED\])(?!-)(?!\x60*[$%(])""" + _NOT_A_SECRET
               + "(?:" + _QUOTED_VALUE + r"|(?=\S*\d)" + _backtick_span()
               + "|" + _unquoted_value(start=r"(?=[^\s,;]*\d)") + "))"),
)

# From AvenoxBeyin 3.21.0 (#1227), MIT License, Copyright (c) 2026 Avenox.
# Placeholder values in an XML element or a curl credential: a word that stands for the password, a
# run of one mask character, or a template or variable that the real value replaces later.
_PLACEHOLDER_WORDS = frozenset({
    'pass', 'passwd', 'password', 'secret', 'token', 'apikey', 'api_key',
    'api-key', 'passphrase', 'changeme', 'change_me', 'change-me', 'changeit',
    'placeholder', 'redacted', '[redacted]', 'your_password', 'your-password',
    'your_secret', 'your-secret', 'your_token', 'your-token', 'your_api_key',
    'your-api-key', 'your_passphrase', 'your-passphrase', 'none', 'null',
    'empty', 'undefined',
})
_PLACEHOLDER_TEMPLATE = re.compile(
    r"(?:\$(?:[A-Za-z_][A-Za-z0-9_]*|\{[^{}\s]+\}|\([^()\s]+\))"
    r"|#\{[^{}\s]+\}|\{\{[^{}\s]+\}\}|%[A-Za-z_][A-Za-z0-9_]*%"
    r"|@[A-Za-z0-9_.-]+@|<[^<>\s]+>)")


def _is_placeholder(value, *, min_len=1):
    if len(value) < min_len:
        return True
    lower = value.lower()
    if lower in _PLACEHOLDER_WORDS:
        return True
    if len(set(lower)) == 1 and lower[0] in '*\u2022x._-?':
        return True
    return _PLACEHOLDER_TEMPLATE.fullmatch(value) is not None


def _xml_value_is_not_secret(value):
    return _is_placeholder(value, min_len=8) or _REFERENCE_VALUE.fullmatch(value) is not None


def _unquoted(raw):
    """A shell argument without the quotes around it, JSON-escaped ones included."""
    if raw.endswith(('"', "'")):
        quote = raw[-1]
        inner = raw.lstrip('\\')
        if inner.startswith(quote):
            inner = inner[1:-1]
            return inner.rstrip('\\') if raw.startswith('\\') else inner
    return raw


def _curl_value_is_not_secret(raw):
    _, separator, password = _unquoted(raw).partition(':')
    return not separator or _is_placeholder(password)


# From AvenoxBeyin 3.30.0 (#1690), MIT License, Copyright (c) 2026 Avenox.
# What stands in the value of a short password flag in documentation and code: a template
# (<parola>, [parola], {password}, {{ password }}, %s), a variable name and a port mapping
# (docker run --name mysql -p3306:3306).
_FLAG_TEMPLATE = re.compile(
    r"<[^<>]+>|\[[^\[\]]+\]|\{[^{}]+\}|\{\{[^{}]+\}\}|%s|%\([^()\s]+\)s|[A-Z]+(?:_[A-Z]+)+"
    r"|(?:[0-9.]+:)?[0-9]{1,5}(?:-[0-9]{1,5})?:[0-9]{1,5}(?:-[0-9]{1,5})?(?:/(?:tcp|udp))?")
_TURKISH_PLACEHOLDERS = frozenset({'parola', 'şifre', 'sifre'})
_FLAG_SUFFIX = re.compile(r"[\u2018\u2019][a-zçğıöşü]{1,20}")
_CREDENTIAL_LOOK = re.compile(r"[0-9@#$%^&*+=~!]|[a-z][A-Z]|\A[a-z]{16,}\Z")


def _flag_value_is_not_secret(raw, attached):
    """True when what follows a short password flag is not a password.

    A quoted value or one attached to the flag (-pSECRET) is a password unless it is a
    placeholder, a variable, a mask or the text between two strings of code or JSON. A
    separate unquoted word may be prose ("sshpass -p kullanma"), so like the value of a long
    flag it has to look like a credential.
    """
    value = _unquoted(raw)
    if raw.lstrip('\\')[:1] in ('"', "'"):
        if (value != value.strip() or not value or value[0] == '$' and raw[0] != "'"
                or value[0] in ',:;}])+.&' and value[-1] in ',:;{[(+.&'):
            return True
        if re.match(r"\$[A-Za-z_]", value):
            # The shell expands nothing in single quotes: '$PASS' names a variable, '$ecretVal9' does not.
            return re.fullmatch(r"\$(?:[A-Z_][A-Z0-9_]*|[a-z_]+)", value) is not None
        attached = True
    else:
        # In the JSON form the next line follows the value behind an escaped line break.
        value = re.split(r"\\{1,8}[nrt]", value, maxsplit=1)[0]
    word = value.strip(' .,;:!?()*_~=\\\u2026\u201c\u201d')
    if value.startswith('[REDACTED]') or not any(map(str.isalnum, word)):
        return True
    if any(_is_placeholder(text) or _FLAG_TEMPLATE.fullmatch(text) for text in (value, word)):
        return True
    if word.replace('İ', 'i').lower() in _TURKISH_PLACEHOLDERS:
        return True
    if attached:
        return _FLAG_SUFFIX.fullmatch(word) is not None
    return len(word) < 4 or _CREDENTIAL_LOOK.search(word) is None


# From AvenoxBeyin 3.31.0 (#1753), MIT License, Copyright (c) 2026 Avenox.
_TURKISH_LETTER = re.compile("[çğıöşüÇĞİÖŞÜ]")
# The shell expands $PASS and $pass, while $ecretVal9 is a password that starts with a dollar sign.
_SHELL_VARIABLE = re.compile(r"\$(?:[A-Z_][A-Z0-9_]*|[a-z_]+)")
_WEB_ADDRESS = re.compile(r"(?i)<?[a-z][a-z0-9+.-]{1,20}://")
_ALGORITHM_NAME = r"(?i:argon2(?:id|i|d)|base(?:32|58|64)url|[a-z]{2,8}[0-9]{1,4}with[a-z]{2,8})"
# One piece of a table cell that explains a field: a word, a number, a word with a short number
# (SHA256) or a number with a unit (128k), and algorithm names of another shape.
_TABLE_WORD = re.compile(r"[A-Za-z]*[0-9]{0,4}|[0-9]+[A-Za-z]{0,3}|[0-9]{2}T[0-9]{2}|" + _ALGORITHM_NAME)
_WORD_LIMIT = 16  # a longer run of lower-case ASCII letters is generated, not a word


def _is_word(text):
    """True for one word of letters: in one case, with a capital first letter or with a Turkish letter in it."""
    return text.isalpha() and (_TURKISH_LETTER.search(text) is not None
                               or text[1:] == text[1:].lower() and len(text) < _WORD_LIMIT)


def _is_template(text):
    if text.startswith('$') and text[1:2] not in ('{', '('):
        return _SHELL_VARIABLE.fullmatch(text) is not None
    return _is_placeholder(text) or _FLAG_TEMPLATE.fullmatch(text) is not None


def _marked_value_is_not_secret(value):
    """True when what follows a label with Markdown marks is not a credential.

    Notes describe a field in this form more often than they fill it ("**API key:** Settings
    sayfasından", "- `password`: zorunlu alan"), so a word stays text for every label here, as do a
    template and a web address. A mixed-case word, a long run of lower-case letters and any value
    with a digit or a symbol are masked. A value that is already masked stays as it is, so a second
    pass changes nothing.
    """
    if '[REDACTED]' in value:
        return sum(map(str.isalnum, value.replace('[REDACTED]', ''))) < 8
    # Jev scans the JSON form too: the next line follows a word behind an escaped line break, and the
    # end of the string adds a quote and closing brackets.
    line = re.split(r"\\{1,8}[nrt]", value, maxsplit=1)[0]
    if len(line) < 8 and len(line) < len(value):
        return True
    text = line.strip(' .,;:!?()[]}*_~"\'\x60\\')
    return (not text or _is_word(text) or re.fullmatch(r"\{[^{}]*", text) is not None
            or _WEB_ADDRESS.match(text) is not None or _is_template(text) or _is_template(line.strip('*_~"\'\x60\\')))


_COUNT_OR_DATE = re.compile(r"[0-9]{1,3}(?:[.,][0-9]{3})+|[0-9]{1,2}([./-])[0-9]{1,2}\1[0-9]{2,4}|[0-9]{4}-[0-9]{2}-[0-9]{2}(?:T[0-9:]+)?")


def _qualified_value_is_not_secret(value):
    """True when what follows a label with a qualifier, or a login label, is not a credential: beside the
    check above it needs a digit, or is a run of 16 or more lower-case letters. "Şifre (en az 8 karakter):
    kullanıcı/yönetici belirler", a date and a count stay text."""
    text = re.split(r"\\{1,8}[nrt]", value, maxsplit=1)[0].strip(' .,;:!?()[]}*_~"\'\x60\\')
    return (_marked_value_is_not_secret(value) or _COUNT_OR_DATE.fullmatch(text) is not None
            or not any(map(str.isdigit, text)) and re.fullmatch("[a-z]{16,}", text) is None)


def _heading_value_is_not_secret(value):
    """True when the line under a "Şifre" heading is not the password: beside the check above, a path or a file."""
    text = value.strip(' .,;:!?()*_~"\'\x60')
    return (_qualified_value_is_not_secret(value) or not any(map(str.isdigit, text)) or text.startswith(('/', './', '../', '~/'))
            or re.fullmatch(r"[^\s!@#$%^&*]+\.(?:md|txt|pdf|kdbx|docx?|xlsx?|json|png|jpe?g)", text, re.I) is not None)


def _table_value_is_not_secret(value):
    """True when a table cell beside a label explains the field instead of holding its value.

    A value mixes letters with digits, or is a long run of lower-case ASCII letters. Words and
    numbers joined by separators name a type, a model, an algorithm or a date (varchar(255),
    sha256-hmac, 2026-12-23T10:00), and a web address or a path points somewhere, so they stay text.
    """
    text = value.strip(' .,;:!?')
    if len(text) < 8 or '[REDACTED]' in text or _is_template(text):
        return True
    if text.isalpha():
        return _is_word(text) or text != text.lower()
    if not (any(map(str.isdigit, text)) and any(map(str.isalpha, text))):
        return True
    if _WEB_ADDRESS.match(text) or text.startswith(('/', './', '../', '~/')):
        return True
    pieces = re.split(r"[-_./:+=()\[\],@]", text)
    if len(pieces) == 1:
        # Password2026 alone is a password: a word with a number explains only beside others.
        return re.fullmatch(_ALGORITHM_NAME, text) is not None
    return all(map(_TABLE_WORD.fullmatch, pieces))


# Patterns that mask only their value group pass it through a check first.
_VALUE_CHECKS = {_XML_SECRET: _xml_value_is_not_secret, _CURL_USER: _curl_value_is_not_secret,
                 _MARKED_ASSIGNMENT: _marked_value_is_not_secret, _OTHER_ASSIGNMENT: _marked_value_is_not_secret,
                 _QUALIFIED_ASSIGNMENT: _qualified_value_is_not_secret, _LOGIN_PAIR: _qualified_value_is_not_secret,
                 _HEADING_ASSIGNMENT: _heading_value_is_not_secret, _FENCED_ASSIGNMENT: _heading_value_is_not_secret,
                 _TABLE_ROW: _table_value_is_not_secret}

# From AvenoxBeyin 3.19.0 (#1019, #1171), MIT License, Copyright (c) 2026 Avenox.
# A note line such as "Şifre: değiştirilmedi." reports the state of a password; it holds none. A
# write keeps it only when the whole line is a Turkish password label, ": " and one known
# password-lifecycle verb in a finite form (or yok, unchanged) with a sentence-ending period. Any
# other lowercase word (zorbalikxq.) may be the password itself and is masked, and every reader
# other than a write (Jev, the MCP server, search) still masks the line.
_STATUS_LABEL = re.compile(_TURKISH_NAME, re.IGNORECASE)
_STATUS_WORD = re.compile(
    r"(?:(?:değiştiril|değiş|yenilen|sıfırlan|güncellen|doğrulan|belirlen|ertelen|unutul)"
    r"(?:[dt][ıiuü]|m[ae]d[ıi]|(?:m[ae]y)?[ae]c[ae]k|(?:m[ae])?m[ıiuü]ş(?:t[ıiuü]r)?)"
    r"|yok|unchanged)")


def _is_status_line(text, start, end):
    if text[end - 1] != '.':
        return False
    if start and text[start - 1] != '\n':
        return False
    if end < len(text) and not text.startswith(('\n', '\r\n'), end):
        return False
    label, _, word = text[start:end - 1].partition(': ')
    return _STATUS_WORD.fullmatch(word) is not None and _STATUS_LABEL.fullmatch(label) is not None


# Patterns that find a value by the name beside it. All the others know a credential by its own shape.
_NAMED_PATTERNS = {BUILTIN_PATTERNS[0], _LOGIN_PAIR, _ASSIGNMENT, _XML_SECRET, _CURL_USER, _SHORT_PASSWORD_FLAG, _MARKED_ASSIGNMENT,
                   _OTHER_ASSIGNMENT, _QUALIFIED_ASSIGNMENT, _HEADING_ASSIGNMENT, _FENCED_ASSIGNMENT, _TABLE_ROW,
                   *VALUE_PATTERNS}
_VALUE_BEHIND_NAME = re.compile(r"""[^:=>]*(?::=|=>|[:=])\s*""")
_EXAMPLE = re.compile(r"(?i)x{3}|\.{3}|\u2026|example|[öo]rnek|placeholder|your[_-]|changeme|de[ğg]i[şs]tir")
_CODE_MARKS = re.compile(r"[(){}<>\[\]]|::|->|\\")


def _explains(pattern, value):
    """Whether what a label names is a word, a type, a date or an address rather than a filled-in value."""
    if pattern is _TABLE_ROW:
        return _table_value_is_not_secret(value)
    text = value.strip(' .,;:!?')
    return (len(text) < 8 or _qualified_value_is_not_secret(value) or not any(map(str.isalpha, text)) or not any(map(str.isdigit, text))
            or _WEB_ADDRESS.match(text) is not None or text.startswith(('/', './', '../', '~/')))


def credentials(text):
    """[(where it starts, "key" or "password")] of what in the text is a credential beyond doubt.

    For a check that stops work, as the sync's does before a note goes to GitHub. redact() may mask one word too many
    and nobody minds; stopping for it does: over a real vault of 121,000 lines nearly all of the 16 places it masks are
    code and templates. A credential of a known shape counts wherever it stands. A value that only its label tells
    ("parola: ...") counts when it looks filled in: letters and digits, no code, no example."""
    found = []
    for pattern in (*BUILTIN_PATTERNS, *VALUE_PATTERNS, *_PROVIDER_TOKEN_PATTERNS):
        for match in pattern.finditer(text):
            span = _mask_span(pattern, text, match, True)
            if span is None:
                continue
            start, stop = span
            if pattern not in _NAMED_PATTERNS:
                found.append((start, 'key'))
                continue
            value = text[start:stop]
            if 'value' in pattern.groupindex:
                value = match['value']
            elif label := _VALUE_BEHIND_NAME.match(value):
                start, value = start + label.end(), value[label.end():]
            value = value.strip('*_~"\'\x60')
            if pattern is _CURL_USER:
                value = value.partition(':')[2]
            if not (_explains(pattern, value) or _EXAMPLE.search(value) or _CODE_MARKS.search(value)):
                found.append((start, 'password'))
    return sorted(set(found))


def _custom_literals(state):
    """Load bounded literal values, not executable regular expressions."""
    path = Path(state) / 'secret-patterns.txt'
    if not path.exists():
        return []
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 64 * 1024:
        raise ValueError('secret-patterns.txt must be a regular file no larger than 64 KiB')
    values = []
    # utf-8-sig: with Notepad's BOM the first line was another value and nothing matched it.
    for number, raw in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        value = raw.strip()
        if not value or value.startswith('#'):
            continue
        if len(value) < 4 or len(value) > 1000 or value == '[REDACTED]':
            raise ValueError(f'invalid secret literal at line {number}')
        values.append(value)
        if len(values) > 100:
            raise ValueError('secret-patterns.txt supports at most 100 literals')
    # The longest first: with "Ayşe" before it, "Ayşe Demir" kept the surname readable (AvenoxBeyin 3.45.2).
    return sorted(values, key=len, reverse=True)


# The variable that holds the credential names it only: `password: ${DB_PASSWORD}` stays. Beside another value
# (`${NAME:-value}`, `|| "value"`) it is masked, and so is a name that does not end like one of a credential:
# $UMMER2026 and $ECRET_2026 are passwords. From AvenoxBeyin 3.42.3, MIT License, Copyright (c) 2026 Avenox.
_ENV_NAME = r"[A-Za-z_]\w*(?<=(?i:.key|oken|cret|word|pass|.pwd|sswd|rola|ifre))"
_ENV_REFERENCE = re.compile(
    r"""[^:=]{1,80}(?::=|=>|[:=])\s*\\{0,8}["']?(?:\$(?:env:""" + _ENV_NAME + r"""|(?=[A-Z0-9]+_[A-Z0-9_]+(?!\w))""" + _ENV_NAME + ")"
    r"""|\$\{(?:env[:.])?""" + _ENV_NAME + r"""\}|\$\(""" + _ENV_NAME + r"""\))[.,;:)\]}"'\\]*""")
_ENV_DEFAULT = re.compile(r"[ \t]*(?:\|\||[?+]|(?:\|[ \t]*default|or|if)\b)")


def _mask_span(pattern, text, match, status):
    """The part of a match to mask, or None when the match is not a secret after all."""
    if pattern is _SHORT_PASSWORD_FLAG:
        start, stop = match.span('value')
        attached = text[start - 1] == 'p'  # -pSECRET; the value of redis-cli -a always stands apart
        return None if _flag_value_is_not_secret(text[start:stop], attached) else (start, stop)
    check = _VALUE_CHECKS.get(pattern)
    if check is not None or 'value' in pattern.groupindex:
        start, stop = match.span('value')
        while pattern is _TABLE_ROW and stop - start > 2 and text[start] == text[stop - 1] and text[start] in '*_~\x60"\'':
            start, stop = start + 1, stop - 1  # the marks around a cell's value stay
        if check is not None and check(text[start:stop]):
            return None
        return start, stop
    start, stop = match.span()
    if pattern is _ASSIGNMENT and _ENV_REFERENCE.fullmatch(text, start, stop) and not _ENV_DEFAULT.match(text, stop):
        return None
    if status and pattern is _ASSIGNMENT and _is_status_line(text, start, stop):
        return None
    return start, stop


def _apply(pattern, text, status, positions=None, spans=None):
    """Mask every match of one pattern. With positions (each character's index in the original
    text), also record what was masked in original coordinates."""
    parts, mapped, end, count = [], [], 0, 0
    for match in pattern.finditer(text):
        span = _mask_span(pattern, text, match, status)
        if span is None:
            continue
        start, stop = span
        parts += (text[end:start], '[REDACTED]')
        if positions is not None:
            mapped.extend(positions[end:start])
            mapped.extend([positions[start]] * len('[REDACTED]'))
            spans.append((positions[start], positions[stop - 1] + 1))
        end, count = stop, count + 1
    if not count:
        return text, positions, 0
    parts.append(text[end:])
    if positions is not None:
        mapped.extend(positions[end:])
        positions = mapped
    return ''.join(parts), positions, count


def _scan(text, literals, status, track=False):
    """The patterns and then the vault's own literals, one after another on the masked text."""
    positions, spans, count = (range(len(text)) if track else None), [], 0
    for pattern in VALUE_PATTERNS + BUILTIN_PATTERNS:
        text, positions, matches = _apply(pattern, text, status, positions, spans)
        count += matches
    for literal in literals:
        if track:
            text, positions, matches = _apply(re.compile(re.escape(literal)), text, False, positions, spans)
        else:
            matches = text.count(literal)
            if matches:
                text = text.replace(literal, '[REDACTED]')
        count += matches
    return text, count, spans


# From AvenoxBeyin 3.22.0 (#1277, #1294), MIT License, Copyright (c) 2026 Avenox.
# Masks are applied one after another, so an earlier mask can take the closing quote of a curl
# argument (-H "X-Api-Key: ...") and the curl pattern then no longer reads the -u credential after
# it, or cover only the inner part of a provider token. curl credentials and provider tokens are
# therefore also found in the original text, and joined with the other masks there.
def _early_spans(text):
    spans = []
    if 'curl' in text.lower() and re.search(r'(?i)[ \t]-(?:u[ \t]|-user[ \t=])', text):
        for match in _CURL_USER.finditer(text):
            span = _mask_span(_CURL_USER, text, match, False)
            if span is not None:
                spans.append(span)
    for pattern in _PROVIDER_TOKEN_PATTERNS:
        offset = 0
        while (match := pattern.search(text, offset)) is not None:
            spans.append(match.span())
            # Another token of the same family can start inside this one.
            offset = match.start() + 1
    return spans


def _merge(spans):
    merged = []
    for start, stop in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(stop, merged[-1][1]))
        else:
            merged.append((start, stop))
    return merged


# From AvenoxBeyin 3.33.0 (#1790), MIT License, Copyright (c) 2026 Avenox.
# A Turkish letter in decomposed form (NFD: the letter, then its mark), as macOS file names and some
# copied texts hold it. Each of these pairs composes to one letter; other marks stay as they are, so a
# long run of marks costs nothing.
_DECOMPOSED = re.compile('[cCsS]\u0327|[gG]\u0306|[oOuU]\u0308|[aAiIuU]\u0302|I\u0307')


def _composed(text):
    return _DECOMPOSED.sub(lambda match: unicodedata.normalize('NFC', match[0]), text)


def _masks(text, literals, status):
    """(masked text, its mask count, None) of a text as it is written, or (None, count, spans) where
    masks found in the text before any other had to be joined with them."""
    early = _early_spans(text)
    if not early:
        result, count, _ = _scan(text, literals, status)
        return result, count, None
    result, count, spans = _scan(text, literals, status, track=True)
    sequential, merged = _merge(spans), _merge(spans + early)
    if sum(b - a for a, b in merged) == sum(b - a for a, b in sequential):
        return result, count, None
    return None, len(merged), merged


def _joined(text, spans):
    parts, end = [], 0
    for start, stop in spans:
        parts += (text[end:start], '[REDACTED]')
        end = stop
    return ''.join(parts) + text[end:]


def _decomposed_spans(text, literals, status):
    """What to mask in a text that holds decomposed Turkish letters, in its own coordinates.

    The label rules read the composed letters; the text as written is scanned too, so nothing that was
    masked in it before is shown now. Only a word the composed reading left is let through: one that
    reaches eight characters by its marks alone ("Parola: değişti"), or prose after a bare token."""
    starts, at = [], 0  # the index in `text` of every character of the composed text
    for match in _DECOMPOSED.finditer(text):
        starts.extend(range(at, match.start() + 1))
        at = match.end()
    starts.extend(range(at, len(text) + 1))
    composed = _composed(text)
    read = _early_spans(composed) + _scan(composed, literals, status, track=True)[2]
    spans = [(starts[start], starts[stop]) for start, stop in _merge(read)]
    for start, stop in _merge(_early_spans(text) + _scan(text, literals, status, track=True)[2]):
        value = re.search(r"[:=]\s*(\w+)\Z", _composed(text[start:stop]))
        if value is None or not value[1].isalpha():
            if _DECOMPOSED.match(text, stop - 1):
                stop += 1  # the mark of a masked last letter goes with it
            spans.append((start, stop))
    return _merge(spans)


def redact(text, state, *, preserve_status=False):
    """Mask secrets in text; returns the masked text and how many masks it holds.

    preserve_status keeps a Turkish password status line ("Şifre: değiştirilmedi."); only a write
    into the vault asks for it."""
    if not isinstance(text, str):
        raise ValueError('secret filter input must be text')
    status = preserve_status and ': ' in text and '.' in text
    literals = _custom_literals(state)
    literals += [one for one in map(_composed, literals) if one not in literals]
    if not text.isascii() and _DECOMPOSED.search(text):
        spans = _decomposed_spans(text, literals, status)
        return _joined(text, spans), len(spans)
    result, count, spans = _masks(text, literals, status)
    return (result if spans is None else _joined(text, spans)), count


def record(state, count):
    """Persist only aggregate counts outside the vault; never persist matches."""
    if type(count) is not int or count < 0:
        raise ValueError('redaction count must be a nonnegative integer')
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = state / 'secret-filter.sqlite3'
    if path.is_symlink():
        raise ValueError('secret filter health database must not be a symlink')
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS health (id INTEGER PRIMARY KEY CHECK(id=1), total INTEGER NOT NULL, last_count INTEGER NOT NULL, last_at TEXT)')
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT total FROM health WHERE id=1').fetchone()
        total = (row[0] if row else 0) + count
        db.execute('INSERT OR REPLACE INTO health VALUES (1,?,?,?)',
                   (total, count, datetime.now(timezone.utc).isoformat()))
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return {'total': total, 'last_count': count}


def health(state):
    path = Path(state) / 'secret-filter.sqlite3'
    if not path.exists():
        return {'total': 0, 'last_count': 0, 'last_at': None}
    if path.is_symlink() or not path.is_file():
        raise ValueError('secret filter health database must be a regular file')
    with closing(sqlite3.connect(path, timeout=2)) as db:
        row = db.execute('SELECT total,last_count,last_at FROM health WHERE id=1').fetchone()
    return ({'total': row[0], 'last_count': row[1], 'last_at': row[2]}
            if row else {'total': 0, 'last_count': 0, 'last_at': None})
