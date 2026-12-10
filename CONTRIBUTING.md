# Contributing

Thanks for your interest! This is a small learning project, so contributions
of any size are welcome: bug reports, documentation fixes, new features from
the [roadmap](ROADMAP.md).

## Getting set up

```bash
git clone https://github.com/amarinelloa/ai-booking-assistant.git
cd ai-booking-assistant
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

The tests need no API keys or network access: Google Calendar is replaced by
an in-memory fake and every test gets its own temporary database.

## Making a change

1. Open an issue first for anything bigger than a small fix, so we can agree on the approach.
2. Create a branch: `git checkout -b feature/short-description`.
3. Keep the code style consistent: `ruff format .` and `ruff check .` must pass.
4. Add or update tests for what you change, and make sure `pytest` passes.
   If you change the prompt or a tool, run the evaluation set too
   (`python -m evals.run_evals`, needs `GOOGLE_API_KEY`) and add a case for the new behavior.
5. Update the README, `.env.example` or docs if behavior or configuration changes.
6. Open a pull request and fill in the template.

## Dependencies

Versions are pinned, so every install and every CI run gets exactly the same packages.

- `requirements.in` and `requirements-dev.in` list what we depend on directly, with the
  version ranges we accept. **Edit these.**
- `requirements.txt` and `requirements-dev.txt` are generated lock files with exact versions
  for everything, including indirect dependencies. **Don't edit them by hand.**

After changing a `.in` file, regenerate the locks with [uv](https://docs.astral.sh/uv/):

```bash
scripts/lock_dependencies.sh            # add or remove what changed, keep other versions
scripts/lock_dependencies.sh --upgrade  # move everything to the newest allowed versions
```

The locks are universal: one file serves every Python version from 3.10 and every OS.
For example, google-genai 3.x needs Python 3.11+, so Python 3.10 gets 2.x. CI fails if
the locks don't match the `.in` files.

## Guidelines

- **Everything in English:** code, comments, docs and user-facing text.
- **Never commit secrets or personal data:** `.env`, credential JSON files,
  `*.db` and real client profiles are git-ignored for a reason.
- **Enforce rules in the tools, not only in the prompt.** If the agent must not
  do something, make the tool refuse it.
- Tool docstrings are read by Gemini. Write them for the model: say when to
  use the tool and describe every argument.

## Commit messages

Short and in the imperative mood, e.g. `Add reminder emails` or
`Fix weekday check for all-day events`.
