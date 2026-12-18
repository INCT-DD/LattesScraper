# LattesScraper - PDF Export

## Overview

Optional web application for importing academic curriculum spreadsheets,
validating Lattes URLs, exporting curricula as PDF, and packaging
results into a ZIP archive.

The original scraping and parsing notebooks remain unchanged.

## Requirements

- Python 3.13 or newer
- uv
- Playwright Chromium

## Installation

    uv sync --locked --extra web
    uv run --no-sync python -m playwright install chromium

## Running the application

    uv run --no-sync python -m uvicorn lattes_pdf.web:app --host 127.0.0.1 --port 8000

Open:

    http://127.0.0.1:8000

## Spreadsheet format

The application accepts XLSX files containing:

| Column | Description |
|--------|-------------|
| Nome | Professor name |
| Link Lattes | Lattes curriculum URL |

Invalid and duplicate identifiers are reported before processing.

## Features

- Lattes URL normalization
- Excel spreadsheet import and validation
- Sequential PDF export
- Real-time processing progress
- Manual curriculum verification
- Batch resumption
- ZIP archive generation
- JSON processing report

## Authorization and access restrictions

Automated exports are disabled by default.

Automation requires prior express authorization from CNPq.
Access restrictions must be respected.

When verification is required, processing pauses for manual review.
The application does not automatically solve CAPTCHA challenges.

Official terms:
https://wwws.cnpq.br/cvlattesweb/pkg_publicar.mostrar_termo_comp

## Data handling

The application runs locally.

Imported data and generated files are stored in temporary directories.
Export jobs are not persistent across server restarts.

Download the generated archives before shutting down the application.

## Automated tests

    uv run --no-sync python -m unittest discover -s tests -v

The test suite covers URL normalization, spreadsheet validation,
PDF generation, batch processing, ZIP archives, background jobs,
API endpoints, frontend interactions, manual review, and
authorization controls.

Network-dependent scenarios use simulated responses.

## Current limitations

- Only XLSX spreadsheets are supported.
- Jobs are stored in memory.
- Public deployment is not supported by the current configuration.
- Full production batch validation remains pending authorization.

## License

GNU General Public License v3.0.

See the original LICENSE file.
