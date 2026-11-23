# Codex KPI Wall: release notes

## Unreleased

- Value Format "Currency" with Decimal Places never set now prints 2 decimals (it printed none), and the format pane shows that 2; a Decimal Places count you set, 0 included, is kept.
- Under an explicit Value Format (Currency, Number, Percent) the "vs target" line and the screen-reader name print the target in that same format ("$" and decimals included), on cards and on Wall cards tiles.
- A change or target percentage with no format of its own (the pill, its tooltip and the Wall cards tile tooltip) now prints with the report locale's decimal separator ("18,0%" in German), through the same formatter as every other number. A pill percentage too large to print reads "1.79E309%" (it read "Infinity%").
- A tooltip is never coarser than the card: under an explicit Value Format (Currency, Number, Percent) the value and target tooltips print the same text as the drawn headline and target line ("1,234.57", not "1235"), on cards and on every tile style.
- Value Format Number, Percent and Currency print through the same number formatter as Model format. Output is unchanged except that a value which rounds to zero prints "0.0" (it printed "-0.0") and a value exactly half-way at the chosen decimals rounds as Power BI does (1.005 at 2 decimals prints "1.00").
- A numeric card label, change label or Text-mode value prints through its column format ("1,234.5", "25.0%"; it printed the raw "1234.5", "0.25"), on cards and tiles; with no column format it prints a plain number. Text stays text.
- Under Value Format "Text" the target in a tile tooltip prints as it does on a card (the Value Format's decimals and grouping, "1,000.40"; it printed the model format, "1000").
- The "(exact)" line a tile tooltip adds under a value or computed change that shows as zero prints through the same number formatter as every other number: no thousands separator ("400100.5"; it printed "400,100.5"), and a value too small for plain digits in exponent form ("1E-20").
- Tile map under Value Format "Text": no tile draws a dashed zero line and the key line no longer explains one (a Text tile shows no number to measure against zero).
- Tile map under Value Format "Text": a Wall cards tile tooltip no longer lists a computed change or its "Calculated as" operands (the tile shows no number and no change pill).
- Value Format "Text": a number from 1e15 up with no format, General or a plain digit format ("0", "#,0", "0.00") prints in exponent notation ("1.5E+308"), on tiles (headline, screen-reader name, tooltip) and on cards; it printed every digit of the number (309 for 1e308). Certified 1.1.0.x printed the raw "1.5e+308" on cards; smaller numbers keep their format.
- Tile map too-small state: where the heading and message do not fit (160x100, 120x80), the heading goes and the message reads "Too small. Enlarge to see the regions." inside the card, clear of the corner accents, at 12px; it was cut off at the edges and ran under the accents. The full text stays in the hover title and screen-reader name; larger sizes are unchanged.
