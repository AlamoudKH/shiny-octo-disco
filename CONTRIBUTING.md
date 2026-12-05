# Contributing to PanelAudit

Thank you for considering a contribution. PanelAudit is an early-stage project, and reproducible bug reports, clearer documentation, and well-tested improvements are welcome.

## Report a problem or propose a change

Open an [issue](https://github.com/khaledaabalkhail-max/shiny-octo-disco/issues) with the expected behavior, actual behavior, Python version, and the smallest example that demonstrates the problem. Include the command used and relevant report fields when helpful.

Use synthetic or already-public data. Do not attach private research datasets, credentials, or personally identifiable records. For security issues, follow [SECURITY.md](SECURITY.md).

Discuss larger features in an issue before investing substantial work. Suitable areas include integer-period edge cases, CSV validation, report clarity, performance measurements, and documentation examples. The README's roadmap describes ideas rather than assigned or completed work.

## Set up a development environment

Fork the repository, clone your fork, and create a branch for one focused change:

```sh
git clone https://github.com/YOUR-USERNAME/shiny-octo-disco.git
cd shiny-octo-disco
git switch -c describe-your-change
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

On Windows, use `.venv\Scripts\activate` to activate the environment. Python 3.10 or later is required.

## Validate your change

```sh
python -m unittest discover -s tests
ruff check .
ruff format --check .
python -m build
```

Add regression tests for bug fixes and meaningful behavior tests for new features. Keep examples small, synthetic, and reproducible. Preserve deterministic reports and the absence of raw identifiers and values in findings. Document changes to the report schema, command-line arguments, or exit statuses.

## Submit a pull request

Explain the problem, what the change does, and how you verified it. Link a relevant issue when one exists. Keep unrelated cleanup separate so a reviewer can assess the behavior change.

AI-assisted contributions are welcome. Describe substantial assistance when relevant, review the resulting code yourself, and confirm that the work can be distributed under the project's MIT license. Do not copy code or data whose license or provenance is unclear.

By submitting a contribution, you agree that it may be distributed under the [MIT License](LICENSE). Be respectful, specific, and constructive in project discussions. Reviews are performed as capacity permits; the project makes no response-time promise.
