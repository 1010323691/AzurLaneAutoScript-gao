# 私の主人公へ

JP event starting 2026-12-16. The map layouts and reinforcements come from
[chapter_template.lua](https://github.com/AzurLaneTools/AzurLaneLuaScripts/blob/3e5505a273cc796f152f6f683494e2530d1822ce/JP/sharecfgdata/chapter_template.lua)
using `dev_tools/map_extractor.py` with server `JP`, chapter `2080001` and SELECT enabled.
The Japanese menu uses the grouped A/C and B/D stage selector.

| Normal | Hard | Size | Boss | Battles before boss (normal / hard) |
| --- | --- | --- | --- | --- |
| A1 | C1 | 9×7 | C2 | 3 / 4 |
| A2 | C2 | 9×7 | E3 | 4 / 4 |
| A3 | C3 | 9×8 | I5 | 4 / 5 |
| B1 | D1 | 9×8 | C8 | 4 / 5 |
| B2 | D2 | 10×8 | E7 or F7 | 5 / 6 |
| B3 | D3 | 9×10 | E5 | 5 / 6 |
| SP | | 9×10 | E5 | 7 |

## SP

The game data lists 14 enemies. In the JP client, C6, G6, D7 and F7 are
stationary elites with no normal enemy marker. The map initializes the
four elites and ten regular enemies explicitly.

## EXTRA

The extractor skips EXTRA in event-wide selection. Extracting 2080051 and
2080052 individually gives the same 9×7 layout for both difficulties.
One fleet starts at D6 and the boss is present immediately at F6.
These are single-battle challenges outside the farming stage sequence.

```
-- -- ++ -- -- -- ++ -- --
-- -- -- ++ ++ ++ -- -- --
-- ++ -- ++ ++ ++ -- ++ --
-- -- -- ++ ++ ++ -- -- --
-- -- ++ -- -- -- ++ -- --
-- -- -- SP -- MB -- -- --
-- -- -- -- -- -- -- -- --
```
