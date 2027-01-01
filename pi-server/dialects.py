"""Gujarati as it is spoken from Surat to Kutch → the Gujarati that the rules and the model read. Words only; no number and no name changes.

What the regions do, and where it is handled:
  Surti (south)               the y moves forward: આઇપા for આપ્યા (_surti); ળ → લ: મલ્યા; "ની" for not
  Kathiyawadi, Bhavnagari     દેવું for આપવું: દઈ દીધા, દીધેલ; ગ્યા for ગયા; "નો" for not; સ → હ: પૈહા, હાંજે
  Mehsani, Charotari          આલવું for આપવું: આલ્યા; ક → ચ: ચેટલા; a → o before a nasal: ખોંડ, દુકોન; જોડેથી, કનેથી
  Amdavadi                    આઈ ગયા for આવી ગયા; બકા, લ્યા, યાર; English words (જીપે)

Which word belongs where is only a comment: a shop gets customers from everywhere, so every word works for everybody.
The list was made without a native speaker of each dialect. To add a word: one entry in _SAID, one sentence in
model/eval/app_exam_dialect.jsonl.
"""
import functools, re

import gujarati

_SAID = {  # standard: what is said for it
    "પાસેથી": "પાહેથી પાંહેથી પાસેથિ જોડેથી કનેથી પાહેથિ", "પાસે": "પાહે પાંહે કને જોડે", "પૈસા": "પૈહા પૈશા પૈહાં પઈસા પૈયા", "રૂપિયા": "રૂપિયાવ રૂપૈયા રુપૈયા રૂપીયા",
    "ગયા": "ગ્યા ગીયા જ્યા ગિયા", "ગયો": "ગ્યો ગીયો જ્યો ગિયો", "ગયું": "ગ્યું ગીયું જ્યું ગિયું", "થયો": "થ્યો થીયો", "થયા": "થ્યા થીયા", "થયું": "થ્યું થીયું",
    "આવ્યા": "આયા આઇવા", "આવ્યો": "આયો આઇવો", "આવ્યું": "આયું આઇવું", "આવી ગયા": "આઈ_ગયા આઈ_ગ્યા આઈ_જ્યા", "આવી ગયું": "આઈ_ગયું આઈ_ગ્યું આઈ_જ્યું", "આવી ગયો": "આઈ_ગયો આઈ_ગ્યો આઈ_જ્યો", "લાવ્યા": "લાયા લાઇવા", "લાવ્યો": "લાયો લાઇવો", "લાવ્યું": "લાયું લાઇવું",
    "મળ્યા": "મલ્યા મલેલ મલેલા મળેલ મળેલા", "મળ્યો": "મલ્યો", "મળ્યું": "મલ્યું", "મળી": "મલી", "મળશે": "મલશે મલસે મળસે મળહે",
    "આપી": "દઈ દઇ આલી", "આપ્યા": "દીધેલ દીધેલા આપેલ આપેલા આલેલ આલેલા", "આપ્યું": "દીધેલું આપેલું આલેલું", "આપ્યો": "દીધેલો આપેલો આલેલો",
    "લીધા": "લીધેલ લીધેલા", "લીધું": "લીધેલું", "લીધો": "લીધેલો", "લીધી": "લીધેલી", "વેચ્યા": "વેચેલ વેચેલા", "ખરીદ્યા": "ખરીદેલ ખરીદેલા", "મોકલ્યા": "મોકલેલ મોકલેલા", "ભર્યા": "ભરેલ ભરેલા",
    "આપશે": "દેહે દેસે દેશે આલશે આલસે આલહે આપસે આપહે", "લેશે": "લેહે લેસે", "આપીશું": "દેશું દેહું આલીશું આપીહું", "આપીશ": "દઈશ આલીશ", "આપવાના": "દેવાના આલવાના", "આપવાનું": "દેવાનું આલવાનું",
    "નથી": "નથ નથિ", "નહીં": "નૈ નય નઈ નઇ નંઈ", "કેટલો": "ચેટલો", "કેટલા": "ચેટલા", "કેટલું": "ચેટલું", "કેટલી": "ચેટલી", "ક્યારે": "ચ્યારે", "શું": "ચ્યું",
    "સાંજે": "હાંજે હોંજે", "સવારે": "હવારે", "કાલે": "કાલ", "ગઈકાલે": "ગઈકાલ ગઇકાલ", "માટે": "હાટુ હાટું સાટુ", 
    "ખાંડ": "ખોંડ", "પાણી": "પોણી", "મીઠું": "મેઠું", "ખર્ચ": "ખરચો ખરચ ખરચા", "દુકાન": "દુકોન", "દુકાનનું": "દુકોનનું", "દુકાને": "દુકોને", "દુકાનથી": "દુકોનથી", "ગૂગલ_પે": "જીપે જીપેથી", "ઉધાર": "ઉધારે બાકીમાં",
    "સાત": "હાત", "સાઠ": "હાઠ", "સિત્તેર": "હિત્તેર", "સત્તર": "હત્તર", "સોળ": "હોળ", "છે": "સે"}
_DROP = "હંધાય હંધુય હંધું બકા બકુ લ્યા અલ્યા યાર બોસ ભૂરા ટોપા"  # only a manner of speaking
_VERBS = {"આપ": "આપ", "મળ": "મલ મળ", "વેચ": "વેચ", "ભર": "ભર", "કર": "કર", "મોકલ": "મોકલ", "ખર્ચ": "ખરચ", "ચૂકવ": "ચૂકવ ચુકવ", "ઉતાર": "ઉતાર", "રાખ": "રાખ", "ખરીદ": "ખરીદ", "નાખ": "નાખ"}
_AAL = re.compile("^આલ(્યા|્યું|્યુ|્યો|ો|જો|વા|વું)$")
_PAST = "આપ્યા આપ્યું આપ્યો આપી દીધા દીધું દીધો દીધી મળ્યા મળ્યું મળ્યો લીધા લીધું લીધો લીધી આવ્યા આવ્યું આવ્યો વેચ્યા કર્યા કર્યું ચૂકવ્યા મોકલ્યા ભર્યા"
# the same words in English letters. Only those that are no word of Hindi or English: "aaya" and "se" stay
_LATIN = {"aapya": "aalya alya aaipa aipa aapela aapel didhel didhela", "aapyu": "aalyu alyu aaipu aipu", "aapyo": "aalyo aaipo", "aapi": "aali dai", "aapshe": "aalshe aalse dese dehe",
          "malya": "maila mayla malela", "vechya": "veicha vecha", "bharyu": "bhairu", "karyu": "kairu", "mokalya": "mokaila", "lidha": "lidhel lidhela", "pase thi": "pahethi pahe_thi jodethi jode_thi kanethi kane_thi",
          "gaya": "gya jya giya", "gayo": "gyo jyo giyo", "gayu": "gyu giyu", "thayo": "thyo", "thayu": "thyu", "paisa": "paiha", "ketla": "chetla", "ketlo": "chetlo", "ketlu": "chetlu", "khand": "khond",
          "kharcho": "kharacho", "sanje": "hanje haanje"}
_LATIN_SURE = re.compile(r"(?i)\b(?:aaly[aou]|aali d\w+|aal[sv]\w+|aaip[aou]|maila|veicha|bhairu|mokaila|pahe ?thi|jode ?thi|kane ?thi|(?:did|lid)hela?|dai (?:did|gay|gy)\w+|(?:lai|aapi|thai) g[iy]*y[aou]|chetl[aou]|paiha|ha?anje)\b")
_LATIN_DROP = "baka bakaa lya yaar boss"
_WHICH, _BACK = re.compile("(?:ેલ|ેલા|ેલો|ેલુ|ેલિ|ela?)$"), re.compile("(?i)પાછ|પરત|pac?c?hh?[aiou]|parat")
_LETTER = r"\w\u0a80-\u0aff"


def _forms():
    say = gujarati.norm
    out = {}
    for right, said in _SAID.items():
        for w in said.split():
            out[tuple(say(x) for x in w.split("_"))] = right.replace("_", " ")
    for right, said in _VERBS.items():  # આઇપા, વેઇચું, મોકઇલો
        for v in said.split():
            for end, real in (("ા", "્યા"), ("ો", "્યો"), ("ું", "્યું"), ("ુ", "્યું")):
                out[(say(v[:-1] + "ઇ" + v[-1] + end),)] = right + real
    for w in _DROP.split():
        out[tuple(say(x) for x in w.split("_"))] = ""
    return out


_FORMS = _forms()
_LATIN_FORMS = dict([(tuple(w.split("_")), right) for right, said in _LATIN.items() for w in said.split()] + [((w,), "") for w in _LATIN_DROP.split()])
_DONE = set(_PAST.split()) | set("aapya aapyu aapyo aapi didha didhu didho didhi malya malyu lidha lidhu lidho lidhi aavya vechya karya chukavya mokalya bharya".split())
_TOOK = re.compile("^(?:લિધ|ખરિદ્ય|લાવ્ય|lidh|kharidy|lavy)")


def _name_ends(w):
    """રમેશભઈ → રમેશભાઈ, સીતાબૂનને → સીતાબેનને."""
    w = re.sub(r"(?<=[\u0a80-\u0aff]{2})ભ[ઈઇ](?=$|ને$|એ$|ના$|નો$|ની$|નું$|પાસે)", "ભાઈ", w)
    return re.sub(r"(?<=[\u0a80-\u0aff]{2})(?:બૂન|બુન|બોન)(?=$|ને$|ે$|ના$|નો$|ની$|નું$)", "બેન", w)


def standard(text, names=()):
    """The sentence in standard words. names: of the shop; a word of theirs is never touched."""
    gu = bool(gujarati.SCRIPT.search(text))
    if not gu and not _LATIN_SURE.search(text) and not gujarati.is_it(text):
        return text
    own, back = _own(tuple(names)), _BACK.search(text)
    bits = re.split(r"([^" + _LETTER + r"]+)", text)  # words at even places, what is between them at odd ones
    words = [gujarati.norm(w) for w in bits[::2]]
    out, i, changed = [], 0, False
    while i < len(words):
        w, size, new = words[i], 1, None
        for n in (2, 1):
            key = tuple(words[i:i + n])
            if len(key) == n and not own.intersection(key) and (n == 1 or bits[2 * i + 1].isspace()):
                new = _FORMS.get(key, _LATIN_FORMS.get(key))
                if new is not None and back and _WHICH.search(key[-1]):
                    new = None  # "લીધેલા 5 કિલો પાછા આપ્યા": which goods, not what was done
                if new is not None:
                    size = n
                    break
        if new is None and w not in own:
            if _AAL.match(w):
                new = "આપ" + bits[2 * i][2:]
            else:
                new = _name_ends(bits[2 * i])
                new = None if new == bits[2 * i] else new
        if new in ("પાસે", "pase") and any(_TOOK.match(x) for x in words[i + 1:]):  # "કુમાર જોડે 10 થેલી લીધી"
            new += "થી" if gu else " thi"
        changed |= new is not None
        out.append(bits[2 * i] if new is None else new)
        last = 2 * (i + size - 1) + 1
        out.append(bits[last] if last < len(bits) else "")
        i += size
    text = re.sub(r"\s+", " ", "".join(out)).strip(" ,") if changed else text
    # these two need to see the words beside them in standard spelling, and both would turn an entry upside down
    text = _HUNDRED.sub(r"\1 સો", text)
    return _NOT.sub(lambda m: m[1] + (" નથી " if gu else " nathi "), text)


_HUNDRED = re.compile(r"(?<![" + _LETTER + r"])(\d|એક|બે|ત્રણ|ચાર|પાંચ|છ|સાત|આઠ|નવ) હો(?![" + _LETTER + "])")  # હાત હો: 700
_NOT = re.compile(r"(?i)((?:\d|(?<![" + _LETTER + r"])(?:પૈસા|રૂપિયા|રોકડા|paisa|rupiya|rokda))(?:/-)?) (?:નો|ની|નીં|no|ni) (?=(?:" + "|".join(sorted(_DONE, key=len, reverse=True)) + r")(?![" + _LETTER + "]))")  # 500 નો દીધા: not given


@functools.lru_cache(64)
def _own(names):
    return {gujarati.norm(w) for n in names for w in re.findall(r"[" + _LETTER + r"]+", n)}
