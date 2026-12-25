## Summary

<!-- Describe what changed and why. Reference any related issue (e.g. Fixes #123). -->

## Checklist

- [ ] `python scripts/portability_check.py` passes (all `SKILL.md` frontmatter valid)
- [ ] `python scripts/doctor.py` passes
- [ ] `python tests/run_all_tests.py` passes
- [ ] `python -m pytest tests -q` passes (including unit/security tests for new behavior)
- [ ] Network-fetching code validates URLs through `scripts/url_safety.py` and file output paths through `scripts/path_safety.py`
- [ ] No credentials, personal paths, or hardcoded API keys added (HOL `plugin-scanner` stays green)
