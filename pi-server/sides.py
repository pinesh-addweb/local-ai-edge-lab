"""Who gave and who got, read from the grammar of the sentence: a second opinion on the side the model chose.

A small model mixes up "Pooja paid us" and "we paid Pooja". The ending of the name settles it: પૂજાએ … આપ્યા (by Pooja), પૂજાને … આપ્યા
(to Pooja), પૂજા પાસેથી (from Pooja); in English "from", "to", "by"; in Hindi "ne", "ko", "se". said() gives what those words mean, or
None when they do not settle it. When the model says the opposite, these words win (books._by_grammar); the person still sees the card."""
import re

import gujarati

MONEY = ("received", "paid")
GOODS = ("sale", "purchase")
BACK = ("they returned", "we returned")
_GIVES, _TAKES = {"GAVE", "FILLED", "DEPOSIT", "SOLD"}, {"TOOK", "BOUGHT"}
_WE = re.compile(r"(?i)^(?:aa?pa?ne|aa?pe|ame|me|આપણે|અમે|મેં)$")
_GU_TAKES = re.compile(r"(?i)^(?:upadya|upadyu|upadi|ઉપાડ્\S+|ઉપાડી|kharidi|ખરીદી)$")
_THEY_LEFT = re.compile(r"(?i)\b(?:aapi|kari|muki|lai|bhari|utari) ga(?:y[aoie]|i)\b|(?:આપી|કરી|મૂકી|લઈ|ભરી) ગ(?:યા|યો|ઈ)")
_FROM_PLACE = re.compile(r"(?i)^(?:dukanethi|dukanthi|tyanthi|tyathi|godaunmanthi|godaunthi|દુકાનેથી|દુકાનથી|દુકાનમાંથી|ત્યાંથી|ગોડાઉનમાંથી|ગોડાઉનથી)$")
_TO_PLACE = re.compile(r"(?i)^(?:dukane|tya|tyan|ghare|દુકાને|ત્યાં|ઘરે|ઘેર)$")
_PHONED = re.compile(r"(?i)\b(?:fon|phone|order|ordar)\b|ફોન|ઓર્ડર")  # "Harshad phoned, so …": the ending belongs to the phoning
_TITLE = {"money": [("received", re.compile(r"(?i)\bvas(?:oo|u)li\b|વસૂલી|\bjama tha(?:ya|yu|i)\b|જમા થ|ખાતામાં આવ|પૈસા આવ્યા|\b(?:nakhya|nakhyu|bharya|mokalya|aapya) aa?pa?na (?:khata|ekaunt|account)|આપણા ખાતામાં")), ("paid", re.compile(r"(?i)\bchukavani\b|ચૂકવણી"))],
          "goods": [("sale", re.compile(r"(?i)\b(?:vechan|bikri)\s*:|વેચાણ\s*:|નામે બિલ|\bna(?:me| naam ka) bil|ને બિલ આપ્યું|\bne bil aapyu")), ("purchase", re.compile(r"(?i)\bkharidi\s*:|ખરીદી\s*:"))]}
_ASKED_FOR = re.compile(r"(?i)\bmang(?:y|av|aav)\w*|માંગ્ય|મંગાવ")  # "Peter asked for wheat, gave it": the ending belongs to the asking
_NOT_LIKED = re.compile(r"(?i)\bpasand\b|\bna (?:favy|gamy)\w*|ન(?:હીં|હિ|ા)? (?:ફાવ|ગમ)|(?:ફાવ્|ગમ્)\S* ન|\b(?:favy|gamy)\w* na")  # "સીતાને ન ફાવ્યા, પાછા આપી ગયા": no "to" there
_BILL_CAME = re.compile(r"(?i)\bn[ui] bill? (?:aa?vyu|aa?vi)|નું બિલ આવ્યું")
_THEIR_MAN = re.compile(r"(?i)\bmanas\b(?!ne)|માણસ(?!ને)")


def _gujarati(text, party, kind):
    try:
        toks = gujarati._tokens(text.translate(gujarati._DIGITS), (), [party], ())
    except gujarati.Ask:
        return None
    at = next((i for i, t in enumerate(toks) if t[0] == "P"), None)
    if at is None or gujarati._TO_US.search(text) or _PHONED.search(text):
        return None
    if kind == "goods" and _ASKED_FOR.search(text):
        return None
    if kind == "goods" and _BILL_CAME.search(text):
        return "purchase"
    if kind == "back" and _NOT_LIKED.search(text):
        return "they returned" if _THEY_LEFT.search(text) else None
    title = next((side for side, rx in _TITLE.get(kind, ()) if rx.search(text)), None)
    if title:
        return title
    end = toks[at + 1][0] if at + 1 < len(toks) else ""
    ours = any(_WE.match(str(t[2])) for t in toks)
    deed = next(("gives" if t[0] in _GIVES else "takes" for t in toks if t[0] in _GIVES | _TAKES or _GU_TAKES.match(str(t[2]))), None)
    place = toks[at + 2:at + 4] if end == "OF" else []
    spot = bool(place) and bool(_TO_PLACE.match(str(place[0][2])) or _FROM_PLACE.match(str(place[0][2])))
    thence = spot and (bool(_FROM_PLACE.match(str(place[0][2]))) or place[-1][0] in ("FROM", "OUTOF"))
    there = spot and not thence
    if kind == "back":
        if there or thence:
            return "we returned" if there else "they returned" if re.search(r"(?i)aa?v|આવ", text) else None
        if end == "TO":
            return "we returned" if deed == "gives" or ours else None
        if re.search(r"(?i)\baavel[aio]\b|\blidhel[aio]\b|આવેલ|લીધેલ", text) and end == "FROM":
            return "we returned"
        if end == "FROM" and re.search(r"(?i)\b(?:aa?vy[aou]|aa?vi)\b|આવ્ય|આવી", text):
            return "they returned"  # … પાસેથી 16 રોલ પાછા આવ્યા
        if end == "BY" or not ours and _THEY_LEFT.search(text) or end == "OF" and _THEIR_MAN.search(text):
            return "they returned"
        return None
    if kind == "goods" and (thence or end in ("FROM", "OUTOF")):
        return "purchase"
    if kind == "goods" and there and deed == "gives":
        return "sale"
    if kind == "goods" and end == "OF" and _THEIR_MAN.search(text) and _THEY_LEFT.search(text):
        return "sale" if re.search(r"(?i)\blai ga|લઈ ગ", text) else None if re.search(r"(?i)\bbhari ga|ભરી ગ", text) else "purchase"  # ભરી ગયો: loaded or unloaded?
    if kind == "goods" and not end and not ours and re.search(r"(?i)\blai ga|લઈ ગ", text):
        return "sale"
    if end == "BY" and not ours and deed:
        return {"gives": ("received", "purchase"), "takes": ("paid", "sale")}[deed][kind == "goods"]
    if end == "TO" and deed == "gives":
        return ("paid", "sale")[kind == "goods"]
    if kind == "money" and end == "OF" and deed == "gives" and not _THEIR_MAN.search(text) and not _THEY_LEFT.search(text):
        return "paid"  # તુષારના જૂના 4375 ભર્યા: what we owed Tushar
    return None


_P = "§"  # stands for the person's name
_ENGLISH = {
    "money": [("paid", r"\b(?:paid|transferred|sent|gave|cheque|check|handed|out)\b[^§]*\bto §|\b(?:we|i) (?:settled|cleared)\b[^§]*\bwith §|\b(?:we|i) (?:paid|gave|sent) §|^(?:paid|gave|sent) §|§ came for (?:the |his |her |their )?(?:payment|money)|§ apn[ae] (?:maal|saman) k[aei]\b.*\ble ga|§ k[aei] pais[ae] h[ua]m ?(?:pe|par) ba+ki\b.*\bde di|\bwe owed §"),
              ("received", r"§ came and (?:cleared|paid|settled|gave)|§ put\b.*\bour account|§ e\b.*\b(?:nakhya|nakhyu|bharya|mokalya|aapya)\b.*\baa?pa?na (?:khata|account)|§ (?:gave|sent|paid|settled|cleared|transferred|returned)\b(?! by us)|\b(?:received|got|collected|came)\b[^§]*\bfrom §")],
    "goods": [("purchase", r"\b(?:bought|got|purchased?|collected|received|came|arrived)\b[^§]*\bfrom §|(?<!needed )\b(?:i|we) took\b[^§]*\bfrom §|\btruck of § came|§ (?:brought|dropped off|supplied|delivered|filled our|charged us)\b|§ (?:aaya aur|aake|aakar|aa ke)\b.*\bde ga|^[^\w§]*(?:purchased?|bought)\b(?! by\b)"),
              ("sale", r"\b(?:sold|gave|delivered|sent|loaded)\b[^§]*\b(?:to|for) §|\bat the shop of §|\bto the (?:house|shop) of §|\bwent to §|\bbill for §|§ (?:his|her) (?:boy|man|driver) (?:took|picked)|§ (?:needed stock|took|bought|purchased|picked|collected)\b|^[^\w§]*sold\b(?! (?:by|us)\b)")],
    "back": [("we returned", r"\b(?:returned|sent back|gave back|took back)\b[^§]*\bto §"),
             ("they returned", r"\b(?:returned|came back|brought back|took back)\b[^§]*\b(?:by|from) §|§ (?:returned|brought back|sent back|gave back)\b")]}
_HINDI = {
    "money": [("paid", r"§ (?:ke|ka|ki)\b(?: bill| khat[ae]| purane| udhaar)?.*\b(?:daal[ae]|bhar di[yae]+|chukta ki[yae]+|saaf ki[yae]+|chuka di[yae]+)\b"),
              ("received", r"§ (?:aaya aur|aake|aakar)\b.*\bde (?:ke )?gaya\b|\bvasooli\b|§ (?:ke|ka|ki)\b.*\b(?:jama hu[ea]|mil ga[yaei]+)\b")],
    "goods": [("sale", r"§ ne\b(?!.*\b(?:se|ko) kharid)[^,]*\b(?:liy[ae]|li|uthay[ae]|kharid[aie])\b|§ ko\b[^,]*\b(?:di[yae]+|bech\w*|bhej\w*|pakda)\b|\bbikri\b|§ ke naam ka bill|§ ke ghar pahunch"),
              ("purchase", r"§ ke (?:godown|yahan|yaha|dukaan|dukan) se\b|§ (?:ka|ke) bill aa?ya\b|§ ne\b[^,]*\b(?:bhar[ae]|bhej[ae]|di[yae]+|utaar[ae])\b")],
    "back": [("we returned", r"§ ka maal kharab\b.*\b(?:lauta|wapas)|§ (?:ko(?! pasand)|ke yahan?)\b.*\b(?:lauta|wapas)"),
             ("they returned", r"§ ko pasand nah?i\b.*\bwapas (?:kar|de|chhod) ga|§ se\b.*\bwapas aa|§ ne\b.*\b(?:wapas|lauta)|§\b.*\bwapas (?:kar|chhod|de) ga")]}
_TO_US = re.compile(r"\b(?:hume|hame|hamein|humko|hamko|mujhe|mujhko|humse|hamse|mujhse|humne|hamne|maine|hum|hamne|us|hamar[aei]|humar[aei]|apn[aei])\b")


def said(text, party, kind):
    """kind: "money", "goods" or "back" → one of MONEY, GOODS or BACK that the words say, or None."""
    if not party:
        return None
    if gujarati.is_it(text):
        return _gujarati(text, party, kind)
    low = re.sub(r"\s+", " ", text.lower())
    one = re.sub(r"(?<!\w)" + re.escape(party.lower()) + r"(?: ?bhai| ?ji| ?ben)?(?!\w)", _P, low)
    if one.count(_P) != 1:
        return None
    hits = {side for side, rx in _ENGLISH[kind] if re.search(rx, one)}
    if not _TO_US.search(one) or kind == "money":
        hits |= {side for side, rx in _HINDI[kind] if re.search(rx, one)}
    return hits.pop() if len(hits) == 1 else None
