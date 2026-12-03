# Presentation script: Olist seller quality dashboard

This is a presentation of the **tool**, not an analysis of Olist. Each section answers "what does this part do, and how would I use it". Numbers are proof, not the point.

The numbers use **January–July 2018** compared with **June–December 2017**. Re-read them on the morning of the presentation if the extract changes.

## Before you start

- Open http://localhost:8502 and restart the 8501 server if you present from there.
- Set **From month Jan 2018**, **To month Jul 2018**, **Comparison Previous period**, all regions, all categories, **All sellers**.
- Do not combine the two use cases. Reset the filter you changed between them.
- Keep the cheat sheet next to you.

---

## 1. Opening (45 seconds)

> "I work in media for the Amazon marketplace back home. My daily question is which products and categories to push. The media plan gets the attention, but the result depends on the retail side: seller quality, shipping, reviews. A perfect ad to a bad seller is money burned.
>
> I am not saying this is the exact tool I use at work. I took the question I face every day and adapted it to Olist. Olist is a Brazilian company that connects small sellers to big marketplaces like Amazon. It gets them listed, coordinates the shipping with partners, and earns when sellers sell. Strong sellers mean more revenue and a better reputation. Weak sellers do the opposite.
>
> This dashboard answers two questions: what should we push, and who can deliver it? Let me show you how it works."

---

## 2. The tour (3 minutes)

### One market

**Do:** point at the filter bar, then change one region so the page updates.

> "Everything starts here. Months, comparison, regions, categories. One rule: the filters define one market, and every panel follows. If I change a region, the KPIs, the tables, the map and the forecast update together. No copy-paste between tabs, no numbers from different windows."

### How the business is doing

**Do:** point at the KPI cards, then the line chart.

> "KPIs and the trend. The solid line is the period, the dashed line is the comparison. The space between them is growth. Here it is R$ 6.38 million and plus 44%, but the point is that the same filter drives every number on the page."

### What and where

**Do:** point at Categories, then Locations and the map.

> "Categories, products, locations and the map. Each panel has a ranking mode: top sales, bottom, fastest increase, fastest decrease. The map follows the region filter. You can go from a category to a map in one click."

### Who delivers

**Do:** point at the three seller cards, then the colored strip.

> "Sellers. Average rating 4.12 out of 5, deliveries about 12 days before the promised date, 7.9% late. The strip splits revenue by the seller's rating. I can click a band and the table shows the sellers inside it. That is the supply side, inspectable without leaving the page."

### What next and where to act

**Do:** point at the forecast chart, then Where to find sellers.

> "The forecast is always on. It trains on the full history, not just the months in the filter, so the outlook is stable. The chart shows the history and the September forecast with an 80% band. Below it, the focus list shows the excluded sellers' actual revenue and the growth of the sellers who stay. That is the action lens."

---

## 3. How the forecast works (1.5 minutes)

**Do:** scroll to the forecast, leave the scenario on All sellers.

> "I want to be transparent about the technical part, because a forecast is only useful if you trust it.

> We have **593 complete days, about 20 months of history**. That is enough for weekly patterns and the overall trend, but it gives us only one Black Friday and one Christmas. A longer timeframe would make the annual seasonality and the forecast stronger. This is the best we can do with the data we have, and it is already good enough to compare scenarios.

> The method is a **backtest**, a dress rehearsal. We hide the last part of the history, train on what came before, and check how close the forecast gets. We did it on **three separate windows of 41 days**, the same horizon we use for September.

> We tested **eleven different models**. Some are simple, like repeating last week or extending the trend. Some are statistical, like regression with calendar effects, exponential smoothing and SARIMA. We also tested **TimesFM 3**, a large model pre-trained on many time series.

> The best single model was not the winner. The **ensemble** was. It is the equal-weight average of the three models with the smallest errors on the backtest. Averaging them cancels out their individual mistakes. It is not a fixed recipe: the three members can change with the scope, and you can see them under Model details.

> On the recent backtest the ensemble missed by about **21%**. The best single model was around 23%, and simply repeating last week was around 35%. So the ensemble cut the error by roughly **38% compared with repeating last week**. The annual holdout, the one November in the data, scored about 24%. Same order of accuracy.

> That is why the forecast is the default. It is the most accurate thing we could build with this history, and it shows its uncertainty with the 80% band."

**Do:** open Model details.

> "If you want the receipt, this is it. The members, their error, and the ensemble's own error. Nothing is hidden."

**Do:** switch the scenario to 4+ stars, then back to All sellers.

> "One technical note. When we filter or apply a seller scenario, TimesFM disappears. It is trained on total sales, so it cannot speak to a filtered scope. The ensemble can."

---

## 4. Use case 1: which categories to push (1 minute)

This is the reporting use case. It matches the question from the opening.

**Do:** keep **All sellers**. Open the category filter, choose **Percentile**, **Sales**, **0.90 to 1.00**.

> "First, reporting. I want the outlook for the core. The top 10% of categories by sales is eight categories, 57% of the business. The September forecast for that core is R$ 586k. If we push anything, we defend and scale here."

**Do:** switch the percentile to **Growth**, **0.80 to 1.00**.

> "Now the watchlist. The fastest-growing 20% of categories is fourteen categories. They are only 6% of sales today, but they grew 437%. The forecast error is higher because the base is small. That is not the core. It is where the next core might come from.
>
> Two clicks, two different outlooks. Define a segment, get its forecast."

**Do:** back to **All categories**, percentiles off.

---

## 5. Use case 2: who can deliver (1 minute)

This is the action use case.

**Do:** set the seller scenario to **4+ stars**. Wait for the gap card.

> "Second, action. I want to know what the weak seller tail costs. The forecast drops from R$ 1.09 million to R$ 882k. The gap is R$ 206k, 19%, and 278 sellers are excluded in this market.
>
> Now I go to Where to find sellers. Ranked by growth, it points to São Paulo and computers first, because they are big holes with fast-growing good sellers. Ranked by gap, bed and bath and Rio appear as quality fixes. The tool does not tell me what to do. It gives me the two lenses to decide."

**Do:** switch **Rank by** to Biggest gap, read one line, switch back to Fastest growth.

---

## 6. Close (20 seconds)

> "Two questions, one screen. The category lens says where to push. The seller lens says who can deliver. The forecast says what happens next. That is the tool: a monthly report turned into a decision."

---

# Cheat sheet

**Three controls:** months and comparison, categories or percentile, seller scenario.

**Three questions:** how is the market, who delivers it, what next.

**Three numbers as proof:** R$ 6.38M and +44%, 57% of sales in the core, R$ 206k and 19% gap.

**Three technical anchors:** 593 days, 11 models, about 21% error, 38% better than repeating last week.

**Three moves:** filter, rank, drill.

---

# Q&A

**Why January–July?**
It is the calendar year to date, seven complete months. August is incomplete.

**Why plus 44%?**
The comparison is the seven months before, June–December 2017, and the current period still outgrew that base.

**Why four stars and not three?**
At three stars only five sellers and about 1% of revenue are excluded. At four stars it is 278 sellers and 19%. That is material.

**Why do the seller table and the strip disagree?**
The table uses the selected seven months. The strip and the scenario use the all-time rating with at least ten reviews.

**Why doesn't the forecast change with the months?**
It always trains on the full history. The months are the analysis window.

**Why does the seller panel still show the removed sellers?**
It is the evidence, the full market. The scenario is the what-if. Keeping it stable lets the audience compare the two.

**Is the gap the money we lose?**
No. It is a forecast difference between two refitted models. The Where to find sellers list is their actual revenue.

**Why keep unrated sellers?**
They are new. We cannot judge them yet, and excluding them would punish the sellers Olist needs to grow. The gap is conservative.

**What is the method exactly?**
An equal-weight ensemble of the three individual models with the lowest recent backtest error. The members are chosen per scope and shown under Model details.

**Why an ensemble and not one model?**
Because the models make different mistakes. Averaging the three best cancels some of them. On the backtest it beat every individual model, including the best single one.

**What models did you test?**
Eleven: last day, last week, trend, moving average, weekday average, regression with calendar effects, annual regression, seasonal profile, year over year, exponential smoothing, and SARIMA. Plus TimesFM 3 as a challenger.

**What is the error number?**
WAPE, the weighted average percentage error. Read it as the average miss per R$ 100 of sales. About 21% on the recent backtest.

**Why would more data help?**
More years mean more annual cycles. We have one Black Friday and one Christmas. A longer history would make the seasonal pattern and the forecast stronger.

**What is the 80% band?**
The range where 80% of the backtest errors fell. It shows uncertainty, not a guarantee.

**What is the percentile for?**
A shortcut for choosing categories. Top 10% by sales is the core assortment. Top 10% by growth is where the market is moving. It ranks on the selected months across all regions.

**Why is TimesFM missing when I filter?**
It is trained on total sales. A filtered scope is a different series, so it cannot speak to it. The ensemble can.

---

# Notes for the day

- The dashboard's **Where to find sellers** has a **Rank by: Fastest growth / Biggest gap** control. Fastest growth is the recruitment view. Biggest gap is the quality view.
- The growth view looks at the **ten largest gaps**, so tiny categories with huge percentages do not take over the list.
- The gap card is a **September forecast**. The Where to find sellers numbers are **actual Jan–Jul revenue**. Do not add them together.
- The **scenario label** under the seller cut says it applies to the forecast, the gap and Where to find sellers only.
- If the numbers move, change the months and re-read the same anchors: sales and growth, core share, gap and percentage.
