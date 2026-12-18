"""Podcast 標題與腳本共用的語言判斷。"""

from collections.abc import Iterator
import re


_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_KANA_RE = re.compile(r"[\u3041-\u3096\u30a1-\u30fa]")
_HANGUL_RE = re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_SPEAKER_RE = re.compile(r"^[A-Za-z]{1,12}[：:]\s*")
_UNIT_BOUNDARY_RE = re.compile(r"(?<=[。！？!?])|(?<=\.)\s+")
_CHECKED_LANGS = {"ja", "ko", "en"}


def _line_units(text: str) -> Iterator[str]:
    """逐句取出原字串片段，保留標點與句間空白。"""
    start = 0
    for boundary in _UNIT_BOUNDARY_RE.finditer(text):
        end = boundary.end()
        while end < len(text) and text[end].isspace():
            end += 1
        yield text[start:end]
        start = end
    yield text[start:]


def split_units(script: str) -> list[str]:
    return [
        unit
        for line in script.splitlines()
        for chunk in _line_units(_SPEAKER_RE.sub("", line))
        if (unit := chunk.strip())
    ]


def _is_foreign(unit: str, lang: str) -> bool:
    if lang == "ja":
        return not _KANA_RE.search(unit) and len(_HAN_RE.findall(unit)) >= 6
    if lang == "ko":
        return not _HANGUL_RE.search(unit) and (
            len(_HAN_RE.findall(unit)) + len(_KANA_RE.findall(unit)) >= 4
        )
    return not title_prefix_ok("en", unit)


def foreign_sentences(script: str, lang: str) -> list[str]:
    if lang not in _CHECKED_LANGS:
        return []
    return [unit for unit in split_units(script) if _is_foreign(unit, lang)]


def strip_foreign_sentences(script: str, lang: str) -> str:
    if lang not in _CHECKED_LANGS:
        return script

    lines: list[str] = []
    for line in script.splitlines(keepends=True):
        content = line.rstrip()
        speaker = _SPEAKER_RE.match(content)
        prefix_end = speaker.end() if speaker else 0
        units = list(_line_units(content[prefix_end:]))
        kept = [unit for unit in units if not _is_foreign(unit, lang)]
        if not kept or (speaker and not any(kept)):
            continue
        if len(kept) == len(units):
            lines.append(line)
        else:
            body = "".join(kept).strip()
            if body:
                lines.append(content[:prefix_end] + body + line[len(content):])
    return "".join(lines)


def phrase_fits_lang(phrase: str, lang: str) -> bool:
    if lang == "zh-TW":
        return True
    text = (phrase or "").strip()
    if not text:
        return False
    latin = bool(_LATIN_RE.search(text))
    if lang == "ja":
        return bool(_KANA_RE.search(text)) or (
            latin and not (_HAN_RE.search(text) or _HANGUL_RE.search(text))
        )
    if lang == "ko":
        return bool(_HANGUL_RE.search(text)) or (
            latin and not (_HAN_RE.search(text) or _KANA_RE.search(text))
        )
    if lang == "en":
        return latin and title_prefix_ok(lang, text)
    return True


def title_prefix_ok(lang: str, prefix: str) -> bool:
    if lang == "zh-TW":
        return bool(_HAN_RE.search(prefix))
    if lang == "ja":
        return bool(_KANA_RE.search(prefix))
    if lang == "ko":
        return bool(_HANGUL_RE.search(prefix))
    if lang == "en":
        return not (_HAN_RE.search(prefix) or _KANA_RE.search(prefix) or _HANGUL_RE.search(prefix))
    return True
