# Guide to the application

Rock Vein Portfolio Manager keeps and analyses a portfolio of mining and oil companies. It runs on your own computer. It does not send buy or
sell orders and does not recommend buying or selling.

## Getting started [inicio]
The app is useful from day one without connecting anything: the screener, the ideas, the market and the example analysis
already work. To see your own portfolio:

1. In [Settings](/ajustes), choose the language and your tax residence.
2. Bring in your transactions. With Interactive Brokers, upload the Flex report or connect the account. With DeGiro, upload
   its files. For other banks, create a manual account in [Import](/importar).
3. Check in [Reconciliation](/cuadre) that the shares match those at the broker. If earlier years are missing, fetch them
   from there.
4. Open [Securities](/valores) and complete whatever appears under “Only this is missing”.
5. Connect what interests you in [Settings](/ajustes). Start with the SEC, which is free and brings news, insiders and
   accounts.

### Finding your way around
- The screens are at the top. “Data” is a menu with Transactions, Securities, Import and Reconciliation.
- The magnifying glass, or the / key, finds a company from anywhere and opens its page.
- The eye covers amounts and share counts with asterisks so you can share screenshots: it changes nothing else.
- The bell leads to the alerts and shows how many are unread.
- The question mark opens this help at the section for the screen you are on.
- “Settings” is another menu: “All settings”, the colours and “Sign out”.
- The rock, at the bottom right, opens the assistant, which answers from this same guide.
- Next to the name of each company you will see its symbol and the exchange where it trades, such as PNB · TSX. If only the
  country is known, the country is shown: the catalogue does not tell NYSE from NASDAQ.
- Anything that cannot be recovered, such as voiding a transaction or deleting an analysis, asks for confirmation.

### Tabs with a padlock
Tabs that are no use without their connector go last, with a padlock: Analysis without an AI, and Watchlist without the
SEC. Once it is set up they return to their place. Where figures are missing because of a connector you will see “Unlock
feature”, which explains what it is for, where to get it and what it costs, and opens that connector in Settings. Only the
person who manages the installation sees it. Tax goes last, as “Coming soon”, if the country is not Spain.

### Before signing in
The first thing you see is the presentation: what each part does, with made-up companies and figures. “Sign in” leads to
the sign-in screen. From there, “Back to the introduction” takes you to the beginning again.

On your own computer, with Docker or on Windows, the first time that screen creates your account, which stays on your
computer. If you already have one, it asks you to sign in. “Look around with a made-up portfolio” signs you in as a guest, without a password: everything can be seen
except the settings, and nothing is saved.

## Portfolio (/)
Value in euros, how it has evolved, exposure by metal, country, stage and currency, a map of projects and a table of
positions.

### Using it
- “Update” downloads the Interactive Brokers report, which comes out once a day, after the close. It needs the connection in
  Settings. It also refreshes the European Central Bank exchange rates.
- The period is chosen at the top and changes the chart, the position map and the table. With “Return” the chart stops
  showing the value.
- Selecting a metal, country, stage or currency filters the screen. The filter is removed at the top.
- Selecting a company opens its page: price, transactions, where the result comes from, trend, projects, analyses and news.
  From there you can follow it or “Create a price alert”.
- “Where the projects are” has two views. “Countries” colours the countries and filters when you select one. “Projects” places
  each project: hovering shows its stage, metals, deposit type, geological setting, rocks, age and measured, indicated and
  inferred resources, as far as each is known, plus the figures of the economic study if your latest analysis found them. Resources are those
  the company publishes, with a link to its website; some give only their own share, and that is shown. Zoom with the buttons, a double click or, after selecting the map, the wheel; a circle with a number groups
  several. The location of two in five projects in the catalogue is included; the rest are listed as “No known location”.
- The table of positions is sorted by selecting a column heading.

### Completing a project
“Search for missing data” is above the map, in the box of each project and on each company's page. It opens
“Complete projects”, with those not yet placed of the companies you hold and follow.

- **Location by hand:** type the latitude and longitude, for example copied from a map, and select “Save”. Decimals, degrees, minutes and
  seconds, and UTM with its zone are accepted. “Search on Google Maps” opens its website with the project's name and country; there,
  right-clicking the point copies its coordinates. If the point falls outside the project's country, it is not saved. Leave it blank to remove it.
- **With the AI:** this is optional, needs Claude connected and only searches when you select “Search for what is missing”: location, deposit type, geology,
  resources and reserves. It shows the estimated cost first. It reads each company's official website and the SEC, not SEDAR+ or ASX, which do not allow programs.
- Each item is saved only if it is written in the document, with its sentence, its link and its date if stated. If the tonnes, grade and
  content do not agree, it is discarded. Check them: the AI may have picked another area of the same property. “Remove” deletes one.
- While it searches, the screen says which company it is on. When it finishes, “What happened with each company” says how many documents it
  opened, what it saved and why it discarded the rest. If it is cut off, what is missing can be repeated straight away.
- Resources are estimated mineralisation; reserves are the part a study considers profitable to mine. They are shown separately and not
  added up, because many companies include reserves within resources. A project in exploration has no reserves.
- **What the AI receives:** the names of the companies you hold or follow with projects not yet located or missing data, and the names of those
  projects. It is not told which you own, and no quantities or amounts are sent. From a company's page, only that one is sent.
- What you type takes priority over the catalogue, and the catalogue over what the AI finds. What is not found is
  included again after three months, or sooner with “Search again”.

### What each figure means
- “Unrealised” is in the currency of each security and does not include dividends. The total result adds up sales, dividends
  and the currency effect; it is empty if transactions are missing, which you can complete in Reconciliation.
- In the exposure, a company with several metals or countries counts in full in each one, so the total can exceed 100%.
- The return leaves out what you add and withdraw: it is time-weighted if the reports follow one another and, if some are
  missing, the IRR for the period, not annualised. The screen says which one it is.

## Watchlist (/seguimiento)
Companies you watch without owning them, with a note of your own. It shows open-market insider transactions and news.

### Where the news comes from
- **US SEC:** press releases and insiders. It needs a contact email in Settings.
- **Newsfile:** a newswire where many Canadian companies publish. It needs nothing.
- **Mining Weekly:** press about Australia and Europe. It is marked “Press”, because a journalist writes it and it is not
  an official announcement by the company.
- For Newsfile and press you see the headline, the date and the link to their website, for 180 days. Switch them off in
  Settings, under “News feeds”.

### Using it
- Search for the company by name, symbol, metal or country and press “Follow”. If it is not there, open “Add one that is not
  in the catalogue”. Those in your portfolio are followed from their page.
- You write the note on the company page, and “Stop following” is next to it.
- “Update news” looks for what is new in all of them. The first SEC download can take several minutes. The others are read
  on their own while the application is on, and if a website does not answer, the screen says so.
- The AI can read a press release from the SEC: open it and look for “Analyse this press release with AI”. It costs money.

### YouTube videos
- On the page of a company in your portfolio or watchlist, “Search videos” brings analyses, interviews and podcasts from
  YouTube, including third-party ones. It needs a free Google key in Settings.
- The search suggests the name and, if known, the symbol with its exchange. You can change the text. If videos about another company appear, add a word, such as its metal.
- “Most recent” and “Most relevant” are the two orders YouTube offers. The star marks a favourite, and “Favourites only”
  leaves just those.
- Thumbnails are downloaded when you search. Results are deleted after 30 days, because YouTube requires it. Favourites stay, but without a title or picture until you search
  again.
- Each search uses two of the 100 free queries a day.

### Several watchlists
- “New watchlist” creates one; open it and, further down, you can rename or delete it. “All” shows them together.
- To sort companies into lists, tick them in the table and choose to move them, add them to another watchlist or remove
  them. You can also choose on the company page. A company can be on several, with the same note.
- Removing a company from the only watchlist it is on stops following it and deletes its note. When you delete a watchlist,
  the ones that were only there move to the first one, unless you ask to stop following them.
- Alerts, the screener and Market count the companies on every watchlist.

### What it does not cover
There is no free source with every announcement from Canada, Australia and the United Kingdom, so some news may be missing,
and companies that only publish there have no insider trades. Their page has links to the official registers. Newsfile and
press are only matched with companies in the catalogue, not with those you add by hand, and they do not trigger alerts.

### Resources and drilling in Australia
The page of some companies with projects in Australia shows the first resources they published for a deposit in 2025 and
their highlighted drilling intervals. They are published by Geoscience Australia, the national geological survey, and come
with the application. They are not all the company's resources and are not used in the analyses. If a company is not in
those tables, the section does not appear.

## Screener (/screener)
The whole catalogue in a table with filters. It does not use AI and costs nothing.

### Using it
- Start from one of the ready-made searches or combine filters. “More filters: signals and figures” has cash, market cap,
  insiders and press releases.
- Select a column heading to sort. The buttons above the table change which columns you see.
- “Save this search” keeps it at the top and tells you who enters and who leaves. Tick two to five companies and press
  “Compare” to see them in columns. “Download in Excel” takes the table with you.

### How it filters
- Metal, country and stage must be met by the same project. Everything is compared in US dollars.
- A missing figure is not a no: those companies are counted separately. Nothing is estimated.
- Accounts more than 200 days old appear in grey and do not count in the filters unless you ask for them.
- The price of companies not listed in the US and the money traded arrive little by little with the EODHD key, 15 companies
  a day.

## Ideas (/ideas)
Goes through the catalogue with fixed rules and brings up five companies at most, two per metal. It does not use AI. It is a
filter to know where to start, and its points are a criterion not tested against historical data.

### Using them
- Choose a metal or a market, if you like, and press “Find ideas”. Each idea gives its reasons, “What would invalidate it”
  and “Still to be checked”.
- Searches are saved so you can go back to them.

### How points are given
- They add: project under construction (+2) or in development (+1), no producing mine (+1), metal in an upward trend (+2),
  local currency falling (+1), insider buying within 90 days (+1, or +2 with two people), a press release showing progress
  (+1), cash for 24 months or generating cash (+1), and cash of 25% or more of the market cap (+1).
- They subtract: metal falling (−2), local currency rising (−1), less than half of the project (−1), a press release about a
  share issue or a problem (−1), cash for less than 12 months (−1) and 15% more shares in a year (−1).
- From 4 points the reasons are considered enough. It does not say whether a share is cheap.

## Market (/mercado)
Describes where metals, the dollar, rates, currencies and stock markets are heading. It does not predict.

### Using it
- At the top, live prices: a large chart, the latest changes and tables of metals, energy, miners, stock markets and your
  companies. Press a row or a catalogue tile to see it on the chart, over 15 minutes, 1 hour or the session.
- A figure lights up when its price changes. Each one carries its time and nothing moves without a new price. “Pause”
  holds it still.
- Gold, silver, platinum, palladium and copper refresh every 30 seconds, with no key. US prices need the free Finnhub key:
  up to 50 fixed securities stream continuously and the rest come every minute or two. Canada, Australia and the United
  Kingdom have no live price.
- If the day’s chart starts late, the application was off: the path is saved while it is running.
- Under “Metals exchanges”, one bar per exchange shows when it opens and closes today, in Madrid time, with the next London
  auctions below. Holidays are reviewed up to the end of 2027; after that, the screen warns you.
- Below are the London closes and lithium, the copper held in the warehouses of three exchanges and what funds are betting
  on in New York. They need no key: they refresh once a day and with “Update”. Each day’s closes are published in the early
  afternoon, and fund positions once a week.
- Choose an indicator and a period to see its chart with both averages. Each block says whether it helps or hurts miners.
- The trend of a security of yours needs 200 sessions of saved prices.

### What each figure means
- Long average: the average price over some 200 sessions. Upward trend: the price and its short average are above the long
  one; downward, both are below; no direction, if they disagree.
- Momentum: how much it has changed over 1, 3, 6 and 12 months. RSI: from 0 to 100, the speed of the move over some 14
  sessions; above 70 is a very fast rise and below 30, a very fast fall.
- Inventories: when they fall, metal is usually short in the near term; when they rise, there is usually a surplus. They
  also change when copper is moved from one country to another.
- Difference: fund contracts betting on a rise minus those betting on a fall. “Against the last year” places it between its
  low and its high. An extreme position does not say where the price will go.

## Your securities in the session (/sesion)
What you own and what you follow, live, one by one. Open it with “Live session” in Portfolio and Watchlist, or from Market.

### Using it
- At the top, how much the part of your portfolio with a live price moves in the session, as a percentage and in money, with its chart. It only counts the
  shares with a live price, and says what part of the portfolio they are. Currency moves are left out.
- Below, one card per security: price, change, path of the day, low and high, weight and contribution. Filter by portfolio or
  watchlist and order by move, gain, weight or name.
- Only what is listed in the US has a live price, with the free Finnhub key. If you bought the share in Canada, it shows the
  US one, in dollars.
- “Streaming” arrives within seconds; “In rounds”, every minute or two.
- “No live price” lists the rest, with their latest known close and the reason.
- There is no volume: the free source does not give the day’s total.

## Analysis (/analisis)
A team of AI agents studies a company. You need to connect an AI in Settings. There is an example that does not need it. An
analysis takes several minutes, and you see the estimated cost before sending.

### Requesting one
1. Search for the company by name or symbol. Searching sends nothing outside your computer.
2. Check the official website and the share price. You can add public documents of your own.
3. Read what is sent, to whom and how much it costs, and confirm it. You can close the page: the work goes on while the app
   is running.
4. If it stops halfway, what is done stays saved and “Continue” does not repeat it.

### How it works
- Steps: finding documents on the official website and the SEC (only with Claude), extracting figures with their quotation,
  geology, finances, risks, valuation, a devil’s advocate who tries to knock the analysis down, an auditor and the front page.
- The program checks that every quotation is in its document and does all the calculations. The AI proposes the assumptions
  you have not set.
- “Your analysis settings” opens from here or from Settings. It sets the return you require, long-term metal prices, the gap
  between scenarios, how cautious to be and some written instructions. The program puts the numbers into the calculations; the
  agents that give opinions follow the caution and the instructions. All of it is optional.
- Those settings apply to new analyses. In a finished one, “Settings it was made with” shows its own, and if today’s are
  different you can see the calculations with the current ones, free, or repeat the valuation, at a cost shown on the button.

### Reading the result
- It comes in six chapters, opened one at a time: Overview, Valuation, The company, Geology, Finances and risks, and Checks.
  The cards at the top switch between chapters, and each one has a traffic light and its reason.
- The program sets the colour with fixed rules, at no cost. It is a guide to find your way, not a recommendation. Grey means
  that data is missing.
- Overview: green if the thesis holds, amber if it holds with conditions and red if it does not, according to the devil’s advocate.
- Valuation: compares the base value with the share price. Green if it is 20% or more above, red if it is 20% or more below
  or if the share price is above all three scenarios, and amber in between. Without a value per share, it compares with the estimate based on assumptions.
- The company: the score for management. Green from 7, amber from 4 and red below that.
- Geology: what the specialist sees in favour and against. Green if there is more in favour and their confidence is not low,
  red if there are two or more things against and none in favour, and amber otherwise.
- Finances and risks: the worse of two answers on the front page, whether it makes money and whether it can pay what it owes. A
  likely risk with a high impact rules out green. Without a front page, it is decided as in Geology.
- Checks: green if the auditor approves, amber if they approve with reservations and red if they reject.
- Value per share: project, cash and other projects, minus debt and overheads, in today’s money. There are three scenarios:
  cautious, base and favourable. It is an estimate, not a price target.
- “Assumptions and calculations” lets you change price, cost or tax and see the effect: it is free and is not saved.
- “Metal price that justifies the share price” is the price at which the calculations would give what the share costs today.
- AISC is the all-in sustaining cost per ounce or pound: operation, royalties, maintenance and overheads.
- PEA, PFS and FS are the economic studies of a mine, from the most preliminary to the definitive one.
- The Lassonde curve is the usual path of a mining company’s share price: it rises with the discovery, falls while the project
  is studied and financed, and rises again close to production.
- A mining company that only explores has no value per share, but an estimate based on assumptions, with the cash and the
  possible metal. An oil company with no production or reserves shows its cash and the prospects weighted by probability.

### The documents read
- “Documents read”, at the top of the analysis, shows each document with what the agents read from it. A PDF opens in full,
  also at the page of each passage, and can be downloaded. For a web page, its text is kept.
- The copies are in your installation. Keeping them costs nothing, and they are deleted with the analysis if no other uses them.
- Analyses made before this feature do not have those copies: they show the passages read and the link to the original.
  Nor do documents you paste or SEC releases, for which the text is kept.

### Your notes
- “Write your conclusion”, in the Overview, saves your stance, what you think, what would change your mind and, if you like,
  your value per share, which appears next to the one in the analysis.
- “Add a note”, at the end of each chapter, saves a comment on it. “My notes” shows them all together.
- They are not sent to any AI, nor to the assistant, and they do not change the calculations or the traffic lights.
- When you update, redo or repeat an analysis, the notes move to the new one with their date. A second opinion from another AI
  starts without notes. They are deleted with the analysis.

### Comparing, updating and exporting
- The list says which AI made each analysis. “Compare results” puts together two to four finished ones for a company: value,
  verdicts, arguments and the assumptions that drive the results apart. It is free.
- “Ask another AI for its opinion”, in “More actions” inside an analysis, repeats it with the same documents, price and settings, without
  showing it what the first one concluded. It costs another analysis, minus the search. You must first add another AI to the
  list in Settings. Several agreeing does not guarantee they are right.
- “Update this analysis” reads only what is new and usually costs less than repeating it. Redo it in full if there is a new
  study or a merger, or if more than six months have passed.
- “Export as PDF” opens a version to save from the browser: summary or full report, in Spanish or English. The first
  translation has a cost, shown on the button. Your notes only appear if you tick “Include my notes”, and they are not
  translated.

## Tax (/fiscalidad)
Estimates Spanish income tax (IRPF) for the tax region chosen in “Settings”: common regime (also the Canary Islands, Ceuta
and Melilla), Navarre, Álava, Bizkaia or Gipuzkoa. With no region chosen it calculates nothing. For other countries it says
“Coming soon”, because there are no rules yet. It is not advice.

### Using it
- Choose the tax year at the top. The screen first says how much would be due and then shows the calculation, step by step.
- In “Try out what would happen if you sell”, tick positions and press “Simulate the sale” to see the effect on the tax.
- Simulating a sale sends no order.
- There is a report per year for your tax adviser, in Excel and PDF, always in Spanish.

### How it is calculated
- FIFO order of sale by ISIN, pooling all accounts and including commissions. The gain on shares is calculated in their
  currency and converted into euros at the rate on the day of the sale.
- If you sell at a loss and buy back within the period, the loss is deferred. Period: 2 months on US and Australian exchanges,
  and 1 year in Canada and the United Kingdom. Outside the US this is an interpretation.
- Losses offset gains and, in the common regime and Navarre, up to 25% of dividends and interest. In the Basque Country they
  do not reduce dividends or interest. What is left over lasts four years.
- Savings tax rates in 2026: from 19% to 30% in the common regime, from 20% to 28% in Navarre and from 19% to 28% in the
  Basque Country.
- In the Basque Country, in addition, the cost is updated with the coefficient for the year of purchase, and the first €1,500
  of dividends a year are exempt.

## Transactions (/operaciones)
List of entries, with filters by security, type, date and status. “Type” takes several at once.

### Adding or removing
- To enter something by hand you need a manual account, created in Import. Then open “Add a transaction”.
- You can enter buys, sells, dividends, withholding tax and fees by hand. Buys and sells take shares, price and fees; the rest,
  only the amount, as a positive number. London in pence is written GBX.
- “Void” takes a transaction out of the calculations and leaves it in the list, crossed out. To correct a figure, void it and
  enter it again.
- “To review” marks what the app could not interpret. Check it and press “Reviewed”.
- To do several at once, tick their boxes, or the one in the header for the whole page, and press “Mark as reviewed” or
  “Void the selected ones” at the foot of the list. The filter is kept.

## Securities (/valores)
Each security with its metal, country, stage and projects. It is filled in automatically from the catalogue, the analyses
and the broker’s report. What you correct always takes priority.

### Correcting a figure
- “Only this is missing” gathers what could not be classified.
- Open a security to see its projects and their source. “Add a project” adds another one and “Correct” changes one; inside,
  “Go back to the catalogue data” undoes the change.
- If the company recognised is not the right one, choose it from the list and press “Change”.
- “Add price” is for funds, private holdings and anything no broker updates.

## Import (/importar)
Uploads Interactive Brokers Flex reports in XML or a CSV from other banks using the template. Repeating a report does not
duplicate transactions. Manual accounts are created here.

### Interactive Brokers
- The Flex report is created on the broker’s website, under **Reporting** and **Flex Queries**, in XML format. If an essential
  field is missing, the import stops and says which one.
- If you save the Flex key and the query number in Settings, there is nothing to upload: just press “Update” in Portfolio.

### DeGiro
- DeGiro does not allow the account to be connected to other applications. On its website you export **Transactions** (since your
  first purchase), **Account statement** and **Portfolio** as CSV, and upload them here together. Repeating them duplicates
  nothing. You are never asked for its username or password.
- The cash balance is not imported from DeGiro. Prices are updated when you upload **Portfolio** again; if they are missing or
  more than 10 days old, the portfolio chart does not draw those days.

### Other banks
Type a name and press “Create account”. Then enter the transactions one by one in Transactions, or use “Download the
template”, fill it in and upload the CSV. If a line has an error, nothing is imported and it says which one.

## Reconciliation (/cuadre)
Compares the shares that result from the transactions with those Interactive Brokers declares. If they do not match, earlier
years are usually missing: “Fetch earlier years” downloads them, and it can take several minutes.

- If Interactive Brokers has nothing earlier to give and it still does not match, open “Add the missing purchase” and enter its
  date and price.
- While a security does not match, the portfolio uses the shares the broker declares, and its total result and taxes may be
  empty.

## Alerts (/alertas)
Alerts inside the app, with no emails. They are only checked while the app is running.

### What it alerts on
- As standard: a 10% move in companies you own or follow and 3% in gold, insider buys and sells, press releases, cash for less
  than 12 months, a company above 20% of the portfolio, and the saved screener searches.
- “Create a rule” adds rules on price, on moves and on weight. Further down you change them, mute them or turn them off.
- “Stop alerting on this” silences that rule for that company only.

## Settings (/ajustes)
Language of the screens and of what the AI writes, connection keys and AI usage.

### Colours
- “Dark”, “Light”, “Rock”, which has the colours of the presentation, and “Match system”, which follows the light or dark
  mode of your computer. You can also choose them in the menu at the top.
- They are saved in that browser. The analysis report in PDF is always light.

### Connections and data
- Tax residence: country and, in Spain, region. “Tax” depends on it.
- Connections, in three groups. Each one says where to get it and its price.
  - Data providers: SEC (free, a contact email), EODHD and Finnhub (free key for personal use),
    YouTube (free Google key) and the news feeds, which come switched on. In EODHD, “Test Canada” shows how late the Toronto price arrives
    during the session; no screen uses it yet.
  - Brokers: Interactive Brokers (Flex key, read-only) and DeGiro, which has no key and is imported with files.
  - AI connectors: artificial intelligence, pay as you go and with an API key. A chat subscription does not work.
- The AIs are a list. The main one makes the analyses; “Add an AI” lets you add up to ten to compare. They can be another model
  from the same provider, with the same key, or another provider with its own, which receives the documents. “Remove from the
  list” deletes its key and keeps its analyses.
- The squares with letters and colours next to each service belong to this app; they are not official logos.
- Type a key only in Settings, never in the assistant. Once saved it is not shown again, and it works at once, without
  restarting. Every change asks for the password.
- The maximum spending per analysis is set there. The usage is what the app records, not the invoice.

### Backups
- While the app is running, a backup is saved every day, and another one before each update of the program. The latest 14 daily
  ones are kept, and one per month for a year.
- They are in the **copias** folder, next to the app. They hold the portfolio unencrypted, but not the keys.
- The documents of the analyses are kept separately, only once, in the **documentos** folder inside it. If you move the
  backups somewhere else, take it too.
- On the same computer they do not protect against a breakdown or theft: take them to an encrypted external drive now and then.
- To go back to one, open the file **Restaurar.cmd**. Before changing anything it saves another backup of what there is.
- In the Windows app they are in `%LOCALAPPDATA%\Rock Vein\copias`. To go back to one, or to bring one from Docker, close the
  app and drag the file onto **Restaurar copia.cmd**. The keys have to be typed again.

### Connecting a service
1. Open the service in “Connections and keys”. “Where to get it” explains how to request the key.
2. Paste the key, type your password for the app and press “Save”.
3. If it says “On”, it works. “Needs checking” says what is wrong.

Only the first account created in the installation sees and changes the connections.

## The assistant [asistente]
The rock at the bottom right opens it. Grey and still means that no AI is connected: you connect one in Settings. It
answers from this guide and, if you leave the box ticked, from the analysis you have open. It does not see the portfolio,
the amounts, the taxes or the other analyses, and it cannot change anything or search the Internet.

- If there are several AIs, “Answered by” lets you choose which one, and below it says which provider the question goes to and
  how much it usually costs.
- When you switch to another AI, it also receives the conversation so far; “Clear conversation” avoids that.
- With Claude it starts with the model that reads documents, which is cheaper than the one for the analyses.

## Privacy [privacidad]
- The portfolio, the amounts and the taxes are stored in your installation. The app has no advertising and does not track what
  you do.
- The connection with the broker only reads: it cannot send orders.
- The AI receives public documents about the company you ask for and your analysis settings, never the portfolio. If you ask it
  to locate projects on the map, it receives the names of your companies with projects not yet located, without saying which you own. Do not write
  personal data in your instructions or in a question to the assistant.
- Automatic downloads from the SEC, Finnhub and EODHD ask for catalogue data regardless of what you own, so as not to reveal
  it. When you prepare an analysis, EODHD may receive the symbol of that company.
- The news feeds are read in full, the same for everyone, and the companies are looked up on your computer. Those websites
  see your internet address, not which companies interest you. When you open a story they do see which one.
- YouTube only receives something when you press “Search videos”: the text you see, your favourites for that company, your key
  and your internet address. Google can work out which companies interest you, but not whether you own them or how much.
- “See on X”, “View source” and the other links open other websites in your browser, and those websites do see your visit.

## If something is missing [problemas]
- **There is no line in the Portfolio chart.** It needs at least two complete reports from different dates. Each day you update
  adds a point.
- **The total result is empty.** Old transactions are missing. Fetch them in [Reconciliation](/cuadre).
- **A security is unclassified.** Complete it in [Securities](/valores).
- **The price of a fund is old.** Nobody updates it for you: enter it in Securities with “Add price”.
- **A company has no price or insiders.** It may only be listed or publish in Canada, Australia or the United Kingdom, where
  there is no free source. A dash means there is no figure, not that it is zero.
- **Alerts do not arrive.** They are only checked while the app is running, on Windows with the window open, and are never more recent than the data.
- **The portfolio does not update by itself.** With the Flex key saved, it updates when starting and every day from 8:00,
  Madrid time. The app has to be running.
- **“Update” fails.** The Flex key expires after a year at most. Create another one on the Interactive Brokers website and
  change it in [Settings](/ajustes).
- **An analysis has stopped.** Open it and read the reason. The provider account may be out of credit, or the maximum spending
  may have been reached. “Continue” picks up where it left off.
- **I cannot sign in.** After ten wrong passwords you have to wait up to fifteen minutes. There is no way yet to recover a
  forgotten password from the app.

## Words worth knowing [palabras]
- **Insider:** an officer, director or large shareholder who declares what they buy and sell of their own company.
- **Dilution:** when a company issues new shares, each of yours becomes a smaller part.
- **Exploration, development, construction and production:** the stages of a mine, from looking for the metal to selling it.
- **Grade:** how much metal there is in the rock, in grams per tonne or as a percentage.
- **Resources and reserves:** resources are the metal calculated from drilling. Reserves are the part a study shows can be mined
  at a profit.
- **Months of cash:** how long the cash lasts at the spending rate in the latest accounts.
- **Market cap:** the share price times the number of shares.
- **FIFO:** when you sell, the shares bought first are counted as sold first.
- **IRR:** a return that takes into account how much money was added or withdrawn, and when.
- **SEC:** the US stock market regulator. It publishes for free what companies declare.
