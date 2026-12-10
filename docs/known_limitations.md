# Known limitations

- Complete calendar years end in 2025. Land Registry can revise historical files and late registrations can change counts. Future revised releases require explicit approval, revalidation and refreshed aggregates.
- Medians describe observed sales and can change with the mix of transactions. Month-level CPIH converts purchasing power to March 2026 pounds. It does not control for property quality or composition.
- May 2026 ONSPD provides a shared geography for multiple historical decades. Postcodes can terminate or be reused and boundaries can change. Missing and unmatched postcodes remain in national statistics.
- Category A and the 30-sales-per-endpoint threshold are provisional. Combined totals include Category B. The historical duplicate-payload groups with distinct publisher IDs remain included.
- Category A region and property type history is annual. Country and combined region/type comparisons use published endpoints. [Postcode history](postcode_exploration.md) covers all observed postcode levels, with gaps where a selected key or population had no sales. There are no invented annual observations or maps.
- The dashboard checks local files and a live release signature on every rerun. It depends on the pinned evidence package and proper refresh discipline, including confirmation of old exports' provenance. The dashboard cannot detect every in-place database edit under unchanged identifiers.
- Current local configuration uses a superuser even though dashboard queries run read-only. Shared access needs a dedicated role, a reviewed private connection, a tested restore and properly managed credentials.
- The current Windows environment and two Edge desktop viewports were tested. Linux/macOS commands, mobile and assistive-technology accessibility, a clean team clone and shared concurrency remain unverified. Browser download coverage is described in the [audit](final_technical_audit.md).
