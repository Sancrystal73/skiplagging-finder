# Skiplagging Candidate Finder

## Generate candidates from route structure

- Run `python3 skiplag.py AUS YYZ --top 15` from the repository root. Default is the V1.1 corrected structural baseline; `--experimental` is the unvalidated V2-alpha research rerank.
- Keep the default same-country filter on: for AUS→YYZ, beyonds should be Canadian such as YOW or YQB, not US cities. Lift it only with `--any-country` when the user asks. If no same-country beyonds exist, say so; never silently fall back to cross-border beyonds.
- Present candidates short, one line per beyond: leading carrier plus alternatives (`1. SFO — AA | also AS/DL/UA/WN`). Structural ranking only; fares unverified. No savings bands and no confidence percentages — neither is calibrated. Add `--why` only when reasons are wanted.
- Define terms at first use in plain words. A hub is an airline home-base airport. Legs are the two booked flights: leg 1 taken, leg 2 skipped. Detour ratio is total booked distance divided by direct distance; near 1.0 is best.
- State confidence honestly: no calibrated percentage exists. Manual Hit@3 means a worthwhile cheaper ticket within the first three manual checks; it grades ranking, it is not the ranking algorithm. Leg-1 competition can erase a hub premium (AUS→YYZ nonstop $118 in Jan 2027; every beyond cost more).

## Price-check the shortlist manually

- Ask for travel dates if not given. Fares are date-specific; check the nonstop operates on that date first.
- Check Google Flights at normal human pace, a few searches only. Compare the cheapest nonstop into the destination against single-ticket options through the destination to each top beyond. Ignore self-transfer separate-ticket options.
- Never scrape fare sites like a bot, rotate proxies, or evade IP locks, CAPTCHAs, or access controls. If a site blocks or challenges, stop and report it.
- Report real prices beside structural ranking and say plainly when no candidate beats the nonstop.
- Never book a hidden-city ticket without explicit instruction naming the exact itinerary. Warn once, briefly: airlines prohibit hidden-city ticketing in their contract of carriage, checked bags go to the final city, and skipping a segment cancels the rest, so it suits one-way carry-on trips only.

## Maintain the tool

- Keep the repo short and clean. Production data ships as six candidate CSV parts under `data/` with `manifest.json` checksums and `.gitattributes` byte preservation. `research/features.csv.gz` is regenerate-on-build and not committed; raw DB1C downloads are never committed.
- Refresh route data from BTS T-100 operated segments when it ages. Canada–Canada legs come from OpenFlights with unknown freshness. Proofread against current operations before pushing; remove defunct carriers and ended routes.
- Batch GitHub pushes and verify the remote tree/head after pushing.
