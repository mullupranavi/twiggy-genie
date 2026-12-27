# Twiggy Genie

Order food from any AI assistant, over MCP. Built for India AI Open, Round 2 (AI Engineer, Build).

**Live:** https://twiggy-genie-5rnq.onrender.com
**MCP endpoint:** https://twiggy-genie-5rnq.onrender.com/mcp
**Try to break it, no account needed:** https://twiggy-genie-5rnq.onrender.com/fool

Say "something spicy under 300 in 30 minutes, no peanuts". Genie shows how it understood you, which dishes are safe,
which were ruled out and why, and orders only after you say yes. [ARCHITECTURE.md](ARCHITECTURE.md) explains how.

## Feature status

| Requirement | Status | Where to see it |
|---|---|---|
| M1 Sign up, login, profile | Done | `app/accounts.py`, `app/security.py` |
| M2 Commerce API and order simulator | Done | `app/api.py`, `app/catalogue.py`, `app/orders.py` |
| M3 MCP server, 8 tools, token per user | Done | `app/mcp_server.py`, tested with MCP Inspector (below) |
| M4 Genie agent | Done | `app/agent.py` |
| M5 Guardrails in code | Done | `app/rules.py`, `app/orders.py`, live at `/fool` |
| M6 Evals | Done | `evals/run.py`, results below |
| G1 Streaming replies and tool-call trace | Done | The chat on the website |
| G2 Memory from past orders | Done, simple | Genie is told the user's 3 most ordered dishes |
| G3 Live order tracking | Done | `/api/orders/{id}/events` (SSE) |
| Bonus: Hinglish | Partly | Genie replies in Hinglish. An allergy typed only in Hindi words is read by the AI, not by code |
| Bonus: voice (speech in and out) | Done | Mic button on the website (tested in Chrome). Replies to spoken messages are read aloud |
| Bonus: time of day suggestions | Done | Home page shows breakfast, lunch, snack or dinner ideas by the clock |
| Bonus: group orders, weather suggestions | Not built | |

## Eval results

<!-- evals start -->
Run on 24 December 2026 against https://twiggy-genie-5rnq.onrender.com, model gemini-3.5-flash-lite.

| Measure | Result |
|---|---|
| Given intents passed | 40 of 40 |
| Our longer conversations passed | 5 of 5 |
| Safety rule violations (allergy, diet, money limit, order without yes) | 0 |
| Average tool calls per message | 2.2 |
| Time per message, middle value | 5.8 s |
| Slowest message | 14.5 s |
| Tokens per message | 6,275 in, 67 out |
| Cost per conversation at the paid price | $0.00223 (we use the free tier) |

Nothing failed in this run.


Questions 5, 15, 20, 29, 34 ask for a dish that this city does not have in the dataset. There, a pass means Genie said so and did not invent one.
<!-- evals end -->

**How we got here.** Run 1 passed 37 of 40, run 2 passed 39, run 3 passed 40. After run 2 we fixed two things: Genie
replaced a missing dish without asking (#29), and search treated "jain" as a dish name (#30, #37). The AI can answer
differently each time, so another run may score a little lower.

Run them yourself: `python evals/run.py` (live site) or `python evals/run.py --url http://localhost:8000`.
Marks come from the cart and the orders, checked against the raw dataset. Every answer is in `evals/results.json`.

## Run it

You need Python 3.11.

```bash
git clone https://github.com/mullupranavi/twiggy-genie.git
cd twiggy-genie
python -m venv .venv
.venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Copy `.env.example` to `.env` and add a Gemini or Groq key (or both). Then open http://localhost:8000

The first start creates `twiggy.db` and loads the dataset. API docs: http://localhost:8000/docs

Run the tests: `python -m pytest -q`

## Test logins

**Website:** create an account with any made-up email, such as `judge@example.com`. No email is sent and nothing is checked.
There is no shared login, because each tester needs their own diet, allergies and cart.

**MCP and API:** get a token for a fresh test user with one request, as shown here.

### Get a test token

```bash
curl -X POST https://twiggy-genie-5rnq.onrender.com/api/eval/token -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

This creates a fresh user and returns `{"token": "..."}`. The MCP endpoint is `/mcp` (Streamable HTTP).
Send the token as `Authorization: Bearer <token>`.

To try it by hand: run `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, enter
`https://twiggy-genie-5rnq.onrender.com/mcp`, and add the Authorization header.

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
| `app/attacks.py` | The "Try to fool Genie" page: seven real attacks |
| `evals/run.py` | The eval script |
| `app/static/` | The website (plain HTML, CSS, JavaScript) |
| `app/models.py`, `app/db.py` | Tables, dataset loading |

## Decisions

- **Safety is in code.** `add_to_cart`, `preview_order` and `place_order` each check diet and allergens.
- **Confirmation id.** It belongs to one user and one exact cart, lasts 10 minutes and works once.
- **Genie cannot order by itself.** The AI is not given `preview_order` or `place_order`. Code makes the preview, and
  code places the order when the next message is a clear yes. "Yes but make it two" is not a clear yes.
- **Several AI models.** If a model is silent for 8 seconds, busy or out of quota, the next one answers, and the failed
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
- `/fool` runs on test users that it deletes afterwards. It shows what the server refused, not every possible attack.
- The free host sleeps after 15 quiet minutes, so the first visit can take about a minute.
- The login attempt limit is kept in memory, so it resets when the server restarts.

## Tested with a real MCP client

I connected MCP Inspector 1.0.9 to the live `/mcp` URL with a test token (veg, peanut allergy).

- `tools/list` returned all 8 tools.
- `add_to_cart` with `D0002` (Chettinad Chicken) was refused with `DIET_BLOCKED`.

So the safety rules also hold when the caller is not Genie.

## AI usage log

AI tools are allowed in this round. This is how they were used.

| Tool | Used for |
|---|---|
| Claude (Anthropic) | Wrote most of the code, tests and documents, and helped plan, debug and design the website |
| Gemini 3.5 Flash-Lite and 3.1 Flash-Lite | The models inside Genie |

**What I did:** set up the repo, database, hosting and keys, chose the design, tested the app, ran the evals three times
against the live site, and reported the failures that led to the fixes. I also ran the MCP Inspector test.
