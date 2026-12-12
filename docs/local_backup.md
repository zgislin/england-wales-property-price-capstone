# Local PostgreSQL backup and recovery

## Verified local backup

| Item | Recorded value |
| --- | --- |
| Archive | `backups/property_capstone_dev-20261202-113808.dump` |
| Created | 2 December 2026 at 11:38:08 London time |
| Format and size | Custom format with gzip compression, 2,671,677,870 bytes |
| Server and tools | PostgreSQL, `pg_dump` and `pg_restore` 19.0 |
| Dump duration | 518.511 seconds |
| SHA-256 | `371408a1e1be68f91b2e75d1e1bc366243918653b0cbe483fb1d462e937d7ac7` |

The archive listing identified the expected database and data sections. A full decode to a discarded output stream succeeded in 43.344 seconds. No SQL was executed during that check. The original database still had 31,258,759 facts, 37 approved snapshots, and 62 national rows matching the validated release. The archive, checksum sidecar and JSON verification record are Git-ignored. An isolated database restore is still pending separate approval.

## What the backup contains

A logical backup records the database objects and data needed to reconstruct PostgreSQL, including schemas, tables, functions, indexes, constraints, data and the materialized national cache. The original CSV and ZIP files are the inputs. They cannot restore ingestion state, constraints or analytical objects by themselves. Keep those inputs, their manifest and the release evidence separately. The dashboard needs the matching JSON files as well as the database, including `data/historical/business_analysis/property_rankings.json` for **Top 10 rankings**. That local cache is outside the PostgreSQL dump; copy the release-matching file or rebuild it after registering the restored release. [Full release evidence list and refresh command](team_setup.md)

## Backup method and capacity

Use PostgreSQL 19 tools for the audited PostgreSQL 19 server. Use `pg_dump` custom format with compression and `pg_restore` for inspection and recovery. This produces one portable archive and supports a selective or parallel restore. The dump is a snapshot of the committed database. Schedule it while ingestion and refresh work are idle. Keep backups on an access-controlled disk because the database includes transaction and address data. Keep a second encrypted copy on a separate local device if available.

The archive is usually smaller than the live database. Row data is compressed, and PostgreSQL saves the instructions for rebuilding indexes rather than copying their physical files. Plan restore space using the database size and headroom below.

The database occupies about **17.76 GB**. At the preflight check the C: drive had **112,405,196,800 bytes** free. The archive's compression ratio remains unmeasured until the first approved backup. For this laptop use **25 GiB free before the dump** as a conservative starting threshold. For an additional test database, allow **50 GiB free on the database volume after storing the archive**, with extra room for other activity. Recheck the destination drive each time. Restore needs space for rebuilt indexes, database logs and temporary files as well as table data.

## Create one backup after approval

In PowerShell at the repository root, adjust the PostgreSQL bin folder if required. The admin password is entered in PostgreSQL's hidden prompt. Use the administrative login configured for the project. The archive stays named `.part` until the dump and archive listing both succeed.

```powershell
$pgBin = 'C:\Program Files\PostgreSQL\19\bin'
$backupDir = Join-Path (Get-Location) 'backups'
New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
$freeBytes = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($backupDir)).AvailableFreeSpace
if ($freeBytes -lt 25GB) { throw 'Allow at least 25 GiB free before backing up.' }
$backup = Join-Path $backupDir ("property_capstone_dev-{0}.dump" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
if ((Test-Path -LiteralPath $backup) -or (Test-Path -LiteralPath "$backup.part")) { throw 'Backup name already exists.' }
& "$pgBin\pg_dump.exe" -h 127.0.0.1 -p 5432 -U postgres -W -Fc -Z 6 -f "$backup.part" property_capstone_dev
if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed. The partial file is not a backup.' }
& "$pgBin\pg_restore.exe" --list "$backup.part" | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Archive listing failed.' }
Move-Item -LiteralPath "$backup.part" -Destination $backup
$hash = (Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash  $([IO.Path]::GetFileName($backup))" | Set-Content -Encoding ascii "$backup.sha256"
Get-Item -LiteralPath $backup | Select-Object Name,Length
```

Record the archive date, server major version, size, SHA-256 and the release used. Recalculate SHA-256 after copying to another drive and compare it with the stored hash. The hash detects byte changes after creation. The archive listing checks that PostgreSQL can read the catalogue. A successful isolated restore is the test of recoverability. Keep the current and previous verified backups until the newer one has been restored successfully. [PostgreSQL pg_dump](https://www.postgresql.org/docs/19/app-pgdump.html) · [PostgreSQL pg_restore](https://www.postgresql.org/docs/19/app-pgrestore.html)

To verify an existing backup, set `$backup` to its full path and run the following from PowerShell. Use the matching PostgreSQL tools folder in `$pgBin`.

```powershell
$expected = ((Get-Content -LiteralPath "$backup.sha256" -Raw).Trim() -split '\s+')[0]
if ((Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash -ne $expected) { throw 'Backup checksum mismatch.' }
& "$pgBin\pg_restore.exe" --list $backup
if ($LASTEXITCODE -ne 0) { throw 'Archive listing failed.' }
```

## Restore only to a newly created database

Obtain separate approval for a restore test. On another computer, install a compatible PostgreSQL version and use the matching restore client. Copy the archive and expected hash securely and confirm the hash. On this computer use a fresh name such as `property_capstone_restore_20261202`. Never use the working database as the test target. The `createdb` command fails if that name already exists. This example deliberately runs the restore only after successful creation.

```powershell
$target = 'property_capstone_restore_20261202'
if ($target -notmatch '^property_capstone_restore_[0-9]+$') { throw 'Choose a fresh restore-test name.' }
$databaseDrive = 'C:' # Set this to the volume that holds PostgreSQL's data directory.
if ([IO.DriveInfo]::new($databaseDrive).AvailableFreeSpace -lt 50GB) { throw 'Allow at least 50 GiB free before the test restore.' }
$expected = ((Get-Content -LiteralPath "$backup.sha256" -Raw).Trim() -split '\s+')[0]
if ((Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash -ne $expected) { throw 'Backup checksum mismatch.' }
& "$pgBin\createdb.exe" -h 127.0.0.1 -p 5432 -U postgres -W $target
if ($LASTEXITCODE -ne 0) { throw 'Creating the isolated database failed. No restore attempted.' }
& "$pgBin\pg_restore.exe" -h 127.0.0.1 -p 5432 -U postgres -W --dbname $target --no-owner --no-acl --exit-on-error --single-transaction $backup
if ($LASTEXITCODE -ne 0) { throw 'Restore failed. Inspect the isolated target before retrying with a fresh name.' }
```

The restore rebuilds indexes and refreshes the populated national materialized view, so allow time for both. Connect to the isolated database in DBeaver and verify the database name, full fact count **31,258,759**, national cache row count **62**, and the **37** approved input snapshots. Compare CPIH reference **140.8** and national results against the saved evidence. Verify index and constraint validity. Record restore time. The dashboard connection guard deliberately rejects the restore-test name. Only a fresh, designated working environment should be configured with the expected working name `property_capstone_dev`.

Cluster logins and host authentication configuration are separate from a single-database dump. The restore example skips owner and ACL replay so a new administrator owns the restored objects and can reapply reviewed grants. Recreate `dashboard_reader` with the role attributes in the [local security guide](security_review.md), apply the checked-in grant script in the intended working database, restore the role-specific connection policy, and set a fresh password through the hidden prompt. A cluster-wide `pg_dumpall --globals-only` export is a separate option for an administrator. It can contain password verifiers and other cluster role settings, so store it encrypted and outside Git if deliberately used. [PostgreSQL cluster globals](https://www.postgresql.org/docs/19/app-pg-dumpall.html)
