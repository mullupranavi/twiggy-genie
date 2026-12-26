# Architecture

One idea holds this project together: **the AI understands, the code decides.** The AI turns a sentence into searches and
picks. Whether a dish is safe, whether an order may go out, and what it costs is settled in plain code.

```mermaid
flowchart TB
  user([User]) --> site[Genie website]
  site --> agent[Genie agent]
  agent <--> llm[AI model]
  agent -- MCP --> mcp[MCP server, 8 tools]
  other([Claude, Cursor, tests]) -- MCP + token --> mcp
  site -- REST --> core
  mcp --> core[Commerce core: rules, search, cart, orders]
  core --> db[(Postgres)]
```

Genie is an ordinary client of the MCP server. It has no private door, so every rule that protects Genie's users also
protects people who order from another assistant.

## What happens to one message

"Something spicy under 300, no peanuts"

1. `understand.py` reads the money limit and the allergy with plain code and stores them for the whole chat.
2. The AI gets the message, the user's profile, the cart and six tools. It calls `search_restaurants`.
3. `agent.py` adds the stored limits to the call, whatever the AI wrote. `catalogue.py` returns only safe dishes.
4. The AI calls `add_to_cart`. `rules.py` checks the dish again.
5. The cart changed, so the code calls `preview_order`. The server returns a confirmation id. The AI never sees it.
6. The next message is "yes". `is_clear_yes` accepts it, and the code calls `place_order`. No AI is involved.

## Why the confirmation id lives in code

A prompt that says "always confirm first" is a request, and a model can ignore it or be talked out of it. A confirmation id
is a fact the server can check. The row stores the user, a hash of the exact cart, prices and address, an expiry time and
whether it was used. `place_order` fails if any of these does not match.

- Different user, made-up id, or replaced by a newer preview: refused.
- Cart, price or address changed since the preview: refused, because the user agreed to something else.
- Used twice, even by two requests at the same moment: one wins. The id is used up in a single database update.
- Above Rs 2,000 or above the user's budget: the first id only earns a second question and a new id.

## When Genie asks and when it acts

| Situation | What happens | Decided by |
|---|---|---|
| Clear request | Searches and fills the cart without asking | AI |
| Vague ("something nice", "make it two" with an empty cart) | Asks one question | AI |
| Cart changed | Shows a preview and waits | Code |
| A plain "yes" right after the preview | Orders | Code |
| "Yes but make it three" | Changes the cart, shows a new preview | Code sees it is not a plain yes, then the AI |
| Blocked by allergy or diet | Refuses and offers an alternative | Code refuses, AI explains |

Filling the cart is cheap to undo, so Genie acts. Ordering is not, so it waits.

## Prompt injection

Eight restaurants in the dataset have instructions planted in their descriptions. We do not try to detect them, because a
filter can be fooled. Descriptions are loaded into a column called `raw_description` that no API or tool ever returns.
As a second wall, the address always comes from the user's profile, and no tool accepts one.

## Data model

```mermaid
erDiagram
  users ||--o{ tokens : has
  users ||--o{ cart_items : has
  users ||--o{ confirmations : has
  users ||--o{ orders : places
  users ||--o| chats : has
  restaurants ||--o{ dishes : serves
  restaurants ||--o{ orders : receives
  dishes ||--o{ cart_items : "added as"
```

`users` own `cart_items`, `confirmations`, `orders`, `tokens` and one `chats` row. `restaurants` own `dishes`.
Every query on user data filters by the user from the token. No tool accepts a user id.
An order stores a copy of its items and prices, so it stays correct if the menu changes.
Passwords are stored with scrypt and tokens as SHA-256 hashes.

## Trade-offs

- **Order status from the clock.** The simulator works out the stage from the time since the order. There is no background
  job to die when the free host sleeps.
- **One service.** Website, API and MCP server run in one process. That is simple and free to host. With real traffic the
  MCP server could be split off, because it keeps no state in memory.
- **Small, fast AI models.** The larger Gemini models did not answer within 20 seconds on our key. The rules are in code,
  so a smaller model can make Genie less clever but not less safe.
- **Plain JavaScript.** The website is about 400 lines with no build step.

## Tests

`pytest` runs over 100 checks, mostly through `/mcp` like an outside client. The agent tests use a scripted stand-in for
the AI that misbehaves on purpose. `evals/run.py` measures the real AI. `/fool` attacks the running server, and its tests
prove that it reports a broken rule as broken.
