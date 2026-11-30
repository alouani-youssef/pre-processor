# Annotation fixes — 2026-11-30 (EN/FR datasets v1.4 → v1.5)

Every case below was reviewed individually against `docs/annotation-guidelines.md`. All four
files (`use_cases/{en,fr}/reservation_management_{train,eval}.yaml`) were rewritten with the
same YAML settings they were produced with, so the diff shows only these changes.
`entity_schema.version` is now 3, matching the ontology.

| Change | Count | Rule applied |
|---|---|---|
| Exact duplicate messages removed from training (same text, intent and annotations) | 208 | first copy kept; up to 14 copies of one sentence existed |
| Value inside a booking reference moved to the intended number | 25 | e.g. RES120 `party_size` "4" pointed at the last digit of `REF-33214`; moved to "party of **4**". Each case had exactly one standalone occurrence |
| `feedback_text` / `cancellation_reason` / `reservation_status` given their position (words already in the message) | 203 | the value occurs once, as whole words, overlapping nothing |
| Paraphrased value replaced by the verbatim words of the message | 121 | chosen by hand, keeping the annotator's scope; split in two when a reference or date sits inside the sentence |
| `feedback_rating` span → `stated_rating`, normalized `{value, scale}` | 148 | the scale is read from the text: "5 stars" → `{5, 5}`, "10/10" → `{10, 10}`, "4.8/5" → `{4.8, 5}` |
| Open-ended party size → `{min: N}` | 28 | ">6" → `{min: 7}`, ">8" → `{min: 9}`, ">=10" → `{min: 10}` |
| `personnes` trimmed from FR `party_size` spans | 8 | "plus de 6 personnes" → "plus de 6" (guidelines exclude *personnes*); "10 personnes ou plus" kept whole |

Counts after de-duplication: the 49 overlaps and 76 open-ended values reported earlier were
mostly inside duplicate copies.

## Judgement calls worth a second look

- **confirmation_missing** → `never got a confirmation email` / `pas reçu de mail de confirmation`.
- **"wanted to tell someone about the service"** (EN) / **"faire remonter quelque chose concernant le service"** (FR): annotated `feedback_text` "Feedback about the service", though the message states no opinion. Kept as the closest verbatim phrase: `tell someone about the service` / `faire remonter quelque chose concernant le service`.
- **Split spans:** "Billing mistake…" (around `REF-77120`), "Great family gathering…" (around `BK-2026-9921`), "Accueil déplorable…" (around `BK-2026-1188`), "Great ambiance…" (around "tonight"), and the waits around "yesterday" / "hier" and "dimanche midi".

Every manual choice is listed below (annotated paraphrase → verbatim span(s)):

- *Unable to attend* → `I won't be able to make it`
- *Something came up* → `something came up`
- *Found another restaurant* → `We found another place`
- *confirmation_missing* → `never got a confirmation email` **or** `pas reçu de mail de confirmation`
- *Great ambiance and cocktails but pasta slightly oversalted* → `Great ambiance and cocktails tonight, but pasta was slightly oversalted` **or** `Great ambiance and cocktails` + `but pasta was slightly oversalted`
- *Extremely slow service, waited an hour for appetizers* → `Extremely slow service during Sunday lunch. Waited an hour for appetizers` **or** `Extremely slow service` + `Waited an hour for appetizers`
- *Table was cramped and noisy near kitchen* → `Table was cramped and noisy near the kitchen`
- *Creative vegan tasting menu and lovely presentation* → `Loved the vegan tasting menu! Creative flavors and lovely presentation`
- *Billing mistake but rectified quickly* → `The bill had an incorrect bottle of wine charged on REF-77120. Rectified quickly though` **or** `The bill had an incorrect bottle of wine charged` + `Rectified quickly though`
- *Cold table next to drafty entrance* → `Our table was right next to the drafty front entrance. Very cold dining`
- *Cold soup and drinks took 30 minutes* → `The soup was cold and drinks took 30 minutes to arrive`
- *Great family gathering, kids loved pizzas* → `Great family gathering on Friday for booking BK-2026-9921. Kids loved the pizzas` **or** `Great family gathering` + `Kids loved the pizzas`
- *Pleasant dinner, polite waitstaff, clean restrooms* → `Pleasant dinner overall, polite waitstaff and clean restrooms`
- *Helpful waiter and excellent seafood* → `The waiter was super helpful and the seafood was incredible`
- *Long food waiting time and loud music* → `Food took forever and the music was too loud`
- *Feedback about the service* → `tell someone about the service`
- *Complaint about the last visit* → `I have a complaint about my last visit`
- *Long waiting time and table not ready on arrival* → `I was disappointed with the waiting time yesterday. Our table wasn't ready when we arrived` **or** `I was disappointed with the waiting time` + `Our table wasn't ready when we arrived`
- *Desserts were fabulous but main courses took over 45 minutes* → `The desserts were fabulous, but the main courses took over 45 minutes to arrive`
- *Server Mark was fantastic and courteous* → `Our server Mark was fantastic! Extremely courteous and made our anniversary unforgettable`
- *Seafood risotto was phenomenal* → `The seafood risotto was phenomenal`
- *Mediocre experience for the high price* → `Everything was mediocre given the high price point. Expected much better`
- *Duck breast was overcooked* → `Nice cozy atmosphere but the duck breast was overcooked`
- *Average meal but decent service* → `Average meal, nothing to write home about. Service was decent though`
- *Top tier eggs benedict and fresh juices* → `The eggs benedict and fresh juices were top tier`
- *Impossible de venir* → `Je ne pourrai finalement pas venir` **or** `on ne pourra finalement pas venir`
- *Autre restaurant trouvé* → `on a trouvé un autre restaurant`
- *Nourriture délicieuse et personnel très accueillant* → `La nourriture était délicieuse et le personnel très accueillant`
- *Magret de canard cuit à la perfection et service impeccable* → `Le magret de canard était cuit à la perfection et le service impeccable`
- *Musique assourdissante et plats arrivés tièdes* → `la musique était assourdissante et les plats sont arrivés tièdes`
- *Service d'une lenteur incroyable pour les entrées* → `Service d'une lenteur incroyable dimanche midi. Plus d'une heure pour recevoir les entrées` **or** `Service d'une lenteur incroyable` + `Plus d'une heure pour recevoir les entrées`
- *Menu végan avec saveurs originales et superbe dressage* → `J'ai adoré le menu dégustation végan ! Saveurs originales et superbe dressage`
- *Accueil déplorable, personnel froid et distant* → `Accueil déplorable à notre arrivée pour le dossier BK-2026-1188. Personnel froid et distant` **or** `Accueil déplorable à notre arrivée` + `Personnel froid et distant`
- *Erreur de facturation corrigée avec courtoisie* → `Une erreur de facturation sur une bouteille sur REF-77120, bien que corrigée rapidement avec courtoisie` **or** `Une erreur de facturation sur une bouteille` + `bien que corrigée rapidement avec courtoisie`
- *Courants d'air froids près de l'entrée* → `Table placée près de l'entrée avec des courants d'air désagréables toute la soirée`
- *Soupe tiède et attente de 30 minutes pour les boissons* → `La soupe est arrivée tiède et les boissons après 30 minutes`
- *Dîner agréable, serveurs polis et propreté impeccable* → `Dîner agréable dans l'ensemble, serveurs polis et propreté impeccable`
- *Serveur sympathique et excellents fruits de mer* → `Le serveur était vraiment sympa et les fruits de mer étaient excellents`
- *Service trop lent et musique trop forte* → `Le service était trop lent et la musique beaucoup trop forte`
- *Commentaire concernant le service* → `faire remonter quelque chose concernant le service`
- *Réclamation concernant la dernière visite* → `J'ai une réclamation concernant ma dernière visite`
- *Temps d'attente trop long et table non prête à l'arrivée* → `Je suis déçu par le temps d'attente hier. Notre table n'était même pas prête à notre arrivée` **or** `Je suis déçu par le temps d'attente` + `Notre table n'était même pas prête à notre arrivée`
- *Pâtisseries succulentes mais attente de 50 minutes pour les plats* → `Les pâtisseries étaient succulentes mais nous avons attendu les plats principaux 50 minutes`
- *Serveur Marc attentionné et dîner parfait* → `Notre serveur Marc a été sensationnel ! Très attentionné, il a rendu notre dîner parfait`
- *Risotto aux fruits de mer extraordinaire* → `Le risotto aux fruits de mer était extraordinaire`
- *Expérience moyenne au vu des prix élevés* → `Expérience très moyenne au vu des prix pratiqués. Nous espérions bien mieux`
- *Cadre charmant mais cuisson décevante* → `Cadre charmant mais la cuisson du canard laissait à désirer`
- *Repas convenable et service correct* → `Repas convenable sans être marquant. Service correct néanmoins`
- *Œufs bénédictine délicieux lors du brunch* → `Les œufs bénédictine étaient un vrai régal`

## v1.5 → v1.6: missing `modification_field` labels

The stricter validator (role values must fit the type their `modification_field` names) found 22
`reservation.modify` messages that change **both** the date and the time ("from tomorrow to
December 4th at 8 PM") but carried only `modification_field: booking_date`. Guidelines §5 say one
label per changed field, so each got `modification_field: booking_time` (EN 9 train + 2 eval,
FR 9 train + 2 eval). Each was checked to have a time-valued before/after span.

## v1.6 → v1.7 (ontology v4): Phase 5 data

- **`policy_topic` groups** (ontology v4): the 52 topics are mapped to 11 groups. The classifier predicts the group; the fine topics stay in the data unchanged. Groups: cancellation_fees, refunds_deposits, cancellation_special_cases, cancellation_timing, payment_billing, house_rules, outside_items, children_family, dietary, animals, access_seating.
- **`feedback_rating` label (1–5)** on all 149 `feedback.submit` examples, from the written rating: `round_half_up(value × 5 / scale)`, clamped to 1–5. For example "4/5" → 4, "9/10" → 5, "2.5/5" → 3, "3.5/5" → 4, "4.8/5" → 5. Every feedback message carried a written rating, so no sentiment judgement was needed.
- **RES6007** ("mark was lovely, food was great — 5/5") had no annotations. It now has `feedback_text` and `stated_rating`.
- **20 out-of-scope eval messages per language** (`EVALNONE001–020`, `FREVALNONE001–020`). Each one is new: no overlap with the 40 `none` training messages. They include hard near-domain negatives (a taxi, a hotel room, a tagine recipe). Drafted for owner review.

Noted, not changed: a few hard-case messages carry no slot annotations although they contain values, e.g. RES600x "is Rose's booking confirmed?" (no `customer_name` or `reservation_status`). This matters for slot tagging (Phase 6).
