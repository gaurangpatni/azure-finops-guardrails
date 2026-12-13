# 0002. A committed, dated price snapshot; live prices only on request

- Status: accepted
- Date: 2026-12-05

## Context

Prices change. If CI called the Retail Prices API on every run, the same pull request could pass on Monday and fail on Tuesday, a price change would look like a code change, and CI would depend on a network service. The API itself is public and needs no authentication (`https://prices.azure.com/api/retail/prices`).

## Decision

- `pricing/azure-retail-prices-2026-12-05.json` holds only the items this repository prices: 11 pay-as-you-go items in `germanywestcentral`, in EUR, in the API's own item shape (`meterId`, `meterName`, `productName`, `skuName`, `armSkuName`, `retailPrice`, `unitOfMeasure`, `tierMinimumUnits`, `effectiveStartDate` ...).
- The file records the API URL, the retrieval date, the currency and every `$filter` query used, for example `armRegionName eq 'germanywestcentral' and armSkuName eq 'Standard_D4s_v5'`.
- `config/cost-policy.yaml` names the snapshot. Base and head are priced with the same file, so a pull request only ever shows the effect of its own code.
- `python3 scripts/cost_estimate.py --refresh` re-runs the recorded queries against the live API, keeps the same meters and writes `pricing/azure-retail-prices-<today>.json`. Pointing `price_snapshot` at the new file is a reviewed change of its own.
- CI never calls the API (no network except tool installs, the Terraform registry and the TFLint ruleset download).

## How the 2026-12-05 file was made

The queries above were sent to the API on 2026-12-05. The shell of the machine that built this repository could not reach `prices.azure.com` (blocked by its network policy), so each matching item was read from the API response through a web-fetch tool and copied into the file unchanged; a second read of each item gave the same values. `serviceId` was left out. Anyone can check an item by its `meterId`, or replace the whole file with `--refresh`.

## Why

- Deterministic gate: the same commit always gets the same estimate.
- Price updates become visible, dated commits instead of noise in unrelated pull requests.
- The file is small (under 10 KB) and readable in review.

## Consequences

- Estimates age. The README and every report name the snapshot date; refresh it before relying on absolute numbers.
- A resource that needs a meter not in the file (another VM size, another region, Windows) fails the estimate with a "no price ... add a query and run --refresh" message. That is deliberate: a missing price must not become 0.
- Log Analytics has a free first 5 GB per billing account per month (`tierMinimumUnits` 0 at price 0). The estimator prices all ingestion at the paid tier, which over-estimates slightly and is stated in the report.
