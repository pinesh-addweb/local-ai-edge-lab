"""Gujarati for the books: ગુજરાતી script and Gujarati typed in English letters ("ramesh ne 5 bori chokha 1200 ma vechya").

read() turns a sentence into the same action the English rules make. Every word must be understood: one that is not
leads to a question, never to a guessed entry. Who gave and who got is in the ending of the name, so that is what counts:
રમેશને 2000 આપ્યા = we paid Ramesh, રમેશે 2000 આપ્યા = Ramesh paid us. (In Hindi "ramesh ne" is the second one, so a
sentence in English letters is only read here when it has a word that Hindi does not have.)"""
import datetime, difflib, functools, re

SCRIPT = re.compile(r"[઀-૿]")
_DIGITS = {0x0AE6 + i: str(i) for i in range(10)}

# meaning → how it is written: ગુજરાતી forms | forms in English letters
_WORDS = {
    # what happened
    "SOLD": "વેચ્યા વેચ્યું વેચ્યો વેચી | vechya vechyu vechyo vechi vechyaa sold",
    "BOUGHT": "ખરીદ્યા ખરીદ્યું ખરીદ્યો | kharidya kharidyu kharidyo bought",
    "TOOK": "લીધા લીધું લીધો લીધી લઈ_ગયા લઈ_ગયો લઈ_ગઈ લઇ_ગયા | lidha lidhu lidho lidhi lai_gaya lai_gayo lai_gai",
    "GAVE": "પહોંચાડ્યા પહોંચાડ્યો પહોંચાડ્યું પહોંચાડી મોકલાવ્યા મોકલાવ્યું મોકલાવી મોકલાવ્યો આપ્યા આપ્યું આપ્યો આપી દીધા દીધું દીધી ચૂકવ્યા ચૂકવ્યું ચૂકવ્યો ચૂકવી મોકલ્યા મોકલ્યું મોકલ્યો મોકલી આપી_દીધા આપી_દીધો દીધો ચૂકવી_દીધા | pahonchadya pahonchadyo pahonchadyu pahonchadi moklavya moklavyu moklavi moklavyo "
            "aapya aapyu aapyo aapi apya apyu apyo didha didhu didhi chukavya chukavyu chukavyo chukavi chukvya mokalya mokalyu mokali aapi_didha api_didha aapi_didho didho",
    "CAME": "મળ્યા મળ્યું મળ્યો મળી આવ્યા આવ્યું આવ્યો આવી આવી_ગયા મળી_ગયા | malya malyu malyo mali aavya aavyu aavyo aavi avya avyu avyo aavi_gaya mali_gaya",
    "FILLED": "ભર્યા ભર્યું ભર્યો ભરી ભરી_દીધું ભરાવ્યું ભરાવ્યા | bharavyu bharavya bharya bharyu bharyo bhari bhari_didhu",
    "SPENT": "ખર્ચ ખર્ચ્યા ખર્ચ્યું ખર્ચો ખર્ચા ખર્ચાયા | kharch kharcho kharcha kharchya kharchyu",
    "BACK": "પાછા પાછું પાછો પાછી પરત રિટર્ન | pacha pachha pachu pachhu pacho pachho pachi pachhi parat return",
    "DEPOSIT": "જમા મૂક્યા મૂકી નાખ્યા નાંખ્યા | jama mukya mukyaa nakhya",
    "WITHDREW": "ઉપાડ્યા ઉપાડી કાઢ્યા | upadya upadi kadhya",
    "NOT": "નથી નહીં નહિ ન નહોતા નહોતું નહોતી નહોતો ના_પાડી | nathi nahi nahin nai n nahota nahotu",
    "PLAN": "આપવાના આપવાનું આપવાની લેવાના લેવાનું લેવાની વેચવાના વેચવાનું વેચવાની ખરીદવાના ખરીદવાનું ખરીદવાની આપશે આપીશ લેશે લઈશ વેચીશ ખરીદીશ આવશે "
            "મળશે જોઈએ માંગ્યા માંગ્યું માંગ્યો માંગી હતા કદાચ ઓર્ડર | aapvana aapvanu apvana apvanu mangya mangyu mangyo mangi levana levanu vechvana vechvanu kharidvana aapshe apshe aapish leshe laish vechish "
            "kharidish aavshe avshe malshe joie joiye hata kadach order",
    "OFF": "ડિસ્કાઉન્ટ છૂટ વટાવ એડવાન્સ | discount chhut vatav advance",
    "GONE": "તૂટી તૂટ્યા બગડી બગડ્યા ખોવાઈ ચોરી | tuti tutya bagdi bagdya khovai chori",
    # endings and little words
    "TO": "ને | ne", "BY": "એ | e", "FROM": "પાસેથી પાસે_થી તરફથી થી | pasethi pase_thi pasthi paase_thi taraf_thi tarafthi thi",
    "OF": "નો ની નું ના નાં | no ni nu na", "IN": "માં | ma maa", "OUTOF": "માંથી | mathi maathi ma_thi", "AND": "અને તથા + & | ane tatha and",
    "RATE": "ભાવે ભાવ ભાવથી લેખે દરે દર કિંમત રેટ એકના @ | ekna bhave bhav bhaave bhaav lekhe dare kimat rate price at",
    "TOTAL": "કુલ ટોટલ બધા_મળીને | kul total", "CASH": "રોકડા રોકડ રોકડેથી રોકડું રોકડી કેશ | rokda rokad roka rokdethi kesh cash",
    "CREDIT": "પૈસા_આપવાના_બાકી_છે પૈસા_આપવાના_બાકી પૈસા_પછી_આપીશું પૈસા_આવતા_મહિને_આપશે આવતા_મહિને_આપશે પૈસા_પછી_આપશે પૈસા_પછી_આપીશ પછી_આપશે પૈસા_બાકી_છે ઉધાર ઉધારે ઉધારી બાકી પૈસા_પછી પૈસા_બાકી | paisa_aapvana_baki_chhe paisa_aapvana_baki paisa_pachi_aapishu paisa_pachhi_aapishu paisa_aavta_mahine_aapshe aavta_mahine_aapshe paisa_pachhi_aapshe paisa_pachi_aapshe pachhi_aapshe pachi_aapshe paisa_baki_che paisa_pachhi paisa_pachi paisa_baki udhar udhaar udhare udhari baki baaki credit",
    "BANK": "બેંક બેન્ક ઓનલાઇન ઓનલાઈન યુપીઆઈ યુ.પી.આઈ ચેક ચેકથી ગૂગલપે ગૂગલ_પે ફોનપે ફોન_પે પેટીએમ એટીએમ | bank bankthi benkthi online onlain upi cheque chek chekthi gpay phonepe paytm atm",
    "FILL": "ન_ફાવ્યા ન_ફાવ્યું ન_ગમ્યા ન_ગમ્યું ન_ગમી બગડેલા_હતા બગડેલું_હતું બગડેલી_હતી ખરાબ_હતા ખરાબ_હતું ખરાબ_હતી જૂના મેં અમે છે છું મને અમને આપણે આપણને માલના_પૈસા રૂપિયા રૂપિયાના રૂ રૂ. રોકાણ ભાઈ બેન સાથે જરા મહેરબાની_કરીને પ્લીઝ મારો મારી મારું મારા અમારો અમારી અમારું અમારા આપણો આપણી આપણું "
            "પૈસા દરેક બરાબર હોં આપણી_પાસેથી આપણી_પાસે_થી | na_favya na_gamya na_gamyu bagdela_hata bagadela_hata kharab_hata kharab_hatu kharab_hati juna aapni_pasethi aapni_pase_thi barabar aapni aapne aapnu me ame chhe che chhu amne aapnne aapanne aapanane malana_paisa malna_paisa mal_na_paisa apne rupiya rupiyana rs mara maro mari maru amaro amari amaru please paisa darek sathe bhai ben",
    "TODAY": "આજે આજ આજનું આજનો આજની આજના આજે_સવારે આજે_સાંજે | aaje_savare aaje_sanje aaje aaj aajnu aajno aajni aajna today", "PCT": "% ટકા | taka",
    "GST": "gst જીએસટી જી.એસ.ટી | gst",
    # lists, changes
    "SALE": "વેચાણ વેચાણો | vechan sale sales", "PURCHASE": "ખરીદી ખરીદીઓ ખરીદ | kharidi kharid purchase purchases",
    "PAYMENT": "ચૂકવણી પેમેન્ટ ચુકવણું | chukavani payment payments", "TRANSFER": "ટ્રાન્સફર | transfer",
    "LAST": "છેલ્લું છેલ્લા છેલ્લી છેલ્લો | chhellu chhella chhelli chhello chellu chella chelli chello last",
    "CANCEL": "રદ કેન્સલ ડિલીટ કાઢી_નાખો કાઢી_નાંખો કાઢી_નાખ હટાવો દૂર | radd rad cancel delete kadhi_nakho hatavo",
    "DO": "કરો કર કરી_દો કરી_નાખો કરવું | karo kar kari_do kari_nakho", "DID": "કર્યા કર્યું કર્યો કરી કરાવ્યા કરાવ્યું | karya karyu karyo kari karavya karavyu",
    "CHANGE": "બદલો સુધારો બદલીને | badlo sudharo change", "ADD": "ઉમેરો ઉમેર ઉમેરવી એડ બનાવો ખોલી_આપો | umero umer add banavo",
    "QTY": "જથ્થો સંખ્યા નંગસંખ્યા | jaththo jattho jatho sankhya qty quantity", "AMOUNT": "રકમ | rakam amount", "NO": "નંબર નં | nambar number",
    "BUYPRICE": "ખરીદ_ભાવ ખરીદ_કિંમત ખરીદી_ભાવ | kharid_bhav kharid_kimat", "SELLPRICE": "વેચાણ_ભાવ વેચાણ_કિંમત | vechan_bhav vechan_kimat",
    "NAME": "નામ | naam name", "PHONE": "ફોન_નંબર મોબાઇલ_નંબર મોબાઈલ_નંબર | phone_nambar phone_number mobile_nambar mobile_number",
    "NEW": "નવી નવો નવું નવા | navi navo navu nava new", "THING": "વસ્તુ આઇટમ આઈટમ પ્રોડક્ટ | vastu item",
    "CUSTOMER": "ગ્રાહક ઘરાક | grahak gharak customer", "SUPPLIER": "વેપારી સપ્લાયર | vepari supplier",
    # asking
    "PROFIT": "નફો નફા પ્રોફિટ | nafo nafa profit", "PROFITLOSS": "નફો_નુકસાન નફા_નુકસાન નફા_નુકસાની નફો_કે_નુકસાન | nafo_nuksan nafa_nuksan",
    "STOCK": "સ્ટોક માલ જથ્થામાં | stock maal", "LOW": "ઓછો ઓછું ખૂટતો ઓછા | ochho ochhu ocho khutto low", "REPORT": "રિપોર્ટ અહેવાલ યાદી લિસ્ટ | report yadi list",
    "SHEET": "સરવૈયું સરવૈયા પાકું_સરવૈયું બેલેન્સ_શીટ બેલેન્સશીટ | sarvaiyu paku_sarvaiyu balance_sheet", "TRIAL": "કાચું_સરવૈયું ટ્રાયલ_બેલેન્સ | kachu_sarvaiyu trial_balance",
    "CASHBOOK": "રોકડમેળ કેશબુક કેશ_બુક | rokadmel cash_book", "BANKBOOK": "બેંક_બુક બેંકબુક | bank_book", "DAYBOOK": "રોજમેળ ડે_બુક | rojmel day_book",
    "DUES": "ઉઘરાણી લેણા લેણું | ugharani lena_nikalta", "OVERDUE": "મુદત_વીતી મુદતવીતી ઓવરડ્યુ | mudat_viti overdue",
    "WHO": "કોણે કોની કોણ કોના | kone koni kona", "PLACE": "પાસે હાથમાં | pase hathma",
    "ACCOUNT": "ખાતું ખાતાવહી ખાતાં ખાતા | khatu khata khatavahi ledger", "HISAB": "હિસાબ | hisab hisaab",
    "BOOKS": "ચોપડા ચોપડો હિસાબો | chopda chopdo books", "ASK": "કેટલો કેટલી કેટલું કેટલા | ketlo ketli ketlu ketla", "SHOW": "બતાવો બતાવ જુઓ આપો જણાવો કહો | batavo batav aapo apo janavo kaho show",
    "EXPORT": "એક્સપોર્ટ ડાઉનલોડ | export download", "EXCEL": "એક્સેલ એક્સેલમાં | excel xlsx", "CSV": "સીએસવી csv | csv", "ALL": "બધું બધા બધો બધી | badhu badha badho badhi",
    "EXPENSES": "ખર્ચાઓ ખર્ચાની | expenses expense", "PEOPLE": "ગ્રાહકો વેપારીઓ | grahako vepario customers suppliers",
    "THIS": "આ ચાલુ | aa chalu this", "PAST": "ગયા ગત ગયું ગઈ | gaya gat gayu", "MONTH": "મહિને મહિના મહિનો મહિનાનો | mahine mahina mahino", "WEEK": "અઠવાડિયે અઠવાડિયું અઠવાડિયા | athvadiye athvadiyu athvadiya",
    "YEAR": "વર્ષે વર્ષ વરસે વરસ | varshe varsh varas", "UNTIL": "સુધી સુધીના | sudhi", "CLOSE": "બંધ લોક | bandh lock", "OPEN": "ખોલો ચાલુ_કરો | kholo",
    # money that is no sale and no payment
    "LOAN": "લોન | loan", "HOME": "ઘર ઘરખર્ચ ઘરે | ghar gharkharch", "FOR": "માટે | mate maate", "SHOP": "દુકાન ધંધા ધંધો દુકાને | dukan dhandha",
    "OPENING": "શરૂઆતની શરૂઆતનું શરૂઆતના શરૂઆત ઓપનિંગ | sharuatni sharuatnu sharuat opening", "BALANCE": "બેલેન્સ સિલક | balance silak",
    "INTEREST": "વ્યાજ | vyaj", "COMMISSION": "કમિશન દલાલી | commission dalali",
    # the team
    "USER": "યુઝર યુઝરનેમ સ્ટાફ_મેમ્બર | user", "AS": "તરીકે | tarike", "PASSWORD": "પાસવર્ડ | password", "RESET": "રીસેટ રિસેટ ભૂલી_ગયા ભૂલી_ગયો ભૂલી_ગઈ | reset bhuli_gaya bhuli_gayo",
    "ROLE": "રોલ હોદ્દો | role", "SEE": "જોવા જોઈ જોવાની | jova joi jovani", "ENTER": "નાખવા ઉમેરવા ઉમેરી નાખી લખવા લખી | nakhva umerva umeri lakhva lakhi",
    "EDIT": "બદલવા સુધારવા બદલી સુધારી | badalva badlva sudharva badli", "LET": "દો દેવા મંજૂરી_આપો | do deva", "CAN": "શકે | shake shake_chhe", "WHICH": "જે | je",
    "COLUMN": "કોલમ ખાનું | column", "HELP": "મદદ હેલ્પ | madad help", "UNDO": "અનડુ | undo"}
_UNITS = {"bag": "બોરી ગુણી બેગ થેલી થેલા | bori bag bags guni", "kg": "કિલો કિગ્રા કિ.ગ્રા કેજી કિલોગ્રામ | kilo kg kgs", "pcs": "નંગ પીસ | nang pcs pc piece pieces nos",
          "box": "બોક્સ ખોખું ખોખા ખોખાં પેટી | box boxes khokha khokhu peti", "packet": "પેકેટ પડીકું પડીકા | packet packets", "litre": "લિટર લીટર | litre litres liter",
          "dozen": "ડઝન | dozen", "carton": "કાર્ટન કાર્ટૂન | carton cartons"}
_SPEND = {"rent": "ભાડું ભાડા ભાડુ દુકાન_ભાડું દુકાનનું_ભાડું | dukan_nu_bhadu bhadu bhada rent", "transport": "ટેમ્પો_ભાડું ગાડી_ભાડું ટેમ્પો ટ્રાન્સપોર્ટ ડ્રાઇવર ડ્રાઈવર | tempo_bhadu tempo transport driver",
          "electricity": "લાઇટ_બિલ લાઈટ_બિલ લાઇટબિલ વીજળી વીજળી_બિલ વીજળીનું_બિલ લાઇટનું_બિલ લાઈટનું_બિલ | light_bill light_nu_bill vijli_bill vijli vijli_nu_bill",
          "salary": "પગાર પગારના | pagar salary", "fuel": "પેટ્રોલ ડીઝલ | petrol diesel", "tea": "ચા ચા_નાસ્તો ચાનાસ્તો નાસ્તો | cha chaa cha_nasto nasto tea",
          "repairs": "રિપેરિંગ રિપેર રીપેરીંગ સમારકામ | repairing repair samarkam", "internet": "ઇન્ટરનેટ ઇન્ટરનેટ_બિલ | internet internet_bill",
          "phone": "ફોન ફોન_બિલ ફોનનું_બિલ મોબાઇલ_બિલ મોબાઇલ મોબાઈલ | phone phone_bill mobile mobile_bill", "water": "પાણી પાણીનું_બિલ | pani paani", "cleaning": "સફાઈ | safai",
          "packing": "પેકિંગ | packing"}
# goods: what the shop may have written in English → how it is said
_GOODS = {"rice|chawal|chokha": "ચોખા રાઇસ રાઈસ | chokha chawal", "sugar|khand|cheeni": "ખાંડ સુગર | khand", "tea|chai patti|chai|cha": "ચા ચાની ચાય_પત્તી ચા_પત્તી | cha chaa",
          "soap|sabun|sabu": "સાબુ સોપ | sabu", "biscuits|biscuit": "બિસ્કિટ બિસ્કીટ બિસ્કુટ | biscuit biskit", "wheat flour|atta|flour": "ઘઉંનો_લોટ ઘઉંનાં_લોટ લોટ આટો | ghau_no_lot ghauno_lot lot",
          "wheat|gehu|gehun|ghau": "ઘઉં | ghau ghaun", "cooking oil|oil|tel": "તેલ ખાદ્ય_તેલ ખાવાનું_તેલ રસોઈનું_તેલ | tel khavanu_tel", "toor dal|tuver dal|dal": "તુવેર_દાળ તુવેરદાળ તુવેરની_દાળ દાળ | tuver_dal tuverdal",
          "salt|namak|mithu": "મીઠું | mithu", "milk|doodh|dudh": "દૂધ | dudh", "ghee|ghi": "ઘી | ghee", "jaggery|gol|gud": "ગોળ | gol", "potato|potatoes|aloo|bataka": "બટાકા બટેટા | bataka bateta",
          "onion|onions|pyaz|dungli": "ડુંગળી | dungli kanda", "gram flour|besan": "બેસન ચણાનો_લોટ | besan", "groundnut oil|moongfali tel|sing tel": "સીંગતેલ સિંગતેલ | singtel", "notebook|notebooks|copy": "નોટબુક | notebook copies notbuk notbook",
          "pen|pens": "પેન | pen",
          "cement": "સિમેન્ટ | siment", "paint|rang": "પેઇન્ટ પેઈન્ટ | peint", "wire|wires": "વાયર | vayar", "led bulb|led bulbs|bulb": "એલઇડી_બલ્બ એલઈડી_બલ્બ બલ્બ | elaidi_balb balb",
          "moong|mung": "મગ | mag", "chilli powder|mirchi powder|lal mirch": "મરચું_પાવડર મરચું લાલ_મરચું | marchu_pavadar marchu", "turmeric|haldi": "હળદર | haldar haladar",
          "cumin|jeera": "જીરું જીરુ | jiru", "cotton cloth|cloth|kapda": "કાપડ | kapad", "candle|candles|mombatti": "મીણબત્તી | minbatti minabatti", "broom|brooms|jhadu": "સાવરણી ઝાડુ | savarni savarani zadu"}
_GOODS["gram flour|besan"] += " chanano_lot chana_no_lot"
_NUMBERS = dict(zip("શૂન્ય એક બે ત્રણ ચાર પાંચ છ સાત આઠ નવ દસ અગિયાર બાર તેર ચૌદ પંદર સોળ સત્તર અઢાર ઓગણીસ વીસ".split(), range(21)))
_NUMBERS.update(zip("ek be tran char panch chha sat aath nav das agiyar bar ter chaud pandar sol sattar adhar ognis vis".split(), range(1, 21)))
_NUMBERS.update({"પચીસ": 25, "પચ્ચીસ": 25, "ત્રીસ": 30, "ચાલીસ": 40, "પચાસ": 50, "સાઠ": 60, "સિત્તેર": 70, "એંસી": 80, "નેવું": 90, "દોઢ": 1.5, "અઢી": 2.5,
                 "pachis": 25, "tris": 30, "chalis": 40, "pachas": 50, "dodh": 1.5, "adhi": 2.5})
_SCALES = {"સો": 100, "હજાર": 1000, "લાખ": 100000, "કરોડ": 10000000, "so": 100, "hajar": 1000, "lakh": 100000}
_ENGLISH_DAYS = {"monday": "સોમવારે સોમવાર સોમવારના | somvare somvar", "tuesday": "મંગળવારે મંગળવાર | mangalvare mangalvar", "wednesday": "બુધવારે બુધવાર | budhvare budhvar",
                 "thursday": "ગુરુવારે ગુરુવાર ગુરૂવારે | guruvare guruvar", "friday": "શુક્રવારે શુક્રવાર | shukravare shukravar", "saturday": "શનિવારે શનિવાર | shanivare shanivar",
                 "sunday": "રવિવારે રવિવાર | ravivare ravivar", "yesterday": "ગઈકાલે ગઇકાલે ગઈકાલ ગઈ_કાલે કાલે ગઈકાલનું ગઈકાલનો ગઈકાલના ગઈકાલની | gaikale gai_kale gaikal kale yesterday",
                 "jan": "જાન્યુઆરી જાન્યુઆરીએ | january", "feb": "ફેબ્રુઆરી ફેબ્રુઆરીએ | february", "mar": "માર્ચ માર્ચે | march", "apr": "એપ્રિલ એપ્રિલે | april",
                 "may": "મે | may", "jun": "જૂન જૂને | june", "jul": "જુલાઈ જુલાઇ | july", "aug": "ઓગસ્ટ ઓગસ્ટે ઑગસ્ટ | august", "sep": "સપ્ટેમ્બર સપ્ટેમ્બરે | september",
                 "oct": "ઓક્ટોબર ઓક્ટોબરે ઑક્ટોબર | october", "nov": "નવેમ્બર નવેમ્બરે | november", "dec": "ડિસેમ્બર ડિસેમ્બરે | december"}
_ROLE_WORDS = {"accountant": "એકાઉન્ટન્ટ હિસાબનીશ", "sales staff": "સેલ્સ_સ્ટાફ સેલ્સસ્ટાફ સેલ્સમેન", "store keeper": "સ્ટોર_કીપર સ્ટોરકીપર", "cashier": "કેશિયર"}
# only words that Hindi and English do not have: one of these says that English letters are Gujarati
_ONLY_GUJARATI = re.compile(
    r"\b(?:mala?na paisa|pahonchady[aou]|mangavel[aiou]|aavine|moklavy[aou]|moklavi|lekhe|aapshe|aapisho?|chukvi|patavy[aou]|upady[aou]|bharavy[aou]|utary[aou]|tyathi|tyanthi|vechy[auo]+|vechi|vechan|kharidy[auo]|aapy[auo]|apy[auo]|aapi didha|didh[aui]|lidh[auoi]|maly[auo]|\d\s+(?:rupiya\s+|rs\s+)?a?avy[auo]|jama kary[auo]|bhary[auo]|chukav\w+|chukvya|mokaly[auo]|"
    r"pase ?thi|paase thi|taraf ?thi|nafo|chhe|chhell[auio]|chell[auio]|gai ?kale?|ketl[auio]|chokha ?n[oaiu]|upady[ao]|umero|badlo|batavo|kadhi nakho|"
    r"aapvan[aui]|apvan[aui]|levana|lai gay[auoi]|aapi|bharavy[auo]|n[aiou] \d[\d,]* aavy[auo]|mahin[ao] ?n[oaiu]|aa mahin[aeo]|aajn[oaiu]|sarvaiyu|rojmel|ugharani|athvadiy[aeu]|kone paisa|tarike|kharchya|nathi|madad karo)\b", re.I)


@functools.lru_cache(20000)
def norm(w):
    """One spelling for what people write in several ways (ઇ/ઈ, ુ/ૂ, a last ં, joiners)."""
    w = re.sub(r"[​-‍﻿]", "", w.lower())
    for a, b in (("ઈ", "ઇ"), ("ઊ", "ઉ"), ("ી", "િ"), ("ૂ", "ુ"), ("ન્ક", "ંક"), ("ઑ", "ઓ"), ("ૉ", "ો")):
        w = w.replace(a, b)
    return re.sub("ં$", "", w)


def _table(source):
    out = {}
    for code, forms in source.items():
        for f in forms.replace("|", " ").split():
            out.setdefault(" ".join(norm(x) for x in f.split("_")), code)
    return out


_LEX, _UNIT, _EXP, _GOOD, _WHEN = _table(_WORDS), _table(_UNITS), _table(_SPEND), _table(_GOODS), _table(_ENGLISH_DAYS)
_ROLES = _table(_ROLE_WORDS)
_NUM, _SCALE = {norm(k): v for k, v in _NUMBERS.items()}, {norm(k): v for k, v in _SCALES.items()}
_GU_ENDS = [("પાસેથી", "FROM"), ("તરફથી", "FROM"), ("માંથી", "OUTOF"), ("ને", "TO"), ("એ", "BY"), ("ે", "BY"), ("થી", "FROM"), ("નો", "OF"), ("ની", "OF"),
            ("નું", "OF"), ("નાં", "OF"), ("ના", "OF"), ("માં", "IN")]
_EN_ENDS = [("pasethi", "FROM"), ("mathi", "OUTOF"), ("ne", "TO"), ("e", "BY"), ("no", "OF"), ("ni", "OF"), ("nu", "OF"), ("na", "OF"), ("ma", "IN")]
# names where a "ને" at the end may as well be the name and "એ": મોહને = Mohan gave, or given to "Moh"?
_N_NAMES = set("મોહ રત નવી નવિ ચેત જતિ જતી નીતિ નિતિ કિશ કેત રોહ પવ કિર મદ અમ હસ સલમા ઇમરા ઇરફા વિપિ બિપિ સચિ સચી અશ્વિ અશ્વિની પ્રવી ગગ અર્જુ હર્ષદ".split())

TEXT = {  # what we answer: (ગુજરાતી, in English letters)
    "side": ("{0}: ખરીદ્યું કે વેચ્યું?", "{0}: Kharidyu ke vechyu?"),
    "paid": ("પૈસા તેમણે તમને આપ્યા કે તમે તેમને?", "Paisa temne tamne aapya ke tame temne?"),
    "unread": ("આ સમજાયું નહીં, કંઈ સેવ થયું નથી. આ રીતે લખો: \"રમેશને 5 બોરી ચોખા 1200 ના ભાવે વેચ્યા\".",
               "Aa samjayu nahi, kai save thayu nathi. Aa rite lakho: \"ramesh ne 5 bori chokha 1200 na bhave vechya\"."),
    "way": ("પૈસા કોણે આપ્યા એ સ્પષ્ટ નથી. આ રીતે લખો: \"રમેશ પાસેથી 2000 મળ્યા\" અથવા \"રમેશને 2000 આપ્યા\".",
            "Paisa kone aapya e spasht nathi. Aa rite lakho: \"ramesh pase thi 2000 malya\" athva \"ramesh ne 2000 aapya\"."),
    "not": ("જે થયું નથી, ડિસ્કાઉન્ટ, એડવાન્સ કે હજી બાકી કામની એન્ટ્રી થતી નથી. જે થયું હોય તે જ લખો.",
            "Je thayu nathi, discount, advance ke haji baki kaam ni entry thati nathi. Je thayu hoy te j lakho."),
    "total": ("કુલ રકમ નહીં, એક નંગ/બોરી/કિલોનો ભાવ લખો: \"રમેશને 5 બોરી ચોખા 1200 ના ભાવે વેચ્યા\".",
              "Kul rakam nahi, ek nang/bori/kilo no bhav lakho: \"ramesh ne 5 bori chokha 1200 na bhave vechya\"."),
    "date": ("તારીખ બરાબર નથી (આવતી તારીખ ચાલતી નથી). આ રીતે લખો: \"12 ડિસેમ્બરે\" અથવા \"12/12/2026\".",
             "Tarikh barabar nathi (aavti tarikh chalti nathi). Aa rite lakho: \"12 december\" athva \"12/12/2026\"."),
    "gone": ("તૂટેલા, બગડેલા કે ખોવાયેલા માલ માટે સ્ટોક સુધારો: \"ચોખાનો સ્ટોક 25 કરો\".",
             "Tutela, bagdela ke khovayela maal mate stock sudharo: \"chokha no stock 25 karo\"."),
    "which": ("કઈ વસ્તુ: {}? આખું નામ લખો.", "Kai vastu: {}? Aakhu naam lakho."),
    "one": ("એક સાથે એક જ એન્ટ્રી લખો, બીજી તેના પછી. જેમ કે: \"રમેશને 5 બોરી ચોખા 1200 ના ભાવે વેચ્યા\".",
            "Ek sathe ek j entry lakho, biji tena pachhi. Jem ke: \"ramesh ne 5 bori chokha 1200 na bhave vechya\"."),
    "undo": ("છેલ્લી એન્ટ્રી રદ કરવા લખો: \"છેલ્લું વેચાણ રદ કરો\".", "Chhelli entry radd karva lakho: \"chhellu vechan radd karo\".")}
EXAMPLES = [  # (permission, sentences): each one works as it is. The books put the shop's own names in
    ("sale.add", ["રમેશને 5 બોરી ચોખા 1200 ના ભાવે રોકડા વેચ્યા", "ramesh ne 2 bori chokha 1200 ma udhar vechya"]), ("purchase.add", ["કુમાર પાસેથી 10 બોરી ચોખા 1000 ના ભાવે ઉધાર ખરીદ્યા"]),
    ("payment.add", ["રમેશ પાસેથી 2000 મળ્યા", "કુમારને 5000 બેંકથી આપ્યા"]), ("expense.add", ["લાઇટ બિલ 1340 ભર્યું", "ભાડું 8000 આપ્યું"]),
    ("reports.view", ["આ મહિનાનો નફો", "કોણે પૈસા આપવાના છે", "સરવૈયું"]), ("items.view", ["સ્ટોક"]), ("transfer.add", ["બેંકમાં 5000 જમા કર્યા"]),
    ("sale.edit", ["છેલ્લું વેચાણ રદ કરો"]), ("parties.edit", ["નવો ગ્રાહક હેતલ ઉમેરો"])]


def is_it(text):
    return bool(SCRIPT.search(text) or _ONLY_GUJARATI.search(text))


def say(key, text, *more):
    """Our answer in the letters the person used."""
    return TEXT[key][0 if SCRIPT.search(text) else 1].format(*more)


# ── names: રમેશ is Ramesh ────────────────────────────────────────────────────────────────────────────────────
_CONS = dict(zip("કખગઘઙચછજઝઞટઠડઢણતથદધનપફબભમયરલવશષસહળ", "k k g g n c c j j n t t t t n t t t t n p f b b m y r l v s s s h l".split()))
_VOW = {"અ": "a", "આ": "a", "ઇ": "i", "ઈ": "i", "ઉ": "u", "ઊ": "u", "ઋ": "ri", "એ": "i", "ઐ": "a", "ઓ": "u", "ઔ": "a", "ઑ": "u", "ઍ": "i",
        "ા": "a", "િ": "i", "ી": "i", "ુ": "u", "ૂ": "u", "ૃ": "ri", "ે": "i", "ૈ": "a", "ો": "u", "ૌ": "a", "ૉ": "u", "ૅ": "i"}


@functools.lru_cache(20000)
def _sound_gu(w):
    out = ""
    for i, c in enumerate(w):
        if c in _CONS:
            out += _CONS[c] + ("a" if i + 1 < len(w) and (w[i + 1] in _CONS or w[i + 1] == "ં") else "")
        elif c in _VOW:
            out += _VOW[c]
        elif c == "ં":
            out += "n"
        elif c != "્":
            return None
    return re.sub(r"([^aiu])\1", r"\1", out)  # ક્ક is one sound; the two i of હરિએ are not


@functools.lru_cache(20000)
def _sound_en(w):
    w = re.sub(r"c(?=[eiy])", "s", re.sub(r"[^a-z]", "", w.lower()))
    for a, b in (("wh", "h"), ("ph", "f"), ("chh", "c"), ("ch", "c"), ("sh", "s"), ("ksh", "ks"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("gh", "g"), ("kh", "k"), ("jh", "j"), ("ck", "k"),
                 ("q", "k"), ("x", "ks"), ("w", "v"), ("z", "j"), ("ee", "i"), ("oo", "u"), ("ai", "a"), ("au", "a"), ("aa", "a")):
        w = w.replace(a, b)
    return re.sub(r"(.)\1", r"\1", re.sub(r"(?<!a)y$", "i", w).replace("d", "t").replace("e", "i").replace("o", "u"))


@functools.lru_cache(20000)
def _bones(s):
    return re.sub("n(?=[pb])", "m", re.sub(r"[aiu]|(?<=.)y", "", s))  # two n of નવીનન stay two: that is not Navin


_BUSINESS = {norm(g): e for g, e in (x.split("=") for x in "ન્યુ=new ન્યૂ=new એજન્સી=agency એજન્સીઝ=agencies એન્ટરપ્રાઇઝ=enterprise એન્ટરપ્રાઈઝ=enterprise મેડિકલ=medical કંપની=company".split())}


def _same_word(gu, en):
    """Does this Gujarati word sound like this English one? (score 0 when not)"""
    if _BUSINESS.get(norm(gu)) == en.lower():
        return 1
    g, e = _sound_gu(gu), _sound_en(en)
    if not g or not e or _bones(g) != _bones(e) or not _bones(g):
        return 0
    silent = en.lower().endswith("e") and g[-1] not in "aiu"  # Wholesale
    if not silent and (g[-1] if g[-1] in "aiu" else "") != (e[-1] if e[-1] in "aiu" else ""):
        return 0  # રમેશે is not Ramesh: it has an ending
    return difflib.SequenceMatcher(None, g, e).ratio()


@functools.lru_cache(20000)
def _parts(name):
    return re.findall(r"[^\s.&-]+", name)


def _same_name(words, name):
    parts = _parts(name)
    if len(parts) != len(words):
        return 0
    if [norm(w) for w in words] == [norm(p) for p in parts]:
        return 2
    if not any(SCRIPT.search(w) for w in words) and all(SCRIPT.search(p) for p in parts):
        words, parts = parts, words  # "sanjay" typed, સંજય in the books
    if not all(SCRIPT.search(w) for w in words):
        return 0
    vowel = lambda s: (re.search(r"[aiu]", s or "") or [""])[0]  # noqa: E731
    first = _same_word(words[0], parts[0])
    if first < 1 and vowel(_sound_gu(words[0])) != vowel(_sound_en(parts[0])):
        return 0  # ગોટા is not Gita
    # every word in full: "ટ્રેડર્સન" (a half cut ending) is not Traders
    return first if first >= .6 and all(_same_word(w, p) for w, p in zip(words[1:], parts[1:])) else 0


def _best(words, names):
    """The known name these words are, or None. Two that sound the same: none (the card then says it is new)."""
    score = sorted(((_same_name(words, n), n) for n in names), reverse=True)
    if not score or not score[0][0] or len(score) > 1 and score[0][0] < 2 and score[0][0] - score[1][0] < .05:
        return None
    return score[0][1]


# ── words → tokens ───────────────────────────────────────────────────────────────────────────────────────────
class Ask(Exception):
    """Something to ask back (a key of TEXT, and what goes in it)."""


def _splits(word):
    """(base, ending): the word itself first, then without each ending it may have."""
    out = [(word, None)]
    for end, code in (_GU_ENDS if SCRIPT.search(word) else _EN_ENDS):
        base = word[:-len(end)]
        if word.endswith(end) and len(base) > (0 if end != "e" else 2):
            if end == "ે" and base[-1] not in _CONS or end == "એ" and base[-1] in _CONS:
                continue
            out.append((base, code))
    return out


def _known(chunk, items, parties):
    """("P" | "I", name, ending) for words that name a person or an item of the shop."""
    found = []
    for base, end in _splits(chunk[-1]):
        words = chunk[:-1] + [base]
        who, what = _best(words, parties), _best(words, items)
        if who or what:
            found.append(("P" if who else "I", who or what, end))
        elif re.search("(?:ભાઈ|ભાઇ|બેન|બહેન|bhai|ben)$", base) and len(base) > 4:  # રમેશભાઈને
            who = _best(chunk[:-1] + [re.sub("(?:ભાઈ|ભાઇ|બેન|બહેન|bhai|ben)$", "", base)], parties)
            if who:
                found.append(("P", who, end))
    if not found:
        return None
    if len({f[2] for f in found} & {"TO", "BY"}) > 1:
        raise Ask("way")  # મોહને, with a Mohan and a Moh in the books
    exact = next((f for f in found if f[2] is None), None)
    cut = next((f for f in found if f[2] == "BY"), None)
    return cut if cut and chunk[-1].endswith(("ે", "એ")) and (not exact or exact[1] == cut[1]) else exact or found[0]


def is_a_word(name):
    """A verb or a small word of the sentence, and no name: આપ્યા, pachha."""
    return norm(name) in _LEX and _LEX[norm(name)] not in ("FILL",)


def spent_on(text):
    """The kinds of expense a sentence names (ચાનો ખરચો → tea)."""
    words = [b for w in re.findall(r"[^\s,.;:!?()]+", text) for b, _ in _splits(w)]
    return {_EXP[norm(w)] for w in words if norm(w) in _EXP}


def known_party(name, parties):
    """The shop's own spelling of a person's name (કિરણભાઈ → Kiran), or None."""
    words = [norm(w) for w in name.split()]
    try:
        found = words and _known(words, (), parties)
    except Ask:
        return None
    return found[1] if found else None


def _good(words, items):
    """The item of the shop that ચોખા means (Rice), or None. Several: ask."""
    key = " ".join(norm(w) for w in words)
    if key not in _GOOD:
        return None
    names = _GOOD[key].split("|")
    for n in names:
        hit = [i for i in items if i.lower() == n]
        if hit:
            return hit[0]
    hit = [i for i in items if any(re.search(r"\b" + re.escape(n) + r"\b", i.lower()) for n in names)]
    if len(hit) > 1:
        raise Ask("which", " / ".join(hit[:4]))
    return hit[0] if hit else None


def _tokens(text, items, parties, roles):
    """The sentence as [(kind, value, as typed)]. Kinds: N number, P person, I item, U unit, X kind of expense, ? unknown, or a key of _WORDS."""
    text = re.sub(r"₹|/-", " ", text)
    text = re.sub(r"(\d)\s*%", r"\1 % ", text)
    text = re.sub(r"([^\s\d.,+-])(\d)", r"\1 \2", re.sub(r"(\d)([^\s\d.,%/-])", r"\1 \2", text))
    words = []
    for w in text.split():
        comma = w.endswith((",", ";")) and not re.fullmatch(r"[,;]+", w)
        if w not in ("+", "&", "@", "%"):
            w = w.strip("\"'“”‘’()[]:;,!?।|=-") if norm(w.strip(",:;!?")) not in _LEX else w.strip(",:;!?")
            w = w.rstrip(".") if norm(w) not in _LEX else w
        if w:
            words.append(w)
        if comma:
            words.append("&")
    out, i, n = [], 0, len(words)
    add = lambda kind, value, raw, end=None: out.extend([(kind, value, raw)] + ([(end, None, "+")] if end else []))  # noqa: E731
    while i < n:
        for size in range(min(5, n - i), 0, -1):
            chunk = words[i:i + size]
            raw, key = " ".join(chunk), " ".join(norm(w) for w in chunk)
            if size == 1 and re.fullmatch(r"\+?\d[\d,]*(?:\.\d+)?", raw):
                add("N", float(raw.replace(",", "").lstrip("+")), raw)
                break
            if any(re.fullmatch(r"\+?[\d,.]+", w) or w == "&" for w in chunk) and size > 1:
                continue
            role = next((r for r in roles if r.lower() == raw.lower()), None)
            if role:
                add("R", role.lower(), raw)
                break
            names = _known(chunk, items, parties) if size > 1 or key not in _LEX or any(norm(x) == key for x in list(items) + list(parties)) else None
            if names and not (size == 1 and key in _UNIT):
                add(names[0], names[1], raw, names[2])
                break
            hit = False
            for base, end in _splits(chunk[-1]):
                b = chunk[:-1] + [base]
                k = " ".join(norm(w) for w in b)
                good = _good(b, items)
                r = _ROLES.get(k)
                if good:
                    add("I", good, raw, end)
                elif r and r in [x.lower() for x in roles]:
                    add("R", r, raw, end)
                elif k in _LEX and not (end == "BY" and _LEX[k] in ("OF", "IN", "FILL")):
                    add(_LEX[k], None, raw, end)
                elif k in _UNIT:
                    add("U", _UNIT[k], raw, end)
                elif k in _EXP:
                    add("X", _EXP[k], raw, end)
                elif size == 1 and (k in _NUM or k in _SCALE):
                    add("N" if k in _NUM else "SCALE", _NUM.get(k, _SCALE.get(k)), raw, end)
                elif size == 1 and end is None and any(k.endswith(norm(s)) and k[:-len(norm(s))] in _NUM for s in ("સો",)):  # પાંચસો
                    add("N", _NUM[k[:-len(norm("સો"))]] * 100, "SCALED")
                else:
                    continue
                hit = True
                break
            if hit:
                break
        else:
            size, w = 1, words[i]
            cut = next(((b, e) for b, e in _splits(w)[1:] if e in ("TO", "FROM", "OUTOF", "BY") and len(b) > 1 and (SCRIPT.search(w) or e == "FROM")), (w, None))
            if cut[1] == "TO" and SCRIPT.search(w) and norm(cut[0]) in {norm(x) for x in _N_NAMES}:
                raise Ask("way")
            add("?", cut[0], cut[0], cut[1])
        i += size
    return _join_numbers(out)


def _join_numbers(toks):
    """2 હજાર → 2000, બે હજાર પાંચસો → 2500."""
    out = []
    for i, t in enumerate(toks):
        if t[0] == "SCALE":
            if out and out[-1][0] == "N":
                before = out.pop()
                t = ("N", before[1] * t[1], "SCALED")
            else:
                t = ("N", float(t[1]), "SCALED")
        if t[0] == "N" and t[2] == "SCALED" and out and out[-1][0] == "N" and out[-1][2] == "SCALED" and t[1] < out[-1][1]:
            t = ("N", out.pop()[1] + t[1], "SCALED")
        out.append(t if t[0] != "N" else ("N", float(t[1]), t[2]))
    return out


# ── tokens → an action ───────────────────────────────────────────────────────────────────────────────────────
_TABLES = {"SALE": "sales", "PURCHASE": "purchases", "PAYMENT": "payments", "SPENT": "expenses", "EXPENSES": "expenses", "TRANSFER": "transfers"}
_ENDS = {"TO", "BY", "FROM", "OF", "IN", "OUTOF"}
_PAY = {"CASH": "cash", "BANK": "bank", "CREDIT": "credit"}


class _Said:
    """The tokens, with the names and numbers found by a pattern over their kinds."""
    def __init__(self, toks, drop=()):
        self.toks = [t for t in toks if t[0] not in drop]
        self.kinds = " ".join(t[0] for t in self.toks)

    def match(self, rx):
        """fullmatch over the kinds → the tokens of each named part."""
        m = re.fullmatch(rx, self.kinds)
        if not m:
            return None
        at = lambda pos: len(self.kinds[:pos].split())  # noqa: E731
        return dict({k: self.toks[at(m.start(k)):at(m.end(k))] if v else [] for k, v in m.groupdict().items()}, all=self.toks)


def _raw(toks):
    words = " ".join(t[1] if t[0] in "?PI" else t[2] for t in toks)
    return words if SCRIPT.search(words) or words != words.lower() else words.title()


def _digits(toks):
    return " ".join(t[2] for t in toks)


def _span(kinds, day):
    """What period the words name, in the words of the English rules."""
    if day:
        return None
    for rx, words in ((r"\bTHIS MONTH\b", "this month"), (r"\b(?:PAST|LAST) MONTH\b", "last month"), (r"\bTHIS WEEK\b", "this week"), (r"\b(?:PAST|LAST) WEEK\b", "last week"),
                      (r"\bTHIS YEAR\b", "this year"), (r"\b(?:PAST|LAST) YEAR\b", "last year"), (r"\bYDAY\b", "yesterday"), (r"\bTODAY\b", "today")):
        if re.search(rx, kinds):
            return words
    return ""


def _commands(toks, day, english):
    """Everything that is no new entry: change, cancel, add, export, close, the team."""
    s = _Said(toks, _ENDS | {"FILL", "DO", "DID"})
    asked = any(t[0] in ("DO", "CHANGE", "ADD") for t in toks)
    ref = r"(?P<ref>(?:LAST )?(?:SALE|PURCHASE|PAYMENT|SPENT|EXPENSES|TRANSFER)(?: NO)?(?: N)?)"
    if day or any(t[0] == "NOT" for t in toks) and not any(t[0] == "R" for t in toks):
        m = None
    else:
        m = s.match(ref + " CANCEL") or s.match("CANCEL " + ref)
    if m:
        return dict(_ref(m["ref"]), action="cancel")
    m = asked and not day and s.match(ref + r" (?P<f>(?:QTY|RATE|SELLPRICE|AMOUNT|GST) N(?: U)?(?: PCT)?|CASH|BANK|CREDIT)(?: CHANGE)?")
    if m:
        a = dict(_ref(m["ref"]), action="edit")
        if m["f"][0][0] in _PAY:
            a["paid" if a["table"] in ("sales", "purchases") else "mode"] = _PAY[m["f"][0][0]]
        else:
            a[{"QTY": "qty", "AMOUNT": "amount", "GST": "gst"}.get(m["f"][0][0], "rate")] = m["f"][1][1]
        return a
    if day:
        m = s.match(r"UNTIL (?:BOOKS|HISAB) CLOSE") or s.match(r"(?:BOOKS|HISAB) UNTIL CLOSE")
        return {"action": "lock_books", "date": day} if m else None
    m = s.match(r"(?P<p>(?:PAST|LAST) (?:MONTH|WEEK|YEAR)) UNTIL (?:BOOKS|HISAB) CLOSE")
    if m:
        return english("close books up to " + _span(" ".join(t[0] for t in m["p"]), None))
    if s.match(r"(?:BOOKS|HISAB) OPEN"):
        return {"action": "lock_books", "date": ""}
    m = asked and s.match(r"(?P<i>I) (?P<f>RATE|SELLPRICE|BUYPRICE|STOCK|GST) N(?: U)?(?: PCT)?(?: CHANGE)?")
    if m:
        f = {"BUYPRICE": "buy_price", "STOCK": "stock", "GST": "gst"}.get(m["f"][0][0], "sell_price")
        return {"action": "edit_item", "name": m["i"][0][1], f: next(t[1] for t in s.toks if t[0] == "N")}
    m = asked and s.match(r"(?P<i>[IP]) NAME (?P<n>(?:\?|I|P|X)(?: (?:\?|I|P|X))*)(?: CHANGE)?")
    if m:
        kind = m["i"][0][0]
        return {"action": "edit_item" if kind == "I" else "edit_party", "name": m["i"][0][1], "new_name": " ".join(t[2] for t in m["n"])}
    m = asked and s.match(r"(?P<i>P) (?:PHONE|X NO|X)(?: NO)? (?P<n>N(?: N)*)(?: CHANGE)?")
    if m and all(t[1] == "phone" for t in s.toks if t[0] == "X"):
        return {"action": "edit_party", "name": m["i"][0][1], "phone": _digits(m["n"])}
    verb = any(t[0] == "ADD" for t in toks)
    plain = _Said(s.toks, {"ADD", "NEW", "&"})
    m = verb and plain.match(r"(?:CUSTOMER|SUPPLIER) (?P<n>(?:\?|P)(?: \?)*)(?:(?: AND)?(?: PHONE| X)?(?: NO)? (?P<p>N(?: N)*))?")
    if m:
        return dict({"action": "add_party", "name": _raw(m["n"])}, **({"phone": _digits(m["p"])} if m["p"] else {}))
    m = verb and plain.match(r"THING (?P<n>(?:\?|I|X)(?: (?:\?|I|X))*)(?P<rest>(?: (?:AND|U|(?:RATE |SELLPRICE |BUYPRICE |STOCK |GST )N(?: U)?(?: PCT)?|N))*)")
    if m:
        a, field = {"action": "add_item", "name": _raw(m["n"])}, "sell_price"
        for kind, value, _ in m["rest"]:
            if kind == "U":
                a["unit"] = value
            elif kind == "N":
                if field in a:
                    return None
                a[field] = value
                field = "sell_price"
            elif kind not in ("AND", "PCT"):
                field = {"BUYPRICE": "buy_price", "STOCK": "stock", "GST": "gst"}.get(kind, "sell_price")
        return a
    m = s.match(r"(?:THING )?(?P<i>I) CANCEL") or s.match(r"(?:CUSTOMER |SUPPLIER )?(?P<i>P) CANCEL")
    if m:
        return {"action": "delete", "table": "items" if m["i"][0][0] == "I" else "parties", "name": m["i"][0][1]}
    m = s.match(r"(?P<t>SALE|PURCHASE|PAYMENT|SPENT|EXPENSES|STOCK|THING|CUSTOMER|SUPPLIER|PEOPLE|ALL)?(?: ?ALL)?(?: REPORT)? ?(?P<f>EXCEL|CSV)? ?EXPORT")
    if m:
        kind = m["t"][0][0] if m["t"] else "ALL"
        return {"action": "export", "table": dict(_TABLES, STOCK="items", THING="items", CUSTOMER="parties", SUPPLIER="parties", PEOPLE="parties").get(kind, "all"),
                "format": "csv" if m["f"] and m["f"][0][0] == "CSV" else "xlsx"}
    return _team(s, toks, english)


def _ref(toks):
    """"છેલ્લું વેચાણ" / "વેચાણ 3" → which entry."""
    table = next(_TABLES[t[0]] for t in toks if t[0] in _TABLES)
    n = [t[1] for t in toks if t[0] == "N"]
    if bool(n) == (toks[0][0] == "LAST"):
        raise Ask("unread")
    return {"table": table, "id": int(n[0]) if n else "last"}


def _team(s, toks, english):
    login = lambda t: t[1].lower() if re.fullmatch(r"[A-Za-z0-9][\w.-]{2,31}", t[1]) else None  # noqa: E731
    for rx, make in ((r"(?:NEW )?(?:USER )?(?P<u>\?|P) (?P<r>R) (?:USER )?AS ADD", lambda u, r: {"action": "invite_user", "username": u, "role": r}),
                     (r"(?:NEW )?USER (?P<u>\?|P) (?P<r>R) (?:AS )?ADD", lambda u, r: {"action": "invite_user", "username": u, "role": r}),
                     (r"(?:NEW )?(?P<r>R) USER (?P<u>\?|P) ADD", lambda u, r: {"action": "invite_user", "username": u, "role": r}),
                     (r"(?P<u>\?|P) (?P<r>R) ADD", lambda u, r: {"action": "set_role", "username": u, "role": r}),
                     (r"(?:USER )?(?P<u>\?|P) (?:NEW )?PASSWORD (?:RESET|CHANGE|ADD)", lambda u, r: {"action": "reset_password", "username": u}),
                     (r"USER (?P<u>\?|P) CANCEL", lambda u, r: {"action": "set_role", "username": u, "role": ""})):
        m = s.match(rx)
        if m:
            typed = m["u"][0]
            u = login((typed[0], typed[2] if typed[0] == "P" else typed[1], ""))
            return make(u, m["r"][0][1] if m.get("r") else None) if u else None
    things = {"SALE": "sales", "PURCHASE": "purchases", "PAYMENT": "payments", "SPENT": "expenses", "EXPENSES": "expenses", "STOCK": "stock", "REPORT": "reports",
              "CUSTOMER": "customers", "PEOPLE": "customers", "THING": "items"}
    verbs = {"SEE": "see", "ENTER": "enter", "EDIT": "change"}
    what = r"(?:(?:%s)(?: AND)? ?)+(?:%s)" % ("|".join(things), "|".join(verbs))
    words = lambda part: " ".join(things.get(t[0]) or verbs.get(t[0]) or "and" for t in part)  # noqa: E731
    flip = lambda part: verbs[part[-1][0]] + " " + words(part[:-1])  # noqa: E731  "રિપોર્ટ જોવા" → "see reports"
    m = s.match(r"(?P<r>R) (?P<w>" + what + r")(?P<no> NOT)? LET")
    if m:
        return english(f"{'do not let' if m['no'] else 'let'} {m['r'][0][1]} {flip(m['w'])}")
    m = s.match(r"(?:NEW )?ROLE (?P<r>\?(?: \?)?) ADD WHICH (?P<w>" + what + r") CAN(?: AND (?P<w2>" + what + r") CAN)?") or \
        s.match(r"(?:NEW )?(?P<r>\?(?: \?)?) ROLE ADD WHICH (?P<w>" + what + r") CAN(?: AND (?P<w2>" + what + r") CAN)?")
    if m:
        name = " ".join(t[1] for t in m["r"]).lower()
        return english(f"make a role {name} that can {flip(m['w'])}" + (f" and {flip(m['w2'])}" if m.get("w2") else "")) if re.fullmatch(r"[a-z ]+", name) else None
    m = _Said(toks).match(r"(?P<t>SALE|PURCHASE|PAYMENT|SPENT|STOCK|THING|CUSTOMER) IN (?P<n>\?(?: (?:\?|NO|OF))*) COLUMN ADD(?: DO)?")
    if m:
        name = " ".join(t[2] for t in m["n"]).lower()  # "batch no": here "no" is a word of the name
        return english(f"add {name} column to {things[m['t'][0][0]]}") if re.fullmatch(r"[a-z0-9_ ]+", name) else None
    return None


def _reports(toks, day, english):
    """Questions: no number in them (a date apart)."""
    if any(t[0] == "N" for t in toks):
        return None
    kinds = " ".join(t[0] for t in toks)
    s = _Said(toks, _ENDS | {"FILL", "SHOW", "DO", "DID", "ASK"})
    span = _span(s.kinds, day)
    core = re.sub(r"\b(?:(?:THIS|PAST|LAST) (?:MONTH|WEEK|YEAR)|YDAY|TODAY)\b ?", "", s.kinds).strip()
    names = {t[0]: t[1] for t in s.toks if t[0] in "PI"}
    if core in ("STOCK", "STOCK REPORT") and not day and span in ("", "today"):
        return {"action": "stock"}
    if core in ("I STOCK", "STOCK I", "I STOCK CREDIT", "I CREDIT") or core == "I" and "ASK" in kinds:
        return {"action": "stock", "item": names["I"]} if not day and span in ("", "today") else None
    if core in ("P HISAB", "P CREDIT", "P BALANCE", "P CREDIT AMOUNT", "P CREDIT HISAB", "HISAB P") or core == "P PLACE CREDIT" or core == "P PLAN" and "ASK" in kinds:
        return {"action": "report", "kind": "balances", "party": names["P"]} if not day and not span else None
    if core in ("P ACCOUNT", "ACCOUNT P", "I ACCOUNT"):
        return dict(english("cash book"), account=names.get("P") or names["I"]) if not day and not span else None
    simple = {"LOW STOCK": "low stock", "STOCK LOW": "low stock", "LOW STOCK REPORT": "low stock", "DUES": "who owes me money", "DUES REPORT": "who owes me money", "WHO PLAN": "who owes me money",
              "WHO PLACE CREDIT": "who owes me money", "WHO CREDIT": "who owes me money", "CREDIT REPORT": "who owes me money", "OVERDUE": "overdue", "OVERDUE REPORT": "overdue",
              "CASH": "cash in hand" if "ASK" in kinds or "SHOW" in kinds else None, "CASH PLACE": "cash in hand", "PLACE CASH": "cash in hand", "CASH BALANCE": "cash in hand", "BANK BALANCE": "bank balance"}
    if core in simple:
        return english(simple[core]) if simple[core] and not day and span in ("", "today") else None
    plain = {"PROFIT": "profit", "PROFIT REPORT": "profit", "SALE": "sales", "SALE REPORT": "sales", "PURCHASE": "purchases", "PURCHASE REPORT": "purchases", "SPENT": "expenses", "SPENT REPORT": "expenses",
             "EXPENSES": "expenses", "HISAB": "daybook", "REPORT": "daybook", "HISAB REPORT": "daybook", "DAYBOOK": "daybook"}
    tables = {"SHEET": "balance sheet", "TRIAL": "trial balance", "PROFITLOSS": "profit and loss", "CASHBOOK": "cash book", "BANKBOOK": "bank book", "PROFITLOSS REPORT": "profit and loss", "GST": "gst report", "GST REPORT": "gst report"}
    if span == "today" and core.startswith("GST"):
        return english("gst")
    if core in plain:
        kind = plain[core]
        if day:
            return {"action": "report", "kind": kind, "from": day, "to": day}
        if kind == "daybook":
            return english("report " + span if span and span != "today" else "today's report")
        return english(f"{kind} {span}".strip())
    if core in tables:
        if day:
            return english(f"{tables[core]} on {datetime.date.fromisoformat(day):%d/%m/%Y}")
        return english(f"{tables[core]} {span}".strip() if span != "today" else tables[core])
    core = core.replace("EXCEL EXPORT", "EXPORT")
    if core.endswith(" EXPORT") and core[:-7] in tables:
        return english(f"export {tables[core[:-7]]} {span}".strip())
    return None


def _who(toks, i):
    """The name that ends just before token i: a known person, or up to three unknown words."""
    if i and toks[i - 1][0] == "P":
        return toks[i - 1][1], i - 1
    j = i
    while j and toks[j - 1][0] == "?" and i - j < 3:
        j -= 1
    if i - j == 3 and re.search("(?:ના|ની|નું|નો)$", str(toks[j][2])):
        raise Ask("unread")  # "મહેશના બિલ પેટે": somebody's bill, no name of three words
    return (_raw(toks[j:i]), j) if j < i else (None, i)


_TO_US = re.compile(r"(?i)\b(?:aapa?n(?:an|n)e|amne)\b|(?:આપણને|અમને)(?=[\s,.]|$)")


def _entries(toks, day, text):
    """A sale, purchase, return, bill, payment, expense or transfer."""
    toks = [t for t in toks if t[0] not in ("FILL", "TODAY")]
    kinds = [t[0] for t in toks]
    has = set(kinds)
    if "N" not in has:
        return None
    if has & {"NOT", "PLAN", "OFF"} or re.search(r"\?\s*$", text) or has & {"ASK", "WHO"} or any(
            a == "OF" and toks[i][2] != "+" and b in ("SOLD", "BOUGHT", "TOOK", "GAVE", "CAME", "FILLED", "SPENT") for i, (a, b) in enumerate(zip(kinds, kinds[1:]))):
        raise Ask("not")  # "ના આપ્યા" too: did not give
    if "GONE" in has:
        raise Ask("gone")
    when = {"date": day} if day else {}
    way = next((_PAY[k] for k in kinds if k in _PAY), None)
    if len({_PAY[k] for k in kinds if k in _PAY}) > 1 and not has & {"DEPOSIT", "WITHDREW"}:
        raise Ask("unread")
    a = _transfer(toks, way)
    if a:
        return dict(a, **when)
    # who, and what the ending says: to them, by them, from them
    who, side, rest = None, None, None
    for i, k in enumerate(kinds):
        if k in ("TO", "BY", "FROM"):
            name, j = _who(toks, i)
            if name:
                if who:
                    raise Ask("unread")
                who, side, cut = name, k, (j, i + 1)
    if side == "TO" and _TO_US.search(text):
        raise Ask("unread")  # "ramesh ne aapanane": to him or to us?
    if who:
        rest = toks[:cut[0]] + toks[cut[1]:]
    else:
        rest = list(toks)
        at = [i for i, k in enumerate(kinds) if k == "P"]
        if len(at) == 1:
            who, side = toks[at[0]][1], "OF" if kinds[at[0] + 1:at[0] + 2] == ["OF"] else None
            rest.pop(at[0])
    if any(t[0] == "P" for t in rest):
        raise Ask("unread")  # two people
    rk = {t[0] for t in rest}
    back, total = "BACK" in rk, "TOTAL" in rk
    verbs = rk & {"SOLD", "BOUGHT", "TOOK", "GAVE", "CAME", "FILLED", "SPENT", "SALE", "PURCHASE"}
    goods = bool(rk & {"I", "U"}) or bool(rk & {"SOLD", "BOUGHT", "SALE", "PURCHASE"})
    if "X" in rk and not rk & {"SOLD", "BOUGHT", "U", "SALE", "PURCHASE"} or "SPENT" in rk or \
            "I" in rk and not who and "U" not in rk and "FILLED" in rk:
        return dict(_expense(rest, who, side, way, text), **when)
    if goods:
        if total:
            raise Ask("total")
        if len(verbs) > 1 and not (back and verbs <= {"GAVE", "CAME", "TOOK"}):
            raise Ask("unread")
        verb = next(iter(verbs), None)
        kind = {("SOLD", "TO"): "sale", ("SOLD", None): "sale", ("SALE", "TO"): "sale", ("SALE", None): "sale", ("BOUGHT", "FROM"): "purchase", ("BOUGHT", None): "purchase",
                ("PURCHASE", "FROM"): "purchase", ("PURCHASE", None): "purchase", ("BOUGHT", "BY"): "sale", ("TOOK", "BY"): "sale", ("TOOK", "FROM"): "purchase", ("GAVE", "TO"): "sale",
                ("GAVE", "BY"): "purchase", ("CAME", "FROM"): "purchase"}.get((verb, side))
        if verb == "CAME" and not who:
            kind = "purchase"  # goods came: the app asks from whom
        if verb in ("SOLD", "SALE", "BOUGHT", "PURCHASE") and side is None and who:
            kind = None  # "રમેશ ચોખા વેચ્યા": to or by?
        if verb == "TOOK" and who and side is None and any("ગ" in t[2] or "ga" in t[2] for t in rest if t[0] == "TOOK"):
            kind = "sale"  # રમેશ ... લઈ ગયા
        if back:
            kind = {("GAVE", "BY"): "sale", (None, "BY"): "sale", ("CAME", "FROM"): "sale", ("TOOK", "FROM"): "sale", ("GAVE", "TO"): "purchase", (None, "TO"): "purchase"}.get((verb, side))
        if not kind:
            raise Ask("unread")
        lines = _lines([t for t in rest if t[0] not in _PAY and t[0] not in verbs and t[0] not in ("BACK", "DID", "DO")])
        head = dict(when, **({"paid": way} if way else {}))
        if len(lines) == 1:
            return dict({"action": kind, "party": who or ""}, **lines[0], **({"back": True} if back else {}), **head)
        if any(not x.get("unit") and x["item"].lower() not in {_raw([t]).lower() for t in rest if t[0] == "I"} for x in lines):
            raise Ask("unread")  # "…, 276 onlain": a word that was not read is no second item
        if back or len({x["item"].lower() for x in lines}) < len(lines):
            raise Ask("unread")
        return dict({"action": "bill", "kind": kind, "party": who or "", "lines": lines}, **head)
    numbers = [t[1] for t in rest if t[0] == "N"]
    if who and len(numbers) == 1 and len(verbs) == 1 and not back and way != "credit" and rk <= {"N", "OF", "IN", "FROM", "CASH", "BANK", "DID", "PAYMENT", "AMOUNT"} | verbs:
        direction = {("GAVE", "TO"): "paid", ("GAVE", "BY"): "received", ("CAME", "FROM"): "received", ("CAME", "OF"): "received", ("TOOK", "FROM"): "received", ("TOOK", "BY"): "paid"}.get((next(iter(verbs)), side))
        if direction:
            return dict({"action": "payment", "party": who, "direction": direction, "amount": numbers[0], "mode": way or "cash"}, **when)
    raise Ask("way" if who and len(numbers) == 1 and verbs else "unread")


_HAPPENED = re.compile("થય[ોીાું]*|thay[oiau]|લાગ્ય[ોીાું]*|lagy[oiau]")  # "ચાનો ખરચો 150 થયો": no part of the name


def _expense(rest, who, side, way, text):
    cats = [t for t in rest if t[0] == "X"]
    numbers = [t[1] for t in rest if t[0] == "N"]
    kinds = {t[0] for t in rest}
    if way == "credit" or len(numbers) != 1 or len(cats) > 1 or side in ("BY", "FROM") or "CAME" in kinds or not kinds & {"GAVE", "FILLED", "SPENT"} or \
            not kinds <= {"X", "N", "I", "OF", "IN", "FROM", "FOR", "CASH", "BANK", "GAVE", "FILLED", "SPENT", "DID", "?"}:
        raise Ask("unread")  # "લાઇટ બિલ 1340 આવ્યું" came, it is not paid yet
    words = [t for t in rest if t[0] in "?I" and not (t[0] == "?" and _HAPPENED.fullmatch(t[2]))]
    if cats and words or not cats and not words or len(words) > 3:
        raise Ask("unread")
    cat = cats[0][1] if cats else _raw(words)
    return dict({"action": "expense", "category": cat, "amount": numbers[0], "mode": way or "cash"}, **({"note": who} if who else {}))


def _lines(toks):
    """"5 બોરી ચોખા 1200 ના ભાવે અને 2 કિલો ચા 400" → [{item, qty, rate, unit, gst}]."""
    parts, now = [], []
    for t in toks:
        if t[0] == "AND" or t[2] == "&":
            parts.append(now)
            now = []
        else:
            now.append(t)
    parts = [p for p in parts + [now] if any(t[0] not in _ENDS for t in p)]
    return [_line(p) for p in parts] if parts else _line([])


def _line(toks):
    out, gst = {}, re.compile(r"\b(?:N PCT(?: OF)? GST|GST N(?: PCT)?)\b")
    s = _Said(toks)
    m = gst.search(s.kinds)
    if m:
        a, b = len(s.kinds[:m.start()].split()), len(s.kinds[:m.end()].split())
        out["gst"] = next(t[1] for t in toks[a:b] if t[0] == "N")
        toks = toks[:a] + toks[b:]
    kinds = [t[0] for t in toks]
    numbers = [i for i, k in enumerate(kinds) if k == "N"]
    units = [i for i, k in enumerate(kinds) if k == "U" and i and kinds[i - 1] == "N"]
    names = [i for i, k in enumerate(kinds) if k in "?IX"]
    if len(numbers) not in (1, 2) or len(units) > 1 or not names or names != list(range(names[0], names[-1] + 1)) or len(names) > 3 or \
            not set(kinds) <= {"N", "U", "I", "?", "X", "RATE", "OF", "IN", "FROM"} or "I" in kinds and len(names) > 1:
        raise Ask("unread")
    qty = units[0] - 1 if units else next((i for i in numbers if i + 1 == names[0] and not (i and kinds[i - 1] == "RATE")), None)
    if qty is None and len(numbers) == 2 and numbers[1] == names[-1] + 1 and kinds[numbers[0] - 1:numbers[0]] == ["RATE"]:
        qty = numbers[1]  # "@1450 notebook 2"
    if qty is None:
        raise Ask("unread")
    rate = [i for i in numbers if i != qty]
    out.update(item=_raw([toks[i] for i in names]), qty=toks[qty][1])
    if rate:
        out["rate"] = toks[rate[0]][1]
    if units:
        out["unit"] = toks[units[0]][1]
    return out


def _transfer(toks, way):
    """Bank and cash, the owner's own money, loans, interest."""
    kinds = {t[0] for t in toks}
    n = [t[1] for t in toks if t[0] == "N"]
    if len(n) != 1:
        return None
    move = lambda src, dst, **more: dict({"action": "transfer", "src": src, "dst": dst, "amount": n[0]}, **more)  # noqa: E731
    s = _Said(toks, {"DID", "CASH", "OF"})
    place = "bank" if way == "bank" else "cash"
    if s.match(r"BANK IN N DEPOSIT") or s.match(r"N BANK IN DEPOSIT"):
        return move("cash", "bank")
    if s.match(r"(?:BANK (?:OUTOF|FROM) N|N BANK (?:OUTOF|FROM)) WITHDREW"):
        return move("bank", "cash")
    s = _Said(toks, {"DID", "CASH", "OF", "BANK", "IN", "OUTOF", "FROM"})
    if s.match(r"HOME(?: FOR)?(?: SPENT)? N (?:TOOK|WITHDREW|GAVE)") or s.match(r"N HOME(?: FOR)? (?:TOOK|WITHDREW|GAVE)"):
        return move(place, "owner")
    if s.match(r"SHOP N DEPOSIT") or s.match(r"N SHOP DEPOSIT"):
        return move("owner", place)
    s = _Said(toks, {"DID", "OF", "BALANCE"})
    m = s.match(r"OPENING (?P<p>CASH|BANK)(?: IN)? N") or s.match(r"(?P<p>CASH|BANK) OPENING N")
    if m:
        return move("owner", _PAY[m["p"][0][0]], note="Opening balance")
    if "LOAN" in kinds:
        s = _Said(toks, {"DID", "CASH", "BANK", "IN", "OF"})
        name = r"(?P<w>(?:\?|P)(?: \?)?)"
        took = s.match(name + r" FROM (?:N LOAN|LOAN N) (?:TOOK|CAME)")
        gave = s.match(name + r" TO (?:N LOAN|LOAN N) (?:GAVE|FILLED|BACK GAVE)") or s.match(name + r" LOAN N (?:FILLED|GAVE)")
        m = took or gave
        if not m:
            raise Ask("unread")
        who = " ".join(t[1] for t in m["w"])
        who = (who.upper() if who == who.lower() and len(who) <= 4 and not SCRIPT.search(who) else who) + " loan"
        return move(who, place, group="loan") if took else move(place, who, group="loan")
    s = _Said(toks, {"DID", "CASH", "BANK", "IN", "OF"})
    m = s.match(r"(?P<w>INTEREST|COMMISSION) N CAME") or s.match(r"N (?P<w>INTEREST|COMMISSION) CAME")
    if m:
        return move(m["w"][0][0].capitalize() + " received", place, group="income")
    return None


def _english_days(text):
    """ગઈકાલે → yesterday, 12 ડિસેમ્બરે → 12 dec: the date rules of the books read the rest."""
    words, out, i = text.split(), [], 0
    while i < len(words):
        for size in (2, 1):
            key = " ".join(norm(w.strip(",.")) for w in words[i:i + size])
            hit = _WHEN.get(key) or next((_WHEN[b] for b, e in _splits(key)[1:] if b in _WHEN and e in ("OF", "TO")), None) if len(words) - i >= size else None
            if hit == "may" and not (out and out[-1].isdigit()):
                hit = None  # મે / મેં is also "I"
            if hit:
                out.append(hit)
                i += size
                break
        else:
            out.append(words[i])
            i += 1
    return " ".join(out)


def read(text, items, parties, roles, said_date, english):
    """A Gujarati sentence → (action, None), or (None, a question in Gujarati). said_date and english are the date rule and the
    English rules of books.py."""
    text = re.sub(r"\s+", " ", text.translate(_DIGITS)).strip()
    parties = list(dict.fromkeys(list(parties) + ["Cash Customer", "Cash Supplier"]))  # what joined() puts in for "nobody"
    try:
        dated = _english_days(text)
        low = re.sub(r"\bગયા (?=\w+day\b)", "last ", dated)
        low = re.sub(r"(?i)\bgaya (?=\w+day\b)", "last ", low)
        day, rest = said_date(" " + low + " ")
        if day is False:
            raise Ask("date")
        yday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        if not day and re.search(r"(?i)\byesterday\b", rest):
            day, rest = yday, re.sub(r"(?i)\byesterday\b", " ", rest)
        toks = _tokens(rest, items, parties, roles)
        kinds = [t[0] for t in toks if t[0] not in ("FILL", "DO", "SHOW")]
        if kinds == ["HELP"]:
            return None, None
        if kinds == ["UNDO"]:
            raise Ask("undo")
        a = _commands(toks, day, english) or _reports(toks, day, english) or _entries(toks, day, text)
        if a:
            return a, None
        raise Ask("unread")
    except Ask as e:
        return None, say(e.args[0], text, *e.args[1:])


_MAN = re.compile("(?<=[\u0a80-\u0aff]{2})વાળ(?:ાએ|ા|ો|ી)$")  # કુમાર ટ્રેડર્સવાળા: the people of Kumar Traders


def names_in(text, names):
    """The text with what it says in the shop's own spelling behind it ("રમેશને 5 હજાર" + "Ramesh 5000"), so that the answer of
    a model can be compared with what was really said."""
    words = re.findall(r"[^\s,.;:!?()]+", text.translate(_DIGITS))
    more = set()
    for i in range(len(words)):
        for size in (1, 2, 3):
            try:
                found = _known(words[i:i + size - 1] + [_MAN.sub("", words[i + size - 1])], (), names) if i + size <= len(words) else None
            except Ask:
                found = None
            more |= {found[1]} if found else set()
    sums = [float(a.replace(",", "")) * _SCALE[norm(w)] for a, w in zip(words, words[1:]) if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", a) and norm(w) in _SCALE]
    return " ".join([text.translate(_DIGITS)] + sorted(more) + ["%d" % x for x in sums])


_GOODS_SAID = []  # (pattern, which goods), the longest names first: "wheat flour" before "wheat"


def goods_in(text, whole=False):
    """Which common goods a sentence names, in any of the languages → a set of keys of _GOODS. For names, not for grammar: whole words only.
    whole: the text must be that name and nothing else ("chana dal" is not "dal")."""
    if not _GOODS_SAID:
        rows = [(w.replace("_", " "), k) for k, said in _GOODS.items() for w in k.split("|") + said.replace("|", " ").split()]
        _GOODS_SAID.extend((re.compile(r"(?<![\w\u0a80-\u0aff])" + re.escape(w.lower()) + r"(?:s|es|ni|na|nu|no|નો|ની|ના|નું)?(?![\w\u0a80-\u0aff])"), k)
                           for w, k in sorted(rows, key=lambda r: -len(r[0])))
    found, low = set(), re.sub(r"(\d)([^\d\s.,])", r"\1 \2", text.lower())
    for rx, k in _GOODS_SAID:
        low, n = rx.subn(" ", low)
        if n:
            found.add(k)
    return set() if whole and low.strip() else found


def goods_phrase(item, said):
    """The whole name of common goods when the model copied only a part of it ("પાવડર" from "મરચું પાવડર"), else None."""
    goods_in("")  # fills the list
    low, part = said.lower(), item.lower().split()
    for rx, _ in _GOODS_SAID:
        m = rx.search(low)
        words = m[0].split() if m else []
        if len(words) > len(part) and (set(part) < set(words) or {latin(w) for w in words} > {latin(w) for w in part}):
            return m[0]
    return None


# ── Gujarati in English letters, the way people type it ───────────────────────────────────────────────────────
_ROMAN = dict(zip("કખગઘચછજઝટઠડઢણતથદધનપફબભમયરલવશષસહળ", "k kh g gh ch chh j z t th d dh n t th d dh n p f b bh m y r l v sh sh s h l".split()))
_ROMAN_V = {"ા": "a", "િ": "i", "ી": "i", "ુ": "u", "ૂ": "u", "ે": "e", "ૈ": "ai", "ો": "o", "ૌ": "au", "ૅ": "e", "ૉ": "o", "ૃ": "ru"}
_ROMAN_I = {"અ": "a", "આ": "aa", "ઇ": "i", "ઈ": "i", "ઉ": "u", "ઊ": "u", "એ": "e", "ઐ": "ai", "ઓ": "o", "ઔ": "au", "ઑ": "o"}


@functools.lru_cache(20000)
def latin(w):
    """ચોખા → chokha, ખરીદ્યા → kharidya, રમેશને → rameshne."""
    w = w.replace("જ્ઞ", "gn")
    out, n = [], len(w)
    for i, c in enumerate(w):
        nxt = w[i + 1] if i + 1 < n else ""
        if c in _ROMAN:
            out.append(_ROMAN[c])
            if nxt in _ROMAN_V or nxt == "્" or not nxt:
                continue
            after = w[i + 2] if i + 2 < n else ""
            vowels = any(x[-1] in "aeiou" for x in out[:-1])
            if not (vowels and nxt in _ROMAN and after in _ROMAN_V and (i < 2 or w[i - 1] != "્") and out[-2:-1] != ["a"]):  # ખબરને: the weak a goes
                out.append("a")
        elif c in _ROMAN_V:
            out.append(_ROMAN_V[c])
        elif c in _ROMAN_I:
            out.append(_ROMAN_I[c])
        elif c == "ં":
            out.append("m" if nxt and nxt in "પફબભમ" else "n" if nxt else "")
        elif c != "્":
            out.append(c)
    return "".join(out)


def latin_text(text):
    return re.sub("[\u0a80-\u0aff]+", lambda m: latin(m[0]), text)


def own_script(name, said):
    """A new name that the model read in English letters, as it was typed: "kiran" + "કિરણને 400 આપ્યા" → કિરણ. Else the name as it is."""
    out = []
    for w in name.split():
        typed = next((t[:n] for t in re.findall("[\u0a80-\u0aff]+", said) for n in range(len(t), 1, -1) if latin(t[:n]) == w.lower()), None)
        if not typed:
            return name
        out.append(typed)
    return " ".join(out) or name


@functools.lru_cache(20000)
def _heard(word):
    """A word of any script as (its letters, how it sounds, only the consonants of that)."""
    w = norm(word) if SCRIPT.search(word) else word.lower()
    s = (_sound_gu(w) if SCRIPT.search(w) else _sound_en(w)) or ""
    return w, s, _bones(s)


@functools.lru_cache(20000)
def _name_heard(name):
    return tuple(_heard(p) for p in _parts(name)), frozenset(goods_in(name))


@functools.lru_cache(20000)
def _only_goods(name):
    return frozenset(goods_in(name, True))


def same_goods(a, b):
    """Sugar and ખાંડ: one thing with two names."""
    return bool(_only_goods(a) & _only_goods(b))


def nearest(names, said, most, only=False):
    """The names of a big shop that a sentence may be about, the likeliest first: the same letters, the same sound in the other script
    with any ending (રમેશે, rameshbhai → Ramesh), or the same goods (ખાંડ, khand → Sugar). only: without those that fit nothing in it."""
    words, goods = {_heard(w) for w in re.findall(r"[^\s,.;:!?()@/]+", said.translate(_DIGITS)) if not re.match(r"\d", w)}, goods_in(said)

    def like(part):
        p, sound, bones = part
        best = 0
        for w, s, b in words:
            if w == p:
                return 4
            if len(p) > 2 and w.startswith(p):
                best = max(best, 3.5)
            elif len(bones) > 1 and b.startswith(bones):
                best = max(best, 2 + len(bones) / 10 + (s[:2] == sound[:2]) / 2)
            elif sound and len(bones) < 2 and len(sound) > 1 and s.startswith(sound):
                best = max(best, 2)
            elif len(p) > 3 and len(w) > 3 and (p[:4] == w[:4] or len(b) > 1 and bones.startswith(b)):
                best = max(best, 1)
        return best

    def score(name):
        parts, kinds = _name_heard(name)
        fit = [like(p) for p in parts] or [0]
        return max(fit) + sum(fit) / len(fit) + (4 if kinds & goods else 0)
    fits = sorted(((-score(n), at, n) for at, n in enumerate(names)))[:most]
    return [n for s, _, n in fits if s or not only]


def about_books(text, items, parties):
    """In the main chat: does an unread sentence still look like an entry (so ask, and do not let the assistant chat about it)?"""
    if not re.search(r"\d", text.translate(_DIGITS)):
        return False
    try:
        kinds = {t[0] for t in _tokens(text.translate(_DIGITS), items, parties, ())}
    except Ask:
        return True
    return bool(kinds & {"P", "I", "U"} and kinds & {"SOLD", "BOUGHT", "TOOK", "GAVE", "CAME", "BACK"}) and not kinds & {"WHO", "ASK"}


def joined(before, question, answer):
    """The sentence and the answer to our question, as one sentence again."""
    gu = bool(SCRIPT.search(before))
    n = re.fullmatch(r"(?:₹\s*)?(\d[\d,]*(?:\.\d+)?)(?:\s*(?:ના|na|rs|રૂપિયા)?\s*(?:ભાવે|bhave)?)?(?:\s+(.+))?", answer.translate(_DIGITS).strip(" ."))
    if n:
        return f"{before} {n[1]} {'ના ભાવે' if gu else 'na bhave'}" + (f" {n[2]}" if n[2] else "")
    who = re.search(r"Who did you (sell|buy) ", question)
    if not who:
        return f"{before} {answer}"
    answer = re.sub(r"\s*(?:ને|પાસેથી|\bne|\bpase ?thi)$|^(?:to|from)\s+", "", answer.strip(" ."))
    if re.fullmatch(r"(?i)cash|nobody|no|none|skip|કોઈ નહીં|રોકડા?|ખબર નથી|ના|koi nahi|khabar nathi", answer):
        answer = "Cash Customer" if who[1] == "sell" else "Cash Supplier"
    return f"{answer} {('ને' if gu else 'ne') if who[1] == 'sell' else ('પાસેથી' if gu else 'pase thi')} {before}"
