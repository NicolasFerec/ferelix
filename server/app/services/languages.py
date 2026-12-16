"""ISO 639-1/639-2 aliases for matching scanned language tags.

The table contains ISO code facts from the iso-codes 639-2 data. Keeping the
small mapping here avoids depending on the host OS locale/iso-codes packages.
"""

import re
from dataclasses import dataclass

_ALIASES = {
    "aar": "aa",
    "abk": "ab",
    "afr": "af",
    "aka": "ak",
    "alb": "sq",
    "amh": "am",
    "ara": "ar",
    "arg": "an",
    "arm": "hy",
    "asm": "as",
    "ava": "av",
    "ave": "ae",
    "aym": "ay",
    "aze": "az",
    "bak": "ba",
    "bam": "bm",
    "baq": "eu",
    "bel": "be",
    "ben": "bn",
    "bis": "bi",
    "bod": "bo",
    "bos": "bs",
    "bre": "br",
    "bul": "bg",
    "bur": "my",
    "cat": "ca",
    "ces": "cs",
    "cha": "ch",
    "che": "ce",
    "chi": "zh",
    "chu": "cu",
    "chv": "cv",
    "cor": "kw",
    "cos": "co",
    "cre": "cr",
    "cym": "cy",
    "cze": "cs",
    "dan": "da",
    "deu": "de",
    "div": "dv",
    "dut": "nl",
    "dzo": "dz",
    "ell": "el",
    "eng": "en",
    "epo": "eo",
    "est": "et",
    "eus": "eu",
    "ewe": "ee",
    "fao": "fo",
    "fas": "fa",
    "fij": "fj",
    "fin": "fi",
    "fra": "fr",
    "fre": "fr",
    "fry": "fy",
    "ful": "ff",
    "geo": "ka",
    "ger": "de",
    "gla": "gd",
    "gle": "ga",
    "glg": "gl",
    "glv": "gv",
    "gre": "el",
    "grn": "gn",
    "guj": "gu",
    "hat": "ht",
    "hau": "ha",
    "heb": "he",
    "her": "hz",
    "hin": "hi",
    "hmo": "ho",
    "hrv": "hr",
    "hun": "hu",
    "hye": "hy",
    "ibo": "ig",
    "ice": "is",
    "ido": "io",
    "iii": "ii",
    "iku": "iu",
    "ile": "ie",
    "ina": "ia",
    "ind": "id",
    "ipk": "ik",
    "isl": "is",
    "ita": "it",
    "jav": "jv",
    "jpn": "ja",
    "kal": "kl",
    "kan": "kn",
    "kas": "ks",
    "kat": "ka",
    "kau": "kr",
    "kaz": "kk",
    "khm": "km",
    "kik": "ki",
    "kin": "rw",
    "kir": "ky",
    "kom": "kv",
    "kon": "kg",
    "kor": "ko",
    "kua": "kj",
    "kur": "ku",
    "lao": "lo",
    "lat": "la",
    "lav": "lv",
    "lim": "li",
    "lin": "ln",
    "lit": "lt",
    "ltz": "lb",
    "lub": "lu",
    "lug": "lg",
    "mac": "mk",
    "mah": "mh",
    "mal": "ml",
    "mao": "mi",
    "mar": "mr",
    "may": "ms",
    "mkd": "mk",
    "mlg": "mg",
    "mlt": "mt",
    "mon": "mn",
    "mri": "mi",
    "msa": "ms",
    "mya": "my",
    "nau": "na",
    "nav": "nv",
    "nbl": "nr",
    "nde": "nd",
    "ndo": "ng",
    "nep": "ne",
    "nld": "nl",
    "nno": "nn",
    "nob": "nb",
    "nor": "no",
    "nya": "ny",
    "oci": "oc",
    "oji": "oj",
    "ori": "or",
    "orm": "om",
    "oss": "os",
    "pan": "pa",
    "per": "fa",
    "pli": "pi",
    "pol": "pl",
    "por": "pt",
    "pus": "ps",
    "que": "qu",
    "roh": "rm",
    "ron": "ro",
    "rum": "ro",
    "run": "rn",
    "rus": "ru",
    "sag": "sg",
    "san": "sa",
    "sin": "si",
    "slk": "sk",
    "slo": "sk",
    "slv": "sl",
    "sme": "se",
    "smo": "sm",
    "sna": "sn",
    "snd": "sd",
    "som": "so",
    "sot": "st",
    "spa": "es",
    "sqi": "sq",
    "srd": "sc",
    "srp": "sr",
    "ssw": "ss",
    "sun": "su",
    "swa": "sw",
    "swe": "sv",
    "tah": "ty",
    "tam": "ta",
    "tat": "tt",
    "tel": "te",
    "tgk": "tg",
    "tgl": "tl",
    "tha": "th",
    "tib": "bo",
    "tir": "ti",
    "ton": "to",
    "tsn": "tn",
    "tso": "ts",
    "tuk": "tk",
    "tur": "tr",
    "twi": "tw",
    "uig": "ug",
    "ukr": "uk",
    "urd": "ur",
    "uzb": "uz",
    "ven": "ve",
    "vie": "vi",
    "vol": "vo",
    "wel": "cy",
    "wln": "wa",
    "wol": "wo",
    "xho": "xh",
    "yid": "yi",
    "yor": "yo",
    "zha": "za",
    "zho": "zh",
    "zul": "zu",
}


def normalize_language(value: str | None) -> str | None:
    """Compare language families, accepting tags such as fr-CA and bibliographic fre."""
    primary = (value or "").strip().lower().replace("_", "-").split("-", 1)[0]
    if primary in {"", "und", "zxx", "mul"}:
        return None
    return _ALIASES.get(primary, primary)


# Only trust a language at the start of a track label. A language mentioned in
# a commentary title or a list of dubbed languages isn't reliable evidence.
_LANGUAGE_NAMES = {
    "english": "en",
    "anglais": "en",
    "eng": "en",
    "français": "fr",
    "francais": "fr",
    "french": "fr",
    "fre": "fr",
    "fra": "fr",
    "vff": "fr",
    "vfq": "fr",
    "vfi": "fr",
    "truefrench": "fr",
    "german": "de",
    "deutsch": "de",
    "allemand": "de",
    "deu": "de",
    "ger": "de",
    "spanish": "es",
    "español": "es",
    "espagnol": "es",
    "castellano": "es",
    "italian": "it",
    "italiano": "it",
    "italien": "it",
    "portuguese": "pt",
    "português": "pt",
    "portugais": "pt",
    "japanese": "ja",
    "日本語": "ja",
    "japonais": "ja",
    "jpn": "ja",
    "chinese": "zh",
    "中文": "zh",
    "mandarin": "zh",
    "chinois": "zh",
    "korean": "ko",
    "한국어": "ko",
    "coréen": "ko",
    "russian": "ru",
    "русский": "ru",
    "russe": "ru",
    "dutch": "nl",
    "nederlands": "nl",
    "néerlandais": "nl",
    "arabic": "ar",
    "العربية": "ar",
    "arabe": "ar",
    "hindi": "hi",
    "polish": "pl",
    "polski": "pl",
    "polonais": "pl",
}
_AUDIO_VARIANTS = {"vff", "vfq", "vfi", "truefrench"}
_AUDIO_WORD = re.compile(r"[^\W_]+")
_AUDIO_SUFFIX = re.compile(
    r"(?i)^(?:\d|ac-?3|e-?ac-?3|ddp?|dolby|dts|truehd|atmos|aac|flac|mp3|pcm|opus|st[eé]r[eé]o|mono|"
    r"surround|original|commentary|commentaire|audio|descriptive|version|dub|forced|vff|vfq|vfi|truefrench)\b"
)


def audio_identity(language: str | None, title: str | None) -> tuple[str | None, str | None]:
    """Resolve the spoken language and leave edition/technical information for display."""
    declared = normalize_language(language)
    text = (title or "").strip()
    first = _AUDIO_WORD.match(text.lstrip("[("))
    if not first:
        return declared, title
    word = first[0].casefold()
    detected = _LANGUAGE_NAMES.get(word)
    if not detected:
        return declared, title
    words = {token.casefold() for token in _AUDIO_WORD.findall(text)}
    if any(_LANGUAGE_NAMES.get(token, detected) != detected for token in words) or words & {
        "dual",
        "multi",
        "bilingual",
    }:
        return declared, title
    rest = text.lstrip("[(")[first.end() :]
    if rest.lstrip().startswith(("/", "+", "&")):
        return declared, title
    suffix = rest.lstrip(" ]):_\u2013-([")
    if suffix and not _AUDIO_SUFFIX.match(suffix) and not rest.lstrip().startswith(("-", "\u2013", ":", "(", "[")):
        return declared, title
    if word in _AUDIO_VARIANTS:
        return detected, text
    return detected, rest.lstrip(" ]):_\u2013-") or None


@dataclass(frozen=True)
class SubtitleInfo:
    language: str | None
    forced: bool
    full: bool
    sdh: bool
    commentary: bool
    extra: str | None


_SUBTITLE_NAMES = {
    **_LANGUAGE_NAMES,
    **{c: c for c in ("fr", "en", "de", "it", "es", "pt", "ja", "ko", "zh", "ru", "nl", "ar", "pl")},
}
_SUBTITLE_REGIONS = {"vff": "fr-FR", "truefrench": "fr-FR", "vfq": "fr-CA", "quebec": "fr-CA", "québec": "fr-CA"}
_FULL = {"full", "complete", "complet", "complets", "intégral", "intégrale"}
_FORCED = {"forced", "forcé", "forcée", "forcés", "forcées", "forces"}
_SDH = {"sdh", "cc", "malentendants", "sme"}
_COMMENTARY = {"commentary", "commentaire", "commentaires"}
_FORMATS = {"pgs", "srt", "subrip", "ass", "ssa", "webvtt", "vtt", "vobsub", "subtitles", "subs"}
_LANGUAGE_TAG = re.compile(r"(?i)^([a-z]{2,3})[-_]([a-z]{2})$")


def _subtitle_language(tag: str | None, tokens: list[str]) -> tuple[str | None, set[str]]:
    declared = normalize_language(tag)
    tagged = _LANGUAGE_TAG.fullmatch(tag or "")
    original = f"{declared}-{tagged[2].upper()}" if declared and tagged else declared
    regions = {_SUBTITLE_REGIONS[t] for t in tokens if t in _SUBTITLE_REGIONS}
    languages = {_SUBTITLE_NAMES[t] for t in tokens if t in _SUBTITLE_NAMES}
    languages.update(region[:2] for region in regions)
    if len(languages) > 1 or len(regions) > 1:
        return original, set()
    language = next(iter(languages), declared)
    remove = {t for t in tokens if t in _SUBTITLE_NAMES or t in _SUBTITLE_REGIONS}
    if language == "fr" and "ca" in tokens:
        regions.add("fr-CA")
        remove.add("ca")
    if len(regions) > 1:
        return original, set()
    return next(iter(regions), original if language == declared else language), remove


def subtitle_info(tag: str | None, title: str | None, *, forced: bool, sdh: bool, commentary: bool) -> SubtitleInfo:
    text = (title or "").strip()
    # Recognize a region prefix without mistaking "FR-HI" (hearing impaired)
    # or mixed-language names for a regional tag.
    prefix = re.match(r"(?i)^(fr[-_](?:fr|ca)|en[-_](?:us|gb)|pt[-_](?:br|pt)|es[-_](?:es|mx)|zh[-_](?:cn|tw))\b", text)
    if prefix:
        tag, text = prefix[1], text[prefix.end() :].strip()
    text = re.sub(r"(?i)\b(?:hearing[ _-]+impaired|closed[ _-]+captions?|sourds et malentendants)\b", "SDH", text)
    original = _AUDIO_WORD.findall(text)
    tokens = [word.casefold() for word in original]
    words = set(tokens)
    language, remove = _subtitle_language(tag, tokens)
    full = bool(words & _FULL)
    negated = bool(re.search(r"(?i)\b(?:non|not|no|pas)[ _-]+forc", text))
    forced = bool(forced or (words & _FORCED and not full and not negated))
    sdh = bool(sdh or words & _SDH or ("hi" in words and language != "hi" and ("HI" in original or len(tokens) > 1)))
    commentary = bool(commentary or words & _COMMENTARY)
    remove.update(_FORMATS | _FULL | _SDH | _COMMENTARY)
    if forced:
        remove.update(_FORCED)
    if sdh:
        remove.add("hi")
    extra = " ".join(raw for raw, token in zip(original, tokens, strict=True) if token not in remove)
    return SubtitleInfo(language, forced, full and not forced, sdh, commentary, extra or None)
