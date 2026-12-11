# Frozen tariff sources

The application is a historical ordinary-fare calculation at **1 June 2026**.
The four official PDFs were opened through web tools and downloaded on 10 December
2026. Their covers all state the same edition. Byte hashes are in
`data/application/catalogue.json` and `freeze.json`; local PDFs are in
`data/application/sources/`. No distance-price approximation is used.

| Source | Verified contents |
|---|---|
| [Frimobil T651.4, 1 June 2026](https://frimobil.ch/fileadmin/user_upload/public/Frimobil/T651.4_au_1er_juin_2026_FR.pdf) | Adult eligibility, zonal travel and ticket expiry; weekly/monthly/annual/Flexi100 terms; tables on pp.35–37 |
| [Alliance SwissPass T654, 1 June 2026](https://www.allianceswisspass.ch/de/index.php?download=2673&section=Downloads) | Adult GA, Half Fare, standalone GA month, national day and six-day cards; pp.54,57–58 |
| [Alliance SwissPass T658, 1 June 2026](https://www.allianceswisspass.ch/fr/asp/Telechargements?download=21470) | PLUS contributions, bonus order, refund of unused contributions and product values; pp.4,7,10–12,14 |
| [Alliance SwissPass T601, 1 June 2026](https://www.allianceswisspass.ch/de/?download=16350&section=Downloads) | Exact monthly expiry convention; §2.9.2, p.14 |

The live [BLS adult GA page](https://www.bls.ch/en/fahren/fahrausweise/abonnemente/ga-generalabonnement/ga-erwachsene)
already shows prices from 13 December 2026. Those prices were **not** mixed into
this snapshot. The [Frimobil FlexiAbo page](https://frimobil.ch/abonnements/abonnement-flexiabo)
also separates the tariff grid before and after that date and confirms activation
before boarding and 100 chosen days within one year.

## Registered second-class adult prices

All values below are CHF. Computation uses integer cents.

| Frimobil product | One zone | Two zones |
|---|---:|---:|
| Single, ordinary | 3.00 | 5.40 |
| Single, reduced | 2.30 | 3.20 |
| Day card, ordinary | 9.00 | 11.40 |
| Day card, reduced | 5.80 | 6.50 |
| Weekly | 36.00 | 41.00 |
| Calendar month | 71.00 | 81.00 |
| Annual | 639.00 | 729.00 |
| FlexiAbo 100 days | 328.00 | 374.00 |
| Monthly with PubliBike | 76.00 | 86.00 |
| Annual with PubliBike | 668.00 | 758.00 |

Single tickets cover unlimited journeys in their purchased zones for 60 minutes
(one zone) or 120 minutes (two zones), with each journey completed before expiry.
Day cards and activated Flexi days continue to 05:00 the following day. Registered
journeys are between 08:00 and 18:20, so no cross-midnight assumption is needed.

The first adult Half Fare is CHF 190/year; annual adult GA CHF 3995;
GA monthly contract CHF 355/month with six-month minimum; standalone adult GA
month CHF 440; national Half Fare day CHF 78 and six days CHF 468. PLUS deposits
are CHF 800/1500/2100 for credits CHF 1000/2000/3000. These values and conditions
are recorded separately from the regional prices.

## Catalogue completeness within the registered task

All 29 registered products/payment entries are either searched or have an explicit
tariff dominance check. The five regional durations and all Half Fare combinations
are considered. Flexi activations and remaining single/day/week/month purchases
are jointly optimised. Two Flexi cards cost more than one annual pass. National
day/month/year products cost more than regional coverage of the same interval.
PubliBike adds a service outside the stated objective and costs more.

PLUS cannot lower the optimum here: before the smallest CHF 800 deposit is used,
there is no bonus; after it is used, the regional annual fare of at most CHF 729
is cheaper. This argument still holds if unused contributions are refunded.
The check does not mistake PLUS for a half-price travelcard.

For fixed two-zone journeys, a one-zone period pass plus connecting singles cannot
beat both a two-zone period pass and two-zone day tickets. `dominance.json`
checks each registered period and every possible number of covered days, using
the conservative lower bound of one reduced connecting single per day. Two
partial subscriptions also cost more than full two-zone coverage of their
overlap. The application does not support journeys whose required zones vary
between days; those need a different coverage optimiser.

The catalogue explicitly excludes employer, school, family, disability, voucher,
group, child, animal and military offers when their eligibility is absent. It also
excludes seasonal or limited-inventory promotions, outside-community/modular
journeys, parking, bicycle hire, optional refunds and cancellation optimisation.
These are **task restrictions**, not claims that such products do not exist.
Thus “minimum” means minimum ordinary purchase outlay in this registered scope,
not the cheapest currently purchasable offer for every Swiss traveller.

Actual fixtures use dates 1 June–12 December 2026, age 30, first purchase, resident,
second class, one passenger, and explicitly supplied zones 10 or10+11. Unknown
routes or missing eligibility produce a stop/question, never a distance-based
zone guess. Annual and GA products need not win on this short regional horizon.
