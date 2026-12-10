# Historical data acquisition

## Storage assessment before transfer

Measured on 1 December 2026. The workspace and PostgreSQL data directory are on the same drive.

| Measure | Bytes | Approximate decimal GB |
| --- | ---: | ---: |
| Available disk space | 134,158,188,544 | 134.16 |
| Existing raw directory | 4,442,402,616 | 4.44 |
| Existing PostgreSQL database | 2,324,568,607 | 2.32 |
| Pending property CSVs, from publisher HEAD responses | 5,289,441,795 | 5.29 |
| Minimum free space threshold including profiling and reserve | 13,879,376,387 | 13.88 |

The preflight added 8 GiB of scratch and reserve to the transfer estimate. Storage was sufficient. The profiler holds the 2.73 million postcode keys and one year's price frequencies in memory. It sorts duplicate keys one disk bucket at a time. A profiling progress check measured about 361 MB peak working set during the CSV scan. The machine had roughly 16.94 GB physical RAM and 3.44 GB available during a later progress check. The [full-scale ingestion plan](full_scale_ingestion_plan.md) estimates staging, core, indexes and PostgreSQL temporary space separately.

## Commands

From the repository root with the existing environment active, run the following.

```powershell
python -m src.historical assess
python -m src.historical download
python -m src.historical profile
python -m pytest -q
```

For the project-local Windows runtime, substitute `.\.venv\tools\python.exe` for `python`. Keep the original selection and acquisition manifest for reproducibility. The assessor reads both official catalogues and uses HEAD requests for sizing, which retrieve metadata without transferring the CSV. The downloader uses the verified selection, checks free space again, and streams missing files in 1 MiB chunks. It validates the response byte count when provided, checks file shape, records SHA-256, and only then publishes the CSV and its manifest entry. Interrupted transfers can be retried by repeating the download command. A local final file without a valid manifest entry is preserved and reported for investigation.

The downloader uses the existing manifest in `data/raw/manifest.json`. The selection, download timing and aggregate profiling evidence are generated into ignored `data/historical/` files. To profile alongside a running download, use `python -m src.historical profile --follow-downloads` in a separate terminal. The profiler waits for each completed manifest entry and verifies the file before reading. Temporary key buckets are removed when the profiler exits normally. The profile and the source selection use the same file list. See the [snapshot policy](source_snapshot_policy.md) and [historical profile](historical_data_profile.md).

After downloads complete, `python -m src.historical profile --workers 3` spreads complete years across three worker processes. Each worker needs a copy of the postcode lookup in memory. Use one worker when memory is limited. The duplicate check merges all worker results before counting overlaps.

During the three-worker run, the parent and workers' reported working sets summed to approximately 1.35 GB. This sum can count shared pages more than once. Per-process peaks observed at that point were about 418 MB. CSV parsing, postcode membership checks and duplicate sorting are the main profiling costs.

## Measured transfer

The downloader completed **36 new files** in **453.86 seconds** and reused one verified file for 2025. The new files total **5,289,441,795 bytes** (5.29 GB), exactly the preflight estimate. All **37 selected files** total **5,464,423,892 bytes** (5.46 GB). The effective rate across the run was **11.65 MB/s**, including validation and manifest writes. The CPIH, ONSPD and 2025 downloads were reused without fetching their payloads.

A repeat run verified all 37 local property files and downloaded **zero files and zero bytes**. It writes its result separately to `data/historical/download-replay.json`, leaving the initial timing available. A read-only database check still found **1,004,363** facts and exactly the three original registry entries for 2025, CPIH and ONSPD.
