# Building the manual four-week baseline

The baseline is the answer key. It is built by hand from the order Excel, independently of the tracker, and the tracker must match it to the rupee for the same period. Any difference is a bug to explain, in either the baseline or the tracker.

Use [`baseline_template.xlsx`](baseline_template.xlsx). It contains formulas only, no data. Keep the filled copy under `data/real/`, which git ignores, and never commit it.

## Before you start

1. Confirm the open definitions with SuperYou and write the answers down (see [`COLUMNS_CHECKLIST.md`](COLUMNS_CHECKLIST.md)):
   - which date puts a line in a week (PO date by default);
   - the PO validity window;
   - how several GRNs for one line are treated (first GRN closes the line, or all GRNs within validity);
   - how returns after a GRN are treated.
2. Agree the four weeks (Monday to Sunday, IST) and the as-of date: the day the baseline is "as of".
3. Agree the scope: quick-commerce and marketplace POs only.

## Steps

1. **Copy the template** to `data/real/baseline_<period>.xlsx`.
2. **List the PO lines.** From the PO sheet of the order Excel, copy one row per PO line whose date falls in the four weeks into the *Lines* sheet:
   - PO number, PO date, channel, SuperYou warehouse, buyer warehouse, SKU, ordered quantity and unit price;
   - in *Source file / sheet / row*, write where each row came from.
3. **Check the ordered value.** *Ordered value* is quantity × unit price. If the source also has a line value, spot-check that it matches. Never use the PO header total.
4. **Add accepted value.** For each line, add up the accepted value on every GRN dated on or before the as-of date. A GRN covers the accepted part only. A line refused completely has no GRN, so its accepted value is 0.
5. **Mark closed lines.** Set *Closed?* to Y if, by the as-of date, any of these happened:
   - a GRN was issued (or, under the "all GRNs within validity" rule, the line is fully accepted or past validity);
   - the PO was cancelled;
   - the whole line was refused;
   - the PO validity ended.

   Otherwise set N.
6. **Read the formulas.** *Pending* and *Lost* fill in automatically. *Row check* must be 0 on every row. Pending and lost are never both non-zero on one row.
7. **Fill the summary sheets.** In column A of *By week*, *By channel*, *By SuperYou warehouse* and *By buyer warehouse*, type each key once: week starts, channel names, warehouse names. Each sheet must show *Balances? yes* on every row and *All keys listed? yes*.
8. **Compare with the tracker.** Load the same Excel into the tracker with the same as-of date and closure rule (`python scripts/load.py <file> --as-of YYYY-MM-DD`). Then compare every figure on the Week screen (Raised, Accepted, Pending, Lost by week, channel and warehouse) with the summary sheets.
9. **Explain every difference.** For each mismatch, open the PO list behind the figure (click the figure), find the line, and decide whether the baseline or the tracker is wrong. Write the answer in *Notes*. If the tracker's rule was wrong, change it and log the change in `DECISIONS.md`.
10. **Reconcile independently.** Run `python scripts/reconcile.py`, which recomputes the bridge from raw rows with plain pandas, and keep its output with the baseline.

## Tips

- Data-quality rows the tracker excluded (for example a non-numeric quantity) appear in its Data Quality view. Treat them the same way in the baseline, or fix the source and reload both.
- Keep the baseline to the four agreed weeks. Lines from other weeks belong to another baseline.
- Do not round. Keep rupees with paise if the source has them.
