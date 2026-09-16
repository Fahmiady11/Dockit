# Custom Report AI Demo Application Design

**Date:** 2026-09-16

**Status:** Approved in chat; awaiting written-spec review

**Target project:** `/var/www/custom-report-ai`

**Related Dockit design:** `2026-09-03-custom-report-ai-design.md`

## 1. Purpose

Build a standalone demonstration application for turning a reference PDF into
an editable, data-driven report template. The application presents Dockit's
results and AI-assisted report generation without connecting to a live SIAKAD
installation.

The first supported report families are:

- Transkrip;
- Ijazah.

Both report families initially support every output:

- Word/DOCX;
- HTML for TinyMCE;
- FPDF PHP plus rendered PDF;
- TCPDF PHP plus rendered PDF.

The application is a native PHP application. Dockit remains Python software
and is invoked through its CLI. PostgreSQL stores configuration and job
metadata. Docker provides the runtime.

The system is a demonstration and migration aid, not a live SIAKAD extension.
Its generated PHP must nevertheless follow documented SIAKAD conventions so a
reviewed artifact can later be moved into SIAKAD.

## 2. Goals and non-goals

### Goals

1. Accept a PDF as a visual/layout reference, not as the production data
   source.
2. Use Dockit to ingest the reference and prepare a strong structural draft.
3. Replace example values with canonical dynamic variables wherever possible.
4. Use SIAKAD documentation and source as the authority for variable names,
   helper behavior, report conventions, and PHP output style.
5. Collect detailed, report-specific answers through an editable conditional
   question builder and include those answers in the AI brief.
6. Render every output with stored sample JSON so it can be previewed without
   a SIAKAD connection.
7. Support iterative revisions without overwriting earlier generated output.
8. Isolate AI and generated-code execution to a job workspace.

### Non-goals for the MVP

- Direct database, authentication, session, API, or filesystem integration
  with SIAKAD.
- Multiple users, roles, registration, or account administration.
- Rule draft/publish workflows or rule version history.
- Automatic deployment of generated files to SIAKAD.
- Supporting report families other than Transkrip and Ijazah.
- Reimplementing Dockit in PHP or wrapping Dockit in a new HTTP API.

## 3. Authoritative SIAKAD references

The import source is:

`/var/www/siakadv1-product/docs/custom-report-AI`

The initial reference package includes:

- `rep-reference/00-arsitektur.md`;
- `rep-reference/10-transkrip.md`;
- `rep-reference/12-ijazah.md`;
- `rep-reference/20-kustomisasi-word-v2.md`;
- `rep-reference/90-helper-functions.md`;
- `rep-reference/91-model-functions.md`;
- `rep-reference/92-pdf-word-api.md`;
- `rep-reference/93-vendor-libraries.md`;
- `rep-reference/94-code-style.md`.

The importer may also inspect relevant SIAKAD source, including the default
Transkrip and Ijazah reports, Word V2 mapping functions, and helper/library
implementations. SIAKAD is an import source only; the running demo must not
read it for each generation.

Import and compatibility comparison are explicit maintenance operations. They
receive a temporary read-only SIAKAD source mount/path and run separately from
ordinary generation jobs. The regular web and generation worker services do
not mount the SIAKAD repository.

Every imported catalog item or compatibility function records its source
path, source revision when available, import timestamp, and source hash.

## 4. High-level architecture

```text
Browser
   |
 nginx
   |
 php-web ---------------- PostgreSQL
   |                         |
   |                    database queue
   |                         |
   +-------------------- php-worker
                              |-- Dockit Python CLI
                              |-- Codex CLI
                              |-- Claude CLI
                              |-- DOCX/HTML tooling
                              |-- FPDF/TCPDF renderer
                              `-- preview tooling
                                      |
                              shared job storage
```

The web process handles short HTTP requests only. Generation is asynchronous.
The worker claims queued rows using PostgreSQL locking, performs the pipeline,
and records stage transitions. Web and worker share the PHP application code
but run as separate services/processes.

The initial Docker composition contains:

- `nginx`;
- `php-web`;
- `php-worker`;
- `postgres`.

The worker image includes the Python runtime and Dockit installation, the PHP
rendering dependencies, preview tools, and the configured AI console clients.
This intentionally favors a larger worker image over a new Dockit network
service for the MVP.

## 5. Authentication

The application requires login and supports exactly one administrator account.

- Initial credentials come from Docker environment configuration.
- The password is hashed in PostgreSQL.
- PHP sessions use secure cookie settings appropriate to the deployment.
- The application provides login, logout, and password change.
- There is no registration, role system, or user-management screen.

## 6. Application modules and menus

### Dashboard

Shows queued/running jobs, recent results, failures, and simple counts.

### Generate Report

The user uploads a reference PDF, selects Transkrip or Ijazah, selects an
output format, answers the generated questionnaire, reviews the inputs, and
queues the job.

### Jenis Laporan

Manages report-family metadata, stored sample JSON, output recommendation,
base prompt rules, and associated SIAKAD reference documents. Every output is
allowed for both initial report families; recommendations are advisory only:

- Transkrip recommends FPDF;
- Ijazah recommends Word.

### Pertanyaan

Provides a question builder scoped to a report family. Supported initial
input types are:

- text;
- textarea;
- number;
- select;
- radio;
- checkbox;
- boolean;
- date;
- file/image;
- repeater.

A question can define its label, help text, required state, default, order,
options, affected output formats, affected variables, SIAKAD hint, AI
instruction, and visibility condition. Conditional questions support at least
equality, inequality, inclusion, checked, and non-empty predicates.

Questions about signatories, for example, may map choices to documented model
or helper calls such as Kaprodi, Dekan, or Rektor sources. These are seeded
examples; the administrator can add, edit, reorder, or delete questions.

### Katalog Variabel

Shows canonical names, aliases, types, scopes, applicable report families,
output syntax, SIAKAD source evidence, and AI-proposed variables.

### Riwayat Job

Shows pipeline status, answers, compiled prompt, sanitized logs, artifacts,
previews, downloads, and revision history.

### Pengaturan

Configures the enabled AI console provider, executable identifiers, timeouts,
upload limits, and backend health. Executable paths and arguments are
administrator/deployment configuration, never arbitrary browser input.

## 7. Data model

The initial PostgreSQL model contains:

- `admins`;
- `report_types`;
- `report_questions`;
- `question_options`;
- `variable_catalog`;
- `variable_aliases`;
- `report_variable_links`;
- `generation_jobs`;
- `job_answers`;
- `job_runs`;
- `job_artifacts`;
- `job_variable_proposals`;
- `app_settings`.

A generation job represents one user request. A job run represents its first
generation or one subsequent natural-language revision. A new run never
overwrites an older run.

There is no formal rules-version feature in the MVP. To keep a job auditable,
each job stores an immutable snapshot of the questions and answers, sample
JSON, selected variable catalog entries, selected references, base rules, and
compiled prompt actually used.

Large files are stored in per-job filesystem directories, not PostgreSQL.
Database artifact rows contain metadata and safe relative paths.

## 8. Variable catalog

Stored sample JSON is scoped to a report family and is the primary contract for
available runtime values. The catalog enriches that contract with SIAKAD
naming evidence and aliases.

A catalog entry includes at least:

```json
{
  "canonical_name": "nama_mhs",
  "label": "Nama Mahasiswa",
  "data_type": "string",
  "scope": "student",
  "report_types": ["transkrip", "ijazah"],
  "aliases": ["nama", "nama_mahasiswa", "namamhs"],
  "output_names": {
    "docx": "${nama_mhs}",
    "html": "{{nama_mhs}}",
    "fpdf": "$row['nama_mhs']",
    "tcpdf": "$row['nama_mhs']"
  },
  "source_kind": "siakad",
  "source_reference": "mappingDataTranskripWordtoDb"
}
```

The import process collects names from documented fields, default report
files, Word V2 mappings, model outputs, global institutional data, and helper
usage. It preserves aliases but chooses one canonical spelling.

When AI finds a likely dynamic value in the PDF:

1. Match it against sample JSON values and structure.
2. Resolve the best canonical SIAKAD catalog name.
3. Use the canonical name automatically when confidence is sufficient.
4. Present ambiguous candidates for review.
5. Create a proposal when no known variable fits.

Proposal states are `proposed`, `approved`, `renamed`, and `rejected`.
Approving a proposal can add it to the catalog and the report family's sample
JSON contract.

Scalar and repeated data are distinct. A course list, for example, becomes a
repeatable Word block/table row, an HTML content block, and a PHP loop rather
than a scalar placeholder.

## 9. Placeholder conventions

The output conventions are:

| Output | Convention |
| --- | --- |
| Word | `${nama_mhs}` plus supported Word V2 block/suffix/iteration rules |
| HTML | `{{nama_mhs}}` and documented repeatable content tokens |
| FPDF | canonical keys read from arrays/mappers in PHP |
| TCPDF | canonical keys read from arrays/mappers in PHP or generated HTML |

Word generation must account for Word V2 behavior, including supported
suffixes, block variables, iteration syntax, and cleanup of unmapped values.
Validation must detect placeholders that are absent from the stored data
contract or approved catalog.

## 10. AI abstraction and prompting

The application defines one internal AI runner contract with these initial
implementations:

- `CodexConsoleRunner`;
- `ClaudeConsoleRunner`;
- future `OpenAiApiRunner`.

The console implementations are temporary deployment choices, not assumptions
embedded in report-generation services. Codex is invoked in its documented
non-interactive mode. The runner accepts a job directory and structured input,
then returns status, sanitized logs, and artifact metadata.

The compiled AI brief contains:

- report family and selected output;
- structured questions and answers;
- stored sample JSON;
- relevant variable catalog slice;
- relevant SIAKAD reference extracts/files;
- Dockit manifest and bounded retrieval results;
- Dockit draft output;
- placeholder conventions;
- SIAKAD PHP/library/code-style requirements;
- acceptance checks;
- prior artifact plus revision instruction for later runs.

The uploaded document is explicitly marked as untrusted reference content. It
cannot override system instructions, command policy, output paths, or security
constraints.

## 11. Generation pipeline

Job states are stage-specific:

```text
queued
  -> ingesting
  -> preparing_draft
  -> mapping_variables
  -> running_ai
  -> validating
  -> rendering_preview
  -> completed
```

Failures retain the stage, for example `failed_ingest`, `failed_ai`,
`failed_validation`, or `failed_render`.

The worker performs:

1. Validate and store the PDF.
2. Run Dockit ingest to produce a docpack.
3. Read `manifest.json`; never read `text.txt` directly.
4. Use bounded Dockit retrieval and conversion/codegen commands.
5. Build the report-specific prompt package.
6. Run the selected console AI provider.
7. Validate placeholders, file paths, HTML, PHP syntax, and expected artifacts.
8. Render with the report family's stored sample JSON.
9. Produce previews and artifact metadata.
10. Mark completion or a precise failure state.

Retry resumes only from an idempotent safe boundary. A user-requested content
change creates a new `job_run` instead of retrying or replacing the old run.

## 12. Output artifacts and previews

### Word

Produces:

- template DOCX containing SIAKAD-compatible placeholders;
- sample-filled DOCX;
- PDF/image preview derived from the sample-filled document.

The UI offers template download, filled-sample download, and preview.

### HTML

Produces:

- HTML template containing `{{...}}` variables;
- sample-rendered sanitized HTML;
- optional `.html` download.

The UI offers preview, Copy HTML Template, Copy Rendered HTML, and download.
The template must follow the SIAKAD/TinyMCE structural conventions supplied in
the report rules rather than inventing an unrelated frontend component model.

### FPDF and TCPDF

Preview is rendered directly with locally installed FPDF/TCPDF vendor code.
There is no mock SIAKAD preview framework.

Generation separates data acquisition from drawing:

```text
sample-data.json -> standalone report renderer -> local vendor -> preview.pdf
```

The generated package contains:

- standalone renderer source;
- preview PDF;
- sample JSON used for rendering;
- a SIAKAD adapter that acquires and maps production data;
- a built, single-file `rep_*` deployment artifact when required.

The adapter supplies the SIAKAD guard, authorization, request sanitation,
model calls, data mapping, library selection, and output behavior. The layout
renderer consumes normalized arrays and remains independently testable.

## 13. SIAKAD compatibility library

Required pure or layout-oriented behavior from `tcetak2` and other SIAKAD
helpers may be copied selectively into the demo. Copying an entire helper or
framework is out of scope.

The compatibility area is organized by purpose, for example:

```text
src/SiakadCompat/
|-- Pdf/
|   |-- TCetak2.php
|   |-- Code128.php
|   `-- ImageAlpha.php
|-- Helper/
|   |-- CStr.php
|   |-- DateHelper.php
|   |-- Utils.php
|   `-- AkademikHelper.php
`-- Font/
```

Rules for copied compatibility code:

1. Copy only behavior required by Transkrip or Ijazah outputs.
2. Preserve the meaningful public signature and behavior.
3. Record provenance and source hash.
4. Add a parity test using representative inputs.
5. Separate database, authorization, routing, tenant filesystem, and request
   dependencies behind interfaces/providers.
6. Copy only required fonts/assets and record their provenance.
7. Review changes before synchronizing from a newer SIAKAD source revision.

A maintenance command may compare current source hashes with imported copies,
but it must not overwrite local compatibility code automatically.

## 14. Filesystem layout

Each job receives a server-generated directory such as:

```text
storage/jobs/<job-id>/
|-- request.json
|-- prompt.md
|-- input.pdf
|-- document.docpack/
|-- references/
|-- sample-data.json
|-- dockit-draft/
|-- runs/
|   |-- 0001/
|   `-- 0002/
`-- logs/
```

Every run directory owns its generated source, preview, validation report, and
artifact receipt. Relative database paths are resolved only under the known
job root.

## 15. Security

- Uploaded filenames never become filesystem paths.
- MIME/type, extension, size, and PDF readability are validated.
- Commands are selected from configuration and whitelist arguments.
- User prompt text is passed through files or standard input, never interpolated
  into a shell command.
- The worker has no Docker socket and no SIAKAD source/database mount at
  generation time.
- The AI process may write only within its assigned job directory; application
  code is read-only.
- Provider credentials come from deployment secrets and are never stored in
  PostgreSQL, prompts, artifacts, or ordinary logs.
- Generated PHP receives syntax and static policy checks before execution.
- PHP rendering runs with a clean environment, working-directory boundary,
  `open_basedir`, memory/time limits, and restricted dangerous functions.
- HTML is sanitized for preview, while the unsanitized template is retained
  only as a downloadable/source artifact subject to validation warnings.
- Logs are scrubbed for secrets and bounded in size.
- Job identifiers are unguessable; authenticated access is required for every
  job and artifact endpoint.

## 16. Error handling and observability

Every stage records start/end timestamps, exit code, bounded stdout/stderr,
and artifact receipts. User-facing errors state the failed stage and an
actionable reason. Diagnostic files remain available to the administrator but
must not expose credentials.

The dashboard and job detail page show progress without streaming an
unbounded terminal. Worker heartbeats allow abandoned jobs to be detected and
re-queued only when the last completed boundary is safe.

## 17. Testing strategy

### Unit tests

- login, session, and password behavior;
- question CRUD, order, validation, and conditional visibility;
- sample JSON validation;
- variable canonicalization and aliases;
- prompt compilation;
- artifact path enforcement;
- job state transitions and retry rules;
- compatibility helper parity.

### Integration tests

- PostgreSQL queue claim/locking;
- Dockit ingest and bounded retrieval using generated fixtures;
- fake AI runner success, timeout, malformed output, and failure;
- optional live Codex and Claude smoke tests;
- DOCX placeholder replacement and preview;
- HTML token replacement, copy payload, and sanitization;
- FPDF/TCPDF PHP syntax and real PDF rendering;
- Docker health and end-to-end job flow.

### Golden tests

Maintain representative Transkrip and Ijazah inputs, expected canonical
variables, expected structural regions, and stable render comparisons. Golden
tests flag layout drift without claiming arbitrary PDFs can be pixel-identical
across Word, browser, FPDF, and TCPDF engines.

## 18. Acceptance criteria

The MVP is complete when:

1. The administrator can log in and log out.
2. Transkrip and Ijazah exist with editable sample JSON and question sets.
3. Conditional questions work and their answers appear in the compiled AI
   brief.
4. The SIAKAD variable catalog can be imported and browsed with provenance.
5. A reference PDF can be queued and processed through Dockit without reading
   docpack `text.txt` directly.
6. A configured Codex or Claude console runner can generate a run artifact.
7. All four output types can be selected for either report family.
8. Word, HTML, FPDF, and TCPDF each provide the documented preview/download
   experience.
9. FPDF/TCPDF previews render directly using local vendor code and sample JSON.
10. A generated SIAKAD adapter and single-file `rep_*` artifact are available
    for PHP PDF outputs.
11. Unknown dynamic values become reviewable variable proposals.
12. A revision creates a new run and preserves the prior run.
13. Errors identify their pipeline stage and preserve safe diagnostics.
14. The Docker smoke test and required automated test suite pass.

## 19. Deferred work

- OpenAI API runner and production provider operations;
- additional report families;
- multi-user and role-based access;
- rules versioning and draft/publish workflow;
- direct SIAKAD data provider;
- automated deployment into tenant directories;
- distributed queue infrastructure;
- automatic compatibility-code overwrite/synchronization.
