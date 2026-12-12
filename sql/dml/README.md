# Data Manipulation Language (DML)

Store SQL scripts that add, update or remove data here, such as `INSERT`, `UPDATE` and `DELETE` statements.

Use descriptive filenames and document any required execution order or input data in the main [README](../../README.md). Keep statements that define the database structure in [sql/ddl/](../ddl/README.md).

These scripts run through the Python setup/load commands, which bind source IDs as parameters and control the transaction:

| Script | Inputs and result | Why it works this way |
| --- | --- | --- |
| [promote_geography.sql](promote_geography.sql) | One validated staged ONSPD snapshot becomes typed geography rows. | Compact postcode keys make spacing irrelevant to joins; optional blank codes and termination dates become `NULL`. |
| [promote_transactions.sql](promote_transactions.sql) | Staged property rows plus selected geography/CPIH IDs become transaction facts. | Left joins retain missing references. Snapshot-aware keys prevent duplicate matches, and status fields explain why a postcode did not resolve. |
| [validate_development.sql](validate_development.sql) | Small synthetic rows exercise constraints during setup, then the caller rolls them back. | Negative source IDs avoid advancing real identity values. Expected violations prove duplicates and invalid links are rejected while revisions, extreme prices and unresolved sales survive. |

Load the reference dimensions before promoting transactions because a matched postcode or CPIH month must exist in its selected snapshot. The fact grain remains the original file position, so revised UUIDs are kept for audit and the analytics layer chooses the approved reporting release later.
