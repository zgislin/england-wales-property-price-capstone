# Security review

## Local dashboard account

The dashboard uses `dashboard_reader` with a separate password. Its database connections open read-only transactions and have narrow SELECT grants on the national cache and release metadata, plus EXECUTE on the growth function. It has no role memberships, schema creation, temporary-table or fact-table permissions. Ingestion and maintenance continue to use the administrator from `.env`. The grant file applies only to `property_capstone_dev`. [Grant script](../sql/dcl/dashboard_reader.sql)

### Set or rotate the password

The local setup saved a generated password in `.env.dashboard`. To choose a different password, connect as your local administrator with PostgreSQL's `psql -W` and run `\password dashboard_reader` at its prompt. Type the new password in the hidden prompts. Open your local `.env.dashboard` in the editor and update the value after `DASHBOARD_PGPASSWORD=`. On a fresh setup copy `.env.dashboard.example` first. Keep your administrator login and password in `.env` under `PGUSER` and `PGPASSWORD`. Both real files are Git-ignored. Prefer a strong password manager generated password and keep it out of chat and command arguments. A pre-existing `DASHBOARD_PGPASSWORD` environment variable overrides the file.

### Recreate the local account

In `psql` connected as administrator to the intended working `property_capstone_dev`, create the login, set the password using the hidden prompt, and apply the grants from the repository root.

```sql
CREATE ROLE dashboard_reader LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOINHERIT NOREPLICATION NOBYPASSRLS;
```

```text
\password dashboard_reader
\i sql/dcl/dashboard_reader.sql
```

The local PostgreSQL host-based authentication file also has these role-specific rules **before** the general rules. PostgreSQL uses the first matching rule. Keep a small protected copy of the original configuration and validate with `pg_hba_file_rules` when applying changes. The last two lines prevent this role from connecting to other databases even when those databases grant CONNECT to PUBLIC. Other administrator authentication rules retain their existing order.

```text
local   property_capstone_dev   dashboard_reader                        scram-sha-256
host    property_capstone_dev   dashboard_reader   127.0.0.1/32         scram-sha-256
host    property_capstone_dev   dashboard_reader   ::1/128              scram-sha-256
local   all                     dashboard_reader                        reject
host    all                     dashboard_reader   all                 reject
```

The Streamlit listener binds to loopback. PostgreSQL currently listens on all interfaces, with the existing HBA allowing only loopback password authentication. For additional defense in depth, consider a separately scheduled change to PostgreSQL's `listen_addresses` to use loopback only. This requires a server restart. Never add internet-facing authentication rules or port forwarding for this project.

### Verification on 2 December 2026

- PostgreSQL reported `dashboard_reader` connected to `property_capstone_dev`. A connection attempt to the maintenance database was rejected by the role-specific authentication rule. The administrative connection still worked.
- The full dashboard release loaded using the restricted login. There were **37** selected snapshots and all **62** national result rows matched the validated export. All five pages rendered in a local Edge session.
- Permission checks confirmed no superuser, database creation, role management, replication, bypass-RLS flags or role memberships, no CREATE on the required schemas and no access to staging or the default public schema. PostgreSQL rejected INSERT, UPDATE, DELETE, CREATE TABLE and DROP TABLE with insufficient privilege when tested against disposable objects inside a rolled-back transaction.
- All **55 tests passed** with live checks enabled. A separate administrative read found **31,258,759** fact rows. 

## Final audit context

| Finding | Risk and action |
| --- | --- |
| The final audit found a superuser dashboard login. | Resolved by the dedicated local reader above. Administration keeps its separate connection. |
| `.env` and environment overrides are ignored. `.env.example` uses local settings, a sample username and a blank password. Streamlit secrets, raw data, virtual environments, caches, and historical artifacts are ignored. | The audit checked paths and tracked filenames without reading the local password. The root PostgreSQL connector enforces the loopback host and dedicated database. Never put password files, terminal screenshots or DSNs in a PR. |
| Generic backup patterns were absent. | Fixed the ignore rules for dump, backup, bak, compressed SQL, partial-file suffixes and the root backups folder. Use the backups folder or approved external storage for plain SQL exports because source SQL must remain trackable. Check the staged diff and run the team’s approved secret scanner before submitting. |
| Data access is through fixed statements or bound values. COPY uses identifier composition. UI filters operate on aggregates in Python. | Preserve this pattern. The dashboard returns an actionable connection message without the underlying exception. Keep detailed operator logs private. |
| Current HMLR yearly selections include publisher HTTP links. SHA-256 is generated and checked locally. | A matching checksum proves the bytes stayed consistent after receipt. It does not independently authenticate the original publisher transfer. Preserve the approved bytes and provenance. For a future acquisition prefer publisher-supported HTTPS after verifying availability and identical content. |
| Dependencies use version ranges. The current environment passed `pip check`. | This verifies installed dependency compatibility. A dependency vulnerability scan and reviewed team lock or constraints file remain outstanding. Windows Application Control required Pandas 2.x on this laptop. |
| Local runtime evidence and older reports can contain user-specific filesystem paths or host timings. | Runtime paths are repository-relative apart from platform examples and local evidence. Prefer portable commands in team docs. Review runtime JSON and screenshots before sharing. |
| Release checks compare live snapshot identities, the returned national cache values and evidence hashes. | Mutating already registered fact or lookup rows without refreshing may evade this check. Preserve immutable released inputs, use controlled promotions, and generate aggregate provenance during a future release build. |

Before a shared restore, verify dataset licensing and attribution and limit access to the staging tables containing source address fields. Share the dashboard’s compact aggregates with presenters where possible. [HMLR reuse terms](https://www.gov.uk/government/statistical-data-sets/price-paid-data-yearly-file)
