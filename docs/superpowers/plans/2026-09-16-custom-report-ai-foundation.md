# Custom Report AI Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a Dockerized native-PHP application with PostgreSQL, single-admin authentication, report-type configuration, and a conditional question builder.

**Architecture:** Use a small front controller and PSR-4 application classes without a PHP framework. PostgreSQL repositories own persistence; server-rendered PHP views own the UI. Web and worker services share one PHP image and codebase, while this first plan delivers the web/configuration foundation only.

**Tech Stack:** PHP 8.3 FPM, native PHP views, PDO PostgreSQL, Nginx, PostgreSQL 16, Composer, PHPUnit 11, Docker Compose.

**Spec:** `/var/www/project-ai/docs/superpowers/specs/2026-09-16-custom-report-ai-demo-design.md`

## Global Constraints

- Create the new repository at `/var/www/custom-report-ai`; do not add application code to the Dockit repository.
- Generated SIAKAD PHP must remain PHP 7.4-compatible even though the demo application runs PHP 8.3.
- Use native PHP; do not add Laravel, Symfony, Slim, or another application framework.
- PostgreSQL is the system of record; generated files belong under `storage/`.
- The application has exactly one administrator account and no registration or role system.
- Keep SIAKAD and Dockit source read-only when mounted or inspected.
- Follow TDD and commit after every task.

---

## File Structure

```text
/var/www/custom-report-ai/
├── composer.json
├── phpunit.xml
├── .env.example
├── docker-compose.yml
├── docker/
│   ├── nginx/default.conf
│   └── php/Dockerfile
├── bin/
│   ├── migrate
│   └── seed
├── config/app.php
├── database/
│   ├── migrations/001_foundation.sql
│   └── seeds/report-types.php
├── public/index.php
├── resources/views/
├── src/
│   ├── Auth/
│   ├── Database/
│   ├── Http/
│   ├── Question/
│   ├── ReportType/
│   └── Support/
├── storage/.gitignore
└── tests/
```

## Task 1: Bootstrap the Dockerized Native-PHP Application

**Files:**
- Create: `composer.json`
- Create: `phpunit.xml`
- Create: `.env.example`
- Create: `docker-compose.yml`
- Create: `docker/php/Dockerfile`
- Create: `docker/nginx/default.conf`
- Create: `public/index.php`
- Create: `src/Http/Response.php`
- Create: `tests/Http/HealthTest.php`
- Create: `tests/Support/TestApplication.php`
- Create: `storage/.gitignore`

**Interfaces:**
- Produces: `App\Http\Response::json(array $payload, int $status = 200): self`
- Produces: `Tests\Support\TestApplication` for in-process request tests.
- Produces: `GET /health` returning `{"status":"ok"}`.

- [ ] **Step 1: Create the repository and write the failing health test**

Initialize `/var/www/custom-report-ai` as a Git repository. Configure Composer PSR-4 namespaces `App\` => `src/` and `Tests\` => `tests/`. Add this test:

```php
<?php

namespace Tests\Http;

use App\Http\Response;
use PHPUnit\Framework\TestCase;

final class HealthTest extends TestCase
{
    public function testJsonResponseCarriesStatusAndBody(): void
    {
        $response = Response::json(['status' => 'ok']);

        self::assertSame(200, $response->status());
        self::assertSame('{"status":"ok"}', $response->body());
        self::assertSame('application/json', $response->headers()['Content-Type']);
    }
}
```

- [ ] **Step 2: Run the focused test and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Http/HealthTest.php`

Expected: FAIL because `App\Http\Response` does not exist.

- [ ] **Step 3: Implement the minimum response and runtime scaffold**

Implement immutable `Response` accessors and `Response::json()`. Configure Nginx to route unknown paths to `public/index.php`. Make `/health` emit the response without starting a session. Define `php-web`, `php-worker`, `nginx`, and `postgres` services; keep the worker command idle until Plan 3. Add PHP extensions `pdo_pgsql`, `mbstring`, `zip`, and `gd`.

- [ ] **Step 4: Verify tests and container health**

Run:

```bash
docker compose build php-web
docker compose run --rm php-web composer install
docker compose run --rm php-web vendor/bin/phpunit tests/Http/HealthTest.php
docker compose up -d postgres php-web nginx
curl --fail http://localhost:8080/health
```

Expected: PHPUnit PASS and curl returns `{"status":"ok"}`.

- [ ] **Step 5: Commit the scaffold**

```bash
git add .
git commit -m "chore: bootstrap custom report AI application"
```

## Task 2: Add Configuration, PostgreSQL Connection, and Migrations

**Files:**
- Create: `config/app.php`
- Create: `src/Support/Config.php`
- Create: `src/Database/Connection.php`
- Create: `src/Database/Migrator.php`
- Create: `database/migrations/001_foundation.sql`
- Create: `bin/migrate`
- Create: `tests/Database/MigratorTest.php`
- Create: `tests/Support/TestDatabase.php`
- Modify: `.env.example`
- Modify: `docker-compose.yml`

**Interfaces:**
- Produces: `Config::fromEnvironment(): Config`
- Produces: `Connection::open(Config $config): PDO`
- Produces: `Migrator::migrate(PDO $pdo, string $directory): void`
- Produces: `TestDatabase::fresh(): PDO` and `freshAndMigrated(): PDO`.

- [ ] **Step 1: Write the migration integration test**

```php
public function testMigrationCreatesFoundationTables(): void
{
    $pdo = TestDatabase::fresh();
    (new Migrator())->migrate($pdo, dirname(__DIR__, 2) . '/database/migrations');

    $tables = $pdo->query("SELECT tablename FROM pg_tables WHERE schemaname='public'")
        ->fetchAll(\PDO::FETCH_COLUMN);

    self::assertContains('admins', $tables);
    self::assertContains('report_types', $tables);
    self::assertContains('report_questions', $tables);
}
```

- [ ] **Step 2: Run the test and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Database/MigratorTest.php`

Expected: FAIL because the migration classes and tables do not exist.

- [ ] **Step 3: Implement config, connection, and idempotent migrations**

Create a `schema_migrations` ledger. `001_foundation.sql` must create `admins`, `report_types`, `report_questions`, `question_options`, and `app_settings`, using UUID primary keys generated by PostgreSQL. Read database secrets from environment; never commit `.env`.

- [ ] **Step 4: Run the focused and complete tests**

Run:

```bash
docker compose run --rm php-web php bin/migrate
docker compose run --rm php-web vendor/bin/phpunit tests/Database/MigratorTest.php
docker compose run --rm php-web vendor/bin/phpunit
```

Expected: migration is idempotent and all tests PASS.

- [ ] **Step 5: Commit database foundation**

```bash
git add config src/Database src/Support database bin/migrate .env.example docker-compose.yml tests/Database
git commit -m "feat: add PostgreSQL configuration and migrations"
```

## Task 3: Implement Single-Administrator Authentication

**Files:**
- Create: `src/Auth/Admin.php`
- Create: `src/Auth/AdminRepository.php`
- Create: `src/Auth/Authenticator.php`
- Create: `src/Auth/SessionGuard.php`
- Create: `src/Http/Csrf.php`
- Create: `src/Http/AuthController.php`
- Create: `src/Http/PasswordController.php`
- Create: `resources/views/auth/login.php`
- Create: `resources/views/auth/password.php`
- Create: `bin/seed`
- Create: `tests/Support/InMemoryAdminRepository.php`
- Create: `tests/Auth/AuthenticatorTest.php`
- Create: `tests/Http/AuthControllerTest.php`
- Modify: `public/index.php`

**Interfaces:**
- Produces: `Authenticator::attempt(string $username, string $password): ?Admin`
- Produces: `SessionGuard::login(Admin $admin): void`, `logout(): void`, and `check(): bool`
- Produces: `Csrf::token(): string` and `Csrf::verify(string $token): bool`

- [ ] **Step 1: Write failing authentication tests**

```php
public function testValidPasswordReturnsAdminAndInvalidPasswordDoesNot(): void
{
    $repository = new InMemoryAdminRepository([
        new Admin('a1', 'admin', password_hash('secret', PASSWORD_DEFAULT)),
    ]);
    $auth = new Authenticator($repository);

    self::assertSame('admin', $auth->attempt('admin', 'secret')?->username());
    self::assertNull($auth->attempt('admin', 'wrong'));
}
```

Add controller tests proving protected pages redirect to `/login`, CSRF is required on POST, login regenerates the session ID, logout destroys authentication state, and password change requires the current password.

- [ ] **Step 2: Run tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Auth tests/Http/AuthControllerTest.php`

Expected: FAIL because authentication classes are missing.

- [ ] **Step 3: Implement login, session guard, CSRF, and seed command**

Seed one administrator from `ADMIN_USERNAME` and `ADMIN_PASSWORD` only when no administrator exists. Refuse an empty password. Use `password_hash()` and `password_verify()`. Configure `HttpOnly`, `SameSite=Lax`, and environment-dependent `Secure` cookies. Implement authenticated password change and regenerate the session after success.

- [ ] **Step 4: Verify authentication behavior**

Run:

```bash
docker compose run --rm php-web php bin/seed
docker compose run --rm php-web vendor/bin/phpunit tests/Auth tests/Http/AuthControllerTest.php
docker compose run --rm php-web vendor/bin/phpunit
```

Expected: all tests PASS; repeated seed execution does not create another admin.

- [ ] **Step 5: Commit authentication**

```bash
git add src/Auth src/Http resources/views/auth public/index.php bin/seed tests/Auth tests/Http/AuthControllerTest.php
git commit -m "feat: add single administrator authentication"
```

## Task 4: Implement Report-Type Configuration and Seed Transkrip/Ijazah

**Files:**
- Create: `src/ReportType/ReportType.php`
- Create: `src/ReportType/ReportTypeRepository.php`
- Create: `src/ReportType/ReportTypeController.php`
- Create: `src/ReportType/SampleJsonValidator.php`
- Create: `src/Support/ValidationException.php`
- Create: `resources/views/report-types/index.php`
- Create: `resources/views/report-types/form.php`
- Create: `database/seeds/report-types.php`
- Create: `tests/ReportType/ReportTypeRepositoryTest.php`
- Create: `tests/ReportType/SampleJsonValidatorTest.php`
- Modify: `bin/seed`
- Modify: `public/index.php`

**Interfaces:**
- Produces: `ReportTypeRepository::all(): array`, `find(string $id): ?ReportType`, and `save(ReportType $type): void`
- Produces: `SampleJsonValidator::validate(string $json): array` returning decoded associative data or throwing `ValidationException`.

- [ ] **Step 1: Write failing repository and JSON validation tests**

```php
public function testSampleJsonMustBeAnObject(): void
{
    $validator = new SampleJsonValidator();

    $this->expectException(ValidationException::class);
    $validator->validate('[1,2,3]');
}
```

Add an integration assertion that seeded codes are exactly `transkrip` and `ijazah`, all four outputs are enabled, FPDF is recommended for Transkrip, and DOCX for Ijazah.

- [ ] **Step 2: Run focused tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/ReportType`

Expected: FAIL because report-type classes do not exist.

- [ ] **Step 3: Implement repository, validation, CRUD, and idempotent seeds**

Store `allowed_outputs` and `reference_documents` as JSONB. Reject unknown output values; accepted values are exactly `docx`, `html`, `fpdf`, and `tcpdf`. Require a non-empty JSON object for sample data.

- [ ] **Step 4: Verify configuration flows**

Run:

```bash
docker compose run --rm php-web php bin/seed
docker compose run --rm php-web vendor/bin/phpunit tests/ReportType
docker compose run --rm php-web vendor/bin/phpunit
```

Expected: all tests PASS and the authenticated report-type pages render both seeds.

- [ ] **Step 5: Commit report types**

```bash
git add src/ReportType resources/views/report-types database/seeds bin/seed public/index.php tests/ReportType
git commit -m "feat: manage report type configuration"
```

## Task 5: Implement Conditional Question Builder

**Files:**
- Create: `src/Question/Question.php`
- Create: `src/Question/QuestionOption.php`
- Create: `src/Question/QuestionRepository.php`
- Create: `src/Question/ConditionEvaluator.php`
- Create: `src/Question/QuestionController.php`
- Create: `resources/views/questions/index.php`
- Create: `resources/views/questions/form.php`
- Create: `resources/views/questions/preview.php`
- Create: `database/seeds/questions.php`
- Create: `tests/Question/ConditionEvaluatorTest.php`
- Create: `tests/Question/QuestionRepositoryTest.php`
- Modify: `public/index.php`

**Interfaces:**
- Produces: `ConditionEvaluator::isVisible(?array $condition, array $answers): bool`
- Produces: `QuestionRepository::forReportType(string $reportTypeId): array`
- Produces: ordered questions with nested options and normalized condition JSON.

- [ ] **Step 1: Write failing conditional-visibility tests**

```php
#[DataProvider('conditions')]
public function testConditions(?array $condition, array $answers, bool $expected): void
{
    self::assertSame($expected, (new ConditionEvaluator())->isVisible($condition, $answers));
}

public static function conditions(): array
{
    return [
        'none' => [null, [], true],
        'equals' => [['question' => 'signature_type', 'operator' => 'equals', 'value' => 'digital'], ['signature_type' => 'digital'], true],
        'not equal' => [['question' => 'language', 'operator' => 'not_equals', 'value' => 'en'], ['language' => 'id'], true],
        'includes' => [['question' => 'features', 'operator' => 'includes', 'value' => 'qr'], ['features' => ['qr']], true],
        'non empty false' => [['question' => 'custom_role', 'operator' => 'non_empty'], ['custom_role' => ''], false],
    ];
}
```

- [ ] **Step 2: Run the question tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Question`

Expected: FAIL because question domain classes do not exist.

- [ ] **Step 3: Implement question CRUD and preview evaluation**

Accept only the input types and condition operators enumerated in the spec. Use database transactions when reordering questions or replacing select/radio options. Validate that a condition references another question in the same report type and cannot directly reference itself. Seed editable Transkrip/Ijazah questions for paper, language, signatories, TTD source, QR, logo, and output-specific preferences; include a digital-signature branch as the tested example.

- [ ] **Step 4: Run tests and manually smoke the builder**

Run:

```bash
docker compose run --rm php-web vendor/bin/phpunit tests/Question
docker compose run --rm php-web vendor/bin/phpunit
```

Expected: all tests PASS. In the authenticated UI, selecting digital signature reveals its dependent seed question and changing the selection hides it.

- [ ] **Step 5: Commit the question builder**

```bash
git add src/Question resources/views/questions public/index.php tests/Question
git commit -m "feat: add conditional report question builder"
```

## Task 6: Add Navigation, Dashboard, and Foundation Smoke Test

**Files:**
- Create: `src/Http/DashboardController.php`
- Create: `resources/views/layout.php`
- Create: `resources/views/dashboard.php`
- Create: `tests/Feature/FoundationSmokeTest.php`
- Modify: all existing views to use `resources/views/layout.php`
- Modify: `public/index.php`
- Create: `README.md`

**Interfaces:**
- Produces: authenticated navigation for Dashboard, Generate Report, Jenis Laporan, Pertanyaan, Katalog Variabel, Riwayat Job, Pengaturan, and Logout.

- [ ] **Step 1: Write the failing smoke test**

```php
public function testAdminCanReachConfiguredFoundationPages(): void
{
    $client = TestApplication::authenticatedAdmin();

    self::assertSame(200, $client->get('/')->status());
    self::assertSame(200, $client->get('/report-types')->status());
    self::assertSame(200, $client->get('/questions?report=transkrip')->status());
}
```

- [ ] **Step 2: Run the smoke test and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Feature/FoundationSmokeTest.php`

Expected: FAIL because layout/navigation/dashboard integration is incomplete.

- [ ] **Step 3: Implement shared layout and dashboard**

Use escaped server-rendered views. Display disabled navigation entries for Generate, Katalog, and Riwayat until their owning plans enable the routes; do not create fake working pages. Document setup, migration, seed, login, and test commands in `README.md`.

- [ ] **Step 4: Run all foundation checks**

Run:

```bash
docker compose config --quiet
docker compose run --rm php-web vendor/bin/phpunit
curl --fail http://localhost:8080/health
```

Expected: compose validates, all tests PASS, and health returns HTTP 200.

- [ ] **Step 5: Commit foundation completion**

```bash
git add src/Http resources/views public/index.php tests/Feature README.md
git commit -m "feat: complete application foundation"
```

## Foundation Completion Gate

Before starting Plan 2, verify:

```bash
docker compose run --rm php-web vendor/bin/phpunit
docker compose ps
git status --short
```

Expected: all tests PASS, required containers are healthy, and the worktree is clean.
