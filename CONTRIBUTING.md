# Contributing to SmashRanking

Thank you for considering a contribution!

## Before starting

- Check the existing issues and pull requests to avoid duplicated work.
- For substantial changes, open an issue first to discuss the proposed approach.
- Keep changes focused. Avoid unrelated refactors in feature pull requests.

## Development setup

1. Fork the repository and clone your fork.
2. Create and activate a Python virtual environment.
3. Install dependencies:

   `pip install -r requirements-dev.txt`

4. Create a local `.env` file from `.env.example` and add your own API credentials when needed. Never commit this file or paste credentials into issues or pull requests.

## Tests

Run the test suite from the repository root:

```bash
PYTHONPATH=. pytest -q
```

For changes to the browser prototype, also test it in a browser against a running API.

## Pull requests

- Explain the problem and the intended solution.
- Include tests for changed behavior where practical.
- Update documentation when setup, configuration, or behavior changes.
- Do not include API tokens, personal credentials, collected raw datasets, or generated exports.
- Do not change the scoring rules without a documented proposal and explicit maintainer review.

## Project direction

SmashRanking is intended to support individual player analysis and multi-player Power Rankings for Super Smash Bros. Ultimate. Contributions should preserve the integrity and traceability of tournament results and scoring.
