# Architecture notes

See the [README](../README.md) for the overview, diagrams and design decisions. This page keeps
the details that matter when changing the code.

## Source contract (Azure Synapse Link, F&O tables)

| Column | Meaning | Used for |
|---|---|---|
| `Id` | Unique row id (GUID) | Merge key |
| `versionnumber` | Increases on every change | Picking the latest version, ignoring old rows |
| `SinkModifiedOn` | When the row was written to the lake | Tie-breaker |
| `IsDelete` | Row deleted in the ERP | Deleting from silver |
| `recid`, `dataareaid` | F&O record id and legal entity | Natural keys in gold |

Table contracts (columns and types) live in [`src/d365_lakehouse/tables.py`](../src/d365_lakehouse/tables.py).

## Landing layout

```
/Volumes/d365_<env>/landing/synapse_link/<yyyy-MM-ddTHH.mm.ssZ>/<table>/<table>_00001.csv
```

Bronze reads `[0-9]*/<table>/`, so the generator's in-progress `_tmp_` folders are never picked up.

## Silver merge rules

| Incoming (latest per `Id` in the micro-batch) | Silver has the `Id` | Action |
|---|---|---|
| newer version, not deleted | yes | update |
| newer version, deleted | yes | delete |
| not deleted | no | insert |
| deleted | no | ignore |
| same or older version | yes | ignore |

## Gold

- Grain of `fact_sales_line`: one sales order line (`sales_id`, `line_num`, legal entity).
- Surrogate keys: `xxhash64(<legal entity>, <natural key>)`; the same account in two legal
  entities gets two keys.
- Enums (`ItemType`, `SalesStatus`) are translated to labels; unknown values become `Unknown`.

## Checkpoints

Streaming checkpoints live in the managed volume `ops.checkpoints` (`bronze/<table>`,
`silver/<table>`). Deleting a checkpoint makes the next run re-read everything from the start.
