# Custom Report AI Renderers and End-to-End Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Validate, render, preview, and download DOCX, HTML, FPDF, and TCPDF artifacts, including variable proposals and a hardened end-to-end Docker workflow.

**Architecture:** Each output handler implements one artifact contract and renders stored sample data into a preview. FPDF/TCPDF use a standalone data-driven renderer plus a generated SIAKAD adapter/single-file deployment artifact. A shared validator and artifact registry enforce paths, MIME types, placeholder contracts, and safe execution before the UI exposes output.

**Tech Stack:** Native PHP 8.3, PhpWord, LibreOffice headless, HTMLPurifier, FPDF, TCPDF, selective SIAKAD compatibility helpers, PostgreSQL, PHPUnit 11, Docker Compose.

**Spec:** `/var/www/project-ai/docs/superpowers/specs/2026-09-16-custom-report-ai-demo-design.md`

## Global Constraints

- Complete the Foundation, SIAKAD Knowledge, and Generation Pipeline plans first.
- Both Transkrip and Ijazah support all four output formats.
- Word placeholders use `${name}`; HTML uses `{{name}}`; PHP renderers consume canonical array keys.
- Preview data always comes from the report type's stored job snapshot.
- Never execute generated PHP before syntax, path, and static policy checks pass.
- Preview HTML must be sanitized; source/template views must be escaped as text.
- FPDF/TCPDF preview uses installed vendor code and copied compatibility helpers, not SIAKAD mocks.
- Preserve every run's artifacts and validation receipt.

---

## File Structure

```text
src/Artifact/
├── Artifact.php
├── ArtifactDescriptor.php
├── ArtifactRegistry.php
├── ArtifactValidator.php
├── UnsafeArtifactException.php
└── ValidationReceipt.php
src/Render/
├── OutputHandler.php
├── OutputHandlerFactory.php
├── RenderRequest.php
├── Html/
├── Docx/
└── Pdf/
src/VariableProposal/
resources/views/artifacts/
tests/Render/
tests/Feature/EndToEndGenerationTest.php
tests/golden/
```

## Task 1: Add Shared Artifact Contract and Validation Registry

**Files:**
- Create: `src/Artifact/ArtifactRegistry.php`
- Create: `src/Artifact/ArtifactValidator.php`
- Create: `src/Artifact/Artifact.php`
- Create: `src/Artifact/ArtifactDescriptor.php`
- Create: `src/Artifact/UnsafeArtifactException.php`
- Create: `src/Artifact/ValidationReceipt.php`
- Create: `src/Render/OutputHandler.php`
- Create: `src/Render/OutputHandlerFactory.php`
- Create: `src/Render/RenderRequest.php`
- Create: `tests/Artifact/ArtifactValidatorTest.php`
- Modify: `src/Generation/JobProcessor.php`

**Interfaces:**
- Produces: `OutputHandler::validate(RenderRequest $request): ValidationReceipt`
- Produces: `OutputHandler::renderPreview(RenderRequest $request): array`
- Produces: `ArtifactRegistry::register(string $runId, ArtifactDescriptor $artifact): Artifact`

- [ ] **Step 1: Write failing traversal, MIME, and required-artifact tests**

```php
public function testArtifactOutsideRunDirectoryIsRejected(): void
{
    $this->expectException(UnsafeArtifactException::class);
    $this->registry->register($this->runId, new ArtifactDescriptor('../../etc/passwd', 'text/plain', 'source'));
}
```

Add tests that an HTML job requires template and rendered artifacts, DOCX requires template/filled/preview, and PHP PDF jobs require renderer/source/preview/validation receipt.

- [ ] **Step 2: Run tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Artifact/ArtifactValidatorTest.php`

Expected: FAIL because artifact contracts are missing.

- [ ] **Step 3: Implement normalized paths, MIME sniffing, hashes, and handler factory**

Resolve every path against the run root, reject symlinks escaping it, sniff MIME from bytes, calculate SHA-256, cap size by artifact kind, and register only known artifact roles.

- [ ] **Step 4: Verify shared artifact behavior**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Artifact`

Expected: all artifact validation tests PASS.

- [ ] **Step 5: Commit artifact framework**

```bash
git add src/Artifact src/Render/OutputHandler.php src/Render/OutputHandlerFactory.php src/Generation/JobProcessor.php tests/Artifact
git commit -m "feat: add validated artifact contracts"
```

## Task 2: Implement HTML Template Replacement, Sanitized Preview, and Copy Actions

**Files:**
- Create: `src/Render/Html/HtmlPlaceholderRenderer.php`
- Create: `src/Render/Html/HtmlOutputHandler.php`
- Create: `src/Render/Html/HtmlSanitizer.php`
- Create: `resources/views/artifacts/html.php`
- Create: `tests/Render/Html/HtmlOutputHandlerTest.php`
- Modify: `composer.json`
- Modify: `src/Render/OutputHandlerFactory.php`

**Interfaces:**
- Produces: `HtmlPlaceholderRenderer::render(string $template, array $data): string`
- Produces: explicit scalar token replacement and `{{content}}` repeated-row rendering.
- Produces: template source, sanitized rendered HTML, copy-template payload, and copy-rendered payload.

- [ ] **Step 1: Write failing TinyMCE-compatible rendering tests**

```php
public function testScalarAndCourseContentTokensRenderWithoutChangingTableStructure(): void
{
    $result = $this->renderer->render($this->khsStyleTemplate(), $this->sampleData());

    self::assertStringContainsString('20261', $result);
    self::assertStringContainsString('Algoritma', $result);
    self::assertStringNotContainsString('{{semester}}', $result);
    self::assertSame(1, substr_count($result, '<table class="tb_head"'));
}
```

Add sanitizer tests rejecting scripts, inline event handlers, external iframe/object/embed, and `javascript:` URLs while preserving tables, inline styles from the allowlist, page breaks, and `{{...}}` in template source.

- [ ] **Step 2: Run HTML tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Render/Html`

Expected: FAIL because HTML handlers are missing.

- [ ] **Step 3: Implement deterministic rendering and preview sanitation**

Use a DOM parser for repeatable table rows; do not use a broad regex to rewrite HTML. Escape scalar values before insertion. Add HTMLPurifier with an explicit TinyMCE-compatible element/style allowlist. Render raw template only inside escaped `<textarea>`/code views.

- [ ] **Step 4: Verify HTML artifacts and UI**

Run:

```bash
docker compose run --rm php-web composer update
docker compose run --rm php-web vendor/bin/phpunit tests/Render/Html
```

Expected: tests PASS; copy payloads exactly match template and sanitized rendered variants.

- [ ] **Step 5: Commit HTML output**

```bash
git add composer.json composer.lock src/Render/Html resources/views/artifacts/html.php src/Render/OutputHandlerFactory.php tests/Render/Html
git commit -m "feat: render and preview HTML report templates"
```

## Task 3: Implement DOCX Template Filling and PDF Preview

**Files:**
- Create: `src/Render/Docx/DocxPlaceholderScanner.php`
- Create: `src/Render/Docx/DocxTemplateRenderer.php`
- Create: `src/Render/Docx/DocxOutputHandler.php`
- Create: `src/Render/Docx/LibreOfficeConverter.php`
- Create: `resources/views/artifacts/docx.php`
- Create: `tests/Render/Docx/DocxOutputHandlerTest.php`
- Create: `tests/fixtures/docx/template.docx`
- Modify: `composer.json`
- Modify: `docker/php/Dockerfile`
- Modify: `src/Render/OutputHandlerFactory.php`

**Interfaces:**
- Produces: `DocxPlaceholderScanner::scan(string $docxPath): array`
- Produces: `DocxTemplateRenderer::fill(string $template, array $data, string $target): void`
- Produces: `LibreOfficeConverter::toPdf(string $docx, string $targetDirectory): string`

- [ ] **Step 1: Write failing placeholder and repeat-row tests**

```php
public function testPlaceholderSplitAcrossWordRunsIsDetectedAndNormalized(): void
{
    $tokens = $this->scanner->scan(self::FIXTURE_TEMPLATE);

    self::assertContains('nama_mhs', $tokens);
    self::assertContains('courses', $tokens);
}
```

Add a test that fills scalars, clones a course table row/block, reports unmapped placeholders, preserves the template file, and produces a separate filled DOCX.

- [ ] **Step 2: Run DOCX tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Render/Docx`

Expected: FAIL because DOCX handlers are missing.

- [ ] **Step 3: Implement PhpWord rendering and bounded LibreOffice conversion**

Add PhpWord. Normalize split placeholder runs in a copied working document, honor Word V2 block/suffix/iteration metadata stored in rules, fill sample data, and report unknown tokens. Invoke LibreOffice headless through `ProcessRunner` with a private temporary profile and timeout.

- [ ] **Step 4: Verify DOCX and preview PDF artifacts**

Run:

```bash
docker compose build php-worker
docker compose run --rm php-web composer update
docker compose run --rm php-worker vendor/bin/phpunit tests/Render/Docx
```

Expected: tests PASS and the fixture produces a non-empty valid PDF preview.

- [ ] **Step 5: Commit Word output**

```bash
git add composer.json composer.lock docker/php/Dockerfile src/Render/Docx resources/views/artifacts/docx.php src/Render/OutputHandlerFactory.php tests/Render/Docx tests/fixtures/docx
git commit -m "feat: render and preview Word report templates"
```

## Task 4: Implement FPDF Standalone Renderer and SIAKAD Export Builder

**Files:**
- Create: `src/Render/Pdf/RendererContract.php`
- Create: `src/Render/Pdf/ValidatedRenderer.php`
- Create: `src/Render/Pdf/FpdfOutputHandler.php`
- Create: `src/Render/Pdf/PhpSyntaxValidator.php`
- Create: `src/Render/Pdf/SiakadExportBuilder.php`
- Create: `resources/templates/siakad/rep-fpdf.php.tpl`
- Create: `src/ReportType/ReportRules.php`
- Create: `resources/views/artifacts/php-pdf.php`
- Create: `tests/Render/Pdf/FpdfOutputHandlerTest.php`
- Create: `tests/fixtures/renderers/fpdf-report.php`
- Modify: `src/Render/OutputHandlerFactory.php`

**Interfaces:**
- Produces renderer function `renderReport(\FPDF $pdf, array $data, array $options): void`.
- Produces: `FpdfOutputHandler::renderPreview(RenderRequest $request): array`
- Produces: `SiakadExportBuilder::buildFpdf(ValidatedRenderer $renderer, ReportRules $rules): string`

- [ ] **Step 1: Write failing real-PDF and export tests**

```php
public function testFpdfRendererCreatesValidPreviewAndSingleFileSiakadExport(): void
{
    $artifacts = $this->handler->renderPreview($this->request(self::FIXTURE_RENDERER));

    self::assertStringStartsWith('%PDF-', file_get_contents($artifacts->previewPath(), false, null, 0, 5));
    self::assertStringContainsString("defined('__VALID_ENTRANCE')", $artifacts->siakadSource());
    self::assertStringContainsString('function renderReport', $artifacts->siakadSource());
}
```

- [ ] **Step 2: Run FPDF tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Render/Pdf/FpdfOutputHandlerTest.php`

Expected: FAIL because FPDF output and export builder are absent.

- [ ] **Step 3: Implement direct vendor rendering and SIAKAD adapter generation**

Load local FPDF plus `SiakadCompat\Pdf\TCetak2` behavior. Require normalized data arrays and forbid the renderer from reading request/global/database state. Build the final `rep_*` file from a fixed PHP 7.4-compatible template containing guard, request sanitation, model mapping, library load, renderer function, headers, and output call.

- [ ] **Step 4: Verify syntax and real rendering**

Run:

```bash
docker compose run --rm php-web vendor/bin/phpunit tests/Render/Pdf/FpdfOutputHandlerTest.php
docker compose run --rm php-web php -l tests/fixtures/renderers/fpdf-report.php
```

Expected: tests PASS, preview begins with `%PDF-`, and both renderer/export pass syntax validation.

- [ ] **Step 5: Commit FPDF output**

```bash
git add src/Render/Pdf resources/templates/siakad resources/views/artifacts/php-pdf.php tests/Render/Pdf tests/fixtures/renderers src/Render/OutputHandlerFactory.php
git commit -m "feat: render FPDF previews and SIAKAD exports"
```

## Task 5: Implement TCPDF Output Using the Same Data Contract

**Files:**
- Create: `src/Render/Pdf/TcpdfOutputHandler.php`
- Create: `resources/templates/siakad/rep-tcpdf.php.tpl`
- Create: `tests/Render/Pdf/TcpdfOutputHandlerTest.php`
- Create: `tests/fixtures/renderers/tcpdf-report.php`
- Create: `tests/Support/PdfTextExtractor.php`
- Modify: `src/Render/Pdf/SiakadExportBuilder.php`
- Modify: `src/Render/OutputHandlerFactory.php`

**Interfaces:**
- Produces renderer function `renderReport(\TCPDF $pdf, array $data, array $options): void`.
- Produces: `TcpdfOutputHandler::renderPreview(RenderRequest $request): array`.
- Produces: `SiakadExportBuilder::buildTcpdf(ValidatedRenderer $renderer, ReportRules $rules): string`.

- [ ] **Step 1: Write failing TCPDF Unicode/HTML/export tests**

```php
public function testTcpdfPreviewPreservesUnicodeAndGeneratesSiakadSource(): void
{
    $artifacts = $this->handler->renderPreview($this->unicodeRequest());
    $text = $this->pdfTextExtractor->extract($artifacts->previewPath());

    self::assertStringContainsString('Nama Mahasiswa', $text);
    self::assertStringContainsString('function renderReport', $artifacts->siakadSource());
}
```

- [ ] **Step 2: Run TCPDF tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Render/Pdf/TcpdfOutputHandlerTest.php`

Expected: FAIL because TCPDF handler/template are missing.

- [ ] **Step 3: Implement TCPDF rendering and adapter template**

Use the same normalized data contract as FPDF. Permit TCPDF HTML rendering only from locally generated/sanitized fragments. Select embedded fonts from the compatibility allowlist and emit PHP 7.4-compatible export source.

- [ ] **Step 4: Verify TCPDF rendering and syntax**

Run:

```bash
docker compose run --rm php-web vendor/bin/phpunit tests/Render/Pdf/TcpdfOutputHandlerTest.php
docker compose run --rm php-web php -l tests/fixtures/renderers/tcpdf-report.php
```

Expected: tests PASS and generated output is a valid PDF with extractable Unicode text.

- [ ] **Step 5: Commit TCPDF output**

```bash
git add src/Render/Pdf/TcpdfOutputHandler.php src/Render/Pdf/SiakadExportBuilder.php resources/templates/siakad/rep-tcpdf.php.tpl tests/Render/Pdf/TcpdfOutputHandlerTest.php tests/fixtures/renderers/tcpdf-report.php src/Render/OutputHandlerFactory.php
git commit -m "feat: render TCPDF previews and SIAKAD exports"
```

## Task 6: Harden Generated PHP Execution

**Files:**
- Create: `docker/php/render.ini`
- Create: `src/Render/Pdf/PhpStaticPolicy.php`
- Create: `src/Render/Pdf/RestrictedPhpRenderer.php`
- Create: `tests/Render/Pdf/PhpStaticPolicyTest.php`
- Create: `tests/fixtures/renderers/unsafe/`
- Modify: `docker/php/Dockerfile`
- Modify: `src/Render/Pdf/FpdfOutputHandler.php`
- Modify: `src/Render/Pdf/TcpdfOutputHandler.php`

**Interfaces:**
- Produces: `PhpStaticPolicy::inspect(string $source): ValidationReceipt`
- Produces: `RestrictedPhpRenderer::render(string $entrypoint, string $runDirectory, int $timeout): ProcessResult`

- [ ] **Step 1: Write failing malicious-source tests**

```php
#[DataProvider('forbiddenSources')]
public function testForbiddenPhpNeverExecutes(string $source): void
{
    $receipt = $this->policy->inspect($source);

    self::assertFalse($receipt->valid());
    self::assertFalse($this->rendererWasInvoked);
}
```

Fixtures must cover shell execution, process creation, network URLs, environment reads, absolute filesystem writes, dynamic include paths, `eval`, and traversal.

- [ ] **Step 2: Run security tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Render/Pdf/PhpStaticPolicyTest.php`

Expected: FAIL because policy/renderer are absent.

- [ ] **Step 3: Implement token-based policy and restricted PHP process**

Use `token_get_all()` for PHP policy checks rather than regex alone. Render with a clean environment, run-root `open_basedir`, disabled dangerous functions, memory limit, execution timeout, fixed include paths, and no user-controlled CLI flags.

- [ ] **Step 4: Verify malicious fixtures and valid renderers**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Render/Pdf`

Expected: unsafe fixtures are rejected without side effects; valid FPDF/TCPDF fixtures still PASS.

- [ ] **Step 5: Commit PHP rendering hardening**

```bash
git add docker/php src/Render/Pdf tests/Render/Pdf tests/fixtures/renderers/unsafe
git commit -m "security: restrict generated PHP rendering"
```

## Task 7: Implement Variable Proposal Review

**Files:**
- Create: `src/VariableProposal/VariableProposal.php`
- Create: `src/VariableProposal/VariableProposalRepository.php`
- Create: `src/VariableProposal/VariableProposalService.php`
- Create: `src/VariableProposal/VariableProposalController.php`
- Create: `resources/views/variable-proposals/index.php`
- Create: `tests/VariableProposal/VariableProposalServiceTest.php`
- Modify: `src/Generation/JobProcessor.php`
- Modify: `public/index.php`

**Interfaces:**
- Produces: `VariableProposalService::approve(string $proposalId): void`
- Produces: `rename(string $proposalId, string $canonicalName): void`
- Produces: `reject(string $proposalId): void`

- [ ] **Step 1: Write failing proposal transition tests**

```php
public function testApprovedProposalAddsCatalogVariableAndSampleContractKey(): void
{
    $this->service->approve($this->proposalId);

    self::assertNotEmpty($this->catalog->findByNameOrAlias('nomor_sk_yudisium'));
    self::assertArrayHasKey('nomor_sk_yudisium', $this->reportType->sampleData()['student']);
}
```

Add tests rejecting invalid names, duplicate aliases, transitions from rejected to approved, and cross-report modification.

- [ ] **Step 2: Run proposal tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/VariableProposal`

Expected: FAIL because proposal services are missing.

- [ ] **Step 3: Implement transactional review workflow**

Parse AI `result.json` proposals into `proposed` rows. Approval/rename atomically updates catalog links and adds a null/example entry at the declared sample JSON path. Rejection preserves the audit row without modifying the catalog.

- [ ] **Step 4: Verify proposal flow**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/VariableProposal`

Expected: all transition and catalog/sample update tests PASS.

- [ ] **Step 5: Commit variable proposals**

```bash
git add src/VariableProposal resources/views/variable-proposals src/Generation/JobProcessor.php public/index.php tests/VariableProposal
git commit -m "feat: review AI variable proposals"
```

## Task 8: Complete Artifact UI, Golden Tests, and Docker End-to-End Flow

**Files:**
- Create: `src/Artifact/ArtifactController.php`
- Create: `resources/views/artifacts/index.php`
- Create: `tests/Feature/EndToEndGenerationTest.php`
- Create: `tests/golden/transkrip/`
- Create: `tests/golden/ijazah/`
- Create: `bin/smoke-test`
- Modify: `resources/views/jobs/show.php`
- Modify: `README.md`
- Modify: `docker-compose.yml`

**Interfaces:**
- Produces authenticated preview/download/copy endpoints with correct content disposition and MIME.
- Produces `bin/smoke-test` that creates a fixture job, drains one worker job, and verifies artifacts for all four outputs.

- [ ] **Step 1: Write failing end-to-end test**

```php
#[DataProvider('outputs')]
public function testReferencePdfProducesPreviewAndDownload(string $output): void
{
    $job = $this->submitFixtureJob('transkrip', $output);
    $this->worker->process($job);

    self::assertSame('completed', $this->jobs->find($job->id())->state()->value);
    self::assertNotEmpty($this->artifacts->forRun($job->currentRunId()));
    self::assertSame(200, $this->client->get('/jobs/' . $job->id())->status());
}
```

- [ ] **Step 2: Run the end-to-end test and verify failure**

Run: `docker compose run --rm php-worker vendor/bin/phpunit tests/Feature/EndToEndGenerationTest.php`

Expected: FAIL because final artifact endpoints/golden fixtures are incomplete.

- [ ] **Step 3: Implement artifact pages, golden fixtures, and smoke command**

Use generated/anonymized fixture PDFs and expected structural metrics; do not commit real student data. Downloads require authentication and add `X-Content-Type-Options: nosniff`. Inline PDF/HTML previews use restrictive CSP and sandboxed iframe behavior. Document setup, AI credential mounts, SIAKAD import, worker operation, backups, tests, and artifact retention.

- [ ] **Step 4: Run complete verification**

Run:

```bash
docker compose config --quiet
docker compose build
docker compose run --rm php-web php bin/migrate
docker compose run --rm php-web php bin/seed
AI_PROVIDER=fake docker compose run --rm php-worker vendor/bin/phpunit
AI_PROVIDER=fake docker compose run --rm php-worker php bin/smoke-test
docker compose ps
```

Expected: all tests PASS; smoke test reports DOCX, HTML, FPDF, and TCPDF artifacts for Transkrip and Ijazah; services are healthy.

- [ ] **Step 5: Commit MVP completion**

```bash
git add src/Artifact resources/views tests/Feature tests/golden bin/smoke-test resources/views/jobs/show.php README.md docker-compose.yml
git commit -m "feat: complete custom report AI demo MVP"
```

## MVP Completion Gate

Run:

```bash
AI_PROVIDER=fake docker compose run --rm php-worker vendor/bin/phpunit
AI_PROVIDER=fake docker compose run --rm php-worker php bin/smoke-test
docker compose ps --all
git status --short
```

Expected: full test suite and smoke test PASS, all containers are healthy or cleanly exited, every required artifact is present, and the worktree is clean.
