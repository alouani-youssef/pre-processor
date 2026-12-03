# Annotation Guidelines

How to annotate training and evaluation examples for a use case. The trained intent classifier and slot tagger learn **exactly** what is annotated, so consistency matters more than volume. These rules apply to every file under `uses_cases/<use-case>/<language>/`.

Each entity's **type** (declared in the ontology) decides what its span covers and how its value is normalized. See [`ARCHITECTURE.md`](../ARCHITECTURE.md).

---

## 1. File structure

```yaml
dataset:
  name: reservation_management_train
  version: '1.2'
  language: en                          # one language per file
  domain: reservation_management
  reference_time: '2026-11-30T08:00:00Z'  # "now" for every relative date in this file
  reference_timezone: Africa/Casablanca
  examples:
    - id: RES001                        # unique within the file
      intent: reservation.create        # declared in the ontology (or `none`)
      text: "Book a table for 4 tomorrow at 8 PM, I'm John Smith"
      entities:
        - { type: party_size,    value: "4",          start: 17, end: 18, normalized: 4 }
        - { type: booking_date,  value: "tomorrow",   start: 19, end: 27, normalized: "2026-12-01" }
        - { type: booking_time,  value: "8 PM",       start: 31, end: 35, normalized: "20:00" }
        - { type: customer_name, value: "John Smith", start: 41, end: 51 }
```

## 2. General rules

1. **Exact copy.** `value == text[start:end]`, character for character. Offsets are zero-based Unicode code points, and `end` is exclusive. Keep the original case, accents and typos ("tommorow" stays "tommorow").
2. **Smallest complete span.** Cover only the words carrying the value. Leave out:
   - prepositions and articles (*at, on, for, to, from, à, le, la, pour, vers, de*), unless they change the meaning (see §3, `booking_time`)
   - leading and trailing spaces and punctuation
3. **Spans are never paraphrased.** If the message doesn't contain the value word for word, it is not a span.
4. **No overlapping spans** in one example.
5. **Annotate what matters to the intent.** Values that are irrelevant to the example's intent are not annotated (e.g. "my table for 4" in `feedback.submit`).
6. **Annotate every relevant occurrence,** including repeats.
7. **Never annotate what isn't there.** A slot the message doesn't fill simply has no annotation. Examples with optional slots absent are valuable.
8. **Spans vs labels.** A value that is *in the text* is a span (`start`/`end` required). A judgement about the *whole message* (`policy_topic`, `modification_field`) is a **label**, with no offsets.

## 3. Boundaries by type

| Entity | Type | Span covers | Excluded | Examples |
|---|---|---|---|---|
| `party_size` | number | **the number only** (digits or words) | *people, guests, persons, personnes, pers., couverts* | "for **4** people" · "pour **deux** personnes" |
| `booking_date` | date | the date expression, including its relative word | *on, for, le, pour* | "**this Friday**" · "on **December 15th**" · "**ce vendredi**" · "**demain**" |
| `booking_time` | time | the time, **plus** an approximation word that changes its meaning | *at, à* | "at **7 PM**" · "**around 9**" · "**vers 21h**" |
| `phone` | phone | the full number with its own separators and `+` | *call me on, tel:, au* | "**+212600123456**" · "**06 12 34 56 78**" |
| `email` | email | the full address | surrounding punctuation | "**alex.turner@gmail.com**." |
| `booking_reference` | reference | the full code including its prefix | *ref, reference, réf., #* | "ref **BK-2026-1042**" |
| `reservation_status` | status | the status word or phrase | *is, est, it's* | "is it **confirmed**" · "elle est **confirmée**" |
| `feedback_rating` | rating | **the number and its scale** | *I give, note :* | "**4/5**" · "**5 stars**" · "**5 étoiles**" · "**10/10**" |
| `customer_name` | person | the name only | titles (*Mr, Mrs, Ms, Dr, M., Mme, Mlle*), *my name is, au nom de* | "I'm **Karim**" · "au nom de **Alex Turner**" · "Mme **Dupont**" |
| `special_request` | text | the shortest phrase stating the request | *could we have, si possible, please* | "**near the window**" · "**une chaise haute**" |
| `cancellation_reason` | text | the clause giving the reason | *because, since, car, parce que* | "because **my flight was cancelled**" |
| `feedback_text` | text | the sentence(s) giving the opinion, **verbatim** | greetings, the rating, sign-off | "**The food was excellent and the staff were very friendly**" |

## 4. `normalized` formats

| Type | Format | Example |
|---|---|---|
| number | integer | `4` |
| date | `YYYY-MM-DD`, resolved against the file's `reference_time` and timezone | `"2026-12-01"` |
| time | `HH:MM` (24h); a range is `{from, to}` | `"20:00"`, `{from: "19:00", to: "21:00"}` |
| phone | E.164; local numbers use the use case's default region | `"+212612345678"` |
| email | lowercase | `"alex.turner@gmail.com"` |
| reference | uppercase | `"BK-2026-1042"` |
| status | one of `confirmed, pending, waitlisted, cancelled, seated, unconfirmed` | `"confirmed"` |
| rating | `{value, scale}` | `{value: 4, scale: 5}` |
| person | omit `normalized` | |

For `text` entities, omit `normalized` when the source phrase itself is the value. A use case may
provide an opaque, use-case-specific canonical value when downstream extraction needs structured
data; the shared validator preserves that value without imposing a universal format.

If a value is genuinely vague ("evening", "lunch", "ce soir" as a time), annotate the span and **omit** `normalized`.

## 5. Tricky cases

- **Date and time together:** two spans. "**tomorrow** at **8:30 PM**" → `booking_date` + `booking_time`. "**demain** à **20h**", likewise.
- **Two numbers:** "table for **4** at **7**" → `party_size` "4", `booking_time` "7". Give `normalized: "19:00"` only if the context makes it the evening; otherwise omit it.
- **Before/after values** (`reservation.modify`, `policy.cancellation`): "move from **7 PM** to **8 PM**" → `previous_value` "7 PM" and `new_value` "8 PM", each with its `normalized`, plus the label `modification_field: booking_time`. One label per changed field.
- **Ranges:** "between 7 PM and 9 PM" → one `booking_time` span, `normalized: {from: "19:00", to: "21:00"}`.
- **Corrections and negation:** "not Friday, **Saturday**" → annotate only the final value.
- **French:**
  - "une table" / "un couvert" is never `party_size`
  - contractions: "au nom d'**Alex**" starts after the apostrophe
  - "à **20h**": the span is "20h"
- **Names that are ordinary words** ("Rose", "Mark", "Grace"): annotate them when they are names, and include such examples on purpose.
- **Several values of one slot** (e.g. two emails): annotate both. The model learns that a slot can repeat.

## 6. Labels

- **`policy_topic`:** exactly one value from the ontology's list per `policy.*` example.
- **`modification_field`:** one value per changed field (`party_size`, `booking_date`, `booking_time`, `customer_name`, `email`, `phone`, `special_request`). It must match the type of the `previous_value` / `new_value` spans.

## 7. The `none` intent

Messages that belong to no intent (greetings, small talk, unrelated questions) go under `intent: none`, with no entities. They teach the classifier to reject rather than guess.

## 8. Checklist before committing

- [ ] every span: `text[start:end] == value`
- [ ] no overlapping spans within an example
- [ ] `normalized` follows §4, and relative dates are resolved against the file's `reference_time`
- [ ] every `intent` and entity `type` is declared in the ontology (or is a role / label)
- [ ] no eval example is a rewrite of a training example
- [ ] coverage: each slot appears at least 15 times per intent in training (see `ROADMAP.md`)

The Phase 4 dataset loader checks the first four automatically.
