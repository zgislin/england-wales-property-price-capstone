# Initial load validation report

Measured on 1 December 2026 in the dedicated `property_capstone_dev` database. PostgreSQL reported version 19.0. The connection was verified before loading. All three publisher snapshots and the extracted national postcode CSV passed the acquisition manifest checks.

## Source and database reconciliation

| Metric | Profiled source | Database after load |
| --- | ---: | ---: |
| Price Paid staging records | 1,004,363 | 1,004,363 |
| Price Paid fact records | 1,004,363 | 1,004,363 |
| National postcode rows and unique normalized keys | 2,726,477 | 2,726,477 |
| Terminated postcode rows | 917,415 | 917,415 |
| CPIH physical source rows | 667 | 667 in staging |
| CPIH monthly observations | 466 | 466 in core |
| March 2026 index | 140.8 | 140.8 |
| Transactions with a postcode match | 1,001,544 | 1,001,544 |
| Transactions with missing postcodes | 2,590 | 2,590 |
| Transactions with unmatched nonblank postcodes | 229 | 229 |
| Distinct unmatched nonblank postcodes | 134 | 134 |
| Postcode match rate | 99.719325% | 99.719325% |
| Transactions with a monthly CPIH match | 1,004,363 (100%) | 1,004,363 (100%) |
| Median nominal price | £285,000 | £285,000 |
| Minimum / maximum nominal price | £1 / £793,020,000 | £1 / £793,020,000 |
| Category B records | 172,842 | 172,842 |
| Category B prices at or above £100 million | 12 | 12 |

The requested measures matched the profile. CPIH staging has 201 more rows than the core monthly lookup by design. This comprises 8 metadata pairs, 38 annual observations and 155 quarterly observations. The source file registry assigned ID 1 to Price Paid 2025, ID 2 to the 18 November 2026 CPIH release and ID 3 to May 2026 ONSPD.

The geography helper resolved 2,277,064 England, 142,084 Wales, 230,924 Scotland, 63,240 Northern Ireland, 7,058 Channel Islands and 6,107 Isle of Man directory rows. It found 7,061 with no resolved region name and 13,165 with a nonblank local authority code absent from the supplied lookup. These records remain in core with the original codes. The 2,417 legacy postal formats remain eligible for matching and have no standard subdivisions in the Python helper.

## Execution

- Initial load and commit completed in **436.08 seconds**. It staged all source records and promoted the three lookups before the fact table.
- The replay completed in **63.72 seconds**. It verified the same files and snapshot IDs, took the read-only replay branch, and returned the same counts, match rates and price metrics. The property type lookup contained five rows.
- A separate read-only query joined the committed fact rows back to both dimensions. It returned **1,004,363** rows and **1,004,363** distinct publisher UUIDs. All **1,001,544** postcode matches resolved to England or Wales, **766** of them to terminated postcodes. All **1,004,363** rows matched CPIH.
- Both load commands exited successfully. **24 automated tests passed**, including six added tests for cleaning, staging and replay behavior.
