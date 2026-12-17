# XML → Redis exporter

Reads an XML config and writes it to Redis:

| Key | Value |
|-----|-------|
| `subdomains` | JSON array of all `<subdomain>` values, e.g. `["http://secureline.tools.avast.com", ...]` |
| `cookie:<name>:<host>` | text of each `<cookie name="..." host="...">` element, e.g. `cookie:dlp-avast:amazon` → `mmm_amz_dlp_777_ppc_m` |

## Run

Requires Docker with Compose v2.

```bash
./export.sh -v config.xml           # export the bundled sample, print every saved key
./export.sh /path/to/other.xml      # any other file; prints only a summary
```

The script starts a Redis container, builds the Python app image, and runs it with the XML file mounted read-only.

Check the stored data:

```bash
docker compose exec redis redis-cli get subdomains
docker compose exec redis redis-cli get cookie:dlp-avast:amazon
```

Stop everything: `docker compose down`

## Tests

In Docker:

```bash
docker compose run --rm --build --entrypoint python app -m pytest -v
```

Locally:

```bash
pip install -r requirements-dev.txt
python -m pytest -v
```

Tests use `fakeredis`, so they don't need a running Redis.

## Design notes

- All keys are written in a single Redis `MULTI/EXEC` transaction, so a partial export never happens.
- XML is parsed with `defusedxml`, which blocks XXE and entity-expansion attacks.
- Values are trimmed of surrounding whitespace but otherwise stored exactly as written (e.g. `Mmm_fhp_dlp_779_ppc_m` keeps its capital M).
- With `-v`, the values are read back from Redis, so the output shows what was actually stored.
- Redis isn't exposed on a host port; only the app container on the compose network can reach it.
