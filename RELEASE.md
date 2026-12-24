# Release process

On a checkout containing this new workflow, ordinary commits no longer publish.
**Do not push to the legacy pypi branch while it still has its old automatic
publish workflow.** Adopt this change on the relevant branch before retiring it.

1. Review the diff and run the tests, lint, build and twine check.
2. Update the version in pyproject.toml to a new, unpublished version. Keep the
   existing calendar version convention (YYYY.MM.DD) unless deliberately
   migrating version policy. Update the changelog and commit.
3. Push that reviewed commit using your normal GitHub credentials.
4. Only when ready to publish, create and push a tag exactly matching the raw
   version in pyproject.toml (e.g. v2026.12.25 for version 2026.12.25).
5. GitHub Actions checks the tag/version agreement, runs tests and builds and
   validates both distributions. Only then does it upload to PyPI using the
   existing PYPI_API_TOKEN secret. A separate step creates a GitHub release.
   If an upload fails or is partial, inspect PyPI before retrying. Never reuse
   a published version or assume an unsuccessful workflow uploaded nothing.

A tag push is a release action. Do not use release tags for ordinary previews.
This workflow has not been run against the actual project's secrets or PyPI.
