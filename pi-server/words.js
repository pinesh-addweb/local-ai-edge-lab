// The Books page in Gujarati and Hindi. The page itself is written in English; this file swaps its own words on the screen.
// Names, notes and numbers people typed stay as they are. One line: English | Gujarati | Hindi.
{
const WORDS = `
Books|ચોપડા|बही-खाता
Home|હોમ|होम
Entries|એન્ટ્રી|एंट्री
Stock|સ્ટોક|स्टॉक
People|લોકો|लोग
Reports|રિપોર્ટ|रिपोर्ट
Team|ટીમ|टीम
Chat|ચેટ|चैट
Log out|લૉગ આઉટ|लॉग आउट
Enter|લખો|लिखें
What can I type?|શું લખી શકાય?|क्या लिख सकते हैं?
Sale|વેચાણ|बिक्री
Purchase|ખરીદી|खरीद
Payment|ચૂકવણી|भुगतान
Expense|ખર્ચ|खर्च
Transfer|ટ્રાન્સફર|ट्रांसफर
Sales|વેચાણ|बिक्री
Purchases|ખરીદી|खरीद
Payments|ચૂકવણી|भुगतान
Expenses|ખર્ચ|खर्च
Transfers|ટ્રાન્સફર|ट्रांसफर
You will get|તમારે લેવાના|आपको मिलेंगे
You will give|તમારે આપવાના|आपको देने हैं
Sales today|આજનું વેચાણ|आज की बिक्री
Cash in hand|હાથમાં રોકડ|हाथ में नकद
In the bank|બેંકમાં|बैंक में
Latest entries|છેલ્લી એન્ટ્રી|पिछली एंट्री
Running low|સ્ટોક ઓછો છે|स्टॉक कम है
See all|બધું જુઓ|सब देखें
No entries yet|હજી કોઈ એન્ટ્રી નથી|अभी कोई एंट्री नहीं
Add your first one with a button above, or type it in the bar at the top.|ઉપરના બટનથી પહેલી એન્ટ્રી કરો, અથવા સૌથી ઉપર લખો.|ऊपर के बटन से पहली एंट्री करें, या सबसे ऊपर लिखें।
Sales, purchases, payments and expenses appear here.|વેચાણ, ખરીદી, ચૂકવણી અને ખર્ચ અહીં દેખાશે.|बिक्री, खरीद, भुगतान और खर्च यहाँ दिखेंगे।
Enter opening money|શરૂઆતની રકમ લખો|शुरुआती रकम लिखें
Below zero: the money you started with is missing.|શૂન્યથી ઓછું: શરૂઆતની રકમ લખવાની બાકી છે.|शून्य से कम: शुरुआती रकम लिखनी बाकी है।
Opening money|શરૂઆતની રકમ|शुरुआती रकम
How much you had on the day you started these books.|આ ચોપડા શરૂ કર્યા તે દિવસે તમારી પાસે કેટલા હતા.|यह बही शुरू करने के दिन आपके पास कितने थे।
Where|ક્યાં|कहाँ
Cash|રોકડ|नकद
Bank|બેંક|बैंक
Bank / UPI|બેંક / UPI|बैंक / UPI
Credit|ઉધાર|उधार
Amount|રકમ|रकम
Amount (₹)|રકમ (₹)|रकम (₹)
Date|તારીખ|तारीख
Note|નોંધ|नोट
Date and note|તારીખ અને નોંધ|तारीख और नोट
GST, date and note|GST, તારીખ અને નોંધ|GST, तारीख और नोट
GST, discount, date and note|GST, છૂટ, તારીખ અને નોંધ|GST, छूट, तारीख और नोट
Discount %|છૂટ %|छूट %
All|બધું|सब
All time|બધો સમય|पूरा समय
Today|આજે|आज
Yesterday|ગઈકાલે|कल (बीता)
This month|આ મહિનો|यह महीना
Last month|ગયો મહિનો|पिछला महीना
This financial year|આ નાણાકીય વર્ષ|यह वित्तीय वर्ष
Last financial year|ગયું નાણાકીય વર્ષ|पिछला वित्तीय वर्ष
Choose dates|તારીખ પસંદ કરો|तारीख चुनें
Show cancelled|રદ કરેલી બતાવો|रद्द की हुई दिखाएँ
Find a name, item or number|નામ, માલ કે નંબર શોધો|नाम, सामान या नंबर खोजें
Find an item|માલ શોધો|सामान खोजें
Find a name or phone|નામ કે ફોન શોધો|नाम या फ़ोन खोजें
Period|સમય|समय
New sale|નવું વેચાણ|नई बिक्री
New purchase|નવી ખરીદી|नई खरीद
New item|નવો માલ|नया सामान
New person|નવી વ્યક્તિ|नया व्यक्ति
New customer or supplier|નવો ગ્રાહક કે વેપારી|नया ग्राहक या व्यापारी
New user|નવો યુઝર|नया यूज़र
New role|નવી ભૂમિકા|नई भूमिका
New column|નવી કૉલમ|नया कॉलम
Customer|ગ્રાહક|ग्राहक
Supplier|વેપારી|व्यापारी
Item|માલ|सामान
Qty|જથ્થો|मात्रा
Rate|ભાવ|भाव
Rate (₹)|ભાવ (₹)|भाव (₹)
Add another item|બીજો માલ ઉમેરો|और सामान जोड़ें
Total|કુલ|कुल
Total with GST|GST સાથે કુલ|GST के साथ कुल
Continue|આગળ|आगे
Save|સેવ કરો|सेव करें
Back|પાછળ|पीछे
Close|બંધ કરો|बंद करें
Cancel|રદ કરો|रद्द करें
Delete|કાઢી નાખો|हटाएँ
Change|બદલો|बदलें
Confirm|હા, કરો|हाँ, करें
Done|થઈ ગયું|हो गया
Copy|કૉપી|कॉपी
Copied|કૉપી થયું|कॉपी हो गया
Saved|સેવ થયું|सेव हो गया
Saving…|સેવ થાય છે…|सेव हो रहा है…
Reading…|વાંચે છે…|पढ़ रहा है…
Check and save|તપાસો અને સેવ કરો|जाँचें और सेव करें
Check and confirm|તપાસો અને હા કરો|जाँचें और हाँ करें
One more thing|એક વાત પૂછવી છે|एक बात पूछनी है
Change my sentence|મારું વાક્ય બદલો|मेरा वाक्य बदलें
Not possible|શક્ય નથી|संभव नहीं
Answer|જવાબ|जवाब
Open invoice|બિલ ખોલો|बिल खोलें
Invoice|બિલ|बिल
Credit note|ક્રેડિટ નોટ|क्रेडिट नोट
Cancel entry|એન્ટ્રી રદ કરો|एंट्री रद्द करें
Direction|કોણે આપ્યા|किसने दिए
I received|મને મળ્યા|मुझे मिले
I paid|મેં આપ્યા|मैंने दिए
Person or shop|વ્યક્તિ કે દુકાન|व्यक्ति या दुकान
Payment by|ચૂકવણીની રીત|भुगतान का तरीका
Type what happened…|શું થયું તે લખો…|जो हुआ वह लिखें…
Type what happened...|શું થયું તે લખો...|जो हुआ वह लिखें...
What for|શેનો ખર્ચ|किसका खर्च
Received|મળ્યા|मिले
Paid|આપ્યા|दिए
Receive|લો|लें
Pay|આપો|दें
Goods back|માલ પાછો આવ્યો|माल वापस आया
Sent back|માલ પાછો આપ્યો|माल वापस भेजा
Settled|ચૂકતે|चुकता
Ledger|ખાતાવહી|खाता
Name|નામ|नाम
Phone|ફોન|फ़ोन
Address|સરનામું|पता
State|રાજ્ય|राज्य
Not said|લખ્યું નથી|नहीं लिखा
Balance|બાકી|बकाया
Opening balance|શરૂઆતની બાકી|शुरुआती बकाया
Opening balance (₹)|શરૂઆતની બાકી (₹)|शुरुआती बकाया (₹)
That is money|આ રકમ|यह रकम
to get|લેવાની છે|लेनी है
to pay|આપવાની છે|देनी है
Selling price|વેચાણ ભાવ|बेचने का भाव
Selling price (₹)|વેચાણ ભાવ (₹)|बेचने का भाव (₹)
Buying price (₹)|ખરીદ ભાવ (₹)|खरीद भाव (₹)
In stock|સ્ટોકમાં|स्टॉक में
In stock now|હાલ સ્ટોકમાં|अभी स्टॉक में
Value|કિંમત|कीमत
Unit|એકમ|इकाई
bag, kg, pcs|બોરી, કિલો, નંગ|बोरी, किलो, नग
Warn me at|આટલું રહે ત્યારે ચેતવો|इतना बचे तो बताएँ
HSN code|HSN કોડ|HSN कोड
from the item|માલ પ્રમાણે|सामान के हिसाब से
Low|ઓછો|कम
not set|નક્કી નથી|तय नहीं
No selling price|વેચાણ ભાવ નથી|बेचने का भाव नहीं
All stock is worth|કુલ સ્ટોકની કિંમત|कुल स्टॉक की कीमत
No items yet|હજી કોઈ માલ નથી|अभी कोई सामान नहीं
Items are added by themselves with your first purchase or sale.|પહેલી ખરીદી કે વેચાણ સાથે માલ જાતે ઉમેરાય છે.|पहली खरीद या बिक्री के साथ सामान अपने आप जुड़ता है।
Nobody here yet|હજી કોઈ નથી|अभी कोई नहीं
Customers and suppliers are added by themselves with their first entry.|પહેલી એન્ટ્રી સાથે ગ્રાહક અને વેપારી જાતે ઉમેરાય છે.|पहली एंट्री के साथ ग्राहक और व्यापारी अपने आप जुड़ते हैं।
Nothing found|કંઈ મળ્યું નહીં|कुछ नहीं मिला
Try another word, or clear the search and filters.|બીજો શબ્દ લખો, અથવા શોધ ખાલી કરો.|दूसरा शब्द लिखें, या खोज खाली करें।
Import|ઇમ્પોર્ટ|इम्पोर्ट
Export|એક્સપોર્ટ|एक्सपोर्ट
Excel|એક્સેલ|एक्सेल
Print|પ્રિન્ટ|प्रिंट
Download|ડાઉનલોડ|डाउनलोड
Accounts|હિસાબ|हिसाब
Money|પૈસા|पैसा
Business|ધંધો|कारोबार
Profit and loss|નફો-નુકસાન|लाभ-हानि
Balance sheet|સરવૈયું|बैलेंस शीट
Trial balance|કાચું સરવૈયું|ट्रायल बैलेंस
Cash and bank now|રોકડ અને બેંક હાલ|अभी नकद और बैंक
Overdue|બાકી ઉઘરાણી|बकाया वसूली
Day book|રોજમેળ|रोज़नामचा
Sales by item|માલ પ્રમાણે વેચાણ|सामान के हिसाब से बिक्री
Purchases by item|માલ પ્રમાણે ખરીદી|सामान के हिसाब से खरीद
Nothing to show|બતાવવા જેવું કંઈ નથી|दिखाने को कुछ नहीं
Account|ખાતું|खाता
Shop details|દુકાનની વિગત|दुकान की जानकारी
Shop name|દુકાનનું નામ|दुकान का नाम
Shop and books|દુકાન અને ચોપડા|दुकान और बही
They are printed on your invoices.|આ વિગત તમારા બિલ પર છપાય છે.|यह जानकारी आपके बिल पर छपती है।
UPI ID, for a QR code on unpaid bills|UPI ID, બાકી બિલ પર QR કોડ માટે|UPI ID, बकाया बिल पर QR कोड के लिए
Text under the bill|બિલ નીચેનું લખાણ|बिल के नीचे का लेख
Close a period|સમયગાળો બંધ કરો|अवधि बंद करें
Closed up to|આ તારીખ સુધી બંધ|इस तारीख तक बंद
All periods are open|બધો સમયગાળો ખુલ્લો છે|सारी अवधि खुली है
A closed period can't be changed by anyone|બંધ સમયગાળો કોઈ બદલી શકતું નથી|बंद अवधि कोई नहीं बदल सकता
Open|ખોલો|खोलें
Activity|કોણે શું કર્યું|किसने क्या किया
Roles|ભૂમિકાઓ|भूमिकाएँ
Change role|ભૂમિકા બદલો|भूमिका बदलें
Owner, can do everything|માલિક, બધું કરી શકે|मालिक, सब कर सकते हैं
Everything except the team|ટીમ સિવાય બધું|टीम के अलावा सब
Everything except the team and import / export|ટીમ અને ઇમ્પોર્ટ / એક્સપોર્ટ સિવાય બધું|टीम और इम्पोर्ट / एक्सपोर्ट के अलावा सब
Accountant|હિસાબનીશ|मुनीम
Sales staff|વેચાણ સ્ટાફ|बिक्री स्टाफ
Store keeper|સ્ટોર કીપર|स्टोर कीपर
Your own columns|તમારી પોતાની કૉલમ|आपके अपने कॉलम
Add a column when you want to keep something extra, like a batch number.|બેચ નંબર જેવું કંઈ વધારે રાખવું હોય તો કૉલમ ઉમેરો.|बैच नंबर जैसा कुछ और रखना हो तो कॉलम जोड़ें।
Username|યુઝર નામ|यूज़र नाम
Role|ભૂમિકા|भूमिका
What happened|શું થયું|क्या हुआ
Cash or bank|રોકડ કે બેંક|नकद या बैंक
From|ક્યાંથી|कहाँ से
To|ક્યાં|कहाँ
Put cash in the bank|રોકડ બેંકમાં મૂકી|नकद बैंक में डाला
Take cash from the bank|બેંકમાંથી રોકડ ઉપાડી|बैंक से नकद निकाला
Owner puts money in|માલિકે પૈસા મૂક્યા|मालिक ने पैसे डाले
Owner takes money out|માલિકે પૈસા લીધા|मालिक ने पैसे निकाले
Take a loan|લોન લીધી|लोन लिया
Pay back a loan|લોન પાછી ચૂકવી|लोन चुकाया
From whom|કોની પાસેથી|किससे
To whom|કોને|किसे
Buy something to keep (computer, shop fitting)|રાખવા માટે વસ્તુ ખરીદી (કમ્પ્યુટર, ફર્નિચર)|रखने की चीज़ खरीदी (कंप्यूटर, फ़र्नीचर)
Sell something you kept|રાખેલી વસ્તુ વેચી|रखी हुई चीज़ बेची
Other income (commission, interest)|બીજી આવક (કમિશન, વ્યાજ)|दूसरी आय (कमीशन, ब्याज)
Signed in as owner|માલિક તરીકે લૉગ ઇન|मालिक के रूप में लॉग इन
Unusual sentences can take up to a minute.|અલગ રીતે લખેલું વાક્ય વાંચતાં એક મિનિટ લાગી શકે.|अलग ढंग के वाक्य में एक मिनट लग सकता है।
Type what happened, like: sold 5 bags rice to Ramesh at 1200 cash|શું થયું તે લખો, જેમ કે: રમેશને 5 બોરી ચોખા 1200 ના ભાવે આપ્યા|जो हुआ वह लिखें, जैसे: ramesh ko 5 bori chawal 1200 me becha
This can't be undone.|આ પાછું લાવી શકાશે નહીં.|यह वापस नहीं लाया जा सकता।
It stays visible in the history, marked as cancelled.|તે ઇતિહાસમાં રદ તરીકે દેખાતું રહેશે.|यह इतिहास में रद्द के रूप में दिखता रहेगा।
Server not reachable. Check that it is running.|સર્વર મળતું નથી. ચાલુ છે કે નહીં તે જુઓ.|सर्वर नहीं मिल रहा। देखें कि चालू है या नहीं।
Taxable|કરપાત્ર|कर योग्य
Income|આવક|आय
Net profit|ચોખ્ખો નફો|शुद्ध लाभ
Net loss|ચોખ્ખું નુકસાન|शुद्ध हानि
Debit|ઉધાર (Dr)|नामे (Dr)
In|આવ્યા|आए
Out|ગયા|गए
cancelled|રદ|रद्द
Godowns|ગોડાઉન|गोदाम
New godown|નવું ગોડાઉન|नया गोदाम
Move goods|માલ ખસેડો|माल भेजें
Goods moved|ખસેડેલો માલ|भेजा हुआ माल
Goods from|માલ ક્યાંથી|माल कहाँ से
Goods into|માલ ક્યાં મૂકવો|माल कहाँ रखें
All places|બધી જગ્યા|सभी जगह
Quantity|જથ્થો|मात्रा
Count|ગણો|गिनें
Keep goods in more than one place? Add each godown here. The stock is then shown for each place.|માલ એકથી વધુ જગ્યાએ રાખો છો? દરેક ગોડાઉન અહીં ઉમેરો. પછી દરેક જગ્યાનો સ્ટોક દેખાશે.|माल एक से ज़्यादा जगह रखते हैं? हर गोदाम यहाँ जोड़ें। फिर हर जगह का स्टॉक दिखेगा।
Write what you counted. Leave an item empty if you did not count it.|તમે જે ગણ્યું તે લખો. જે માલ ગણ્યો નથી તે ખાલી રાખો.|जो गिना वह लिखें। जो सामान नहीं गिना उसे खाली छोड़ें।
Write what you counted for at least one item.|ઓછામાં ઓછા એક માલની ગણતરી લખો.|कम से कम एक सामान की गिनती लिखें।
What is missing counts as a cost in the profit, what is found makes it smaller.|જે ઓછું છે તે નફામાં ખર્ચ ગણાય છે, જે વધારે મળ્યું તે ખર્ચ ઘટાડે છે.|जो कम है वह लाभ में खर्च गिना जाता है, जो ज़्यादा मिला वह खर्च घटाता है।
Everything is as in the books: nothing changes.|બધું ચોપડા પ્રમાણે છે: કંઈ બદલાશે નહીં.|सब कुछ बही के अनुसार है: कुछ नहीं बदलेगा।
Bank accounts|બેંક ખાતાં|बैंक खाते
New bank account|નવું બેંક ખાતું|नया बैंक खाता
Bank account|બેંક ખાતું|बैंक खाता
Move money between two bank accounts|બે બેંક ખાતાં વચ્ચે પૈસા ખસેડ્યા|दो बैंक खातों के बीच पैसे भेजे
Money in it now (₹)|હાલ તેમાં પૈસા (₹)|अभी उसमें पैसे (₹)
Money from before stays in the first account. Rename that one to the name of your bank.|પહેલાંના પૈસા પહેલા ખાતામાં જ રહે છે. તેનું નામ બદલીને તમારી બેંકનું નામ રાખો.|पहले के पैसे पहले खाते में ही रहते हैं। उसका नाम बदलकर अपने बैंक का नाम रखें।
Quotation|કોટેશન|कोटेशन
Quotations|કોટેશન|कोटेशन
New quotation|નવું કોટેશન|नया कोटेशन
Open quotation|કોટેશન ખોલો|कोटेशन खोलें
Valid until|ક્યાં સુધી માન્ય|कब तक मान्य
Make it a sale|વેચાણ બનાવો|बिक्री बनाएँ
Became a sale|વેચાણ થઈ ગયું|बिक्री हो गई
Date has passed|તારીખ વીતી ગઈ|तारीख निकल गई
Open again|ફરી ખોલો|फिर खोलें
Closed|બંધ|बंद
No quotations yet|હજી કોઈ કોટેશન નથી|अभी कोई कोटेशन नहीं
Give a customer a price first, and make it a sale with one press when they agree.|પહેલાં ગ્રાહકને ભાવ આપો, અને તે હા પાડે ત્યારે એક દબાવે વેચાણ બનાવો.|पहले ग्राहक को भाव दें, और हाँ कहने पर एक बार दबाकर बिक्री बनाएँ।
Stock and accounts do not change until it becomes a sale.|વેચાણ ન બને ત્યાં સુધી સ્ટોક અને હિસાબ બદલાતા નથી.|बिक्री बनने तक स्टॉक और हिसाब नहीं बदलते।
It stays in the list, marked as closed.|તે યાદીમાં બંધ તરીકે રહેશે.|यह सूची में बंद के रूप में रहेगा।
Send on WhatsApp|WhatsApp પર મોકલો|WhatsApp पर भेजें
Open WhatsApp|WhatsApp ખોલો|WhatsApp खोलें
WhatsApp number|WhatsApp નંબર|WhatsApp नंबर
Message|મેસેજ|संदेश
Language of the message|મેસેજની ભાષા|संदेश की भाषा
Remind|યાદ કરાવો|याद दिलाएँ
WhatsApp opens with this message. Press send there. Without a number, WhatsApp asks who to send it to.|WhatsApp આ મેસેજ સાથે ખૂલશે. ત્યાં મોકલો દબાવો. નંબર ન હોય તો WhatsApp પૂછશે કે કોને મોકલવો.|WhatsApp इस संदेश के साथ खुलेगा। वहाँ भेजें दबाएँ। नंबर न हो तो WhatsApp पूछेगा कि किसे भेजना है।
Please check the WhatsApp number.|WhatsApp નંબર તપાસો.|WhatsApp नंबर जाँचें।
Batch|બેચ|बैच
Expiry date|એક્સપાયરી તારીખ|एक्सपायरी तारीख
Expiry dates|એક્સપાયરી તારીખો|एक्सपायरी तारीखें
Batch and expiry date|બેચ અને એક્સપાયરી તારીખ|बैच और एक्सपायरी तारीख
Batch and expiry date of what is in stock|સ્ટોકમાં છે તેની બેચ અને એક્સપાયરી તારીખ|स्टॉक में जो है उसका बैच और एक्सपायरी तारीख
First to expire|જે પહેલાં એક્સપાયર થાય|जो पहले एक्सपायर हो
No batch|કોઈ બેચ નહીં|कोई बैच नहीं
Barcode|બારકોડ|बारकोड
scan it here|અહીં સ્કેન કરો|यहाँ स्कैन करें
Find an item or barcode|માલ કે બારકોડ શોધો|सामान या बारकोड खोजें
Expires soon|જલદી એક્સપાયર થશે|जल्दी एक्सपायर होगा
Take out|કાઢી નાખો|निकालें
Take out of the stock|સ્ટોકમાંથી કાઢો|स्टॉक से निकालें
Nothing here yet|હજી અહીં કંઈ નથી|अभी यहाँ कुछ नहीं
Give a batch or an expiry date with a purchase.|ખરીદી સાથે બેચ કે એક્સપાયરી તારીખ આપો.|खरीद के साथ बैच या एक्सपायरी तारीख दें।
What it cost counts as a loss in the profit.|તેની ખરીદ કિંમત નફામાંથી નુકસાન તરીકે બાદ થશે.|इसकी खरीद कीमत मुनाफे में नुकसान गिनी जाएगी।
Download a backup|બેકઅપ ડાઉનલોડ કરો|बैकअप डाउनलोड करें
No backup yet|હજી બેકઅપ નથી|अभी बैकअप नहीं है
Made by itself every few hours. Keep a copy on a USB stick or another computer too.|દર થોડા કલાકે જાતે બને છે. એક નકલ USB કે બીજા કમ્પ્યુટરમાં પણ રાખો.|हर कुछ घंटे में अपने आप बनता है। एक कॉपी USB या दूसरे कंप्यूटर में भी रखें।
Entry|એન્ટ્રી|एंट्री
Details|વિગત|विवरण
Result|પરિણામ|नतीजा
Start|શરૂઆત|शुरुआत
Balance now|હાલની બાકી|अभी का बकाया
Your money now|હાલ તમારા પૈસા|अभी आपका पैसा
Together|બંને મળીને|दोनों मिलाकर
On sales|વેચાણ પર|बिक्री पर
On purchases|ખરીદી પર|खरीद पर
Collected on sales|વેચાણ પર લીધો|बिक्री पर लिया
Paid on purchases|ખરીદી પર ચૂકવ્યો|खरीद पर दिया
Credit carried forward|આગળ લઈ જવાની ક્રેડિટ|आगे ले जाने वाला क्रेडिट
To pay|ભરવાનો|भरना है
IGST / total|IGST / કુલ|IGST / कुल
Sales (without GST)|વેચાણ (GST વગર)|बिक्री (GST के बिना)
Cost of goods sold|વેચેલા માલની પડતર|बेचे माल की लागत
Gross profit|કાચો નફો|सकल लाभ
Expenses in all|કુલ ખર્ચ|कुल खर्च
Cost = moving average buying price of each item.|પડતર = દરેક માલનો સરેરાશ ખરીદ ભાવ.|लागत = हर सामान का औसत खरीद भाव।
What you own|તમારી પાસે જે છે|आपके पास जो है
Where it came from|તે ક્યાંથી આવ્યું|यह कहाँ से आया
Customers owe you|ગ્રાહકો પાસે લેવાના|ग्राहकों से लेने हैं
You owe suppliers|વેપારીઓને આપવાના|व्यापारियों को देने हैं
GST credit|GST ક્રેડિટ|GST क्रेडिट
GST to pay|ભરવાનો GST|भरने वाला GST
GST paid|ચૂકવેલો GST|दिया हुआ GST
GST collected|લીધેલો GST|लिया हुआ GST
Owner's money|માલિકના પૈસા|मालिक का पैसा
Owner put in cash|માલિકે રોકડ મૂકી|मालिक ने नकद डाला
Owner put money in the bank|માલિકે બેંકમાં પૈસા મૂક્યા|मालिक ने बैंक में पैसे डाले
Owner took cash|માલિકે રોકડ લીધી|मालिक ने नकद लिया
Owner took money from the bank|માલિકે બેંકમાંથી પૈસા લીધા|मालिक ने बैंक से पैसे लिए
Cash put in the bank|રોકડ બેંકમાં મૂકી|नकद बैंक में डाला
Cash taken from the bank|બેંકમાંથી રોકડ ઉપાડી|बैंक से नकद निकाला
Profit so far|અત્યાર સુધીનો નફો|अब तक का लाभ
Loss so far|અત્યાર સુધીનું નુકસાન|अब तक की हानि
Over 90|90 થી વધુ|90 से ज़्यादा
Money received settles the oldest sale first.|મળેલા પૈસા સૌથી જૂના વેચાણ સામે પહેલાં ગણાય છે.|मिले पैसे सबसे पुरानी बिक्री में पहले गिने जाते हैं।
Money in:|આવ્યા:|आए:
money out:|ગયા:|गए:
difference:|ફરક:|अंतर:
Cash book|રોકડ મેળ|नकद बही
Bank book|બેંક મેળ|बैंक बही
Money to collect, by age|કેટલા દિવસથી લેવાના બાકી|कितने दिन से लेने बाकी
Before|પહેલાં|पहले
Cash, bank, a person or an item|રોકડ, બેંક, વ્યક્તિ કે માલ|नकद, बैंक, व्यक्ति या सामान
IGST is used when the customer or supplier is in another state (by GSTIN or address). Check with your accountant before filing.|ગ્રાહક કે વેપારી બીજા રાજ્યના હોય (GSTIN કે સરનામા પ્રમાણે) ત્યારે IGST લાગે છે. રિટર્ન ભરતાં પહેલાં હિસાબનીશને બતાવો.|ग्राहक या व्यापारी दूसरे राज्य का हो (GSTIN या पते से) तो IGST लगता है। रिटर्न भरने से पहले मुनीम को दिखाएँ।
Add to|ક્યાં ઉમેરવી|किसमें जोड़ें
Stock items|સ્ટોકનો માલ|स्टॉक का सामान
Column name|કૉલમનું નામ|कॉलम का नाम
It holds|તેમાં શું હશે|इसमें क्या होगा
Text|લખાણ|लेख
Number|નંબર|नंबर
batch no|બેચ નંબર|बैच नंबर
Role name|ભૂમિકાનું નામ|भूमिका का नाम
Files|ફાઇલ|फ़ाइल
cashier|કેશિયર|कैशियर
Goods once sold will not be taken back|વેચેલો માલ પાછો લેવાશે નહીં|बिका हुआ माल वापस नहीं होगा
You get a temporary password to give them. They choose their own at the first login.|તમને એક કામચલાઉ પાસવર્ડ મળશે, તે એમને આપો. પહેલી વાર લૉગ ઇન કરતાં તેઓ પોતાનો પાસવર્ડ રાખશે.|आपको एक अस्थायी पासवर्ड मिलेगा, वह उन्हें दें। पहली बार लॉग इन पर वे अपना पासवर्ड चुनेंगे।
After this, nothing dated up to that day can be entered, changed or cancelled. Use it once a month is checked. Only you can open the books again.|આ પછી તે દિવસ સુધીની કોઈ એન્ટ્રી કરી, બદલી કે રદ કરી શકાશે નહીં. મહિનો તપાસ્યા પછી આ કરો. ફક્ત તમે જ ફરી ખોલી શકશો.|इसके बाद उस दिन तक की कोई एंट्री की, बदली या रद्द नहीं की जा सकेगी। महीना जाँचने के बाद यह करें। सिर्फ़ आप ही फिर खोल सकते हैं।
Only you, the owner, can manage people, roles and columns.|ફક્ત તમે, માલિક, યુઝર, ભૂમિકા અને કૉલમ બદલી શકો છો.|सिर्फ़ आप, मालिक, यूज़र, भूमिका और कॉलम बदल सकते हैं।
Enter sales|વેચાણ લખે|बिक्री लिखे
See sales|વેચાણ જુએ|बिक्री देखे
Change and cancel sales|વેચાણ બદલે અને રદ કરે|बिक्री बदले और रद्द करे
Enter purchases|ખરીદી લખે|खरीद लिखे
See purchases|ખરીદી જુએ|खरीद देखे
Change and cancel purchases|ખરીદી બદલે અને રદ કરે|खरीद बदले और रद्द करे
Enter money received or paid|મળેલા કે આપેલા પૈસા લખે|मिले या दिए पैसे लिखे
See payments|ચૂકવણી જુએ|भुगतान देखे
Change and cancel payments|ચૂકવણી બદલે અને રદ કરે|भुगतान बदले और रद्द करे
Enter expenses|ખર્ચ લખે|खर्च लिखे
See expenses|ખર્ચ જુએ|खर्च देखे
Change and cancel expenses|ખર્ચ બદલે અને રદ કરે|खर्च बदले और रद्द करे
Enter transfers (cash and bank, owner's money, loans, things you own)|ટ્રાન્સફર લખે (રોકડ-બેંક, માલિકના પૈસા, લોન)|ट्रांसफर लिखे (नकद-बैंक, मालिक का पैसा, लोन)
See transfers|ટ્રાન્સફર જુએ|ट्रांसफर देखे
Change and cancel transfers|ટ્રાન્સફર બદલે અને રદ કરે|ट्रांसफर बदले और रद्द करे
See items and stock|માલ અને સ્ટોક જુએ|सामान और स्टॉक देखे
Add, change and delete items|માલ ઉમેરે, બદલે અને કાઢે|सामान जोड़े, बदले और हटाए
See customers and suppliers|ગ્રાહક અને વેપારી જુએ|ग्राहक और व्यापारी देखे
Add, change and delete customers and suppliers|ગ્રાહક અને વેપારી ઉમેરે, બદલે અને કાઢે|ग्राहक और व्यापारी जोड़े, बदले और हटाए
See reports (profit, balance sheet, GST, day book, balances)|રિપોર્ટ જુએ (નફો, સરવૈયું, GST, રોજમેળ, બાકી)|रिपोर्ट देखे (लाभ, बैलेंस शीट, GST, रोज़नामचा, बकाया)
Export to Excel or CSV (only what they may see)|એક્સેલ કે CSV માં લઈ જાય (જે જોઈ શકે તે જ)|एक्सेल या CSV में ले जाए (जो देख सके वही)
Import from Excel or CSV (only what they may enter)|એક્સેલ કે CSV માંથી લાવે (જે લખી શકે તે જ)|एक्सेल या CSV से लाए (जो लिख सके वही)`.trim().split('\n').map(l => l.split('|'));

let lang = 'en';
try { lang = localStorage.getItem('books-lang') || 'en'; } catch { /* no storage: English */ }
const n = {gu: 1, hi: 2}[lang], map = new Map(n ? WORDS.map(w => [w[0], w[n]]) : []);

// lines the server makes, with names and amounts inside: [English, Gujarati, Hindi]; $1 stays as it is
const PAID = {'paid in cash': ['રોકડા', 'नकद'], 'paid by bank / UPI': ['બેંક / UPI થી', 'बैंक / UPI से'], 'on credit (udhaar)': ['ઉધાર', 'उधार']};
const part = t => (n && map.get(t)) || t;
const LINES = [
  [/^Sold to (.+)$/, 'વેચ્યું: $1', 'बेचा: $1'], [/^Bought from (.+)$/, 'ખરીદ્યું: $1', 'खरीदा: $1'],
  [/^Came back from (.+)$/, 'માલ પાછો આવ્યો: $1', 'माल वापस आया: $1'], [/^Sent back to (.+)$/, 'માલ પાછો આપ્યો: $1', 'माल वापस भेजा: $1'],
  [/^Received from (.+)$/, 'મળ્યા: $1', 'मिले: $1'], [/^Paid to (.+)$/, 'આપ્યા: $1', 'दिए: $1'], [/^Expense: (.+)$/, 'ખર્ચ: $1', 'खर्च: $1'],
  [/^Date: (.+)$/, 'તારીખ: $1', 'तारीख: $1'], [/^Note: (.+)$/, 'નોંધ: $1', 'नोट: $1'], [/^Amount: (.+)$/, 'રકમ: $1', 'रकम: $1'],
  [/^New customer or supplier: (.+)$/, 'નવો ગ્રાહક કે વેપારી: $1', 'नया ग्राहक या व्यापारी: $1'], [/^New item: (.+)$/, 'નવો માલ: $1', 'नया सामान: $1'],
  [/^Total (₹\S+) · (paid in cash|paid by bank \/ UPI|on credit \(udhaar\))$/, 'કુલ $1 · $2', 'कुल $1 · $2'],
  [/^Only (.+) in stock: (?:stock|it) will go below zero\.$/, 'સ્ટોકમાં ફક્ત $1 છે: સ્ટોક શૂન્યથી ઓછો થશે.', 'स्टॉक में सिर्फ़ $1 है: स्टॉक शून्य से कम हो जाएगा।'],
  [/^"(.+)" is a new item: it will be added\.$/, '"$1" નવો માલ છે: તે ઉમેરાશે.', '"$1" नया सामान है: यह जुड़ जाएगा।'],
  [/^"(.+)" is new\. Did you mean (.+)\?$/, '"$1" નવું નામ છે. શું તમે $2 કહેવા માગો છો?', '"$1" नया नाम है। क्या आपका मतलब $2 है?'],
  [/^(.+) \((\d.* to \d.*?)\)(:.*)?$/, (s, t, d, x) => part(t) + ' (' + d.replace(' to ', ' – ') + ')' + (x || '')], [/^(.+) \(as on (.+)\)$/, (s, t, d) => part(t) + ' (' + d + ')'],
  [/^(\d+-\d+) days$/, '$1 દિવસ', '$1 दिन'], [/^(Sale|Purchase|Payment|Expense|Transfer|Received|Paid|Goods back|Sent back) (#\d+)(, .+)?$/, (s, t, d, x) => part(t) + ' ' + d + (x ? ', ' + part(x.slice(2)) : '')],
  [/^(Sale|Payment) (#\d+) (?:to|from) (.+)$/, (s, t, d, x) => part(t) + ' ' + d + ', ' + x], [/^(Purchase) (#\d+) from (.+)$/, (s, t, d, x) => part(t) + ' ' + d + ', ' + x],
  [/^takes back #(\d+)$/, '#$1 પાછી લીધી', '#$1 वापस ली'], [/^No selling price · worth (.+)$/, 'વેચાણ ભાવ નથી', 'बेचने का भाव नहीं'],
  [/^(.+ × ₹\S+) less (\S+%) (= .+)$/, '$1 માંથી $2 છૂટ $3', '$1 में से $2 छूट $3'], [/^Stock count(?: in |, )(.+)$/, 'સ્ટોક ગણતરી: $1', 'स्टॉक गिनती: $1'], [/^Goods from (.+)$/, 'માલ $1 માંથી', 'माल $1 से'], [/^Goods into (.+)$/, 'માલ $1 માં', 'माल $1 में'], [/^From (.+) to (.+)$/, '$1 થી $2', '$1 से $2'],
  [/^New godown: (.+)$/, 'નવું ગોડાઉન: $1', 'नया गोदाम: $1'], [/^Only (\S+ .+) in (?!stock:)(.+)\.$/, '$2 માં ફક્ત $1 છે.', '$2 में सिर्फ़ $1 है।'], [/^1 item$/, '1 માલ', '1 सामान'], [/^(\d+) items$/, '$1 માલ', '$1 सामान'],
  [/^Bank account: (.+)$/, 'બેંક ખાતું: $1', 'बैंक खाता: $1'], [/^New bank account: (.+)$/, 'નવું બેંક ખાતું: $1', 'नया बैंक खाता: $1'], [/^Money in it now: (.+)$/, 'હાલ તેમાં પૈસા: $1', 'अभी उसमें पैसे: $1'], [/^Cash put in (?!the bank)(.+)$/, 'રોકડ $1 માં મૂકી', 'नकद $1 में डाला'], [/^Cash taken from (?!the bank)(.+)$/, '$1 માંથી રોકડ ઉપાડી', '$1 से नकद निकाला'],
  [/^Bank book, (.+)$/, 'બેંક મેળ, $1', 'बैंक बही, $1'], [/^Batch ([A-Z0-9][^,]*), expires (.+)$/, 'બેચ $1, $2 સુધી', 'बैच $1, $2 तक'], [/^Batch ([A-Z0-9][^,]*)$/, 'બેચ $1', 'बैच $1'], [/^Expires (\d.+)$/, '$1 સુધી', '$1 तक'], [/^Expired (.+)$/, '$1 ના એક્સપાયર થયું', '$1 को एक्सपायर हुआ'], [/^Take out of the stock: (.+)$/, 'સ્ટોકમાંથી કાઢો: $1', 'स्टॉक से निकालें: $1'],
  [/^⚠ (.+) expired on (.+)\. Don't sell it\.$/, '⚠ $1, $2 ના એક્સપાયર થયું છે. વેચશો નહીં.', '⚠ $1, $2 को एक्सपायर हो चुका है। न बेचें।'], [/^Last backup: Today$/, 'છેલ્લું બેકઅપ: આજે', 'आखिरी बैकअप: आज'], [/^Last backup: Yesterday$/, 'છેલ્લું બેકઅપ: ગઈકાલે', 'आखिरी बैकअप: कल'], [/^Last backup: (.+)$/, 'છેલ્લું બેકઅપ: $1', 'आखिरी बैकअप: $1'], [/^Quotation for (.+)$/, 'કોટેશન: $1', 'कोटेशन: $1'], [/^Valid until (.+)$/, '$1 સુધી માન્ય', '$1 तक मान्य'], [/^Quotation (QT\/\d+) becomes a sale$/, 'કોટેશન $1 વેચાણ બનશે', 'कोटेशन $1 बिक्री बनेगा'], [/^Close quotation (.+)$/, 'કોટેશન $1 બંધ કરો', 'कोटेशन $1 बंद करें'], [/^Open quotation (QT.+)$/, 'કોટેશન $1 ફરી ખોલો', 'कोटेशन $1 फिर खोलें'],
  [/^Saved quotation (\S+) for (.+)$/, 'કોટેશન $1 સેવ થયું: $2', 'कोटेशन $1 सेव हुआ: $2'], [/^Against bill (.+)$/, 'આ બિલ સામે: $1', 'इस बिल के सामने: $1'],
  [/^Sells at (.+?)( · worth .+)?$/, 'ભાવ $1', 'भाव $1'], [/^(.+) left$/, '$1 બાકી', '$1 बचा'],
  [/^Saved (sale|purchase|payment|expense|transfer)(?: return)? #(\d+)(.*)$/s, 'સેવ થયું #$2', 'सेव हो गया #$2'],
  [/^Change (?!and )(.+)$/, 'બદલો: $1', 'बदलें: $1'], [/^See all (\d+)$/, 'બધા $1 જુઓ', 'सभी $1 देखें'], [/^(\d+–\d+) of (.+)$/, '$2 માંથી $1', '$2 में से $1']];

if (n) {
  document.documentElement.lang = lang;
  // the letters of these scripts look smaller than English ones at the same size
  document.head.append(Object.assign(document.createElement('style'), {textContent: `@font-face{font-family:Indic;src:local("Noto Sans Gujarati"),local("Nirmala UI"),local("Lohit Gujarati"),local("Shruti");size-adjust:118%;unicode-range:U+0A80-0AFF}
    @font-face{font-family:Indic;src:local("Noto Sans Devanagari"),local("Nirmala UI"),local("Lohit Devanagari"),local("FreeSans"),local("Mangal");size-adjust:112%;unicode-range:U+0900-097F}
    body{--font:Indic,"Inter UI",system-ui,sans-serif;font-family:var(--font);letter-spacing:0}`}));
  const ours = new WeakMap();
  const say = t => {
    const s = t.replace(/^[^\p{L}\p{N}"₹]+/u, '').trim(), at = t.indexOf(s);  // a sign or space in front stays
    if (!s) return null;
    let out = map.get(s);
    if (!out) for (const l of LINES) if (l[0].test(s)) { out = s.replace(l[0], l[n] || l[1]).replace(/(paid in cash|paid by bank \/ UPI|on credit \(udhaar\))$/, x => PAID[x][n - 1]); break; }
    if (!out && s.includes(' · ')) { const all = s.split(' · ').map(x => (say(x) || x)); if (all.join(' · ') !== s) out = all.join(' · '); }
    return out ? t.slice(0, at) + out + t.slice(at + s.length) : null;
  };
  const text = node => {
    if (ours.get(node) === node.nodeValue || node.parentElement && node.parentElement.closest('script,style,textarea,.ex,[data-see],.said a')) return;
    const out = say(node.nodeValue);
    if (out !== null) { ours.set(node, out); node.nodeValue = out; }
  };
  const all = root => {
    if (root.nodeType === 3) return text(root);
    if (root.nodeType !== 1) return;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) text(w.currentNode);
    for (const e of [root, ...root.querySelectorAll('[placeholder],[aria-label]')]) for (const a of ['placeholder', 'aria-label']) {
      const v = e.getAttribute(a), out = v && say(v);
      if (out) e.setAttribute(a, out);
    }
  };
  new MutationObserver(list => { for (const m of list) if (m.type === 'childList') m.addedNodes.forEach(all); else if (m.type === 'characterData') text(m.target); else all(m.target); })
    .observe(document.documentElement, {childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ['placeholder']});
  all(document.documentElement);
}
const pick = document.getElementById('lang');
pick.value = lang;
pick.onchange = () => { try { localStorage.setItem('books-lang', pick.value); } catch { /* it stays for this visit only */ } location.reload(); };
}
