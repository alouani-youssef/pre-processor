# Phase 3a: Duckling adapter — design

**Size:** small change. One independent module, `app.extraction.duckling`, with its tests.

## Intent

Duckling supplies `number`, `date` and `time` candidates (layer 1), normalized into the architecture's typed values (layer 2). The adapter must never lose a candidate that the slot tagger may need, and must never depend on the server clock.

## Findings that shape it (probed against `rasa/duckling:0.2.0.2-r4`)

- Asking for `number` and `time` in one call drops overlapping candidates. For "Table for 4 tomorrow at 7 PM", the party size `4` disappears behind the time `"4 tomorrow"` (04:00). Asking for `number` alone returns it.
- Duckling reads references, phones and ratings as numbers or dates: `-33291`, `612345678`, `4/5` → May 4th. These stay candidates here. Precedence is applied in Phase 3c.
- French `une` → number 1. It stays a candidate; the tagger learns it is not a party size.
- `from 7 PM to 8:30 PM` → a single `interval`, with no offsets for its two ends.

## Goals

- **`DucklingExtractor(client: httpx.Client, base_url: str, locales: Mapping[LanguageCode, str] = {"en": "en_US", "fr": "fr_FR"}, dimensions: Sequence[str] = ("number", "time"))`** implements the `EntityExtractor` protocol, with `name = "duckling"`.
  - The module depends only on `httpx` and `app.core`. No settings, no FastAPI.
- **One `/parse` call per dimension**, built from the `ProcessingContext`:
  - `locale` comes from `ctx.language`
  - `tz` is `ctx.timezone`
  - `reftime` is `ctx.reference_time` in epoch milliseconds
  - `latent=false`
- The input is the **original text**, so Duckling's offsets are already original offsets. Duckling counts code points, the same as Python `str`.
- **Normalization (layer 2):**

  | Duckling value | Entities produced (all share the Duckling span) |
  |---|---|
  | number | `number`: an `int` when integral, otherwise a `float` |
  | time, grain `second`/`minute`/`hour` | `date` `YYYY-MM-DD` **and** `time` `HH:MM` |
  | time, grain `day` | `date` `YYYY-MM-DD` |
  | time, grain `week`/`month`/`quarter`/`year` | `date` (the first day), with the grain in metadata |
  | interval `{from, to}` | `time` `{"from": "HH:MM", "to": "HH:MM"}` when the grain is below a day, otherwise `date` `{from, to}`, plus a `date` part when both ends fall on the same day |

  - The date and time are read from Duckling's local ISO string, which Duckling has already resolved in `tz`. No timezone conversion is done in Python.
  - Duckling's interval `to` is **exclusive only in a closed interval**: "to 8:30 PM" gives `20:31` and "to December 3" gives December 4, so one unit of grain is subtracted. In an open interval ("until Friday", "before 7pm") `to` is the stated point itself and is kept as is. *(Corrected after review.)*
  - A sub-day-grain interval lasting **24 hours or more** ("this weekend", "by Friday") becomes a `date` range. A shorter one becomes a `time` range plus a `date` for its start day, so an overnight "de 23h à 1h" keeps its booking date.
  - Duckling reads "between 7 and 9 PM" as 07:00–21:00. The range is flagged `metadata.ambiguous_meridiem = true` when `pm` appears with no `am`, the start is before noon, and the end is at least 12 hours later. The value is left unchanged.
- An interval end that is missing (open-ended) is `null`.
  - `metadata`: `{"grain", "part": "date" | "time" | "range" | "endpoint", "duckling_dim", "duckling_value"}`.
- **Interval ends:** for every *closed* interval, also emit each end as its own `time` (or `date`) candidate.
  - **The values come from the interval itself.** Nothing is re-parsed, so there are no extra HTTP calls and no out-of-context values. *(The review found that re-parsing "1h" alone gave 13:00.)*
  - The connector split only locates each end's offsets, after a leading `from`/`between` (EN) or `de`/`du`/`entre` (FR):
    - EN: `to`, `until`, `till`, `-`, `and`
    - FR: `à`, `au`, `jusqu'à`, `-`, `et`
  - Each end carries `metadata.part = "endpoint"` and `"side": "from" | "to"`. An open interval has no ends.
- **Errors:** a timeout, a connection error, an HTTP error status or an unparsable body raises `ExternalServiceError` naming the dimension. There is never a silent empty result.

## Non-goals

- Precedence and overlap resolution between extractors (3c).
- Constraint checks (3c).
- Other dimensions (`duration`, `amount-of-money`).
- Wiring the adapter into an endpoint.

## Approaches

- **One call per dimension; interval ends derived from the interval** (picked). Nothing is lost, the tagger sees every candidate, and an end can never contradict its range.
- One call with both dimensions. It loses candidates (finding 1).
- Keep the interval only. Then `reservation.modify` cannot fill `previous_value` / `new_value` with separate times.

## Calls made here

- `latent=false`. Latent parses such as a bare `4` read as a time are noise for this domain.
- The connector lists above.
- Exactly two calls per message, made one after the other. They can be made concurrent later if latency requires it.
