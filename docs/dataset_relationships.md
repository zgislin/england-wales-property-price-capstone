# Dataset relationships

The assessment used all **1,004,363** rows in the local 2025 Price Paid snapshot. It counted how often each transaction key appeared on the lookup side. The profiler did not write a merged dataset.

| Lookup | Matched transactions | Match rate | Unmatched transactions | Rows from an inner join | Rows from a left join |
| --- | ---: | ---: | ---: | ---: | ---: |
| ONSPD, all postcodes | 1,001,544 | 99.719325% | 2,819 | 1,001,544 | 1,004,363 |
| ONSPD, England and Wales only | 1,001,544 | 99.719325% | 2,819 | 1,001,544 | 1,004,363 |
| ONSPD, current postcodes only | 1,000,778 | 99.643057% | 3,585 | 1,000,778 | 1,004,363 |
| CPIH, monthly observations only | 1,004,363 | 100% | 0 | 1,004,363 | 1,004,363 |

Percentages use the entire property snapshot as the denominator. Of the 2,819 postcode-unmatched transactions, **2,590** had a blank postcode and **229** had a nonblank postcode. Those 229 rows contained **134 distinct unmatched postcodes**. The **561,612** distinct property postcodes that matched all resolved to England or Wales in this directory. **766** transactions matched **645 distinct terminated postcodes**, so a current-only filter would lose those matches. Of transactions with nonblank postcodes, **99.9771%** matched.

All 12 transaction months matched one valid monthly observation each. Both lookup keys resolved for **1,001,544** transactions. With both joins performed as left joins, **1,004,363** transactions would remain. With both as inner joins, **1,001,544** would remain. An inner join keeps rows that found a match. A left join keeps every transaction and leaves missing lookup attributes empty.

## Join keys and cardinality

| Left side | Right side | Observed relationship | Future design implication |
| --- | --- | --- | --- |
| Price Paid postcode | ONSPD `pcds` | Many transactions can use one postcode. Each matched postcode has one row in this release. | Uppercase and remove whitespace on both sides. Preserve the source postcode. A missing or unmatched postcode needs a nullable geography reference or explicit unresolved state. |
| First day of Price Paid transfer month | L522 month | Many transactions use one monthly index value. | Use a monthly date key with a series and release context. Keep the annual and quarterly observations out of the monthly lookup. |
| ONSPD `ctry25cd`, `rgn25cd`, `lad25cd` | Country, region and local authority lookup codes | Candidate many-to-one relationships. This run measured directory coverage and inspected supplied lookup files. | Validate lookup-code uniqueness and treatment of pseudo and blank codes before enforcing references. Use the England and Wales country filter independently of region availability. |

There were **zero** postcode or CPIH keys with multiple lookup matches among these transactions. Consequently there were **zero** many-to-many keys and no join-driven inflation in transaction counts. Loading multiple directory releases under a postcode-only key or multiple CPIH releases under a month-only key could cause fan-out. For example, one transaction would be returned twice if its lookup key had two matching rows. Constrain a join to one intended release and validate right-side uniqueness before aggregating prices or counts.

## Matching and interpretation

- Use normalized `pcds` as the unit-postcode key. `pcd7`, `pcd8` and `pcds` are alternative representations of the same value. For standard unit postcodes, the outward code gives the district and its leading letters give the area. Combining the outward code and first inward digit gives the sector.
- The country codes for England and Wales are `E92000001` and `W92000004`. The nine `E12…` codes are English regions. Map Wales using its country code, since `W99999999` is the directory's region pseudo code.
- ONSPD represents recent or most recent occurrences and contemporary geography. A terminated postcode may still be useful. A reused postcode can point to a newer location, and the directory removes the previous occurrence after reuse. Uniqueness within May 2026 establishes lookup cardinality for this release. It cannot establish historical location accuracy. Compare introduction and termination months with the sale month as diagnostics and consider dated directories or historical geography sources before interpreting changes back to 1995. At month resolution the order of events within the same month is unknown. See sections 6–7 and 12 of the user guide in the [ONS release package](https://www.data.gov.uk/dataset/d416ce0f-8c63-4ab8-9a43-2908242391a3/ons-postcode-directory-may-2026).
