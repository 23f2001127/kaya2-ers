uv run ruff check .
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv run pytest -q
exit $LASTEXITCODE
