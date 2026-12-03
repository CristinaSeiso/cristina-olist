# How the dashboard fits together

The current presentation script, with January–July 2018 numbers and the exact wording, is in **PRESENTATION_SCRIPT.md**.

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
| Where to find sellers | The market, the excluded sellers, good-seller growth | Where should we recruit more strong sellers? |

## The chain, step by step

1. **Months and comparison** build two frames: the selected months and the comparison months. The comparison is either the same number of months immediately before, or the same months one year earlier.
2. **Regions and categories** narrow both frames. Every KPI, table, bar and growth chip uses them.
3. **The percentile** is a shortcut for choosing categories. It ranks categories on the selected months and comparison, then feeds the same category filter. It ranks across all regions on purpose, so choosing a region does not change which categories the percentile names.
4. **Sellers** uses the same market frame. The rating band strip is context: it shows how much of the market's delivered GMV sits in each all-time rating band. The band selector filters only the seller table.
5. **The forecast** uses the market's regions and categories but not the selected months. It always trains on the full history, because a few months is not enough training data. This is why moving the month picker does not move the forecast.
6. **The seller scenario** is the only lever inside the forecast. It removes sellers below the chosen all-time rating and refits. It changes the forecast, the gap and Where to find sellers. It does not change the panels above, so the market you just presented stays stable.
7. **The gap card** compares two forecasts, all sellers and the selected rating cut, within the same regions and categories, for September 2018.
8. **Where to find sellers** is the historical counterpart. It shows the excluded sellers' actual revenue in the selected months, split by category and state, next to the good-seller growth in those places. It can rank by the size of the gap or by the growth of the sellers who stay.

## Three things to say out loud

**The months do not train the forecast.** The filter bar is the analysis window. The forecast always uses the full history and always starts after the data ends.

**There are two ratings.** The seller table shows the rating for the selected months. The rating band strip and the forecast scenario use the all-time rating with at least 10 rated orders. A seller can look better or worse in one window than in its full history. That is why the table rating and the band can disagree. Sellers with fewer than 10 reviews are unrated and stay in both forecast scopes, so the cut is "4+ or unrated".

**The gap is a forecast difference.** Both scopes are refitted, all sellers and 4+ or unrated. The gap is the difference between two models, not exactly the revenue the excluded sellers used to make. Where to find sellers shows that historical revenue. The card and the section subtitle say which window each uses.

## Walkthrough and numbers

See **PRESENTATION_SCRIPT.md** for the current January–July 2018 walkthrough, the cheat sheet and the Q&A. This file explains the logic; the script carries the numbers.

## Questions you may get

**Why is TimesFM missing?** TimesFM is trained on total GMV. It is hidden when a region, category or rating filter changes the scope.

**Why does the forecast not follow the months?** More history makes a better model. The month picker is for analysis, not for training.

**Why is the table rating different from the band?** The table uses the selected months; the band and scenario use all-time with at least 10 reviews.

**Why is the gap not the excluded sellers' revenue?** Both scopes are refitted. The gap is the model difference. The Where to find sellers list is the actual excluded revenue.

**Why only two comparison modes?** Months make the comparison natural: the same months before, or the same months last year. Custom dates add choices without adding insight.

**Is a seller below 4 stars "bad"?** The cut is a scenario, not a verdict. The band strip shows the distribution, and 3.0–3.9 is about one in five dollars of the business. The point is to price the risk, not to label sellers.

## The rating band selector

The strip is a picture. The **Rating band** selector under it filters the seller table to one band, up to ten sellers, with a colored dot on each seller to show its all-time band. The cards and the market stay overall. This is a drill-down, not a page filter.
