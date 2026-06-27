# Security Policy

## Supported Version

Security fixes are provided for the latest v1 release.

## Reporting

Report vulnerabilities privately through GitHub Security Advisories. Do not open a public issue for
credentials, path traversal, unsafe file parsing, prompt injection, or data disclosure findings.

## Security Model

- Yo is a single-user local application and binds its web interface to `127.0.0.1`.
- Uploaded filenames are reduced to their basename and limited to 25 MB per file.
- Library names are restricted to lowercase alphanumeric characters, hyphens, and underscores.
- Research has no web, shell, code execution, service restart, or mutation tools.
- Model output is untrusted and validated before becoming structured control data or citations.
- Traces omit full prompts, document text, and hidden model reasoning.

Do not expose the server through a reverse proxy or shared network. Authentication and multi-user
isolation are outside the v1 threat model.
