# CloudDesk

## Local development

Install [uv](https://docs.astral.sh/uv/) and GNU Make, then run:

```sh
make setup
make seed
make test
make lint
make backend
```

`make setup` installs the locked dependencies and creates `.env` from `.env.example`
only if `.env` does not already exist. The demo defaults use the fake LLM provider
and in-memory vector store; no API key is needed for the offline tests.
With `DEMO_MODE=true`, the API creates the local SQLite schema and loads the demo
customers, tickets, and knowledge articles on first startup. `make seed` performs
the same idempotent bootstrap without starting the API.

On Windows, the Makefile uses `.venv/Scripts/python.exe`; the environment can also be
used directly with `.venv\Scripts\python.exe -m pytest -q`.
