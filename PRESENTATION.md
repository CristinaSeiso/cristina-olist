# How the dashboard fits together

## The one idea

The filter bar defines one market. The sections describe that market. The forecast is the only place where the seller rating scenario changes the answer.

## The order of the page

| Section | What drives it | The question it answers |
| --- | --- | --- |
| Filter bar | Months, comparison, regions, categories | What market are we looking at? |
| Performance | The market, current and comparison months | How is the business doing? |
| Assortment | The market, by category and product | What sells? |
| Geography | The market, by state or city | Where does it sell? |
| Sellers | The market, with an all-time quality strip | Who delivers it, and how good are they? |
| Forecast | The market's regions and categories, full history, seller scenario | What does the next month look like, and what does dropping low-rated sellers cost? |
| Where to act | The market, the excluded sellers, good-seller growth | Where should we replace the lost sales? |

## The chain, step by step

1. **Months and comparison** build two frames: the selected months and the comparison months. The comparison is either the same number of months immediately before, or the same months one year earlier.
2. **Regions and categories** narrow both frames. Every KPI, table, bar and growth chip uses them.
3. **The percentile** is a shortcut for choosing categories. It ranks categories on the selected months and comparison, then feeds the same category filter. It ranks across all regions on purpose, so choosing a region does not change which categories the percentile names.
4. **Sellers** uses the same market frame. The rating band strip is context: it shows how much of the market's delivered GMV sits in each all-time rating band. The band selector filters only the seller table.
5. **The forecast** uses the market's regions and categories but not the selected months. It always trains on the full history, because a few months is not enough training data. This is why moving the month picker does not move the forecast.
6. **The seller scenario** is the only lever inside the forecast. It removes sellers below the chosen all-time rating and refits. It changes the forecast, the gap and Where to act. It does not change the panels above, so the market you just presented stays stable.
7. **The gap card** compares two forecasts, all sellers and the selected rating cut, within the same regions and categories, for September 2018.
8. **Where to act** is the historical counterpart. It shows the excluded sellers' actual revenue in the selected months, split by category and state, next to the good-seller growth in those places.

## Three things to say out loud

**The months do not train the forecast.** The filter bar is the analysis window. The forecast always uses the full history and always starts after the data ends.

**There are two ratings.** The seller table shows the rating for the selected months. The rating band strip and the forecast scenario use the all-time rating with at least 10 rated orders. A seller can look better or worse in one window than in its full history. That is why the table rating and the band can disagree. Sellers with fewer than 10 reviews are unrated and stay in both forecast scopes, so the cut is "4+ or unrated".

**The gap is a forecast difference.** Both scopes are refitted, all sellers and 4+ or unrated. The gap is the difference between two models, not exactly the revenue the excluded sellers used to make. Where to act shows that historical revenue. The card and the section subtitle say which window each uses.

## A seven-minute walkthrough

1. Leave the scenario on **All sellers**, months **Feb-Jul 2018**, comparison **Previous period**. Walk the KPIs and the sales progression. This is the market.
2. **Assortment**: the categories and products that carry the period.
3. **Geography**: the location ranking and the map, filtered to the same market.
4. **Sellers**: average rating, distance to the promise, late share. Then the band strip: 69.3% of GMV comes from sellers between 4.0 and 4.9, 20.2% from 3.0 to 3.9, 1.1% from below 3.0, and 9.3% from unrated sellers. Read the strip as "how much of the business sits below 4 stars".
5. **Forecast**: all sellers forecast R$ 1.09M for September. Switch the scenario to **4+**. The gap card shows R$ 882.4k for the 4+ or unrated scope, a gap of R$ 206.2k, 18.9%, and 272 sellers excluded in this market. Sellers with fewer than 10 reviews stay in both scopes.
6. **Where to act**: the excluded sellers sold most in Bed Bath Table (R$ 200.8k, good sellers +6.0%), Computers Accessories (R$ 139.6k, +37.2%) and Health Beauty (R$ 88.5k, +52.6%). By region: SP (R$ 483.0k, +32.6%), MG (R$ 150.0k, +11.4%), RJ (R$ 144.8k, +5.0%).
7. Close with the rule: large gap plus growing good sellers means the gap is closeable there. Use the region and category filters to drill into the chosen area.

The numbers above are from the current extract and the default period. Re-read them on the day if the data changes.

## Questions you may get

**Why is TimesFM missing?** TimesFM is trained on total GMV. It is hidden when a region, category or rating filter changes the scope.

**Why does the forecast not follow the months?** More history makes a better model. The month picker is for analysis, not for training.

**Why is the table rating different from the band?** The table uses the selected months; the band and scenario use all-time with at least 10 reviews.

**Why is the gap not the excluded sellers' revenue?** Both scopes are refitted. The gap is the model difference. The focus list is the actual excluded revenue.

**Why only two comparison modes?** Months make the comparison natural: the same months before, or the same months last year. Custom dates add choices without adding insight.

**Is a seller below 4 stars "bad"?** The cut is a scenario, not a verdict. The band strip shows the distribution, and 3.0-3.9 is a quarter of the business. The point is to price the risk, not to label sellers.

## The rating band selector

The strip is a picture. The **Rating band** selector under it filters the seller table to one band, up to ten sellers, with a colored dot on each seller to show its all-time band. The cards and the market stay overall. This is a drill-down, not a page filter.
