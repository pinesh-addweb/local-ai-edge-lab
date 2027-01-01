"""Shop talk for the books skill: the meaning first, then one of very many ways to say it (stdlib only, seeded).

A random event (who, what, which way it went, numbers, payment, day) is put into words in English, Hinglish, Gujarati in its
own letters, Gujarati in English letters, or a mix. The parts between "|" change places, words have synonyms, spellings vary
the way people type, and the shop knows its goods as "Rice", "chawal" or "ચોખા". The answer comes from the event, never from
the sentence, so a new way of saying it cannot get a wrong answer.

Every 7th way of saying things (FRAMES) is HELD OUT: it is never trained on, only used in the test. So the test asks
"does it understand a sentence it has not seen?", not "does it remember the pattern?".
"""
import datetime, os, re, sys, zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "pi-server"))

# ── names and goods: (as the shop writes it, in Gujarati) ─────────────────────────────────────────────────────
PEOPLE = [tuple(x.split("=")) for x in """Ramesh=રમેશ;Sita=સીતા;Mohan=મોહન;Anita=અનિતા;Raju=રાજુ;Meena=મીના;Joseph=જોસેફ;Fatima=ફાતિમા;Ali=અલી;Hetal=હેતલ;Bhavesh=ભાવેશ;
Kiran=કિરણ;Nilesh=નિલેશ;Jignesh=જિગ્નેશ;Pooja=પૂજા;Harshad=હર્ષદ;Vijay=વિજય;Sanjay=સંજય;Kavita=કવિતા;Dinesh=દિનેશ;Alpesh=અલ્પેશ;Manoj=મનોજ;Rekha=રેખા;Suresh=સુરેશ;Imran=ઇમરાન;
Chetan=ચેતન;Dilip=દિલીપ;Geeta=ગીતા;Farida=ફરીદા;Mahesh=મહેશ;Nita=નીતા;Prakash=પ્રકાશ;Tushar=તુષાર;Usha=ઉષા;Yogesh=યોગેશ;Bharat=ભરત;Jayesh=જયેશ;Kanti=કાંતિ;Lata=લતા;Peter=પીટર;
Kumar Traders=કુમાર ટ્રેડર્સ;Gupta Store=ગુપ્તા સ્ટોર;Patel Brothers=પટેલ બ્રધર્સ;Lakshmi Stores=લક્ષ્મી સ્ટોર્સ;Sharma Kirana=શર્મા કિરાણા;Singh Hardware=સિંઘ હાર્ડવેર;Devi Textiles=દેવી ટેક્સટાઇલ્સ;
Shah Traders=શાહ ટ્રેડર્સ;Ambika Store=અંબિકા સ્ટોર;Jay Agency=જય એજન્સી;Royal Hotel=રોયલ હોટેલ;Sagar Dairy=સાગર ડેરી;New Bharat Mill=ન્યુ ભારત મિલ;Asha Medical=આશા મેડિકલ;Om Enterprise=ઓમ એન્ટરપ્રાઇઝ""".replace("\n", "").split(";")]
# English | Hindi word | Gujarati | unit | Gujarati gender: p plural, f, m, n (the verb follows it)
GOODS = [tuple(x.split("|")) for x in """Rice|chawal|ચોખા|bag|p;Sugar|cheeni|ખાંડ|kg|f;Wheat Flour|atta|ઘઉંનો લોટ|kg|m;Toor Dal|toor dal|તુવેર દાળ|kg|f;Groundnut Oil|moongfali tel|સીંગતેલ|litre|n;Tea|chai patti|ચા|packet|f;
Salt|namak|મીઠું|packet|n;Cement|cement|સિમેન્ટ|bag|f;Soap|sabun|સાબુ|box|m;Notebook|copy|નોટબુક|dozen|f;Biscuit|biscuit|બિસ્કિટ|carton|p;Gram Flour|besan|ચણાનો લોટ|kg|m;Ghee|ghee|ઘી|tin|n;Jaggery|gud|ગોળ|kg|m;
Potato|aloo|બટાકા|kg|p;Onion|pyaz|ડુંગળી|kg|f;Milk|doodh|દૂધ|litre|n;Wheat|gehu|ઘઉં|bag|p;Paint|paint|પેઇન્ટ|litre|m;Wire|wire|વાયર|roll|m;LED Bulb|LED bulb|એલઇડી બલ્બ|piece|m;Moong|moong|મગ|kg|p;
Chilli Powder|mirchi powder|મરચું પાવડર|kg|m;Turmeric|haldi|હળદર|kg|f;Cumin|jeera|જીરું|kg|n;Cotton Cloth|kapda|કાપડ|metre|n;Pen|pen|પેન|box|f;Candle|mombatti|મીણબત્તી|packet|f;Broom|jhadu|સાવરણી|piece|f""".replace("\n", "").split(";")]
UNIT = {"bag": (["bag", "bags", "sacks"], ["bori", "bag", "katta"], ["બોરી", "ગુણી"]), "kg": (["kg", "kilo", "kgs"], ["kg", "kilo"], ["કિલો", "કિગ્રા"]), "litre": (["litre", "litres", "ltr"], ["litre"], ["લિટર"]),
        "packet": (["packets", "pkt"], ["packet"], ["પેકેટ"]), "box": (["box", "boxes"], ["box", "peti"], ["બોક્સ", "પેટી"]), "dozen": (["dozen"], ["darjan", "dozen"], ["ડઝન"]), "carton": (["cartons", "carton"], ["carton"], ["કાર્ટન"]),
        "tin": (["tins", "tin"], ["dabba", "tin"], ["ડબ્બા"]), "roll": (["rolls", "roll"], ["roll"], ["રોલ"]), "piece": (["pcs", "pieces"], ["piece", "nag"], ["નંગ"]), "metre": (["metres", "metre"], ["metre"], ["મીટર"])}

# ── Gujarati in English letters, the way people type it ───────────────────────────────────────────────────────
from gujarati import _ROMAN as CONSONANTS, latin, latin_text  # noqa: E402  (pi-server: the app writes it the same way)

DIGITS = str.maketrans("0123456789", "૦૧૨૩૪૫૬૭૮૯")
SCRIPT = re.compile("[઀-૿]")

# ── words that can stand for each other ───────────────────────────────────────────────────────────────────────
# {sold} and friends follow the goods in Gujarati: p ચોખા વેચ્યા, f ખાંડ વેચી, m સાબુ વેચ્યો, n ઘી વેચ્યું
_END = {"p": "્યા", "f": "ી", "m": "્યો", "n": "્યું"}
_STEM = {"sold": ["વેચ"], "bought": ["ખરીદ"], "gave": ["આપ"], "sent": ["મોકલ"], "unloaded": ["ઉતાર"], "delivered": ["પહોંચાડ"], "ordered": ["મંગાવ"], "came": ["આવ"]}
_DID = {"p": "ધા", "f": "ધી", "m": "ધો", "n": "ધું"}
WORDS = {
    "gu": {"rate": ["{r} ના ભાવે", "{r} માં", "{r} ના ભાવથી", "ભાવ {r}", "{r} રૂપિયા લેખે", "{r} રૂપિયાના ભાવે", "એકના {r}", "@{r}"],
           "cash": ["રોકડા", "રોકડેથી", "કેશ"], "bank": ["ઓનલાઇન", "UPI થી", "બેંકથી", "ચેકથી", "ગૂગલ પે થી"], "credit": ["ઉધાર", "ઉધારીમાં", "પૈસા પછી", "પૈસા બાકી"],
           "gst": ["{g}% GST સાથે", "જીએસટી {g}%", "{g} ટકા GST"], "yesterday": ["ગઈકાલે", "ગઈ કાલે"], "today": ["આજે", "આજે સવારે", "હમણાં"], "on": ["{d} તારીખે", "{d} {m}એ"],
           "hello": ["ભાઈ,", "સાંભળો,", "લખી લો:", "નોંધ કરો", "જુઓ,"], "bye": ["બરાબર", "લખી દેજો", "હોં", "એન્ટ્રી કરો"], "and": "અને"},
    "hi": {"rate": ["{r} ke rate se", "{r} ke bhav", "{r} me", "rate {r}", "{r} rupay ke hisaab se", "bhav {r}", "ek ka {r}", "@{r}"],
           "cash": ["cash", "nakad", "cash me", "nagad"], "bank": ["UPI se", "online", "bank se", "cheque se", "gpay", "phonepe pe"], "credit": ["udhaar", "udhar pe", "baaki", "khate me likh do", "paisa baad me"],
           "gst": ["{g}% gst laga ke", "gst {g}%", "{g} percent gst"], "yesterday": ["kal", "kal shaam ko"], "today": ["aaj", "abhi", "aaj subah"], "on": ["{d} tarikh ko", "{d} {m} ko"],
           "hello": ["bhai", "suno", "likh lo", "haan ji,", "note karo:"], "bye": ["theek hai", "likh dena", "bas", "entry kar do"], "and": "aur"},
    "en": {"rate": ["at {r}", "{r} each", "rate {r}", "@ {r}", "for {r} per unit", "price {r} one", "{r} apiece"],
           "cash": ["cash", "in cash", "cash paid", "paid cash"], "bank": ["by UPI", "online", "by bank transfer", "by cheque", "gpay"], "credit": ["on credit", "will be paid later", "not paid yet", "udhaar", "put it on the account"],
           "gst": ["with {g}% GST", "gst {g}%", "plus {g}% gst"], "yesterday": ["yesterday"], "today": ["today", "just now", "this morning"], "on": ["on {d} {m}", "on {m} {d}"],
           "hello": ["hi,", "note:", "please write", "ok so", "boss,"], "bye": ["thanks", "please enter it", "ok", "that's all"], "and": "and"}}
MONTHS = {"en": "January February March April May June July August September October November December".split(),
          "gu": "જાન્યુઆરી ફેબ્રુઆરી માર્ચ એપ્રિલ મે જૂન જુલાઈ ઓગસ્ટ સપ્ટેમ્બર ઓક્ટોબર નવેમ્બર ડિસેમ્બર".split()}

# ── ways of saying it. {G} the goods with their quantity, {R} rate, {X} how it was paid, {A} money, {M} cash or bank ───
# {to} રમેશને, {by} રમેશે, {from} રમેશ પાસેથી, {of} રમેશના, {P} the bare name
FRAMES = {
    ("sale", "gu"): ["{to}|{G}|{R}|{X}|{sold}", "{to}|{G}|{R}|{X}|{gave}", "{by}|{G}|{R}|{X}|{took}", "{by} આપણી પાસેથી|{G}|{R}|{X}|{bought}", "{P} આવીને|{G}|{R}|{X}|લઈ ગયા", "{of} ઘરે|{G}|{R}|{X}|{sent}",
                     "{to} માલ જોઈતો હતો, તો|{G}|{R}|{X}|આપી {did}", "{of} ઓર્ડર પ્રમાણે|{G}|{R}|{X}|{gave}", "{G} નું બિલ {to} બનાવી આપ્યું, {R} {X}", "{P} દુકાનેથી|{G}|{R}|{X}|ઉપાડી ગયા", "{to} {G} {gave}, {R} {X}",
                     "વેચાણ: {P}, {G}, {R} {X}", "{of} માણસ આવ્યા હતા,|{G}|{R}|{X}|લઈ ગયા", "{to}|{G}|{R}|{X}|વેચી {did}", "{by} {G} માંગ્યા, {R} આપી {did} {X}", "{P} ગાડી લઈને આવ્યા અને|{G}|{R}|{X}|ભરી ગયા",
                     "આપણે {to}|{G}|{R}|{X}|{delivered}", "{by} આજે ખરીદી કરી: {G}, {R} {X}", "{G} ગયા {of} ત્યાં, {R} {X}", "{to} મેં|{G}|{R}|{X}|કાઢી આપ્યા", "દુકાનમાંથી {G} વેચાયા, ઘરાક {P}, {R} {X}"],
    ("purchase", "gu"): ["{from}|{G}|{R}|{X}|{bought}", "{from}|{G}|{R}|{X}|{took}", "{by} આપણને|{G}|{R}|{X}|{gave}", "{by} દુકાને|{G}|{R}|{X}|{sent}", "{P} ની ગાડી આવી,|{G}|{R}|{X}|{unloaded}", "{from} માલ આવ્યો: {G}, {R} {X}",
                         "{from}|{G}|{R}|{X}|{ordered} હતા, આવી ગયા", "ખરીદી: {P}, {G}, {R} {X}", "{from} {G} {bought}, {R} {X}", "{by}|{G}|{R}|{X}|{delivered}", "{of} ત્યાંથી|{G}|{R}|{X}|લઈ આવ્યા", "{by} નવો માલ આપ્યો, {G}, {R} {X}",
                         "સ્ટોક માટે {from}|{G}|{R}|{X}|{took}", "{from}|{G}|{R}|{X}|મળ્યા", "{P} નું બિલ આવ્યું: {G}, {R} {X}", "ગોડાઉનમાં {G} આવ્યા {from}, {R} {X}", "{from} આપણે|{G}|{R}|{X}|ભર્યા", "{P} આવીને|{G}|{R}|{X}|આપી ગયા",
                         "{from} જથ્થાબંધ|{G}|{R}|{X}|{bought}", "માલ ખૂટ્યો હતો એટલે {from}|{G}|{R}|{X}|લઈ {did}"],
    ("received", "gu"): ["{by}|{A}|{M}|આપ્યા", "{by}|{A}|{M}|ચૂકવ્યા", "{from}|{A}|{M}|મળ્યા", "{from}|{A}|{M}|આવ્યા", "{of}|{A}|{M}|જમા થયા", "{of} બાકીમાંથી|{A}|{M}|આવી ગયા", "{by} જૂના હિસાબ પેટે|{A}|{M}|આપી દીધા", "વસૂલી: {P}, {A} {M}",
                         "{P} આવીને|{A}|{M}|આપી ગયા", "{by} ઉધારીના|{A}|{M}|ચૂકવી દીધા", "{from}|{A}|{M}|લીધા", "{by} આપણને|{A}|{M}|મોકલ્યા", "{of} પૈસા આવ્યા, {A} {M}", "{A} આવ્યા {from} {M}"],
    ("paid", "gu"): ["{to}|{A}|{M}|આપ્યા", "{to}|{A}|{M}|ચૂકવ્યા", "{to}|{A}|{M}|મોકલ્યા", "{of} બિલ પેટે|{A}|{M}|ચૂકવી દીધા", "{to} બાકીના|{A}|{M}|આપી દીધા", "{of} ખાતામાં|{A}|{M}|નાખ્યા", "{to} માલના પૈસા|{A}|{M}|આપ્યા",
                     "આપણે {to}|{A}|{M}|ચૂકવ્યા", "{of} માણસને|{A}|{M}|આપી દીધા, એના માલના", "ચૂકવણી: {to} {A} {M}", "{of} જૂના હિસાબના|{A}|{M}|આપણે ભરી દીધા", "{to} {A} પહોંચાડ્યા {M}"],
    ("back", "gu"): ["{by}|{G}|પાછા આપ્યા", "{by}|{G}|પાછા મોકલ્યા", "{from}|{G}|પાછા આવ્યા", "{by}|{G}|પરત કર્યા", "{G} {P} પાછા આપી ગયા", "{to} ગમ્યા નહીં એટલે|{G}|પાછા મૂકી ગયા", "{by} ખરાબ નીકળ્યા કહીને|{G}|પાછા આપ્યા"],
    ("sent_back", "gu"): ["{to}|{G}|પાછા આપ્યા", "{to}|{G}|પાછા મોકલ્યા", "{to}|{G}|પરત કર્યા", "ખરાબ હતા એટલે {to}|{G}|પાછા આપ્યા", "{P} ની ગાડીમાં|{G}|પાછા મોકલી દીધા", "આપણે {to}|{G}|પાછા કર્યા"],
    ("sale", "hi"): ["{to}|{G}|{R}|{X}|becha", "{to}|{G}|{R}|{X}|diya", "{by}|{G}|{R}|{X}|liya", "{by} humse|{G}|{R}|{X}|kharida", "{P} aaya tha,|{G}|{R}|{X}|le gaya", "{of} ghar|{G}|{R}|{X}|bhej diya", "{to} maal chahiye tha,|{G}|{R}|{X}|de diya",
                     "bikri: {P}, {G}, {R} {X}", "{of} order pe|{G}|{R}|{X}|nikala", "{P} ka ladka aake|{G}|{R}|{X}|utha le gaya", "{by} dukaan se|{G}|{R}|{X}|uthaya", "humne {to}|{G}|{R}|{X}|pahunchaya", "{G} gaya {P} ke yahan, {R} {X}", "{to} bill banaya {G} ka, {R} {X}", "{by} aaj saman liya, {G}, {R} {X}"],
    ("purchase", "hi"): ["{from}|{G}|{R}|{X}|kharida", "{from}|{G}|{R}|{X}|liya", "{by} humko|{G}|{R}|{X}|diya", "{by} dukaan pe|{G}|{R}|{X}|bheja", "{P} ki gaadi aayi,|{G}|{R}|{X}|utaara", "{from} maal aaya: {G}, {R} {X}", "kharid: {P}, {G}, {R} {X}",
                         "{from}|{G}|{R}|{X}|mangwaya tha, aa gaya", "{P} aake|{G}|{R}|{X}|de gaya", "godown me {G} aaya {from}, {R} {X}", "{of} yahan se|{G}|{R}|{X}|le aaye", "stock khatam tha to {from}|{G}|{R}|{X}|bhar liya", "{P} ka bill aaya {G} ka, {R} {X}", "{from} thok me|{G}|{R}|{X}|uthaya"],
    ("received", "hi"): ["{by}|{A}|{M}|diye", "{from}|{A}|{M}|aaye", "{from}|{A}|{M}|mile", "{of}|{A}|{M}|jama hue", "{by} purana hisaab ka|{A}|{M}|chukaya", "{P} aake|{A}|{M}|de gaya", "vasooli {P} {A} {M}", "{of} baaki me se|{A}|{M}|aa gaye", "{by} humko|{A}|{M}|bheje", "{A} aaye {from} {M}"],
    ("paid", "hi"): ["{to}|{A}|{M}|diye", "{to}|{A}|{M}|bheje", "{of} bill ka|{A}|{M}|bhar diya", "{to} maal ke paise|{A}|{M}|de diye", "humne {to}|{A}|{M}|chukaye", "{of} khate me|{A}|{M}|daale", "{to} baaki ke|{A}|{M}|de diye", "{of} aadmi ko|{A}|{M}|diye, uske maal ke"],
    ("back", "hi"): ["{by}|{G}|wapas kiya", "{from}|{G}|wapas aaya", "{P} aake|{G}|lauta gaya", "{by} kharab bol ke|{G}|wapas bheja", "{to} pasand nahi aaya,|{G}|wapas de gaya"],
    ("sent_back", "hi"): ["{to}|{G}|wapas kiya", "{to}|{G}|lauta diya", "kharab nikla to {to}|{G}|wapas bheja", "{P} ki gaadi me|{G}|wapas bhej diya"],
    ("sale", "en"): ["sold|{G}|to {P}|{R}|{X}", "gave|{G}|to {P}|{R}|{X}", "{P} bought|{G}|{R}|{X}", "{P} took|{G}|{R}|{X}", "{P} came and picked up|{G}|{R}|{X}", "sent|{G}|to the house of {P}|{R}|{X}", "{G} went to {P} {R} {X}", "{P}: {G} {R} {X}, sale", "{P} needed stock so I gave them|{G}|{R}|{X}",
                     "bill for {P}, {G} {R} {X}", "{P} got|{G}|from our shop|{R}|{X}", "delivered|{G}|to {P}|{R}|{X}", "{P} his boy took|{G}|{R}|{X}", "we supplied {P} with|{G}|{R}|{X}", "customer {P} purchase from us|{G}|{R}|{X}", "packed|{G}|for {P}, they took it|{R}|{X}"],
    ("purchase", "en"): ["bought|{G}|from {P}|{R}|{X}", "purchased|{G}|from {P}|{R}|{X}", "got|{G}|from {P}|{R}|{X}", "{P} supplied us|{G}|{R}|{X}", "{P} sent us|{G}|{R}|{X}", "{P} dropped off|{G}|{R}|{X}", "stock came from {P}: {G} {R} {X}", "truck of {P} came, unloaded|{G}|{R}|{X}", "{P} sold us|{G}|{R}|{X}",
                         "we were out of stock so I took|{G}|from {P}|{R}|{X}", "new goods from {P}, {G} {R} {X}", "{G} arrived from {P} {R} {X}", "picked up|{G}|from the godown of {P}|{R}|{X}", "supplier {P} gave|{G}|{R}|{X}"],
    ("received", "en"): ["received|{A}|from {P}|{M}", "got|{A}|from {P}|{M}", "{P} paid|{A}|{M}", "{P} paid us|{A}|{M}", "{P} gave|{A}|{M} for the old balance", "{P} cleared|{A}|of his dues|{M}", "{A} came from {P} {M}", "{P} sent us|{A}|{M}", "collected|{A}|from {P}|{M}", "{P} settled|{A}|{M}"],
    ("paid", "en"): ["paid|{A}|to {P}|{M}", "gave|{A}|to {P}|{M}", "sent|{A}|to {P}|{M}", "paid {P}|{A}|{M}", "cleared|{A}|of the bill of {P}|{M}", "I settled|{A}|with {P} for their goods|{M}", "{P} was asking for money, gave him|{A}|{M}", "transferred|{A}|to {P}|{M}"],
    ("back", "en"): ["{P} returned|{G}", "{P} brought back|{G}", "{G} came back from {P}", "{P} did not like it, returned|{G}", "took back|{G}|from {P}"],
    ("sent_back", "en"): ["returned|{G}|to {P}", "sent back|{G}|to {P}", "{G} was bad, gave it back to {P}", "we returned|{G}|to {P}"],
    # ── not buying or selling: {w} the words of the event itself
    ("expense", "gu"): ["{w}|{A}|{M}|આપ્યા", "{w} ના|{A}|{M}|ચૂકવ્યા", "{w} પાછળ|{A}|{M}|ખર્ચ થયો", "{A} ખર્ચ {w} {M}", "{w}|{A}|{M}|ભર્યા", "{w} માં|{A}|{M}|ગયા", "ખર્ચ: {w} {A} {M}", "{w} માટે|{A}|{M}|કાઢ્યા"],
    ("expense", "hi"): ["{w}|{A}|{M}|diya", "{w} ka|{A}|{M}|bhara", "{A} kharcha {w} {M}", "{w} me|{A}|{M}|lage", "{w} pe|{A}|{M}|kharch hua", "kharcha: {w} {A} {M}", "{w} ke liye|{A}|{M}|nikale"],
    ("expense", "en"): ["paid|{A}|for {w}|{M}", "{w} {A} {M}", "spent|{A}|on {w}|{M}", "{w} cost us|{A}|{M}", "{A} went on {w} {M}", "expense {w} {A} {M}", "gave|{A}|{M}|for {w}"],
    ("transfer", "gu"): ["{w}"], ("transfer", "hi"): ["{w}"], ("transfer", "en"): ["{w}"],
    ("ask", "gu"): ["{w}", "{w} બતાવો", "{w} જણાવો", "મને {w} જોઈએ છે", "{w} કેટલું છે?"], ("ask", "hi"): ["{w}", "{w} dikhao", "{w} batao", "mujhe {w} chahiye", "{w} kitna hai?"],
    ("ask", "en"): ["{w}", "show {w}", "tell me {w}", "I want to see {w}", "{w} please", "give me {w}"],
    ("as_is", "gu"): ["{w}"], ("as_is", "hi"): ["{w}"], ("as_is", "en"): ["{w}"]}
EXPENSES = [("rent", ["shop rent", "godown rent", "rent", "rent of the store room"], ["dukaan ka kiraya", "godown ka bhada", "kiraya"], ["દુકાન ભાડું", "ગોડાઉન ભાડું", "ભાડું"]), ("electricity", ["electricity bill", "light bill"], ["bijli bill", "light bill"], ["લાઇટ બિલ", "વીજળી બિલ"]),
            ("salary", ["staff salary", "helper wages", "salary of the boy"], ["staff ki pagaar", "ladke ki tankhwah", "mazdoori", "naukar ki salary"], ["સ્ટાફનો પગાર", "માણસનો પગાર"]), ("transport", ["tempo fare", "delivery van", "truck freight", "courier"], ["tempo ka bhada", "gaadi bhada", "rickshaw ka kiraya", "truck ka bhada"], ["ટેમ્પો ભાડું", "રિક્ષા ભાડું"]),
            ("tea", ["tea and snacks", "tea for staff"], ["chai nashta", "chai paani"], ["ચા નાસ્તો", "ચા પાણી"]), ("repairs", ["fridge repair", "shutter repair", "fixing the fan", "AC service", "plumber", "electrician for the wiring"], ["shutter repair", "pankha theek karane", "fridge theek karwane", "nal ki marammat", "AC ki service", "mistri", "bike theek karwayi"], ["ફ્રિજ રિપેરિંગ", "શટર રિપેરિંગ", "પંખો રિપેર", "નળ રિપેર", "એસી સર્વિસ", "ઇલેક્ટ્રિશિયન", "ગાડી રિપેરિંગ"]),
            ("phone", ["mobile recharge", "phone bill"], ["mobile recharge"], ["મોબાઇલ રિચાર્જ", "ફોન બિલ"]), ("packing", ["packing bags", "packing tape"], ["thaili", "packing ka saman"], ["પેકિંગ થેલી", "પેકિંગનો સામાન"]),
            ("fuel", ["petrol", "diesel for the van"], ["petrol", "gaadi ka diesel"], ["પેટ્રોલ", "ગાડીનું ડીઝલ"]), ("cleaning", ["shop cleaning", "sweeper"], ["dukaan ki safai", "safai wale ko"], ["દુકાનની સફાઈ", "ઝાડુવાળાને"])]
TRANSFERS = [("cash", "bank", ["deposited {A} in the bank", "put {A} of cash into our account", "took the cash to the bank, {A}"], ["bank me {A} jama kiye", "galle ka {A} bank me daala"], ["બેંકમાં {A} જમા કર્યા", "રોકડા {A} બેંકમાં ભર્યા", "ગલ્લામાંથી {A} બેંકમાં મૂક્યા"]),
             ("bank", "cash", ["withdrew {A} from the bank", "took {A} out of the ATM"], ["bank se {A} nikale", "ATM se {A} nikala"], ["બેંકમાંથી {A} ઉપાડ્યા", "એટીએમમાંથી {A} કાઢ્યા"]),
             ("owner", "cash", ["I put {A} of my own money in the shop", "added {A} from my pocket to the cash box"], ["apni jeb se {A} dukaan me daale"], ["મારા પોતાના {A} દુકાનમાં નાખ્યા", "ઘરેથી {A} લાવીને ગલ્લામાં મૂક્યા"]),
             ("cash", "owner", ["I took {A} from the cash box for home", "took {A} home for family"], ["ghar ke liye {A} galle se liye"], ["ઘર માટે {A} લીધા", "ગલ્લામાંથી {A} ઘરખર્ચ માટે કાઢ્યા"])]
REPORTS = {"profit": (["profit", "how much we earned"], ["munafa", "kitna kamaya"], ["નફો", "કમાણી"]), "sales": (["sales", "total selling"], ["bikri"], ["વેચાણ"]), "purchases": (["purchases"], ["kharid"], ["ખરીદી"]),
           "expenses": (["expenses"], ["kharche"], ["ખર્ચ"]), "gst": (["GST report"], ["GST report"], ["GST રિપોર્ટ", "જીએસટી"]), "balances": (["who owes us money", "pending balances"], ["kiska kitna baaki", "udhaar list"], ["કોની પાસે કેટલા બાકી", "ઉઘરાણી"]),
           "low_stock": (["what is running low", "items to reorder"], ["kya khatam ho raha hai", "kam stock"], ["શું ખૂટે છે", "ઓછો સ્ટોક"]), "balance_sheet": (["balance sheet"], ["balance sheet"], ["સરવૈયું", "બેલેન્સ શીટ"]),
           "money": (["cash and bank balance", "money in hand"], ["galle aur bank me kitna"], ["રોકડ અને બેંક બેલેન્સ", "હાથમાં રોકડ"]), "overdue": (["late payments", "overdue money"], ["kiska paisa late hai"], ["મુદત વીતી રકમ"]), "today": (["today's summary", "how was today"], ["aaj ka hisaab"], ["આજનો હિસાબ"])}
PERIOD = {"month": (["this month"], ["is mahine"], ["આ મહિને", "ચાલુ મહિને"]), "last": (["last month"], ["pichhle mahine"], ["ગયા મહિને"]), "yesterday": (["yesterday"], ["kal"], ["ગઈકાલે"]), "today": (["today"], ["aaj"], ["આજે"])}
TABLE = {"sales": (["sale"], ["sale", "bikri"], ["વેચાણ"]), "purchases": (["purchase"], ["purchase", "kharid"], ["ખરીદી"]), "payments": (["payment"], ["payment"], ["ચૂકવણી", "પેમેન્ટ"]), "expenses": (["expense"], ["expense", "kharcha"], ["ખર્ચ"])}
FIELD = {"qty": (["quantity"], ["quantity", "matra"], ["જથ્થો"]), "rate": (["rate", "price"], ["rate", "bhav"], ["ભાવ"]), "gst": (["gst"], ["gst"], ["GST"]), "amount": (["amount"], ["amount", "rakam"], ["રકમ"])}
PRICE = {"sell_price": (["selling price"], ["bechne ka bhav"], ["વેચાણ ભાવ"]), "buy_price": (["buying price", "cost"], ["khareed bhav"], ["ખરીદ ભાવ"]), "stock": (["stock"], ["stock"], ["સ્ટોક"])}
SAY = {  # the rest: one list per language, the same order everywhere means nothing
    "cancel": (["cancel {t} {n}", "{t} {n} was a mistake, remove it", "delete {t} number {n}", "{t} {n} never happened, take it out"], ["{t} {n} cancel karo", "{t} {n} galat hai hata do", "{t} number {n} mita do"], ["{t} {n} રદ કરો", "{t} નંબર {n} કાઢી નાખો", "{t} {n} ભૂલથી થયું છે, રદ કરો"]),
    "edit": (["change the {f} of {t} {n} to {v}", "{t} {n}: {f} should be {v}", "{f} in {t} {n} is wrong, make it {v}"], ["{t} {n} me {f} {v} kar do", "{t} {n} ka {f} galat hai, {v} karo"], ["{t} {n} માં {f} {v} કરો", "{t} {n} નો {f} ખોટો છે, {v} કરો"]),
    "edit_item": (["{f} of {i} is now {v}", "make {i} {f} {v}", "{i} {f} changed to {v}"], ["{i} ka {f} {v} kar do", "ab {i} ka {f} {v} hai"], ["{i} નો {f} {v} કરો", "હવે {i} નો {f} {v} છે"]),
    "add_item": (["add item {i}, {f} {v}", "we will also sell {i} now, {f} {v}", "new product {i} {f} {v}"], ["naya item {i}, {f} {v}", "ab {i} bhi rakhenge, {f} {v}"], ["નવી વસ્તુ {i} ઉમેરો, {f} {v}", "હવેથી {i} પણ રાખીશું, {f} {v}"]),
    "add_party": (["new customer {P}, phone {n}", "save {P}, number is {n}"], ["naya grahak {P}, number {n}", "{P} ka naam likh lo, phone {n}"], ["નવા ગ્રાહક {P}, ફોન {n}", "{P} નું નામ ઉમેરો, નંબર {n}"]),
    "edit_party": (["{P} changed his number to {n}", "new phone of {P}: {n}"], ["{P} ka naya number {n}", "{P} ka phone badal gaya, {n}"], ["{P} નો નવો નંબર {n}", "{P} નો ફોન બદલાયો, {n}"]),
    "delete": (["remove {x} from the list", "we don't deal with {x} any more, delete it"], ["{x} ko list se hata do"], ["{x} ને યાદીમાંથી કાઢી નાખો", "{x} હવે નથી રાખવું, કાઢી નાખો"]),
    "export": (["give me the {t} list in {f}", "I need {t} as a {f} file"], ["{t} ki {f} file do"], ["{t} ની {f} ફાઇલ આપો", "{t} {f} માં જોઈએ છે"]),
    "stock": (["how much {i} is left", "{i} stock?", "do we have {i}"], ["{i} kitna bacha hai", "{i} hai kya stock me"], ["{i} કેટલો સ્ટોક છે", "{i} કેટલું બાકી છે", "{i} નો સ્ટોક બતાવો"]),
    "invite_user": (["make a login for {u}, role {r}", "{u} joined as {r}, add him"], ["{u} ko {r} bana do, naya login"], ["{u} ને {r} તરીકે ઉમેરો", "{u} માટે નવું લોગિન, રોલ {r}"])}
UNCLEAR = {  # not an entry, or not clear: ask back, in the same language and letters. {o} another person
    "way": (["{P} {A}", "{A} {P}", "{P} money {A}"], ["{P} {A}", "{P} ka {A}"], ["{P} {A}", "{P} {A} રૂપિયા"], ["Did {P} pay you {A}, or did you pay them?", "{P} ne {A} diye, ya aapne unko diye?", "{P} {A} આપી ગયા કે તમે એમને આપ્યા?"]),
    "plan": (["{P} will take {G} tomorrow", "thinking of buying {G} from {P}", "{P} asked the price of {G}"], ["{to} kal {G} dena hai", "{by} {G} ka bhav poocha", "{from} {G} lena hai agle hafte"], ["{to} કાલે {G} આપવાના છે", "{by} {G} નો ભાવ પૂછ્યો", "{from} {G} લેવાના છે"],
             ["Has that happened already?", "Kya yeh ho chuka hai?", "શું આ થઈ ગયું છે?"]),
    "not": (["{P} did not take {G}", "{P} cancelled the order of {G}", "{P} has not paid {A}"], ["{by} {G} nahi liya", "{by} {A} abhi tak nahi diye"], ["{by} {G} લીધા નથી", "{by} {A} હજી આપ્યા નથી", "{to} {G} આપ્યા નહીં"],
            ["So nothing to enter. What did happen?", "To entry nahi karni hai? Kya hua tha?", "તો એન્ટ્રી નથી કરવાની? શું થયું હતું?"]),
    "two": (["sold {G} to {P} and got {A} from {o}", "{P} took {G}, also paid {A} to {o}"], ["{to} {G} diya aur {o} se {A} mile"], ["{to} {G} આપ્યા અને {o} પાસેથી {A} મળ્યા"],
            ["Those are two entries. Which one shall I write first?", "Yeh do entry hain. Pehle kaun si likhun?", "આ બે એન્ટ્રી છે. પહેલાં કઈ લખું?"]),
    "goods": (["{G}", "{G} {P}", "{P} {G}"], ["{G}", "{G} {P}"], ["{G}", "{P} {G}"], ["Did you buy or sell that, and at what rate?", "Yeh kharida ya becha, aur kis rate pe?", "આ ખરીદ્યા કે વેચ્યા, અને કયા ભાવે?"]),
    "qty": (["sold {i} to {P}", "{P} took some {i}"], ["{to} {i} diya", "{by} thoda {i} liya"], ["{to} {i} આપ્યા", "{by} થોડા {i} લીધા"], ["How much, and at what rate?", "Kitna, aur kis rate pe?", "કેટલા, અને કયા ભાવે?"]),
    "chat": (["hello", "is anyone there", "how is business", "test", "who are you"], ["kya haal hai", "namaste", "kaise ho"], ["કેમ છો", "નમસ્તે", "શું ચાલે છે", "જય શ્રી કૃષ્ણ"],
             ["What would you like to enter: a sale, a purchase, a payment or an expense?", "Kya likhna hai: bikri, kharid, payment ya kharcha?", "શું લખવું છે: વેચાણ, ખરીદી, ચૂકવણી કે ખર્ચ?"])}
COL = {"en": 0, "hi": 1, "gu": 2}
WEIGHTS = [("sale", 22), ("purchase", 22), ("received", 13), ("paid", 13), ("back", 8), ("sent_back", 7), ("expense", 10), ("transfer", 5), ("report", 8), ("stock", 4), ("cancel", 3), ("edit", 4), ("edit_item", 4),
           ("add_item", 3), ("add_party", 2), ("edit_party", 2), ("delete", 2), ("export", 2), ("invite_user", 2), ("unclear", 14)]
TYPO = {"gu": [], "latin": [("aa", "a"), ("ee", "i"), ("chh", "ch"), ("v", "w"), ("sh", "s"), ("kh", "k"), ("oo", "u")]}

# more ways to say who sold to whom: the first trained model read the goods right and the direction wrong
for _k, _more in {('sale', 'gu'): ['{P} આપણી દુકાનેથી|{G}|{R}|{X}|લઈ ગયા', '{of} નામે બિલ બનાવ્યું: {G}, {R} {X}', 'ગ્રાહક {P} આવ્યા,|{G}|{R}|{X}|લીધા', '{to} માલ વેચ્યો: {G}, {R} {X}', '{by} આપણી પાસેથી|{G}|{R}|{X}|લીધા', '{of} ત્યાં|{G}|{R}|{X}|મોકલી આપ્યા', '{to} બિલ આપ્યું: {G}, {R} {X}', 'આપણી દુકાનમાંથી {G} {of} ત્યાં ગયા, {R} {X}'], ('purchase', 'gu'): ['{of} ત્યાંથી માલ આવ્યો: {G}, {R} {X}', '{from} માલ મંગાવ્યો: {G}, {R} {X}', '{by} આપણને માલ આપ્યો: {G}, {R} {X}', 'આપણે {from}|{G}|{R}|{X}|ખરીદી લાવ્યા', '{P} ની દુકાનેથી આપણે|{G}|{R}|{X}|લાવ્યા', '{P} તરફથી બિલ મળ્યું: {G}, {R} {X}', 'સપ્લાયર {P} પાસેથી|{G}|{R}|{X}|લીધા', '{from} ખરીદીનું બિલ: {G}, {R} {X}'], ('sale', 'hi'): ['{by} hamari dukaan se|{G}|{R}|{X}|kharida', 'grahak {P} aaya,|{G}|{R}|{X}|le gaya', '{P} ke naam ka bill banaya: {G}, {R} {X}', '{to} maal becha: {G}, {R} {X}', '{by} hamse|{G}|{R}|{X}|liya', '{to} bill diya: {G}, {R} {X}', 'hamari dukaan se {G} gaya {P} ke paas, {R} {X}', '{to}|{G}|{R}|{X}|bech diya'], ('purchase', 'hi'): ['{from} hamne|{G}|{R}|{X}|kharida', 'supplier {P} se|{G}|{R}|{X}|mangwaya', '{P} ki taraf se bill mila: {G}, {R} {X}', '{by} hame maal diya: {G}, {R} {X}', '{P} ki dukaan se hum|{G}|{R}|{X}|laye', '{from} kharidari: {G}, {R} {X}', '{P} ke yahan se maal utra: {G}, {R} {X}', '{from}|{G}|{R}|{X}|khareed liya'], ('sale', 'en'): ['{P} bought from us|{G}|{R}|{X}', 'made a bill for {P}: {G} {R} {X}', '{P} purchased|{G}|from our shop|{R}|{X}', 'customer {P} took away|{G}|{R}|{X}', 'we sold {P}|{G}|{R}|{X}', '{P} walked in and bought|{G}|{R}|{X}', 'invoice to {P}, {G} {R} {X}', '{G} sold to {P} {R} {X}'], ('purchase', 'en'): ['we bought|{G}|from {P}|{R}|{X}', 'bill received from {P}: {G} {R} {X}', '{P} delivered to us|{G}|{R}|{X}', 'ordered|{G}|from {P}, it arrived|{R}|{X}', 'supplier {P} sent|{G}|{R}|{X}', '{P} sold us|{G}|{R}|{X}', 'restocked|{G}|from {P}|{R}|{X}', 'invoice from {P}, {G} {R} {X}']}.items():
    FRAMES[_k] = FRAMES[_k] + [f for f in _more if f not in FRAMES[_k]]

# Round 3. The small lean model wrote every field right and still guessed the direction: about 25 ways per direction is too few
# to learn the idea behind them. Who is the doer ("{P} took"), and whose goods or debt is it ("cleared {P}'s bill")?
for _k, _more in {
    ("sale", "en"): ["{P} is having|{G}|{R}|{X}", "let {P} have|{G}|{R}|{X}", "{P} lifted|{G}|from the shop|{R}|{X}", "{P} loaded|{G}|on his tempo|{R}|{X}", "handed|{G}|to {P}|{R}|{X}", "{G} sent across to {P} {R} {X}",
                     "loaded|{G}|for {P}|{R}|{X}", "{P} walked out with|{G}|{R}|{X}", "{P} ordered on phone, we delivered|{G}|{R}|{X}", "{P} picked|{G}|{R}|{X}", "charged {P}|{R}|for {G}|{X}", "{P} collected|{G}|{R}|{X}", "{P} has taken|{G}|{R}|{X}",
                     "our boy dropped|{G}|at the shop of {P}|{R}|{X}", "{P} wanted some, gave|{G}|{R}|{X}"],
    ("purchase", "en"): ["{P} unloaded|{G}|here|{R}|{X}", "the van of {P} brought|{G}|{R}|{X}", "truck from {P} left|{G}|with us|{R}|{X}", "we picked up|{G}|from {P}|{R}|{X}", "we collected|{G}|from {P}|{R}|{X}", "{P} gave us|{G}|{R}|{X}", "{P} delivered|{G}|to our shop|{R}|{X}",
                         "stocked|{G}|from {P}|{R}|{X}", "{P} filled our stock with|{G}|{R}|{X}", "ordered from {P} and got|{G}|{R}|{X}", "{P} charged us|{R}|for {G}|{X}", "took delivery of|{G}|from {P}|{R}|{X}", "{G} came in from {P} {R} {X}", "tempo of {P} came with|{G}|{R}|{X}", "{P} brought|{G}|to our godown|{R}|{X}"],
    ("received", "en"): ["{P} cleared|{A}|{M}", "{P} settled|{A}|of the old account|{M}", "{P} came and paid|{A}|{M}", "{P} returned the|{A}|he owed|{M}", "{P} paid back|{A}|{M}", "{A} in from {P} {M}", "{P} finished his credit of|{A}|{M}", "took|{A}|from {P} for his dues|{M}"],
    ("paid", "en"): ["settled|{A}|with {P}|{M}", "cleared|{A}|with {P}|{M}", "we cleared the account of {P},|{A}|{M}", "handed|{A}|to {P}|{M}", "{P} took|{A}|from us for the goods|{M}", "{A} out to {P} {M}", "gave {P} their|{A}|{M}", "{P} came for the payment, gave|{A}|{M}", "finished the bill of {P},|{A}|{M}"],
    ("back", "en"): ["{P} brought back|{G}|, damaged", "{P} gave back|{G}", "{P} was not happy, gave back|{G}", "{P} dropped|{G}|back at the shop", "{G} returned by {P}, spoiled"],
    ("sent_back", "en"): ["gave back|{G}|to {P}", "{G} was spoiled, returned to {P}", "loaded|{G}|back on the truck of {P}"],
    ("sale", "hi"): ["{P} aake|{G}|{R}|{X}|le gaya", "{P} wale|{G}|{R}|{X}|le gaye", "{P} dukaan se|{G}|{R}|{X}|le gaya", "{P} ka aadmi|{G}|{R}|{X}|le gaya", "{to}|{G}|{R}|{X}|bhej di", "{to}|{G}|{R}|{X}|bhijwaya", "{P} gaadi me|{G}|{R}|{X}|bhar ke le gaya", "{to}|{G}|{R}|{X}|nikaal ke diya",
                     "{by} phone kiya, {G} bhej diya {R} {X}", "{P} apne liye|{G}|{R}|{X}|le gaya", "{to}|{G}|{R}|{X}|tol ke diya", "humare yahan se {P}|{G}|{R}|{X}|le gaya", "{by} hamari dukaan se|{G}|{R}|{X}|uthaya", "{to}|{G}|{R}|{X}|pakda diya", "{G} {P} ke ghar pahuncha diya {R} {X}"],
    ("purchase", "hi"): ["{P} ke yahan se|{G}|{R}|{X}|uthaya", "{P} ke yahan se|{G}|{R}|{X}|liya", "{P} ke godown se|{G}|{R}|{X}|uthaya", "{P} ki dukaan se|{G}|{R}|{X}|laye", "{P} ki gaadi se|{G}|{R}|{X}|utra", "{P} ka truck aaya|{G}|{R}|{X}|utaar gaya", "{P} ke tempo me|{G}|{R}|{X}|aaya",
                         "{by} humare yahan|{G}|{R}|{X}|utaara", "{by} maal bheja|{G}|{R}|{X}", "{P} wale|{G}|{R}|{X}|de gaye", "{P} wale dukaan pe|{G}|{R}|{X}|rakh gaye", "humne {from}|{G}|{R}|{X}|uthaya", "humne {from}|{G}|{R}|{X}|bharwaya", "{from} order kiya tha|{G}|{R}|{X}|pahunch gaya", "{by} hamare godown me|{G}|{R}|{X}|bhara"],
    ("received", "hi"): ["{by} apna|{A}|{M}|chuka diya", "{by} apna udhaar|{A}|{M}|chukaya", "{by} purane|{A}|{M}|de diye", "{by} baaki ke|{A}|{M}|bhar diye", "{P} apne|{A}|{M}|jama kara gaya", "{by} apna khata saaf kiya|{A}|{M}", "{P} aaya aur|{A}|{M}|de ke gaya", "{by} humara|{A}|{M}|lauta diya", "{of} udhaar ke|{A}|{M}|mil gaye"],
    ("paid", "hi"): ["{of}|{A}|{M}|chukta kiye", "{of}|{A}|{M}|chuka diye", "{of} khata saaf kiya|{A}|{M}", "humne {of} purane|{A}|{M}|bhar diye", "{of} bill bhar diya|{A}|{M}", "{to} unka|{A}|{M}|de diya", "{P} apne maal ke|{A}|{M}|le gaya", "{of} hisaab kiya|{A}|{M}|humne diye", "{to} maal ka paisa|{A}|{M}|pahunchaya"],
    ("back", "hi"): ["{P} aake|{G}|wapas de gaya", "{P}|{G}|wapas kar gaya, kharab tha", "{P}|{G}|lautane aaya tha, le liya", "{by}|{G}|lautaya, achha nahi tha", "{P}|{G}|wapas chhod gaya"],
    ("sent_back", "hi"): ["humne {to}|{G}|wapas kar diya", "{P} ka maal kharab tha,|{G}|lauta diya", "{P} ke yahan|{G}|wapas bhijwaya"],
    ("sale", "gu"): ["{P} આવ્યા હતા,|{G}|{R}|{X}|લઈ ગયા", "{P} આવ્યો અને|{G}|{R}|{X}|લઈ ગયો", "{P} દુકાનેથી|{G}|{R}|{X}|લઈ ગયો", "{to}|{G}|{R}|{X}|મોકલાવ્યા", "{to}|{G}|{R}|{X}|મોકલાવી", "{to} ઘરે|{G}|{R}|{X}|પહોંચાડ્યા", "{by} ફોન કર્યો એટલે|{G}|{R}|{X}|{sent}", "{P} ટેમ્પામાં|{G}|{R}|{X}|લઈ ગયા",
                     "{of} છોકરો|{G}|{R}|{X}|લઈ ગયો", "{by} આપણે ત્યાંથી|{G}|{R}|{X}|ઉપાડ્યા", "{to}|{G}|{R}|{X}|તોલી આપ્યા", "{P} પોતાને માટે|{G}|{R}|{X}|લઈ ગયા", "{by} દુકાનેથી|{G}|{R}|{X}|ઉપાડ્યા", "{to}|{G}|{R}|{X}|આપવામાં આવ્યા"],
    ("purchase", "gu"): ["{of} ત્યાંથી|{G}|{R}|{X}|ઉપાડ્યા", "{of} ત્યાંથી|{G}|{R}|{X}|{bought}", "{of} ગોડાઉનમાંથી|{G}|{R}|{X}|ઉપાડ્યા", "{of} દુકાનેથી|{G}|{R}|{X}|લાવ્યા", "{of} ગાડી આવી|{G}|{R}|{X}|ઉતાર્યો", "{of} ટ્રક આવી,|{G}|{R}|{X}|ઉતારી ગઈ", "{of} ટેમ્પામાં|{G}|{R}|{X}|આવ્યા", "{by} આપણે ત્યાં|{G}|{R}|{X}|ઉતાર્યા",
                         "{by} માલ મોકલ્યો|{G}|{R}|{X}", "{P} વાળા|{G}|{R}|{X}|આપી ગયા", "{of} માણસ|{G}|{R}|{X}|મૂકી ગયો", "આપણે {of} ત્યાંથી|{G}|{R}|{X}|લીધા", "{from} મંગાવેલા|{G}|{R}|{X}|આવી ગયા", "{by} ગોડાઉનમાં|{G}|{R}|{X}|ભરાવ્યા"],
    ("received", "gu"): ["{by} જૂના|{A}|{M}|ચૂકવી દીધા", "{by} પોતાના|{A}|{M}|ચૂકવ્યા", "{by} બાકીના|{A}|{M}|આપી દીધા", "{by} પોતાનું ખાતું ચોખ્ખું કર્યું|{A}|{M}", "{P} આવીને|{A}|{M}|જમા કરાવી ગયા", "{by} ઉધાર|{A}|{M}|પાછા આપ્યા", "{of} ઉધારના|{A}|{M}|મળી ગયા", "{P} આવ્યો અને|{A}|{M}|આપી ગયો"],
    ("paid", "gu"): ["{of}|{A}|{M}|ચૂકતે કર્યા", "{of}|{A}|{M}|ચૂકવી દીધા", "{of} જૂના|{A}|{M}|ભર્યા", "{of} ખાતું ચોખ્ખું કર્યું|{A}|{M}", "{of} બિલના|{A}|{M}|આપ્યા", "{to} એમના|{A}|{M}|આપી દીધા", "{P} માલના|{A}|{M}|લઈ ગયા", "આપણે {of}|{A}|{M}|ચૂકતે કર્યા", "{to} માલના પૈસા|{A}|{M}|પહોંચાડ્યા"],
    ("back", "gu"): ["{P}|{G}|પાછા આપી ગયો, ખરાબ હતા", "{P}|{G}|પાછા આપી ગયા", "{P} આવીને|{G}|પાછા આપી ગયો", "{by}|{G}|પાછા મોકલાવ્યા", "{by} બગડેલા|{G}|પાછા આપ્યા"],
    ("sent_back", "gu"): ["આપણે {to}|{G}|પાછા આપી દીધા", "{of} માલ ખરાબ હતો,|{G}|પાછા મોકલ્યા", "{of} ત્યાં|{G}|પાછા મોકલાવ્યા"],
}.items():
    FRAMES[_k] = FRAMES[_k] + [f for f in _more if f not in FRAMES[_k]]
for _i, _more in enumerate((["{P} wants {G}", "{P} needs {G}", "{P} is asking about {G}", "{P} may take {G}"],
                            ["{to} {G} chahiye", "{P} {G} lene wala hai", "{by} {G} ke liye poocha", "{to} {G} dena baaki hai"],
                            ["{to} {G} જોઈએ છે", "{P} {G} લેવાના છે", "{by} {G} માટે પૂછ્યું", "{to} {G} આપવાના બાકી છે"])):
    UNCLEAR["plan"][_i].extend(_more)
WORDS["en"]["credit"] += ["will settle later", "pays later", "money pending", "will pay next month"]
WORDS["hi"]["credit"] += ["paise baad me dega", "paisa baaki hai", "baad me denge", "agle hafte paise dega"]
WORDS["gu"]["credit"] += ["પૈસા પછી આપશે", "પૈસા બાકી છે", "પૈસા આવતા મહિને આપશે", "પછી આપશે"]


# People add how it was paid as a second thought: "…, rokda aapya". Whose hand it left depends on who bought.
TAILS = {
    ("sale", "en"): {"cash": ["paid cash", "he gave cash", "cash received"], "bank": ["paid by gpay", "upi received", "paid online"], "credit": ["will pay later", "payment pending", "he will pay next week"]},
    ("purchase", "en"): {"cash": ["cash paid", "we paid cash", "gave cash"], "bank": ["neft done", "paid by cheque", "upi done", "we paid online"], "credit": ["we have to pay later", "payment pending from our side", "not paid yet"]},
    ("sale", "hi"): {"cash": ["cash diya", "nakad mil gaya", "cash de gaya"], "bank": ["upi kar diya usne", "phonepe se paise aa gaye", "online paise mil gaye"], "credit": ["paisa baad me dega", "paise baaki hai", "baad me denge wo"]},
    ("purchase", "hi"): {"cash": ["nagad diya", "cash de diya", "nakad diya humne"], "bank": ["upi kar diya", "cheque de diya", "online bhej diya"], "credit": ["payment dena baaki hai", "paise baad me denge", "udhaar rakha"]},
    ("sale", "gu"): {"cash": ["રોકડા મળી ગયા", "રોકડા આપ્યા એણે", "રોકડા આવી ગયા"], "bank": ["ગૂગલ પે કર્યું એણે", "ઓનલાઇન પૈસા આવી ગયા", "પેટીએમ કર્યું"], "credit": ["પૈસા પછી આપશે", "પૈસા બાકી છે", "ઉધાર લઈ ગયા"]},
    ("purchase", "gu"): {"cash": ["રોકડા આપ્યા", "રોકડા ચૂકવ્યા", "રોકડા આપી દીધા"], "bank": ["ચેકથી ચૂકવ્યા", "ચેક આપ્યો", "ઓનલાઇન પૈસા મોકલ્યા"], "credit": ["પૈસા પછી આપીશું", "પૈસા આપવાના બાકી છે", "ઉધાર લાવ્યા"]}}


# Round 4, Gujarati. One small ending decides who gave and who got ("રમેશને" / "રમેશે"), and the model guessed. So the same
# words are said both ways: every line has its opposite in the other list.
_BY = ["{by} આપણને", "{by} મને", "{by} અમને", "{by} દુકાને આવીને", "{by} માલના પૈસા", "{by} હિસાબના", "{by} આજે આપણને", "{by} ઉધાર પેટે", "{by} બિલ પેટે"]
_TO = ["આપણે {to}", "મેં {to}", "અમે {to}", "{to} દુકાને જઈને", "{to} માલ પેટે", "{to} હિસાબના", "{to} આપણે", "{to} ઉધાર પેટે", "{to} બિલ પેટે"]
_PAID_V = ["આપ્યા", "મોકલ્યા", "ચૂકવ્યા", "પહોંચાડ્યા", "આપી દીધા", "ચૂકવી દીધા", "મોકલી આપ્યા", "મોકલાવ્યા"]
FRAMES[("received", "gu")] += [f"{w}|{{A}}|{{M}}|{v}" for n, w in enumerate(_BY) for v in _PAID_V[n % 2::2]] + [
    "{from} આપણને|{A}|{M}|મળ્યા", "{from} માલના પૈસા|{A}|{M}|આવ્યા", "{from} બાકીના|{A}|{M}|મળ્યા", "{P} આપણને|{A}|{M}|આપી ગયા", "{P} માલના પૈસા|{A}|{M}|આપી ગયા",
    "{P} દુકાને આવીને|{A}|{M}|ભરી ગયા", "{of} માલના પૈસા|{A}|{M}|આવી ગયા", "{of} માણસ આવીને|{A}|{M}|આપી ગયો"]
FRAMES[("paid", "gu")] += [f"{w}|{{A}}|{{M}}|{v}" for n, w in enumerate(_TO) for v in _PAID_V[n % 2::2]] + [
    "{P} આપણી પાસેથી|{A}|{M}|લઈ ગયા", "{to} માલના પૈસા|{A}|{M}|ચૂકવ્યા", "{to} માલના પૈસા|{A}|{M}|મોકલ્યા", "{to} માલના પૈસા|{A}|{M}|આપી દીધા", "{P} પૈસા લેવા આવ્યા,|{A}|{M}|આપ્યા",
    "{P} ઉઘરાણીએ આવ્યા,|{A}|{M}|આપી દીધા", "{of} માલના પૈસા|{A}|{M}|આપણે ચૂકવ્યા", "{of} માણસ પૈસા લેવા આવ્યો,|{A}|{M}|આપ્યા"]
FRAMES[("back", "gu")] += [  # they give it back to us
    "{P} આવીને|{G}|પાછા આપી ગયા", "{P} આવીને|{G}|પાછા મૂકી ગયા", "{P} આવ્યા અને|{G}|પાછા આપી ગયા", "{by} આપણને|{G}|પાછા આપ્યા", "{by} આપણને|{G}|પાછા મોકલ્યા", "{by} આપણને|{G}|પરત કર્યા",
    "{by}|{G}|પાછા આપી દીધા", "{by}|{G}|પરત મોકલ્યા", "{from} આપણને|{G}|પાછા મળ્યા", "{from}|{G}|પરત આવ્યા", "{of} ત્યાંથી|{G}|પાછા આવ્યા", "{of} માણસ|{G}|પાછા આપી ગયો", "{by} દુકાને આવીને|{G}|પાછા આપ્યા",
    "{by} લીધેલા|{G}|પાછા આપ્યા", "{P} લઈ ગયા હતા એ|{G}|પાછા આવ્યા", "{by} ન ગમ્યા એટલે|{G}|પાછા આપ્યા", "માલ પરત: {by} {G} પાછા આપ્યા", "{P}|{G}|પરત કરી ગયા"]
FRAMES[("sent_back", "gu")] += [  # we give it back to them
    "આપણે {to}|{G}|પાછા આપ્યા", "આપણે {to}|{G}|પાછા મોકલ્યા", "આપણે {to}|{G}|પરત કર્યા", "મેં {to}|{G}|પાછા આપ્યા", "અમે {to}|{G}|પાછા મોકલ્યા", "{to}|{G}|પાછા આપી દીધા",
    "{to} આપણે|{G}|પાછા આપી દીધા", "{to}|{G}|પાછા મોકલી દીધા", "{to} ખરાબ|{G}|પાછા આપ્યા", "{to}|{G}|પરત મોકલ્યા", "{of} ત્યાં જઈને|{G}|પાછા આપ્યા", "{from} લીધેલા|{G}|{to} પાછા આપ્યા",
    "{of} માણસને|{G}|પાછા આપ્યા", "{from} આવેલા|{G}|પાછા મોકલ્યા, ખરાબ હતા", "માલ પરત: {to} {G} પાછા મોકલ્યા"]
FRAMES[("sale", "gu")] += [
    "{by} ફોન કર્યો અને આપણે|{G}|{R}|{X}|{sent}", "{of} ફોન આવ્યો,|{G}|{R}|{X}|મોકલી દીધા", "{of} ઘરે આપણે|{G}|{R}|{X}|{sent}", "{of} દુકાને|{G}|{R}|{X}|પહોંચાડ્યા", "આપણે {to}|{G}|{R}|{X}|મોકલ્યા", "મેં {to}|{G}|{R}|{X}|આપ્યા",
    "વેચાણ {to}: {G}, {R} {X}", "વેચ્યું: {P}, {G}, {R} {X}", "{P} દુકાને આવીને|{G}|{R}|{X}|લઈ ગયા", "{P} આવીને|{G}|{R}|{X}|લઈ ગયા", "{of} માણસ આવીને|{G}|{R}|{X}|લઈ ગયો", "{by} આપણી દુકાનેથી|{G}|{R}|{X}|ખરીદ્યા",
    "{by} મંગાવ્યા હતા એ|{G}|{R}|{X}|મોકલી આપ્યા", "{to} જોઈતા હતા તે|{G}|{R}|{X}|આપ્યા", "{P} આપણી પાસેથી|{G}|{R}|{X}|લઈ ગયા", "{P}|{G}|{R}|{X}|ઉપાડી ગયા"]
FRAMES[("purchase", "gu")] += [
    "આપણે ફોન કર્યો એટલે {by}|{G}|{R}|{X}|{sent}", "{by} આપણને|{G}|{R}|{X}|મોકલ્યા", "{by} આપણી દુકાને|{G}|{R}|{X}|પહોંચાડ્યા", "{by} આપણે ત્યાં|{G}|{R}|{X}|મોકલ્યા", "{by} મને|{G}|{R}|{X}|આપ્યા", "ખરીદી {from}: {G}, {R} {X}",
    "ખરીદ્યું: {P}, {G}, {R} {X}", "{P} આવીને|{G}|{R}|{X}|ઉતારી ગયા", "{P}|{G}|{R}|{X}|નાખી ગયા", "{P} આપણે ત્યાં|{G}|{R}|{X}|મૂકી ગયા", "{of} માણસ આવીને|{G}|{R}|{X}|આપી ગયો", "આપણે {of} દુકાનેથી|{G}|{R}|{X}|ખરીદ્યા",
    "આપણે {from} મંગાવ્યા હતા એ|{G}|{R}|{X}|આવી ગયા", "{from} મંગાવેલો માલ આવ્યો:|{G}|{R}|{X}", "{of} ત્યાંથી આપણે|{G}|{R}|{X}|લઈ આવ્યા", "{of} ગોડાઉનમાંથી આપણે|{G}|{R}|{X}|ભરી લાવ્યા"]

# How shop people really say it: the bill was due from our side, a cheque was written, money landed in the account.
FRAMES[("received", "gu")] += ["{by}|{A}|{M}|આપણા ખાતામાં નાખ્યા", "{of}|{A}|{M}|આપણા ખાતામાં આવી ગયા", "{by} જૂના બાકીના|{A}|{M}|આપી દીધા", "{by}|{A}|{M}|જમા કરાવ્યા", "{by} આપણને {A} નો ચેક આપ્યો"]
FRAMES[("paid", "gu")] += ["{of} ખાતામાં|{A}|{M}|નાખ્યા", "{to} આપવાના બાકી હતા એ|{A}|{M}|ચૂકવી દીધા", "{of} બિલ ભરવાનું હતું,|{A}|{M}|આપી દીધા", "{to} {A} નો ચેક લખી આપ્યો", "{to} {A} નો ચેક આપ્યો"]
FRAMES[("received", "hi")] += ["{by}|{A}|{M}|hamare khate me daale", "{by} purana udhaar chukaya|{A}|{M}", "{by} {A} ka cheque diya hume", "{of} paise baaki the, usne|{A}|{M}|de diye"]
FRAMES[("paid", "hi")] += ["{of} khate me|{A}|{M}|daale humne", "{to} dena tha,|{A}|{M}|chuka diya", "{to} {A} ka cheque likh diya", "{of} paise hum pe baaki the,|{A}|{M}|de diye"]
FRAMES[("received", "en")] += ["{P} put {A} in our account {M}", "{P} came and cleared the old balance, {A} {M}", "{P} gave us a cheque of {A}"]
FRAMES[("paid", "en")] += ["{P} bill was pending from our side, gave them {A} {M}", "wrote a cheque of {A} to {P}", "we owed {P}, cleared {A} {M}"]
FRAMES[("purchase", "en")] += ["got {G} from {P}, {R} {X}", "stock came from {P} - {G}, {R} {X}"]
FRAMES[("purchase", "hi")] += ["{from}|{G}|{R}|{X}|uthaya", "{from}|{G}|mangwaya tha wo aa gaya,|{R}|{X}", "{of} yahan se maal utra,|{G}|{R}|{X}"]
for _i, _more in enumerate((["{P} {A} cash", "{P} {A} payment done", "{A} cash {P}", "{P} {A} gpay"], ["{P} {A} cash", "{P} {A} nakad", "{P} {A} payment ho gaya"], ["{P} {A} રોકડા", "{P} {A} ઓનલાઇન", "{P} {A} પેમેન્ટ થઈ ગયું"])):
    UNCLEAR["way"][_i].extend(_more)
for _i, _more in enumerate((["should I buy {G} from {P}?", "need to get {G} from {P}"], ["{from} {G} le lu kya?", "{from} {G} mangwana hai"], ["{from} {G} લઈ લઉં?", "{from} {G} મંગાવવાના છે"])):
    UNCLEAR["plan"][_i].extend(_more)


# Round 4. Two entries in one sentence were written as one.
for _i, _more in enumerate([["{P} took {G} and {o} paid {A}", "bought {G} from {P} and paid {A} to {o}", "gave {A} to {o} and sold {G} to {P}", "{P} paid {A} and {o} took {G}"],
                            ["{by} {G} liya aur {o} ne {A} diye", "{from} {G} kharida aur {o} ko {A} diye", "{o} se {A} mile aur {to} {G} becha", "{to} {G} diya, {o} ko {A} bhi diye"],
                            ["{by} {G} લીધા અને {o} પાસેથી {A} આવ્યા", "{from} {G} ખરીદ્યા અને {o} ને {A} આપ્યા", "{o} પાસેથી {A} મળ્યા અને {to} {G} વેચ્યા", "{to} {G} મોકલ્યા, {o} ને {A} પણ આપ્યા"]]):
    UNCLEAR["two"][_i].extend(f for f in _more if zlib.crc32(f.encode("utf8")) % 7)  # the test keeps the ways it had

# Twins: the same sentence with only the ending of the name changed means the opposite (રમેશે 500 આપ્યા / રમેશને 500 આપ્યા). Next to each
# other they teach what the ending does; apart, a small model learned the usual answer of the other words.
_GIVING = re.compile(r"(?:આપ્યા|આપી દીધા|મોકલ્યા|મોકલી આપ્યા|ચૂકવ્યા|ચૂકવી દીધા|પહોંચાડ્યા|\{gave\}|\{sent\}|\{delivered\}|આપી \{did\}|diye|diya|de diye|de diya|bheje|bheja)$")
_ONE_WAY = re.compile(r"\{(?:P|of|from|o)\}|આપણ|અમ[ેને]|મને|મેં|દુકાન|ઘરે|ત્યાં|ગ્રાહક|સપ્લાયર|ફોન|ખાતા|પોતા|મંગાવ|mangway|mangay|\b(?:hum\w*|ham\w*|main\w*|mujh\w*|dukaan|dukan|apn\w*|ghar|phone|khate|customer|supplier|party)\b")
TURNED = {"received": "paid", "paid": "received", "sale": "purchase", "purchase": "sale"}


def twin(frame):
    """The frame with "by" and "to" changed round, or None when the other words already say who gave."""
    if _ONE_WAY.search(frame) or not _GIVING.search(frame.replace("|", " ").strip()) or ("{by}" in frame) == ("{to}" in frame):
        return None
    other = frame.replace("{by}", "{to}") if "{by}" in frame else frame.replace("{to}", "{by}")
    return None if held_out(other) else other


def held_out(frame):
    """Every 7th way of saying something is only for the test. By its text, so the same ones every time."""
    return zlib.crc32(frame.encode("utf8")) % 7 == 0


class Talk:
    """One sentence with its answer."""
    def __init__(self, rng, held):
        r = self.rng = rng
        self.held, self.frame, self.turn, self.paired = held, "", False, False
        self.lang = r.choices(["gu", "gu_latin", "hi", "en", "mix"], [32, 32, 14, 13, 9])[0]
        self.base = {"gu_latin": "gu", "mix": "gu"}.get(self.lang, self.lang)
        self.digits = self.lang == "gu" and r.random() < .35
        self.today = datetime.date(2025, 1, 1) + datetime.timedelta(days=r.randint(0, 600))
        self.person, other = r.sample(PEOPLE, 2)
        self.other, self.good = other, r.choice(GOODS)
        # how this shop writes its lists: mostly in English letters, sometimes in Gujarati
        self.script_shop = self.base == "gu" and r.random() < .2
        self.new_person, self.new_item = r.random() < .08, r.random() < .08

    # ── the shop's spelling, and what is said ──
    def party(self, p=None):
        p = p or self.person
        return p[1] if self.script_shop else p[0]

    def item(self, g=None):
        g = g or self.good
        return g[2] if self.script_shop else g[zlib.crc32(g[0].encode()) % 2 if self.today.day % 2 else 0]

    def said_name(self, p=None):
        p = p or self.person
        if self.base == "gu" and self.lang != "gu_latin":
            return p[1]
        return p[0] if self.rng.random() < .4 else p[0].lower()

    def said_item(self):
        g, r = self.good, self.rng
        if self.base == "gu":
            return g[2] if r.random() < .85 else {"gu": g[2]}.get(self.lang, g[0].lower())
        return r.choice([g[0].lower(), g[1]]) if self.base == "hi" else r.choice([g[0], g[0].lower()])

    def answer_party(self):
        return (self._as_said(self.name) if SCRIPT.search(self.name) else self.name.title()) if self.new_person else self.party()

    def answer_item(self):
        return self._as_said(self.goods_word) if self.new_item else self.item()

    def _as_said(self, w):  # nobody in the lists: copied as it is
        return latin_text(w) if self.lang == "gu_latin" and SCRIPT.search(w) else w

    # ── numbers ──
    def number(self, v, money=False):
        s = "{:,}".format(v) if isinstance(v, int) and v >= 1000 and self.rng.random() < .25 else ("%g" % v if not isinstance(v, int) else str(v))
        if money:
            s = self.rng.choice(["{}"] * 7 + ["₹{}", "Rs {}", "{}/-"]).format(s)
        return s.translate(DIGITS) if self.digits else s

    def amount(self):
        r = self.rng
        if r.random() < .07:  # "5 hazar", "2 lakh": said in words, the answer is the number
            n, (word, size) = r.randint(1, 9), r.choice([(("thousand", "hazaar", "હજાર"), 1000), (("lakh", "lakh", "લાખ"), 100000)])
            return "{} {}".format(self.number(n), word[COL[self.base]]), n * size
        v = r.choice([r.randint(20, 999), r.randint(1, 90) * 500, r.randint(1000, 95000)])
        return self.number(v, True), v

    # ── building ──
    def pick(self, lists):
        return self.rng.choice(lists[COL[self.base]])

    def frames(self, key):
        """A way of saying it: one that is trained on, or one that is only tested."""
        all_ = FRAMES[(key, self.base)]
        own = [f for f in all_ if held_out(f) == self.held] or ([] if self.held else all_)
        if self.paired:
            own = [f for f in own if twin(f)]
        if not own:
            return None
        self.frame = self.rng.choice(own)
        if self.turn:
            self.frame = twin(self.frame)
        return self.frame

    def slots(self):
        r, g = self.rng, self.good[4]
        n = self.name = self.said_name()
        self.goods_word = self.said_item()
        if self.base == "gu":
            if self.lang == "gu_latin":
                gap = r.choice([" ", " ", ""])
                s = {"to": n + gap + "ને", "by": n + ("e" if n[-1] not in "aeiou" else r.choice([" e", "e"])), "from": n + r.choice([" પાસેથી", " પાસે થી", " તરફથી"]), "of": n + r.choice([" ના", "ના"])}
            else:
                s = {"to": n + "ને", "by": n + ("ે" if n[-1] in CONSONANTS else "એ"), "from": n + r.choice([" પાસેથી", " પાસેથી", " તરફથી"]), "of": n + "ના"}
                if r.random() < .12 and " " not in n and n == self.person[1]:  # રમેશભાઈને
                    s = {"to": n + "ભાઈને", "by": n + "ભાઈએ", "from": n + "ભાઈ પાસેથી", "of": n + "ભાઈના"} if self.person[0] not in ("Sita", "Anita", "Meena", "Fatima", "Hetal", "Pooja", "Kavita", "Rekha", "Geeta", "Farida", "Nita", "Usha", "Lata") else \
                        {"to": n + "બેનને", "by": n + "બેને", "from": n + "બેન પાસેથી", "of": n + "બેનના"}
            s.update({k: r.choice(v) + _END[g] for k, v in _STEM.items()}, took="લી" + _DID[g], did="દી" + _DID[g])
        elif self.base == "hi":
            s = {"to": n + " ko", "by": n + " ne", "from": n + " se", "of": n + r.choice([" ke", " ki"])}
        else:
            s = {"to": "to " + n, "by": n, "from": "from " + n, "of": "of " + n}
        return dict(s, P=n)

    def goods(self):
        r = self.rng
        q = self.qty = r.choice([r.randint(1, 60), r.randint(1, 400), r.randint(1, 20) + (.5 if self.good[3] in ("kg", "litre", "metre") else 0)])
        self.qty = q = int(q) if q == int(q) else q
        u = r.choice(UNIT[self.good[3]][COL[self.base]])
        if self.lang == "mix":
            u = r.choice(UNIT[self.good[3]][r.randint(0, 2)])
        u = u if r.random() < .85 else ""
        num, i = self.number(q), self.goods_word
        tight = "" if u and r.random() < .12 else " "  # "5kg"
        of = " of" if self.base == "en" and u and r.random() < .2 else ""
        return r.choice(["{n}{t}{u}{of} {i}"] * 4 + ["{i} {n}{t}{u}"]).format(n=num, t=tight, u=u, i=i, of=of)

    def put(self, frame, s):
        """The parts between | in any order; the first and last stay when they are the start of a story or the verb."""
        parts = frame.split("|")
        if len(parts) > 2 and self.rng.random() < .6:
            first, mid, last = (parts[:1], parts[1:-1], parts[-1:]) if self.base == "en" or not parts[0].startswith("{") or " " in parts[0] else ([], parts[:-1], parts[-1:])
            if self.base == "en":
                mid, last = mid + last, []
                who = [x for x in mid if "{P}" in x or "{G}" in x or "{A}" in x]  # English needs "sold 5 bags to Ramesh" near the verb
                rest = [x for x in mid if x not in who]
                self.rng.shuffle(rest)
                mid = who + rest
            else:
                self.rng.shuffle(mid)
            parts = first + mid + last
        return " ".join(parts).format(**s)

    def day(self, reply, w):
        r, x = self.rng, self.rng.random()
        if x < .14:
            reply["date"] = (self.today - datetime.timedelta(days=1)).isoformat()
            return r.choice(w["yesterday"])
        if x < .24 and self.today.day > 1:
            d = self.today.replace(day=r.randint(1, self.today.day - 1))
            reply["date"] = d.isoformat()
            return r.choice(w["on"]).format(d=self.number(d.day), m=MONTHS["gu" if self.base == "gu" else "en"][d.month - 1])
        return r.choice(w["today"]) if x < .34 else ""

    def finish(self, text, day="", entry=True):
        r, w = self.rng, WORDS[self.base]
        if day:
            text = day + " " + text if r.random() < .7 else text + " " + day
        if entry and r.random() < .12:
            text = r.choice(w["hello"]) + " " + text
        if entry and r.random() < .1:
            text += r.choice([", ", " "]) + r.choice(w["bye"])
        text = re.sub(r"\s+([,.?])", r"\1", re.sub(r"\s+", " ", text)).strip(" ,")
        text = re.sub(r",(\s*,)+", ",", text)
        if self.lang == "gu_latin":
            text = latin_text(text)
        keep = {x for x in re.findall(r"\w+", " ".join([self.name, self._as_said(self.goods_word), "UPI GST GPay thousand hazaar hajar lakh"]).lower())}
        if self.lang != "gu":
            text = self.typos(text, keep)
        if r.random() < .2:
            text += r.choice([".", "..", "!"])
        return text if r.random() < .6 else text.lower()

    def typos(self, text, keep):
        """People type fast: one or two words are spelled another way. Names and goods stay readable."""
        r = self.rng
        words = text.split(" ")
        for i, w in enumerate(words):
            if len(w) < 4 or not w.isalpha() or w.lower() in keep or SCRIPT.search(w) or r.random() > .08:
                continue
            if self.base != "en" and r.random() < .6:
                a, b = r.choice(TYPO["latin"])
                words[i] = w.replace(a, b, 1)
            else:
                k = r.randint(1, len(w) - 2)
                words[i] = r.choice([w[:k] + w[k + 1:], w[:k] + w[k + 1] + w[k] + w[k + 2:], w[:k] + w[k] + w[k:]])
        return " ".join(words)

    def make(self, kind):
        """→ (said, reply, people it names, goods it names) or None when this kind has no way of saying it for the test."""
        r, w, base = self.rng, WORDS[self.base], self.base
        s = self.slots()
        if kind in ("sale", "purchase", "back", "sent_back"):
            frame = self.frames(kind)
            if not frame:
                return None
            kind = TURNED[kind] if self.turn else kind
            reply = {"action": {"back": "sale", "sent_back": "purchase"}.get(kind, kind), "party": self.answer_party(), "item": self.answer_item()}
            s["G"] = self.goods()
            reply["qty"] = self.qty
            s["R"] = s["X"] = ""
            if kind in ("back", "sent_back"):
                reply["back"] = True
            else:
                if r.random() < .85:
                    reply["rate"] = r.choice([r.randint(5, 99), r.randint(10, 4000), r.randint(1, 80) * 50, r.randint(5, 900) + .5])
                    s["R"] = r.choice(w["rate"]).format(r=self.number(reply["rate"]))
                if r.random() < .55:
                    reply["paid"] = r.choice(["cash", "bank", "credit"])
                    s["X"] = how = r.choice(w[reply["paid"]])
                if r.random() < .15:
                    reply["gst"] = r.choice([5, 12, 18, 28])
                    s["X"] += " " + r.choice(w["gst"]).format(g=self.number(reply["gst"]))
            tail = ""
            if reply.get("paid") and r.random() < .4:
                s["X"], tail = s["X"].replace(how, "", 1), ", " + r.choice(TAILS[(kind, base)][reply["paid"]])
            return self.finish(self.put(frame, s).strip(" ,") + tail, self.day(reply, w)), reply, [self.person], [self.good]
        if kind in ("received", "paid", "expense"):
            frame = self.frames(kind)
            if not frame:
                return None
            s["A"], amount = self.amount()
            s["M"], mode = "", r.choice(["cash", "bank", None])
            if kind == "expense":
                cat, *words = r.choice(EXPENSES)
                s["w"] = self.pick(words)
                reply = {"action": "expense", "category": cat, "amount": amount}
            else:
                reply = {"action": "payment", "party": self.answer_party(), "direction": TURNED[kind] if self.turn else kind, "amount": amount}
            if mode:
                reply["mode"], s["M"] = mode, r.choice(w[mode])
            return self.finish(self.put(frame, s), self.day(reply, w)), reply, [] if kind == "expense" else [self.person], []
        if kind == "transfer":
            src, dst, *ways = r.choice(TRANSFERS)
            way = self.way(ways)
            if not way:
                return None
            text, amount = self.amount()
            return self.finish(way.format(A=text)), {"action": "transfer", "src": src, "dst": dst, "amount": amount}, [], []
        if kind == "report":
            k = r.choice(sorted(REPORTS))
            frame = self.frames("ask")
            if not frame:
                return None
            reply, said = {"action": "report", "kind": k}, self.pick(REPORTS[k])
            if k in ("profit", "sales", "purchases", "expenses", "gst"):
                p = r.choice(sorted(PERIOD))
                first = self.today.replace(day=1)
                y = self.today - datetime.timedelta(days=1)
                end = first - datetime.timedelta(days=1)
                frm, to = {"month": (first, self.today), "last": (end.replace(day=1), end), "yesterday": (y, y), "today": (self.today, self.today)}[p]
                reply.update({"from": frm.isoformat(), "to": to.isoformat()})
                said = " ".join(r.sample([said, self.pick(PERIOD[p])], 2))
            return self.finish(frame.format(w=said), entry=False), reply, [], []
        if kind == "unclear":
            *ways, question = UNCLEAR[r.choice(sorted(UNCLEAR))]
            way = self.way(ways)
            if not way:
                return None
            s.update(G=self.goods(), A=self.amount()[0], o=self.said_name(self.other), i=self.goods_word)
            q = question[COL[base]].format(**dict(s, P=self.party()))
            return self.finish(way.format(**s), entry=False), {"action": "unclear", "question": latin_text(q) if self.lang == "gu_latin" else q}, \
                [self.person, self.other] if "{o}" in way else [self.person], [self.good]
        way = self.way(SAY[kind])
        if not way:
            return None
        t = r.choice(sorted(TABLE))
        n, v = r.randint(1, 500), r.randint(5, 4000)
        s.update(t=self.pick(TABLE[t]), n=self.number(n), v=self.number(v), i=self.goods_word)
        reply, people, goods = {"action": kind}, [], []
        if kind == "cancel":
            reply.update(table=t, id=n)
        elif kind == "edit":
            f = r.choice(["qty", "rate", "gst"] if t in ("sales", "purchases") else ["amount"])
            v = r.choice([5, 12, 18]) if f == "gst" else v
            s.update(f=self.pick(FIELD[f]), v=self.number(v))
            reply.update({"table": t, "id": n, f: v})
        elif kind in ("edit_item", "add_item"):
            f = r.choice(sorted(PRICE))
            s["f"] = self.pick(PRICE[f])
            if kind == "add_item":
                self.new_item = True
            reply.update({"name": self.answer_item(), f: v})
            goods = [self.good] if kind == "edit_item" else []
            if kind == "edit_item" and self.new_item:
                return None
        elif kind in ("add_party", "edit_party"):
            phone = "9" + str(r.randint(10 ** 8, 10 ** 9 - 1))
            self.new_person = kind == "add_party"
            s["n"] = phone.translate(DIGITS) if self.digits else phone
            reply.update(name=self.answer_party(), phone=phone)
            people = [self.person]
        elif kind == "delete":
            self.new_person = self.new_item = False
            who = r.random() < .5
            s["x"] = s["P"] if who else self.goods_word
            reply.update(table="parties" if who else "items", name=self.party() if who else self.item())
            people, goods = ([self.person], []) if who else ([], [self.good])
        elif kind == "export":
            f = r.choice(["xlsx", "csv"])
            s["f"] = "Excel" if f == "xlsx" else "CSV"
            reply.update(table=t, format=f)
        elif kind == "stock":
            self.new_item = False
            reply["item"] = self.item()
            goods = [self.good]
        else:  # a new login: the name is copied as typed
            user, role = self.person[0].split()[0].lower() + r.choice(["", "1", "_k"]), r.choice(["accountant", "cashier", "sales staff", "store keeper"])
            s.update(u=user, r=role)
            reply.update(username=user, role=role)
        return self.finish(way.format(**s), entry=False), reply, people, goods

    def way(self, lists):
        own = [x for x in lists[COL[self.base]] if held_out(x) == self.held] or ([] if self.held else lists[COL[self.base]])
        self.frame = self.rng.choice(own) if own else ""
        return self.frame

    def known(self, people, goods):
        """The lists the app sends: the names in the sentence (if the shop knows them) among others, never two words for one thing."""
        r = self.rng
        p = [] if self.new_person else list(people)
        g = [] if self.new_item else list(goods)
        more_p = r.sample([x for x in PEOPLE if x not in people and x not in (self.person, self.other)], r.randint(2, 9))
        more_g = r.sample([x for x in GOODS if x != self.good], r.randint(2, 8))
        ps, gs = [self.party(x) for x in p + more_p], [self.item(x) for x in g + more_g]
        r.shuffle(ps), r.shuffle(gs)
        return gs, ps


def generate(rng, n, held):
    """n examples → (said, reply, goods list, people list, meta). held: only ways of saying it that are never trained on."""
    kinds = [k for k, w in WEIGHTS for _ in range(w)]
    out, tries = [], 0
    while len(out) < n and tries < n * 60:
        tries += 1
        paired = not held and rng.random() < .2  # one in five: a sentence that has a twin
        start = rng.getstate()
        for turn in (False, True):
            if turn:  # the same choices again, with the other ending
                if held or kind not in TURNED or not twin(t.frame):
                    break
                after = rng.getstate()
                rng.setstate(start)
            t = Talk(rng, held)
            t.turn, t.paired = turn, paired
            kind = rng.choice(sorted(TURNED) if paired else kinds)
            made = t.make(kind)
            if made and held_out(t.frame) == held:
                said, reply, people, goods = made
                items, parties = t.known(people, goods)
                out.append((said, reply, items, parties, t.today.isoformat(), {"lang": t.lang, "frame": t.frame, **({"twin": True} if turn else {})}))
            elif not turn:
                break
            if turn:
                rng.setstate(after)
    return out
