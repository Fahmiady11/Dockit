# Custom Report AI SIAKAD Knowledge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Import a traceable SIAKAD variable catalog, seed complete Transkrip/Ijazah data contracts, and build the selective compatibility library required for accurate previews.

**Architecture:** Maintenance commands receive a temporary read-only SIAKAD path and import normalized knowledge into PostgreSQL. Runtime generation consumes only the imported catalog, copied compatibility code, and local sample data. Every copied function or asset retains provenance and a parity test.

**Tech Stack:** Native PHP 8.3 CLI/application code, PostgreSQL JSONB, PHPUnit 11, SIAKAD PHP 7.4 source as read-only input.

**Spec:** `/var/www/project-ai/docs/superpowers/specs/2026-09-16-custom-report-ai-demo-design.md`

## Global Constraints

- Complete `2026-09-16-custom-report-ai-foundation.md` first.
- SIAKAD source path defaults to `/var/www/siakadv1-product` only for an explicit maintenance command.
- Web and ordinary generation workers must not mount or read the SIAKAD repository.
- Do not copy an entire SIAKAD helper/framework; copy only Transkrip/Ijazah behavior required by a renderer.
- Preserve public behavior and PHP 7.4 compatibility for copied code.
- Record source path, source hash, imported timestamp, and source revision where available.
- Add a parity test before adopting each copied function.

---

## File Structure

```text
database/migrations/002_siakad_knowledge.sql
database/seeds/sample-data/
├── transkrip.json
└── ijazah.json
bin/import-siakad-catalog
bin/compare-siakad-compat
src/SiakadCatalog/
├── CatalogImporter.php
├── CatalogRepository.php
├── CanonicalNameResolver.php
├── ImportSource.php
└── Parsers/
src/SiakadCompat/
├── Pdf/
├── Helper/
├── Font/
└── provenance.json
resources/views/catalog/
```

## Task 1: Add Catalog and Provenance Persistence

**Files:**
- Create: `database/migrations/002_siakad_knowledge.sql`
- Create: `src/SiakadCatalog/VariableDefinition.php`
- Create: `src/SiakadCatalog/CatalogRepository.php`
- Create: `src/SiakadCatalog/ImportSource.php`
- Create: `tests/SiakadCatalog/CatalogRepositoryTest.php`

**Interfaces:**
- Produces: `VariableDefinition` with canonical name, label, type, scope, report types, output names, and provenance.
- Produces: `CatalogRepository::upsert(VariableDefinition $definition): void`
- Produces: `CatalogRepository::findByNameOrAlias(string $name): array`

- [ ] **Step 1: Write the failing persistence test**

```php
public function testUpsertPreservesAliasesAndProvenance(): void
{
    $repository = new CatalogRepository(TestDatabase::freshAndMigrated());
    $definition = VariableDefinition::fromArray([
        'canonical_name' => 'nama_mhs',
        'label' => 'Nama Mahasiswa',
        'data_type' => 'string',
        'scope' => 'student',
        'report_types' => ['transkrip', 'ijazah'],
        'aliases' => ['nama_mahasiswa'],
        'output_names' => ['docx' => '${nama_mhs}', 'html' => '{{nama_mhs}}'],
        'source_path' => 'models/m_kustomisasiwordv2.php',
        'source_hash' => str_repeat('a', 64),
    ]);

    $repository->upsert($definition);

    self::assertSame('nama_mhs', $repository->findByNameOrAlias('nama_mahasiswa')[0]->canonicalName());
}
```

- [ ] **Step 2: Run the test and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/SiakadCatalog/CatalogRepositoryTest.php`

Expected: FAIL because the catalog migration and classes do not exist.

- [ ] **Step 3: Implement schema and repository**

Create `variable_catalog`, `variable_aliases`, and `report_variable_links`. Enforce unique canonical names and unique `(variable_id, alias)` pairs. Store output syntax and source metadata as validated JSONB/scalars.

- [ ] **Step 4: Verify migration and repository**

Run:

```bash
docker compose run --rm php-web php bin/migrate
docker compose run --rm php-web vendor/bin/phpunit tests/SiakadCatalog/CatalogRepositoryTest.php
```

Expected: PASS and a repeated upsert updates provenance without duplicating aliases.

- [ ] **Step 5: Commit catalog persistence**

```bash
git add database/migrations/002_siakad_knowledge.sql src/SiakadCatalog tests/SiakadCatalog
git commit -m "feat: add SIAKAD variable catalog storage"
```

## Task 2: Implement Deterministic SIAKAD Catalog Import

**Files:**
- Create: `src/SiakadCatalog/CatalogImporter.php`
- Create: `src/SiakadCatalog/CanonicalNameResolver.php`
- Create: `src/SiakadCatalog/Parsers/MarkdownFieldParser.php`
- Create: `src/SiakadCatalog/Parsers/PhpArrayKeyParser.php`
- Create: `src/SiakadCatalog/Parsers/WordMappingParser.php`
- Create: `bin/import-siakad-catalog`
- Create: `tests/fixtures/siakad-catalog/`
- Create: `tests/SiakadCatalog/CatalogImporterTest.php`

**Interfaces:**
- Produces: `CatalogImporter::import(string $siakadRoot, array $reportCodes): ImportReceipt`
- Produces: receipt counts `created`, `updated`, `aliases`, `warnings`, and `sources`.
- Produces: `CanonicalNameResolver::resolve(array $candidates): string` with deterministic precedence.

- [ ] **Step 1: Write a failing fixture-based importer test**

```php
public function testImporterCombinesWordMappingAndReportAliases(): void
{
    $receipt = $this->importFixture('transkrip');
    $variable = $this->repository->findByNameOrAlias('nama_mahasiswa')[0];

    self::assertSame('nama_mhs', $variable->canonicalName());
    self::assertContains('transkrip', $variable->reportTypes());
    self::assertGreaterThanOrEqual(2, $receipt->sources());
    self::assertSame([], $receipt->warnings());
}
```

- [ ] **Step 2: Run the importer test and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/SiakadCatalog/CatalogImporterTest.php`

Expected: FAIL because parsers/importer are missing.

- [ ] **Step 3: Implement bounded parsers and canonical precedence**

Read only the allowlisted reference/source files for Transkrip and Ijazah. Canonical precedence is: explicit Word V2 mapping key, documented canonical field, default report array key, then most frequent alias. Reject keys that do not match `^[a-z][a-z0-9_]*$`; record a warning instead of guessing.

- [ ] **Step 4: Run fixture and real-source dry run**

Run:

```bash
docker compose run --rm php-web vendor/bin/phpunit tests/SiakadCatalog/CatalogImporterTest.php
docker compose run --rm -v /var/www/siakadv1-product:/siakad:ro php-web php bin/import-siakad-catalog --source=/siakad --reports=transkrip,ijazah --dry-run
```

Expected: tests PASS; dry run emits one JSON receipt and writes no database rows.

- [ ] **Step 5: Commit deterministic import**

```bash
git add src/SiakadCatalog bin/import-siakad-catalog tests/SiakadCatalog tests/fixtures/siakad-catalog
git commit -m "feat: import SIAKAD variable knowledge"
```

## Task 3: Seed and Validate Transkrip/Ijazah Sample Data Contracts

**Files:**
- Create: `database/seeds/sample-data/transkrip.json`
- Create: `database/seeds/sample-data/ijazah.json`
- Create: `src/ReportType/SampleDataContract.php`
- Create: `tests/ReportType/SampleDataContractTest.php`
- Modify: `database/seeds/report-types.php`
- Modify: `bin/seed`

**Interfaces:**
- Produces: `SampleDataContract::validate(string $reportCode, array $data): void`
- Produces normalized top-level groups `institution`, `student`, `program`, `signatories`, and report-specific collections.

- [ ] **Step 1: Write failing contract tests**

```php
public function testTranskripRequiresCourseCollection(): void
{
    $data = json_decode(file_get_contents(self::FIXTURES . '/transkrip.json'), true, flags: JSON_THROW_ON_ERROR);
    unset($data['courses']);

    $this->expectException(ValidationException::class);
    (new SampleDataContract())->validate('transkrip', $data);
}
```

Add assertions that Ijazah requires graduation identifiers and signatories, while Transkrip requires courses and academic totals.

- [ ] **Step 2: Run tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/ReportType/SampleDataContractTest.php`

Expected: FAIL because contracts and complete seeds are missing.

- [ ] **Step 3: Create realistic anonymized JSON and validators**

Use canonical catalog keys and realistic nested/repeated values. Include logo/photo/QR/TTD paths as relative asset references, not base64 blobs or real personal information. Store the validated JSON into each seeded report type.

- [ ] **Step 4: Verify seeds and catalog coverage**

Run:

```bash
docker compose run --rm php-web php bin/seed
docker compose run --rm php-web vendor/bin/phpunit tests/ReportType/SampleDataContractTest.php
```

Expected: contract tests PASS, including an assertion that every leaf key is canonical or explicitly marked presentation-only.

- [ ] **Step 5: Commit sample contracts**

```bash
git add database/seeds src/ReportType/SampleDataContract.php tests/ReportType/SampleDataContractTest.php bin/seed
git commit -m "feat: seed report sample data contracts"
```

## Task 4: Import Selective PDF and Formatting Compatibility Functions

**Files:**
- Create: `src/SiakadCompat/Pdf/TCetak2.php`
- Create: `src/SiakadCompat/Helper/CStr.php`
- Create: `src/SiakadCompat/Helper/DateHelper.php`
- Create: `src/SiakadCompat/provenance.json`
- Create: `tests/SiakadCompat/TCetak2ParityTest.php`
- Create: `tests/SiakadCompat/FormattingParityTest.php`
- Create: `tests/fixtures/siakad-compat/expected.json`
- Modify: `composer.json`

**Interfaces:**
- Produces: local `TCetak2` subclass with only renderer-required methods.
- Produces: pure date, number, Roman numeral, and text-formatting methods with SIAKAD-compatible signatures.

- [ ] **Step 1: Capture expected behavior before copying implementation**

Create a read-only comparison script/test fixture that records representative outputs from the SIAKAD functions selected from `tcetak2`, `CStr`, and date helpers. Include Indonesian/English dates, IPK formatting, Roman semesters, text fitting, and TTD coordinates.

```php
public function testRomanSemesterMatchesImportedFixture(): void
{
    $expected = $this->fixture()['numberToRoman'];
    self::assertSame($expected['8'], CStr::numberToRoman(8));
}
```

- [ ] **Step 2: Run parity tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/SiakadCompat`

Expected: FAIL because compatibility classes are absent.

- [ ] **Step 3: Copy the minimum implementation and record provenance**

Add FPDF/TCPDF Composer dependencies. Copy only methods exercised by a Transkrip/Ijazah renderer. Remove global database/routing/auth reads by accepting values as arguments. Record each copied symbol, original path, SHA-256, and source revision in `provenance.json`.

- [ ] **Step 4: Run parity and full tests**

Run:

```bash
docker compose run --rm php-web composer update
docker compose run --rm php-web vendor/bin/phpunit tests/SiakadCompat
docker compose run --rm php-web vendor/bin/phpunit
```

Expected: parity fixtures and full suite PASS.

- [ ] **Step 5: Commit compatibility code**

```bash
git add composer.json composer.lock src/SiakadCompat tests/SiakadCompat tests/fixtures/siakad-compat
git commit -m "feat: add selective SIAKAD compatibility helpers"
```

## Task 5: Add Catalog UI and Compatibility Comparison Command

**Files:**
- Create: `src/SiakadCatalog/CatalogController.php`
- Create: `src/SiakadCatalog/CompatibilityComparator.php`
- Create: `resources/views/catalog/index.php`
- Create: `resources/views/catalog/show.php`
- Create: `bin/compare-siakad-compat`
- Create: `tests/SiakadCatalog/CompatibilityComparatorTest.php`
- Create: `tests/Feature/CatalogPageTest.php`
- Modify: `public/index.php`
- Modify: `resources/views/layout.php`

**Interfaces:**
- Produces: searchable catalog pages filtered by report/type/scope/source.
- Produces: `CompatibilityComparator::compare(string $siakadRoot, string $manifestPath): array` with `unchanged`, `changed`, and `missing` entries.

- [ ] **Step 1: Write failing comparison and page tests**

```php
public function testChangedSourceHashIsReportedWithoutOverwritingLocalCode(): void
{
    $result = $this->comparator->compare(self::FIXTURE_ROOT, self::PROVENANCE);

    self::assertSame(['CStr::numberToRoman'], $result['changed']);
    self::assertSame($this->localContentsBefore, file_get_contents($this->localPath));
}
```

- [ ] **Step 2: Run tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/SiakadCatalog/CompatibilityComparatorTest.php tests/Feature/CatalogPageTest.php`

Expected: FAIL because comparator/controller are missing.

- [ ] **Step 3: Implement read-only comparison and catalog pages**

The compare command emits JSON and exits non-zero when a tracked source changed or disappeared. It must never write compatibility code. Escape all catalog source excerpts in HTML and limit displayed excerpts to the exact matching symbol context.

- [ ] **Step 4: Verify maintenance and UI behavior**

Run:

```bash
docker compose run --rm php-web vendor/bin/phpunit tests/SiakadCatalog tests/Feature/CatalogPageTest.php
docker compose run --rm -v /var/www/siakadv1-product:/siakad:ro php-web php bin/compare-siakad-compat --source=/siakad
```

Expected: tests PASS; command reports current hashes without changing tracked files.

- [ ] **Step 5: Commit SIAKAD knowledge completion**

```bash
git add src/SiakadCatalog resources/views/catalog bin/compare-siakad-compat tests/SiakadCatalog tests/Feature public/index.php resources/views/layout.php
git commit -m "feat: expose and audit SIAKAD knowledge"
```

## SIAKAD Knowledge Completion Gate

Run:

```bash
docker compose run --rm php-web php bin/migrate
docker compose run --rm php-web php bin/seed
docker compose run --rm php-web vendor/bin/phpunit
git status --short
```

Expected: all tests PASS, both report data contracts validate, catalog records retain provenance, and the worktree is clean.
