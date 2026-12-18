# LattesScraper - PDF and JSON Export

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
| Link Lattes | Lattes curriculum URL (V1) |
| LATTES | Direct curriculum URL (V2) |

Either URL column is accepted. When both columns exist,
LATTES takes precedence.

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

## Local JSON export

The dashboard provides an independent JSON export mode.

1. Select the XLSX spreadsheet.
2. Select one or more locally available HTML curriculum files.
3. Generate the JSON ZIP archive.
4. Download the resulting archive.

HTML documents must contain the rendered curriculum and
all curriculum sections must be expanded.

The application validates curriculum identifiers against
the spreadsheet and rejects incomplete or unexpected documents.

This mode does not access the Lattes platform and remains
available when automated exports are disabled.

### Archive structure

    curriculos_json.zip
    |-- jsons/
    |   |-- Professor_ID.json
    |-- curriculos_consolidados.json
    |-- relatorio.json

The consolidated JSON contains all successfully imported
curriculum documents. The report identifies invalid files,
missing curricula, and spreadsheet validation issues.

### Processing limits

- Up to 500 HTML files per request.
- Up to 20 MiB per HTML file.
- Up to 256 MiB combined HTML content.
- XLSX spreadsheets up to 10 MiB.

These application-level limits are intended for local usage.

### JSON schema

Schema version 1 preserves curriculum identifiers,
section titles and ordered text blocks.

Semantic interpretation of individual fields, such as course
names, institutions and dates, is outside the current schema.

Partial exports are supported and are explicitly reported.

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
