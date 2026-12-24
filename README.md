## Tested with a real MCP client

I connected MCP Inspector 1.0.9 to the live `/mcp` URL with a test token (veg, peanut allergy).

- `tools/list` returned all 8 tools.
- `add_to_cart` with `D0002` (Chettinad Chicken) was refused with `DIET_BLOCKED`.

So the safety rules also hold when the caller is not Genie.