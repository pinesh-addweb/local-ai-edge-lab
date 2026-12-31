# Use cases

What people do with the app, and what must happen. Every line is run against the real server by
`make usecases` (about 20 seconds, no AI model needed). This file is written from `tests/test_usecases.py`:
change a case there, then run `python3 tests/test_usecases.py --doc`.

## Accounts and login

| No. | Who | Does | What must happen |
|---|---|---|---|
| A1 | Owner | Creates the user alpha1 and gives them the password | Alpha1 logs in, must choose an own password, then sees the books |
| A2 | Anyone | Types a wrong password many times | Is refused, then locked out for a while; nothing is told about who exists |
| A3 | Owner | Helps someone who forgot the password | The old password stops, a new temporary one works |
| A4 | Stranger | Opens the books without logging in | Is sent to the login page; no data comes out |
| A5 | Anyone | Logs out | The old session no longer opens anything |

## Roles and permissions

| No. | Who | Does | What must happen |
|---|---|---|---|
| R1 | Sales staff | Enters a sale | Allowed; but no profit, no cancelling, no purchases, no buying prices |
| R2 | Store keeper | Opens Entries | Sees purchases only, never sales or payments |
| R3 | Owner | Makes the role cashier and gives it to Ravi | Ravi can do exactly that from that moment |
| R4 | Accountant | Tries to make users, change roles or read the activity list | Refused: only the owner can |
| R5 | Owner | Takes someone's access away while they are logged in | Their next click shows nothing |

## Entries with the buttons

| No. | Who | Does | What must happen |
|---|---|---|---|
| E1 | Owner | Buys 20 bags and sells 2 on credit | Stock 18, Ramesh owes 2,400, we owe Kumar 20,000 |
| E2 | Owner | Fills a form wrongly (empty name, letters as a number, zero, date that does not exist) | A clear question, nothing saved |
| E3 | Owner | Enters a payment for an earlier day with a note | The card shows the date and the note before saving |
| E4 | Sales staff | Sells more than there is | A warning on the card; it can still be saved |
| E5 | Owner | Adds an own column (batch no) and uses it | The value is saved and shown in the list |

## Entries by typing

| No. | Who | Does | What must happen |
|---|---|---|---|
| T1 | Owner | Types "sold 5 bags rice to Ramesh at 1200 cash" | A card with the total worked out; saved after Save |
| T2 | Owner | Types in Hinglish ("ramesh se 2000 aaye", "2 bori chawal sita ko 1500 me becha") | Understood the same way |
| T3 | Owner | Forgets the rate | The item's selling price is used, or the app asks for it |
| T4 | Owner | Asks profit this month, who owes me money, stock, cash today, low stock | An answer at once, without the AI model |
| T5 | Owner | Types something nobody can read, with the AI off | A friendly example sentence, never a dropped connection |
| T6 | Anyone | Says the same sale in other words or another order | The same card every time |
| T7 | Anyone | Types money in or out in a few words | The right direction, person and amount |
| T8 | Anyone | Types something the app can't enter safely (a return without the item, a discount, two things at once, "did not sell") | A question, never a wrong card |
| T9 | Anyone | Names the day: yesterday, last monday, on 12 dec, 5/1/2026 | That date is on the card; the future is refused |
| T10 | Owner | Asks about one person or one item | Only that person's balance and entries, only that item's stock |
| T11 | Anyone | Types "help" or opens "What can I type?" | Examples for what their role allows, and every example really works |
| T12 | Owner | Types "add new stock for Biscuits 10box at 250" for an item that is already there | A purchase: the app asks who it came from, then shows the card; never a "new item" that fails at Save |
| T13 | Owner | Answers the app's questions one by one (who? at what rate?) in the chat | All answers are put together into one entry |
| T14 | Owner | Uses our own trained model, and it says "new item" for an item that exists | Still treated as a purchase |
| T15 | Anyone | Tells it in an unusual way (44 real-life sentences, English and Hinglish) | A right card or a question, at once; never a wrong card |
| T16 | Anyone | Says a discount in % in the sentence, in any of the languages | It is on the card, taken off before GST |

## The main chat

| No. | Who | Does | What must happen |
|---|---|---|---|
| C1 | Owner | Writes a sale in the main chat | A card with Save / No in the chat; nothing saved before Save |
| C2 | Owner | Answers the app's question with just "140" | The sale is completed with that rate |
| C3 | Owner | Says hi, asks 18% of 2500 and the EMI of a loan | Instant, exact answers; the books stay out of it |
| C4 | Person without a role | Writes a sale in the chat | Told to ask the owner; nothing is prepared |
| C5 | Anyone | Asks a normal question while the AI engine is off | A clear message, not an endless wait |
| C6 | Owner | Asks normal questions that sound like the books (what is gst, rice recipe, write an email to Ramesh) | The assistant answers, not the books |
| C7 | Anyone | Asks for a poem about rain, or why it rains | Not mistaken for a weather forecast |

## Changing and cancelling

| No. | Who | Does | What must happen |
|---|---|---|---|
| X1 | Accountant | Corrects a wrong quantity | Stock and balance are right again; the old entry stays in the history |
| X2 | Owner | Cancels the same entry twice | The second time is refused; stock is corrected once |
| X3 | Owner | Deletes an item or person | Works if never used; refused with the reason if entries use it |
| X4 | Two people | Change the same sale at the same moment | One wins, the other is told; never both |

## Long lists: pages, search, filters

| No. | Who | Does | What must happen |
|---|---|---|---|
| L1 | Accountant | Pages through 205 sales | 20 on a page, every sale exactly once, newest date first, the last page is short |
| L2 | Accountant | Searches by name, item or entry number, and by period | Only what matches, with the right count |
| L3 | Anyone | Opens a page number that does not exist | Gets the nearest page that does, never an error |
| L4 | Owner | Has 60 items and 60 customers | Both lists come in pages; totals still count everything |
| L5 | Owner | Has 20,000 entries (years of work) | A page still opens in well under a second |

## Stock, people and reports

| No. | Who | Does | What must happen |
|---|---|---|---|
| S1 | Owner | Reads the profit of the month | Sales − cost of goods − expenses, to the rupee |
| S2 | Owner | Receives the money Ramesh owes | Ramesh is settled and no longer under "You will get" |
| S3 | Store keeper | Sells down to the warning level | The item shows as Low on Home and in Stock |
| S4 | Colleague | Has the page open while the owner saves a sale | The page sees that the books changed and refreshes |

## In Gujarati (ગુજરાતી, or typed in English letters)

| No. | Who | Does | What must happen |
|---|---|---|---|
| G1 | Owner | Does all 47 operations in Gujarati | Every one gives the right card or answer, and is saved after Save |
| G2 | Accountant | Tries all 47 operations in Gujarati | Everything in the books works; users, roles, export and closing a month are refused and change nothing |
| G3 | Sales staff | Tries all 47 operations in Gujarati | Sales, money and stock work; the rest is refused and changes nothing |
| G4 | Store keeper | Tries all 47 operations in Gujarati | Purchases, items and stock work; the rest is refused and changes nothing |
| G5 | An own role (cashier) | Tries all 47 operations in Gujarati | Only money received and paid works |
| G6 | Person without a role | Tries all 47 operations in Gujarati | Nothing works, nothing changes |
| G7 | Anyone | Writes who gave and who got (રમેશને / રમેશે / રમેશ પાસેથી, ramesh ne / rameshe) | The right direction every time; not clear = a question |
| G8 | Anyone | Writes something that did not happen, is not clear or does not exist (નથી, ના આપ્યા, વેચીશ, કુલ, 31 ફેબ્રુઆરી) | A question in Gujarati, never a wrong card |
| G9 | Anyone | Writes Gujarati digits, number words, dates and GST (૫, પાંચ, બે હજાર પાંચસો, ગઈકાલે, 12 ડિસેમ્બરે, 18% GST) | The same numbers and dates on the card |
| G10 | Owner | Answers the app's questions in Gujarati (who? at what rate?) | All answers together make one entry |
| G11 | Anyone | Writes Gujarati in the main chat | The books answer what is theirs (card, stock, a question); the rest goes to the assistant |
| G12 | Anyone | Types "મદદ" or opens "What can I type?" | Gujarati examples for what their role allows, and every example really works |
| G13 | Owner | Uses Gujarati names for items, people and the shop | Saved, found, exported, imported and printed exactly as typed |

## Accounts like in Tally

| No. | Who | Does | What must happen |
|---|---|---|---|
| B1 | Owner | Sells several items in one bill, by sentence, and opens the invoice | One bill, one invoice number, GST split, the total in words; a name with < > stays text |
| B2 | Owner | Corrects or cancels a bill with several items | A new customer or payment moves the whole bill, the invoice number stays; the whole bill can be cancelled |
| B3 | Accountant | Enters goods that come back ("Ramesh returned 1 bag rice") | At the rate it was sold, off his balance, back in stock; refused if he never bought it; sales staff may not |
| B4 | Accountant | Types opening money, bank deposits, loans and the owner's money | Cash in hand and bank are right, to the rupee |
| B5 | Accountant | Opens the balance sheet, trial balance, profit and loss, ledgers and overdue money | Both sides are equal and all reports agree with each other |
| B6 | Owner | Closes a month that was checked | Nobody can enter, change, cancel or import into it, until the owner opens it; nobody else may close or open |
| B7 | Owner | Exports a report to Excel | A real file with numbers; only with the permissions to export and to see reports |
| B8 | Each role | Tries every kind of action, straight at the server | Exactly what the role allows, nothing more, whatever the page shows |
| B9 | Anyone | Misspells a name (Ramsh) | The card asks: did you mean Ramesh? |

## Import and export

| No. | Who | Does | What must happen |
|---|---|---|---|
| F1 | Owner | Exports sales to Excel and CSV | A real file with the same numbers as the list |
| F2 | Owner | Imports a price list with one bad row | Sees the bad row and why; the good rows are saved, existing stock untouched |
| F3 | Accountant | Exports or imports without permission | Refused until the owner allows it |
| F4 | Owner | Picks a wrong file (picture, empty, no titles) | A clear reason, nothing saved |

## When something goes wrong

| No. | Who | Does | What must happen |
|---|---|---|---|
| Z1 | Another website | Tries to post into the books through your browser | Refused |
| Z2 | Anyone | Sends nonsense instead of an action | A clear answer, the server keeps running |
| Z3 | Anyone | Uses names with quotes, < > or Hindi letters | Saved and shown exactly as typed |
| Z4 | Ten people | Save at the same moment | Every entry is there once and the stock is right |
