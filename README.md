# Twiggy Genie

Order food from any AI assistant, over MCP. Built for India AI Open, Round 2 (AI Engineer, Build).

**Status:** commerce API, login and MCP server work. The Genie chat website, evals and live link are next.

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The first start creates `twiggy.db` and loads the dataset. API docs: http://localhost:8000/docs

Run the tests: `python -m pytest -q`

## Get a test token

```bash
curl -X POST http://localhost:8000/api/eval/token -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

This creates a fresh user and returns `{"token": "..."}`. The MCP endpoint is `/mcp` (Streamable HTTP).
Send the token as `Authorization: Bearer <token>`.

To try it by hand: run `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, enter
`http://localhost:8000/mcp`, and add the Authorization header.

## Files

| File | Job |
|---|---|
| `app/rules.py` | Diet and allergen rules |
| `app/orders.py` | Cart, confirmation id, orders, status simulator |
| `app/catalogue.py` | Search and menus |
| `app/mcp_server.py` | The 8 MCP tools |
| `app/api.py` | REST API |
| `app/accounts.py`, `app/security.py` | Sign up, login, tokens |
| `app/models.py`, `app/db.py` | Tables, dataset loading |

## Decisions

- **Safety is in code.** `add_to_cart`, `preview_order` and `place_order` each check diet and allergens.
- **Confirmation id.** It belongs to one user and one exact cart, lasts 10 minutes and works once.
- **Asking again.** Above Rs 2,000, or above the user's budget, the first `place_order` does not order. It returns
  `NEEDS_RECONFIRMATION` and a new id.
- **Prompt injection.** Restaurant descriptions are never sent to an AI, so hidden instructions cannot reach it.
- **Delivery time** = preparation + distance x 1.3 / 25 km/h. Without an exact location we use the city centre.
- **Closed** means `is_open: false`, as the dataset README says. `open_hours` is only shown.
- **Order status** is worked out from the clock, so it survives a server restart.
- **Unknown allergens** (such as mustard) cannot be checked with this dataset, so the user gets a warning.

## Limits

- An outside AI assistant is told to wait for the user's "yes", but the server cannot see that chat. The server only
  guarantees that a valid preview of the same cart came first.
- The login attempt limit is kept in memory, so it resets when the server restarts.
