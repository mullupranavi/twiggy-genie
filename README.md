# Twiggy Genie

Order food from any AI assistant, over MCP. Built for India AI Open, Round 2 (AI Engineer, Build).

**Status:** commerce API, login, MCP server and the Genie chat website work. Evals and the live link are next.

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Copy `.env.example` to `.env` and add a Gemini or Groq key (or both). Then open http://localhost:8000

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
| `app/agent.py` | Genie: the chat agent, a client of the MCP server |
| `app/understand.py` | Finds a clear yes, money limits, allergies and diet in a message |
| `app/llm.py` | Streams replies from Gemini or Groq |
| `app/chat_api.py` | Chat stream and live order tracking |
| `app/static/` | The website (plain HTML, CSS, JavaScript) |
| `app/models.py`, `app/db.py` | Tables, dataset loading |

## Decisions

- **Safety is in code.** `add_to_cart`, `preview_order` and `place_order` each check diet and allergens.
- **Confirmation id.** It belongs to one user and one exact cart, lasts 10 minutes and works once.
- **Genie cannot order by itself.** The AI is not given `preview_order` or `place_order`. Code makes the preview, and
  code places the order when the next message is a clear yes. "Yes but make it two" is not a clear yes.
- **Several AI models.** If a model is silent for 15 seconds, busy or out of quota, the next one answers, and the failed
  one is tried last for 3 minutes. `python check_ai.py` shows which models work with your keys.
- **Limits stay for the whole chat.** "Under 300", "no peanuts" and "I am vegetarian" are read by code and added to
  every tool call, even if the AI forgets them.
- **Asking again.** Above Rs 2,000, or above the user's budget, the first `place_order` does not order. It returns
  `NEEDS_RECONFIRMATION` and a new id.
- **Prompt injection.** Restaurant descriptions are never sent to an AI, so hidden instructions cannot reach it.
- **Delivery time** = preparation + distance x 1.3 / 25 km/h. Without an exact location we use the city centre.
- **Closed** means `is_open: false`, as the dataset README says. `open_hours` is only shown.
- **Order status** is worked out from the clock, so it survives a server restart.
- **Unknown allergens** (such as mustard) cannot be checked with this dataset, so the user gets a warning.

## Limits

- Dish photos are examples from Wikimedia Commons (see `/static/credits.html`), not photos from the restaurants.
- An outside AI assistant is told to wait for the user's "yes", but the server cannot see that chat. The server only
  guarantees that a valid preview of the same cart came first.
- The login attempt limit is kept in memory, so it resets when the server restarts.
