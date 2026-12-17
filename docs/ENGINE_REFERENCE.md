# Engine reference

The engine turns the indicator cache into decisions: a **condition** is true or false per stock per
day, and a **strategy** is a complete trading plan whose entry is a condition. Data, commands and the
cache are in [DATA_REFERENCE.md](DATA_REFERENCE.md).

## 1. Conditions

A **condition** is a saved tree of parts that is true or false per stock per day. The user composes it
like a Chartink scan: prices, indicators with custom numbers, index prices, math, comparisons and
groups. There are no prebuilt screeners (removed in CL-24B). The code is in `src/conditions/`.

```python
from src.conditions import parse_condition, evaluate, load_condition, save_condition

node = parse_condition(tree_as_a_dict)  # checks the tree; ConditionError says where it is wrong
answer = evaluate(node, price_history)  # True/False for every stock-day (a pandas Series)
saved = load_condition("my_scan.json")  # name, description and the checked tree
```

`price_history` has `symbol`, `date` and the columns the tree reads (open, high, low, close, volume,
market_cap), many days per stock, because averages and "N days ago" need the earlier rows. The answer
on day `t` uses data up to the close of `t` only. An index part also needs `benchmarks`
(`index_code`, `date`, `close`, the `benchmark_prices` shape) as a third argument.

### Scanning the cache without loading it

`evaluate` needs the history in memory. To run a condition over every cached stock, use `scan`: it
reads the cache one batch of whole stocks (one Parquet row group) at a time and keeps only the
matches, so memory stays at one batch whatever the indicator or its numbers. A one-day scan
(`on_day=`) reads only each stock's newest rows its longest look-back needs
(`rows_needed(node)` in `src/conditions/history.py`): SMA 50 needs 50 rows, max(high, 252) one
day ago 253, EMA 20 230 (enough for older rows to weigh less than `SCAN_HISTORY_TOLERANCE`). A
new indicator must be added to `history.py`; until then a scan reads its whole history.
`time_limit_seconds=` stops a scan between batches once that many seconds have passed and raises
`ScanTimeLimitError` (no partial answer); the default is no limit. The scanner page passes
`SCAN_TIME_LIMIT_SECONDS` (120 s); the CLI and scans over every day pass nothing.

```python
from src.conditions.scan import scan, explain, value_parts
from src.computation import cache_reader

day = cache_reader.latest_day()
result = scan(node, on_day=day, values=value_parts(node))  # on_day=None: every true stock-day
result.rows  # matching rows (prices plus one column per value part)
result.stocks_scanned  # how many stocks were read
explain(node, history)  # per top-level part of one stock's newest row: text, passed, both sides
explain_tree(node, history)  # the same by path, switch-aware (see below)
```

`describe(part)` (`src/conditions/describe.py`) writes a part in plain words, for example
`EMA(close, 20) > SMA(close, 50)`; a group with a label reads `Trend: all of 2 parts`, and
`describe_line(part)` adds ` (off)` to a switched-off part.

`scan(..., on_day=day, with_counts=True)` also fills, in the same single pass over the cache,
`result.series_stocks` (stocks of each series with a row on the day) and `result.part_counts`
(`{path: {series: stocks passing that part on its own}}`). Paths come from
`true_false_paths(node)` in `src/conditions/paths.py`: the root is `""`, children `"0"`, `"1.0"`.
Switched-off parts, parts below an off group and groups with every child off are absent. Both
fields are `{}` without `with_counts`.

`explain_tree(node, history, benchmarks=None)` (`src/conditions/scan.py`) is the by-path version of
`explain` and is what the API's explain call returns. For the newest row of one stock it gives one
dict per `true_false_paths` entry, in that order, switched-off parts included:
`{path, text, on, passed, left, right}`. `on` is True when the part and all its parents are on and
(for a group) something is left after pruning. `passed` judges the part on its own (parents are not
applied) and is None when it is off or the history is empty. `left`/`right` are a compare's two
sides as plain floats (None for groups, off parts and NaN). `explain` is used by the API's `/api/explain`.

### The parts

Every part is an object with a `"type"`. A part gives either a **number** per stock-day or a
**true/false** answer.

| type | gives | fields |
|---|---|---|
| `number` | number | `value` |
| `field` | number | `name` (open, high, low, close, volume, market_cap, rs_rating), `days_ago` (default 0) |
| `index` | number | `index` ("NIFTY 500" ...), `name` (open, high, low, close; default close), `days_ago` |
| `indicator` | number | `name` (sma, ema, wma, rsi, macd, bollinger_bands, atr, true_range, volatility, percent_change), `params` (numbers such as `{"length": 50}`), optional `source` (any number part), `days_ago` |
| `window` | number | `stat` (max, min, sum, mean, count), `length`, `source` (any part; a true/false part for count), `days_ago` |
| `math` | number | `op` (`+ - * /`), `left`, `right` |
| `func` | number | `name` (abs, sqrt, log, log10, floor, ceil, round, square), `arg` |
| `compare` | true/false | `op` (`> >= < <= = !=`, `crossed_above`, `crossed_below`), `left`, `right`, optional `note`, `enabled` |
| `group` | true/false | `mode`, `children`, optional `label`, `note`, `enabled` |

Defaults are in the tool: `days_ago` is 0, an indicator's numbers keep the defaults of its function
(`sma` is length 20 on the close). A saved file holds every field, so it says everything.

The optional `label` (groups only), `note` (each at most `CONDITION_TEXT_MAX` = 200 characters) and
`enabled` fields: `label` and `note` are display text only; `enabled: false` switches a rule or group
off, so every scan, explanation and backtest skips it. A part that leaves them out dumps without
them, so old files keep the same hash. The library files `rsi_momentum_trail.json` and
`swing_volume_atr_trail.json` carry an entry group label; `swing_momentum_2r.json` stays unlabelled
because its spec hash is pinned by a test.

#### Group modes

| mode | true when |
|---|---|
| `all` | every child is true |
| `any` | at least 1 child is true |
| `any_1` | exactly 1 child is true |
| `any_2` | at least 2 children are true |

### RS Rating

`rs_rating` is a field: the stock's strength from 1 (weakest) to 99 (strongest) against every other
`EQ` stock that day. Score = 0.4 x 63-day return + 0.2 x 126-day + 0.2 x 189-day + 0.2 x 252-day
return (`RS_RATING_WEIGHTS`, each over the stock's own rows, so a stock needs 253 closes); the
rating is the rank of the score among that day's scored stocks (equal scores share a rating; all
tied gives 50). A day with fewer than 100 scored stocks (`RS_RATING_MIN_STOCKS`) has no rating.
`python run_pipeline.py --refresh-cache` builds `data/processed/rs_rating.parquet`; a scan that
uses `rs_rating` before it exists stops with "RS Rating is not built yet". `days_ago` works as for
any field. The API accepts it and the catalog lists it, so the web rule builder offers it as
"RS Rating" next to Close and Volume (and as the source of an indicator, e.g. SMA of RS Rating).

### History grid

The scanner page's **History** view shows which stocks the rules being edited matched on each of the
last 10, 20 or 60 trading days. It is one scan pass over the cache (`history_matches` in
`src/history/matches.py`, the same code as the command line's `python -m src.history.cli run`), so
a day's column equals a one-day scan of that day. A row is a stock that matched on at least one day;
rows go by days matched (most first), then symbol; the counts in the header are every match, also of
stocks cut by the 500-row cap. The selected series filter the grid; the minimum market cap box does
not. `POST /api/history` answers it (see ARCHITECTURE "API"); nothing is stored.

### Backtests

`python -m src.backtest.cli run <strategy .json | library id>` backtests a strategy over the
ten-year price file (`python run_pipeline.py --backtest-prices` builds it) and saves the run in
`data/backtests/<run id>/`. The code is in `src/backtest/`; the reasons are in
[decision 41](DECISIONS.md#41-the-backtester-two-stages-a-ten-year-price-file-run-from-the-command-line-view-on-the-web).

**What happens to one signal (`simulate.py`).** The entry condition is true at the close of day `t`.
The trade fills at the OPEN of `t+1` (no fill if there is no such day or it has no volume). The
initial stop, the target and R come from that raw open (`stop_loss_type`: ATR, percentage; targets:
R multiple, percentage, none). From the entry day on, each day is checked in this order: an open at
or below the stop exits at the open (a gap); a low at or below the stop exits at the stop; an open at
or above the target exits at the open; a high at or above the target exits at the target. A day that
reaches both stop and target is therefore a stop. At each close the break-even move (after a gain of
`move_to_breakeven_at_r` times R) and the trailing stop are updated from the highs up to that day and
apply from the next day; a stop never loosens. A time limit (`max_holding_days`, the entry day counts
as day 1) and an exit rule that is true at a close exit at the next open. A trade still open on a
stock's last day of data exits at that close (`end_of_data`). `support` stops and `resistance`
targets are refused: the engine has no price level to use.

**Which signals become trades (`portfolio.py`).** Signals are handled in entry order; on one day,
by turnover on the signal day (close times volume, highest first), then by symbol. A signal is
skipped when the stock is already held (`already_open`), `max_positions` are open (`slots_full`),
the size is zero shares (`zero_shares`) or the cash is gone (`no_cash`), or the open risk would pass
`max_portfolio_heat_percent` (`heat_limit`). Shares come from the risk percent of equity, the fixed
amount and the 25% cap, on the price after slippage, cut to the cash left. Equity for sizing is cash
plus what the open positions cost; heat is measured at their initial stops. A position that exits at
the open (time, rule, gap) frees its slot before that day's entries; one that exits during the day
frees it for the next day. Costs (Zerodha rates in `config/costs.json`, 10 bps slippage per side
unless the strategy overrides it) are charged on every trade; a missing `costs.json` is an error.

**Dividends.** A dividend is credited in cash when the position was bought before the ex-date and is
still held on it (a sale on the ex-date still gets it): `entry_date < ex_date <= exit_date`. Prices
are not adjusted for dividends (decision 8), so the result shows price return and total return as two
numbers. Amounts are read from NSE's text ("Dividend - Rs 5 Per Share", percent-of-face-value
texts); bond interest and REIT/InvIT distributions are not stock dividends and are ignored; an
unreadable row is counted in the run record, not guessed.

**What a run saves.** `run.json` (the strategy and its hash, the resolved cost rates, period,
capital, series, tax switch, the price file token, code version, `survivorship_biased`, signals and
skips, dividend rows left out, the summary), `trades.parquet` and `equity.parquet`. The run id names
those inputs: the same inputs give the same id and byte-identical Parquet files. The summary has
trades, win rate, gross and net profit, costs, dividends, price return, total return, max drawdown,
average R and average days held.

**Limits to know.** Every result is survivorship-biased (no list of tradable stocks per day). The RS
Rating file covers only the two years of the indicator cache, so an RS Rating rule can only be true
there. All series are tradable by default and slippage is 10 bps for all; use `--series EQ` to leave
out the thin SME series. A rule that matches on more than `BACKTEST_MAX_SIGNALS` stock-days stops
with a message. CAGR, Sharpe and the other statistics are P7.

### Rules that always hold

- **Every look-back runs inside each stock.** `days_ago`, windows, averages and crosses never see
  another stock's rows. `days_ago` on a window is applied AFTER the window
  (`1 day ago Max(252, WMA(close, 10))` is yesterday's finished maximum).
- **Unknown, not a default.** A number is unknown (NaN) when there is not enough history or the
  maths has no answer (divide by 0, log of 0). A compare with an unknown side is unknown, a count
  window with an unknown row inside is unknown, a group answers only when its unknown children
  cannot change the answer (so `any` is true when one child is true even if another is unknown).
  The final answer turns every unknown into False.
- `count` takes a true/false part: `Count(20, WMA(volume, 10) >= SMA(volume, 50)) <= 6`.
- A part inside another part must fit: `compare` and `math` need number parts, `group` needs
  true/false parts. A mistake is reported with its place, for example
  `at group.children[1].compare.left: ...`.
- Index prices: the benchmark table has the close only today. An index `open`, `high` or `low`
  stops with a clear message until the index OHLC download exists. "N days ago" of an index counts
  rows of the index's own calendar.
- No `eval` or `exec`: a condition is data, never code.

Not covered: drawn patterns, fundamentals (EPS, ROCE ...), intraday timeframes.

### Example: relative strength against NIFTY 500

The 252-day return of the stock is higher than the 252-day return of the index:

```json
{"type":"compare","op":">",
 "left":{"type":"math","op":"*","right":{"type":"number","value":100},
  "left":{"type":"math","op":"/",
   "left":{"type":"math","op":"-","left":{"type":"field","name":"close"},"right":{"type":"field","name":"close","days_ago":252}},
   "right":{"type":"field","name":"close","days_ago":252}}},
 "right":{"type":"math","op":"*","right":{"type":"number","value":100},
  "left":{"type":"math","op":"/",
   "left":{"type":"math","op":"-","left":{"type":"index","index":"NIFTY 500"},"right":{"type":"index","index":"NIFTY 500","days_ago":252}},
   "right":{"type":"index","index":"NIFTY 500","days_ago":252}}}}
```

### Acceptance scan

Decision 14 and the roadmap name an acceptance scan: the owner's Chartink scan, which this engine
must match. It uses the definitions of decision 14 (volume spike against the 20-day average as of
yesterday, multiplier 1.5; strict 52-week windows, no value before 252 trading days). The scan's
JSON and Chartink's results are the owner's and are not in the repository. To check it:

```bash
python -m src.history.cli run <the scan's .json> --days 30
python -m src.history.cli compare <condition id> <folder of Chartink exports> --report
```

Chartink exports are one CSV per day named `YYYY-MM-DD.csv` with a `Symbol` column (or one CSV with
`date` and `Symbol`). The report lists what only we found, what only Chartink found, and Chartink
stocks we have no rows for; a difference is marked when the stock had a split, bonus or consolidation
in the 60 days before (Chartink does not always adjust these: ROADMAP risk 6). Accepted when every
difference is marked that way or is a known Chartink error; the owner decides, there is no CI gate.
The first reference point is 8 Dec 2026, when a scan matched 23 of Chartink's 24 stocks and the 24th
(CCAVENUE) was a Chartink error.

### Saved files and strategies

A saved scan is `{"name", "version": 1, "description", "condition": <tree>}`
(`save_condition` / `load_condition`). A strategy (`strategies/library/*.json`) holds its entry as
`entry.condition` and optional `exit.exit_rules` (a list of trees); see
section 2. The three library strategies are the old prebuilt
screeners written as trees, and give the same entry signals on the golden dates.

### Cost

Evaluating a strategy over the whole cache (1.47 million rows) takes about 2 to 4 seconds. Parts
are not shared between branches of a tree yet. The condition engine reads only the price columns, so
the 15-column cache of CL-25 does not change its speed or its answers.

## 2. Strategies

The **Strategy Engine** provides the infrastructure for designing, evaluating, and managing systematic swing trading strategies on the National Stock Exchange of India (NSE).

---

### 1. Core Architecture

A **Strategy** is a complete trading plan. Its entry is a **condition** (a condition tree, see section 1); the rest of the plan is trade execution and capital preservation. The prebuilt screeners were removed in CL-24B.

```
+----------------------------------------------------------------+
|                     1. Market Data Panel                       |
|   MySQL daily_prices -> Adjusted Prices -> price cache (Parquet)  |
+-------------------------------+--------------------------------+
                                |
                                v
+----------------------------------------------------------------+
|                     2. Entry Rule Evaluation                   |
|        evaluate_entry(entry, price_history) -> true/false       |
|             Generates Candidate Trade Signals (t)              |
+-------------------------------+--------------------------------+
                                |
                                v
+----------------------------------------------------------------+
|                  3. Strategy Engine Evaluation                 |
|   StrategySpec (JSON) -> Entry / Exit / Sizing / Cost Model    |
|   Orders fill next open (t+1) with slippage                    |
+-------------------------------+--------------------------------+
                                |
                                v
+----------------------------------------------------------------+
|             4. Risk Containment & Sizing (risk.py)             |
|   - Mandatory initial stop (ATR, %, support)                   |
|   - Position size bounded by 1% risk budget & capital cap      |
|   - Dynamic trailing stop ratchet                              |
|   - Breakeven adjustments                                      |
+----------------------------------------------------------------+
```

---

### 2. Strategy Specification (`StrategySpec`)

Strategies are expressed as validated Pydantic v2 JSON models with a defined lifecycle:

- `draft`: Experimental design in development.
- `candidate`: Backtested and undergoing forward verification.
- `approved`: Validated for live execution.
- `retired`: Deprecated historical model.

#### Entry condition

`entry.condition` is a condition tree (a group of comparisons; see section 1). The entry signal is true on a stock-day where it is true at the close; `evaluate_entry` evaluates it over a price history, because averages and "N days ago" need the earlier rows. The old `entry.screener_key` and the rule text `entry.inline_rules` are rejected with a message. `exit.exit_rules` is a list of condition trees too (true = exit). A stop measured in ATR needs the ATR: `signals` computes it from the history and stops with an error if the high, low or close columns are missing; a stock with fewer than 14 days has no ATR and is reported, never given a guessed stop.

#### Example Strategy JSON

The entry is shortened here; the full tree is in `strategies/library/swing_volume_atr_trail.json`.

```json
{
  "name": "Swing Volume ATR Trailing",
  "version": "1.0",
  "description": "Trend alignment with volume surge entry, 2.0x ATR stop, and dynamic trailing stop.",
  "status": "candidate",
  "entry": {
    "condition": {
      "type": "group", "mode": "all",
      "children": [
        {"type": "compare", "op": ">",
         "left": {"type": "indicator", "name": "ema", "params": {"length": 20}},
         "right": {"type": "indicator", "name": "sma", "params": {"length": 50}}},
        {"type": "compare", "op": "<",
         "left": {"type": "indicator", "name": "rsi", "params": {"length": 14}},
         "right": {"type": "number", "value": 70}}
      ]
    }
  },
  "exit": {
    "stop_loss_type": "atr",
    "stop_loss_value": 2.0,
    "target_type": "none",
    "trailing_stop_type": "atr",
    "trailing_stop_value": 2.0,
    "move_to_breakeven_at_r": 1.5,
    "max_holding_days": 20
  },
  "sizing": {
    "risk_percent": 1.0,
    "max_positions": 5,
    "max_portfolio_heat_percent": 5.0
  },
  "costs": {
    "slippage_bps": 15.0
  }
}
```

The `costs` block is optional and holds overrides only. Leave it out and every rate comes from `config/costs.json`, the only place the rates are defined (read once, then cached). If `costs.json` is missing or incomplete, loading fails with a clear error; there is no built-in copy of the rates.

---

### 3. Risk Primitives & Formulas (`src/strategies/risk.py`)

All risk containment functions are pure, deterministic mathematical functions:

| Function | Formula / Principle |
|---|---|
| `round_to_tick(price)` | Rounds to nearest exchange tick (₹0.05) using `ROUND_HALF_UP`. |
| `risk_per_share(entry, stop)` | $R_{share} = \text{entry} - \text{stop}$ (must be $> 0$). |
| `initial_stop(...)` | ATR: $\text{entry} - (\text{mult} \times \text{ATR})$; %: $\text{entry} \times (1 - \text{pct}/100)$. |
| `target_price(...)` | R-Multiple: $\text{entry} + (\text{R\_mult} \times R_{share})$. |
| `position_size(...)` | $\lfloor (\text{equity} \times \text{risk\_pct}) / R_{share} \rfloor$, bounded by max capital cap. |
| `trail_next(...)` | Dynamic stop ratchet: $\max(\text{current\_trail}, \text{new\_trail})$. Stop never loosens. |
| `r_multiple(...)` | $(\text{exit} - \text{entry}) / R_{share}$. |
| `portfolio_heat(...)` | $\sum ((\text{entry}_i - \text{stop}_i) \times \text{shares}_i) / \text{equity} \times 100$. |

---

### 4. Statutory Cost Schedule (NSE Cash Delivery)

Trading costs are strictly calculated using verified official fee schedules (`config/costs.json`, the single source of the rates):

| Cost Item | Rate | Source / Circular |
|---|---|---|
| **Exchange Transaction Fee + IPFT** | 0.00307% (₹307 per crore total: 306.99 fee + 0.01 IPFT) | NSE Circular `NSE/FA/73061` (issued 27 Feb 2026, effective 1 Mar 2026) |
| **STT (Securities Transaction Tax)** | 0.1% buy, 0.1% sell | Finance Act 2004, Finance (No. 2) Act 2024 |
| **Stamp Duty** | 0.015% buy only (₹0 sell) | Indian Stamp Act, 1899 |
| **SEBI Turnover Fee** | ₹10 per crore (0.0001%) | SEBI (Stock Brokers and Sub-brokers) Regulations |
| **GST** | 18% on (Brokerage + Exchange + SEBI) | CGST & IGST Acts |
| **DP Charge** | Broker-specific; charged once per scrip per sell day | Brokerage contract (e.g. ₹0 or ₹15.00) |
| **Slippage** | 10 bps per side by default (`default_slippage_bps`) | Backtest rule in `CLAUDE.md` |
| **STCG (Tax)** | 20% on realized net gain | Section 111A, Income-tax Act (user parameter) |

---

### 5. Strategy CLI Usage

Manage and inspect strategies directly from the terminal:

```bash
## List all registered library strategies
python -m src.strategies.cli list

## Validate a strategy JSON specification
python -m src.strategies.cli validate strategies/library/swing_volume_atr_trail.json

## Evaluate today's trade signals with position sizing for ₹500,000 equity
python -m src.strategies.cli signals strategies/library/swing_volume_atr_trail.json --equity 500000
```
