# Codex KPI Wall: release notes

## Unreleased

- Value Format "Currency" with Decimal Places never set now prints 2 decimals (it printed none), and the format pane shows that 2; a Decimal Places count you set, 0 included, is kept.
- Under an explicit Value Format (Currency, Number, Percent) the "vs target" line and the screen-reader name print the target in that same format ("$" and decimals included), on cards and on Wall cards tiles.
- A change or target percentage with no format of its own (the pill, its tooltip and the Wall cards tile tooltip) now prints with the report locale's decimal separator ("18,0%" in German), through the same formatter as every other number. A pill percentage too large to print reads "1.79E309%" (it read "Infinity%").
