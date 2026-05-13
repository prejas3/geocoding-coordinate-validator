# Security

## API Keys

The application does not persist provider API keys. Users enter keys in the UI for the current session.

Do not commit:

- `geoapify_cache.sqlite`
- input files from customers,
- generated validation reports,
- API keys,
- logs containing private paths or customer data.

## Cache and Data

The local SQLite cache may contain customer addresses and raw provider responses. Treat it as sensitive operational data.

## Reporting Issues

For a private deployment, report security issues through the private repository issue tracker or directly to the repository owner.
