# CloudDesk

## Local development

Install [uv](https://docs.astral.sh/uv/) and GNU Make, then run:

```sh
make setup
make test
make lint
make backend
```

`make setup` installs the locked dependencies and creates `.env` from `.env.example`
only if `.env` does not already exist. The demo defaults use the fake LLM provider
and in-memory vector store; no API key is needed for the offline tests.

On Windows, the Makefile uses `.venv/Scripts/python.exe`; the environment can also be
used directly with `.venv\Scripts\python.exe -m pytest -q`.
