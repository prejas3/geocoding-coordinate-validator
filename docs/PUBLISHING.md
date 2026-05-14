# Publishing Guide

This project is intended to be shared in two forms:

1. Public source repository.
2. Private ready-to-use application repository or release.

## Public Source Repository

Recommended contents:

- `app.py`
- `launcher.py`
- `requirements.txt`
- `GeoapifyValidator.spec`
- `README.md`
- `LICENSE`
- `SECURITY.md`
- `.gitignore`

Do not publish:

- `geoapify_cache.sqlite`
- customer input files
- generated validation results
- `dist/GeoapifyValidator.exe`
- `build/`
- `.venv/`

Recommended GitHub repository visibility: **Public**.

Recommended license: **MIT License**.

Suggested repository name:

```text
geocoding-coordinate-validator
```

## Private Application Repository

Recommended contents:

- `GeoapifyValidator.exe`
- `README.md`
- `LICENSE.txt`

Recommended GitHub repository visibility: **Private**.

Use this repository or a GitHub Release when you want to distribute a ready-to-run Windows executable to selected users.

Suggested repository name:

```text
geocoding-coordinate-validator-app
```

## Why Two Repositories?

The public repository keeps the source code clean, transparent, and easy to build.

The private repository avoids publishing large binaries and keeps end-user distribution, client notes, and support instructions separate from the source project.

## Updating the EXE

Build locally:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --onefile --name GeoapifyValidator --add-data "app.py;." --add-data "docs/change_shipping_locations.xml;docs" --collect-all streamlit launcher.py
```

Then copy:

```text
dist\GeoapifyValidator.exe
```

to the private app repository or attach it to a private GitHub Release.
