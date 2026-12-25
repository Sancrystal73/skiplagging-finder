# Skiplagging Candidate Finder

## Generate candidates from route structure

- Run the candidate tool from the local repo copy at `~/workspace/skiplagging-clean/` with `muse.exec`, for example `python3 ~/workspace/skiplagging-clean/skiplag.py AUS YYZ --top 15`. The GitHub source of truth is Sancrystal73/skiplagging-finder on main.

- Keep the default same-country filter on. A beyond city in a different country than the destination drags in preclearance and customs at the hidden city, so AUS to YYZ beyonds should be Canadian such as YOW or YQB, not US cities. Lift it only with `--any-country` when the user asks.

- Present candidates short, one line each, with the estimated savings band. Add `--why` only when the user asks for reasons, detour ratio, or legs.

- Define terms at first use in plain words. A hub is an airline home base airport where stopping there costs a premium and passing through prices cheap. Legs are the two booked flights, leg 1 taken and leg 2 skipped. Detour ratio is total booked distance divided by direct distance, near 1.0 is best.

- State the confidence honestly when asked. Checking the top 10 to 15 with none cheaper means roughly 95 percent confident no cheaper beyond exists that day for a hub destination, about 90 percent for a Canadian destination, about 85 percent for a non-hub. The residual is one-off fare anomalies no structural model can rule out.

- Treat the savings band as a structural estimate, never a fare quote. Leg 1 nonstop competition can erase the hub premium entirely, as Porter did on AUS to YYZ in January 2027 when the nonstop was 118 USD and every beyond cost more.

## Price-check the shortlist manually

- Ask for travel dates if the user has not given them. Fares are date specific and some nonstops do not operate daily, so check the nonstop exists on that date first.

- Use `browser.browse` to check Google Flights at normal human pace, a few searches only. Compare the cheapest nonstop into the destination against single-ticket options through the destination to each top beyond city. Ignore self-transfer separate-ticket options.

- Never scrape fare sites like a bot, rotate proxies, or evade IP locks, CAPTCHAs, or access controls. If a site blocks or challenges, stop and report it. Structure narrows the list so manual checking stays small and human.

- Report real prices beside the estimated bands and say plainly when no candidate beats the nonstop. Feed misses back into calibration discussion, such as adding a leg 1 competition signal.

- Never book a hidden-city ticket for the user without explicit instruction naming the exact itinerary. Warn once, briefly, that airlines prohibit hidden-city ticketing in their contract of carriage, checked bags go to the final city, and the return leg cancels if the outbound is skipped, so it suits one-way carry-on trips only.

## Maintain the tool

- Keep the repo short and clean. The first real-time scraping version was deleted entirely and stays deleted.

- Batch GitHub pushes to minimize approval cards, and verify the remote tree or head commit after pushing. Full candidate data ships as three text CSV parts under data because one large file exceeds the push size limit.

- Refresh route data from BTS T-100 operated segments when it ages. Canada to Canada legs come from OpenFlights and are the dated slice. Proofread against current operations before pushing, and remove defunct carriers and ended routes.

## Available connectors

- [GitHub](/opt/hatch/connectors/github/CONNECTOR.md) for reading and pushing the skiplagging-finder repository.

- Use `muse.connector_search` to find other connectors and `muse.skill_search` to find related skills.

- If nothing here fits, look on the web for a maintained API or MCP server and set it up with [Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md), or build a custom connector.

## Websites

- [Google Flights](https://www.google.com/travel/flights) for manual price checks of the shortlist. Carry in the exact dates, the nonstop pair, and each beyond city, and verify single-ticket routings through the hidden city.
