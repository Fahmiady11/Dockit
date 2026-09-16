# Custom Report AI Generation Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement asynchronous PDF-reference jobs that use Dockit, compile a SIAKAD-aware AI brief, invoke interchangeable console agents, and preserve revision runs.

**Architecture:** PostgreSQL is both job store and queue. A PHP CLI worker claims one job with row locking and advances explicit idempotent stages. Dockit and AI providers are process adapters that exchange files and structured receipts within one server-created job directory.

**Tech Stack:** Native PHP 8.3 CLI/FPM, PostgreSQL 16, Dockit Python 3.14 CLI, Codex/Claude console adapters, PHPUnit 11, Docker Compose.

**Spec:** `/var/www/project-ai/docs/superpowers/specs/2026-09-16-custom-report-ai-demo-design.md`

## Global Constraints

- Complete the Foundation and SIAKAD Knowledge plans first.
- Never read a docpack `text.txt`; start from `manifest.json` and use bounded Dockit retrieval commands.
- Run long work only in `php-worker`, never during an HTTP request.
- Never interpolate prompt/user text into a shell command.
- AI providers may write only to the assigned run directory.
- Preserve prior runs; a revision always creates a new `job_runs` row and directory.
- Each process adapter returns exit code, bounded stdout/stderr, duration, and artifact metadata.

---

## File Structure

```text
database/migrations/003_generation_jobs.sql
bin/worker
src/Generation/
├── Job.php
├── JobRepository.php
├── JobStorage.php
├── JobProcessor.php
├── JobState.php
├── PipelineStage.php
└── Controllers/
src/Process/
├── ProcessResult.php
└── ProcessRunner.php
src/Dockit/
├── DockitRunner.php
├── DockitReceipt.php
├── DockitContext.php
└── RetrievalPlanner.php
src/Prompt/
├── PromptBuilder.php
└── PromptPackage.php
src/Ai/
├── AiRunner.php
├── AiRunRequest.php
├── AiRunResult.php
├── FakeAiRunner.php
├── CodexConsoleRunner.php
└── ClaudeConsoleRunner.php
```

## Task 1: Add Job, Run, Artifact, and Proposal Persistence

**Files:**
- Create: `database/migrations/003_generation_jobs.sql`
- Create: `src/Generation/Job.php`
- Create: `src/Generation/CreateJob.php`
- Create: `src/Generation/JobRun.php`
- Create: `src/Generation/JobState.php`
- Create: `src/Generation/Artifact.php`
- Create: `src/Generation/JobRepository.php`
- Create: `tests/Generation/JobRepositoryTest.php`

**Interfaces:**
- Produces: `JobRepository::create(CreateJob $command): Job`
- Produces: `JobRepository::claimNext(string $workerId): ?Job`
- Produces: `JobRepository::transition(string $jobId, JobState $from, JobState $to): void`
- Produces: `JobRepository::createRun(string $jobId, ?string $revisionPrompt): JobRun`

- [ ] **Step 1: Write failing queue and history tests**

```php
public function testTwoWorkersCannotClaimTheSameJob(): void
{
    $job = $this->repository->create($this->validCommand());

    self::assertSame($job->id(), $this->repository->claimNext('worker-a')?->id());
    self::assertNull($this->secondConnectionRepository->claimNext('worker-b'));
}
```

Add a test that two runs belong to one job and the first artifact paths remain unchanged after creating the second run.

- [ ] **Step 2: Run tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Generation/JobRepositoryTest.php`

Expected: FAIL because generation tables/classes are absent.

- [ ] **Step 3: Implement schema and transactional repository**

Create `generation_jobs`, `job_answers`, `job_runs`, `job_artifacts`, and `job_variable_proposals`. Claim with `FOR UPDATE SKIP LOCKED`. Constrain state values and artifact relative paths. Record job snapshots as JSONB.

- [ ] **Step 4: Verify concurrency and migration**

Run:

```bash
docker compose run --rm php-web php bin/migrate
docker compose run --rm php-web vendor/bin/phpunit tests/Generation/JobRepositoryTest.php
```

Expected: PASS, including the two-connection lock test.

- [ ] **Step 5: Commit job persistence**

```bash
git add database/migrations/003_generation_jobs.sql src/Generation tests/Generation/JobRepositoryTest.php
git commit -m "feat: add generation job persistence"
```

## Task 2: Implement Safe Job Storage and PDF Submission

**Files:**
- Create: `src/Generation/JobStorage.php`
- Create: `src/Generation/JobDirectory.php`
- Create: `src/Generation/SubmitJob.php`
- Create: `src/Generation/JobSubmissionService.php`
- Create: `src/Http/UploadedFile.php`
- Create: `src/Generation/Controllers/GenerateController.php`
- Create: `resources/views/generate/form.php`
- Create: `resources/views/generate/queued.php`
- Create: `tests/Generation/JobStorageTest.php`
- Create: `tests/Feature/GenerateReportTest.php`
- Modify: `public/index.php`
- Modify: `resources/views/layout.php`

**Interfaces:**
- Produces: `JobStorage::create(string $jobId): JobDirectory`
- Produces: `JobStorage::storeUpload(JobDirectory $job, UploadedFile $pdf): string`
- Produces: `JobSubmissionService::submit(SubmitJob $command): Job`

- [ ] **Step 1: Write failing path and upload tests**

```php
public function testUploadedClientNameCannotEscapeJobDirectory(): void
{
    $directory = $this->storage->create('018f-example');
    $relative = $this->storage->storeUpload($directory, UploadedFile::fake('../outside.pdf', self::PDF_BYTES));

    self::assertSame('input.pdf', $relative);
    self::assertFileDoesNotExist($this->storageRoot . '/outside.pdf');
}
```

Add feature assertions for authentication, CSRF, report/output allowlists, PDF signature/MIME, size limit, required visible questions, and immutable submission snapshot.

- [ ] **Step 2: Run tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Generation/JobStorageTest.php tests/Feature/GenerateReportTest.php`

Expected: FAIL because storage/submission services are missing.

- [ ] **Step 3: Implement server-generated job storage and form submission**

Use UUID job directories and fixed filenames. Persist `request.json` and the exact report/question/sample/catalog/reference snapshot. Evaluate conditional visibility on the server; do not trust hidden browser fields.

- [ ] **Step 4: Verify submission behavior**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Generation/JobStorageTest.php tests/Feature/GenerateReportTest.php`

Expected: PASS; successful POST redirects to the queued job page and performs no Dockit/AI work inline.

- [ ] **Step 5: Commit job submission**

```bash
git add src/Generation resources/views/generate public/index.php resources/views/layout.php tests/Generation/JobStorageTest.php tests/Feature/GenerateReportTest.php
git commit -m "feat: queue report generation requests"
```

## Task 3: Add Process Runner and Worker State Machine

**Files:**
- Create: `src/Process/ProcessResult.php`
- Create: `src/Process/ProcessRunner.php`
- Create: `src/Generation/PipelineStage.php`
- Create: `src/Generation/JobProcessor.php`
- Create: `src/Generation/Worker.php`
- Create: `bin/worker`
- Create: `tests/Process/ProcessRunnerTest.php`
- Create: `tests/Generation/JobProcessorTest.php`
- Modify: `docker-compose.yml`

**Interfaces:**
- Produces: `ProcessRunner::run(array $argv, string $cwd, array $environment, int $timeoutSeconds): ProcessResult`
- Produces: `JobProcessor::process(Job $job): void`
- Produces: worker options `--once`, `--poll-ms`, and `--worker-id`.

- [ ] **Step 1: Write failing timeout and transition tests**

```php
public function testTimedOutProcessIsTerminatedAndOutputIsBounded(): void
{
    $result = (new ProcessRunner(1024))->run(
        [PHP_BINARY, self::FIXTURES . '/slow-output.php'],
        self::FIXTURES,
        [],
        1
    );

    self::assertTrue($result->timedOut());
    self::assertLessThanOrEqual(1024, strlen($result->stderr()));
}
```

Add state-machine tests rejecting `completed -> running_ai` and converting a thrown stage exception into a matching `failed_<stage>` state.

- [ ] **Step 2: Run tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Process tests/Generation/JobProcessorTest.php`

Expected: FAIL because runner/processor are missing.

- [ ] **Step 3: Implement `proc_open` runner and idempotent stage orchestration**

Pass argv as an array. Use a clean allowlisted environment, non-blocking stdout/stderr reads, timeout termination, byte limits, and exact working-directory validation. Configure `php-worker` to run `php bin/worker --poll-ms=1000`.

- [ ] **Step 4: Verify worker behavior**

Run:

```bash
docker compose run --rm php-web vendor/bin/phpunit tests/Process tests/Generation/JobProcessorTest.php
docker compose run --rm php-worker php bin/worker --once
```

Expected: tests PASS; an empty queue exits successfully in `--once` mode.

- [ ] **Step 5: Commit worker infrastructure**

```bash
git add src/Process src/Generation bin/worker docker-compose.yml tests/Process tests/Generation/JobProcessorTest.php
git commit -m "feat: add asynchronous generation worker"
```

## Task 4: Integrate Dockit Through Its CLI Contract

**Files:**
- Create: `src/Dockit/DockitReceipt.php`
- Create: `src/Dockit/DockitRunner.php`
- Create: `src/Dockit/DockitContext.php`
- Create: `src/Dockit/RetrievalPlanner.php`
- Create: `tests/Dockit/DockitRunnerTest.php`
- Create: `tests/fixtures/dockit/fake-dockit`
- Modify: `docker/php/Dockerfile`
- Modify: `docker-compose.yml`
- Modify: `src/Generation/JobProcessor.php`

**Interfaces:**
- Produces: `DockitRunner::ingest(string $pdf, string $docpack): DockitReceipt`
- Produces: `DockitRunner::outline(string $docpack, int $maxTokens): string`
- Produces: `DockitRunner::slice(string $docpack, string $pages, int $maxTokens): string`
- Produces: `DockitRunner::draft(string $docpack, string $output, string $target): DockitReceipt`

- [ ] **Step 1: Write failing receipt and command tests**

```php
public function testIngestUsesFixedArgvAndParsesSingleJsonReceipt(): void
{
    $receipt = $this->runner->ingest('/jobs/j1/input.pdf', '/jobs/j1/document.docpack');

    self::assertSame('ingest', $receipt->command());
    self::assertSame('/jobs/j1/document.docpack', $receipt->output());
    self::assertSame([
        self::DOCKIT, 'ingest', '/jobs/j1/input.pdf', '-o', '/jobs/j1/document.docpack',
    ], $this->process->lastArgv());
}
```

Add a test that fails if code tries to open `document.docpack/text.txt` and a planner test that caps each retrieval call.

- [ ] **Step 2: Run tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Dockit`

Expected: FAIL because Dockit adapters are absent.

- [ ] **Step 3: Implement CLI adapter and worker image integration**

Use `DOCKIT_BIN`, defaulting to `/opt/dockit/bin/dockit`. Build the worker with Dockit supplied through a Docker additional build context from `DOCKIT_HOST_PATH`. Parse exactly one receipt JSON line for mutating commands; retrieval output is bounded by `--max-tokens`.

- [ ] **Step 4: Verify fake and real Dockit integration**

Run:

```bash
docker compose run --rm php-web vendor/bin/phpunit tests/Dockit
docker compose build php-worker
docker compose run --rm php-worker /opt/dockit/bin/dockit doctor
```

Expected: tests PASS and doctor returns a valid JSON receipt.

- [ ] **Step 5: Commit Dockit integration**

```bash
git add src/Dockit src/Generation/JobProcessor.php tests/Dockit tests/fixtures/dockit docker/php/Dockerfile docker-compose.yml
git commit -m "feat: integrate Dockit generation stages"
```

## Task 5: Build the Structured Prompt Package

**Files:**
- Create: `src/Prompt/PromptPackage.php`
- Create: `src/Prompt/PromptBuilder.php`
- Create: `resources/prompts/system.md`
- Create: `resources/prompts/output-docx.md`
- Create: `resources/prompts/output-html.md`
- Create: `resources/prompts/output-fpdf.md`
- Create: `resources/prompts/output-tcpdf.md`
- Create: `tests/Prompt/PromptBuilderTest.php`
- Modify: `src/Generation/JobProcessor.php`

**Interfaces:**
- Produces: `PromptBuilder::build(Job $job, JobRun $run, DockitContext $dockit): PromptPackage`
- Produces: `PromptPackage::writeTo(string $runDirectory): void` writing `prompt.md` and `request.json`.

- [ ] **Step 1: Write failing deterministic prompt test**

```php
public function testPromptContainsOnlyRelevantSiakadReferencesAndAnswers(): void
{
    $package = $this->builder->build($this->transkripJob(), $this->firstRun(), $this->dockitContext());

    self::assertStringContainsString('10-transkrip.md', $package->prompt());
    self::assertStringNotContainsString('12-ijazah.md', $package->prompt());
    self::assertStringContainsString('mUnit::getKaprodi', $package->prompt());
    self::assertStringContainsString('UNTRUSTED REFERENCE DOCUMENT', $package->prompt());
}
```

- [ ] **Step 2: Run the prompt test and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Prompt/PromptBuilderTest.php`

Expected: FAIL because prompt classes/templates are missing.

- [ ] **Step 3: Implement deterministic prompt compilation**

Order sections as: system constraints, requested artifact contract, report rules, visible answers with SIAKAD hints, sample schema/data, variable catalog slice, Dockit manifest/retrieval, draft location, acceptance checks, then revision context. Include hashes for each attached source.

- [ ] **Step 4: Verify prompt snapshots**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Prompt/PromptBuilderTest.php`

Expected: PASS for Transkrip/Ijazah and all four output-specific templates.

- [ ] **Step 5: Commit prompt compiler**

```bash
git add src/Prompt resources/prompts src/Generation/JobProcessor.php tests/Prompt
git commit -m "feat: compile SIAKAD-aware AI prompts"
```

## Task 6: Add Interchangeable Fake, Codex, and Claude Runners

**Files:**
- Create: `src/Ai/AiRunner.php`
- Create: `src/Ai/AiRunRequest.php`
- Create: `src/Ai/AiRunResult.php`
- Create: `src/Ai/FakeAiRunner.php`
- Create: `src/Ai/CodexConsoleRunner.php`
- Create: `src/Ai/ClaudeConsoleRunner.php`
- Create: `src/Ai/AiRunnerFactory.php`
- Create: `src/Ai/AiSettingsController.php`
- Create: `resources/views/settings/ai.php`
- Create: `docker/worker-tools/package.json`
- Create: `docker/worker-tools/package-lock.json`
- Create: `tests/Ai/ConsoleRunnerTest.php`
- Create: `tests/Feature/AiSettingsTest.php`
- Create: `tests/fixtures/ai/fake-codex`
- Create: `tests/fixtures/ai/fake-claude`
- Modify: `.env.example`
- Modify: `docker/php/Dockerfile`
- Modify: `docker-compose.yml`
- Modify: `src/Generation/JobProcessor.php`

**Interfaces:**
- Produces: `AiRunner::run(AiRunRequest $request): AiRunResult`
- Produces: output contract `result.json` plus files under `artifacts/`.
- Produces: provider selection limited to `fake`, `codex`, or `claude`.

- [ ] **Step 1: Write failing provider-contract tests**

```php
#[DataProvider('consoleProviders')]
public function testConsoleRunnerPassesPromptWithoutShellInterpolation(string $provider): void
{
    $runner = $this->factory->make($provider);
    $result = $runner->run($this->request('quote"; touch /tmp/escaped'));

    self::assertTrue($result->successful());
    self::assertFileDoesNotExist('/tmp/escaped');
    self::assertSame('artifacts/report.html', $result->artifacts()[0]->path());
}
```

- [ ] **Step 2: Run runner tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Ai/ConsoleRunnerTest.php`

Expected: FAIL because runner contracts are absent.

- [ ] **Step 3: Implement runners and constrained provider settings**

Codex uses its non-interactive `exec` mode; Claude uses its configured non-interactive command. Create the worker-tools package with `npm install --save-exact @openai/codex @anthropic-ai/claude-code` and commit the resulting lockfile before building the worker image. Read the prompt from stdin/file, set the run directory as working directory, sanitize environment, enforce timeout, validate `result.json`, and reject artifact paths outside `artifacts/`. The authenticated settings page may select `fake`, `codex`, or `claude`, timeout, and upload limit; executable paths and raw arguments remain environment-only read-only values. Mount provider credentials only into `php-worker`.

- [ ] **Step 4: Verify fake console adapters and optional binaries**

Run:

```bash
docker compose run --rm php-web vendor/bin/phpunit tests/Ai
docker compose run --rm php-worker command -v codex
docker compose run --rm php-worker command -v claude
```

Expected: tests PASS; the worker image reports both configured console executables. Live model calls are not part of the default suite.

- [ ] **Step 5: Commit AI runner abstraction**

```bash
git add src/Ai src/Generation/JobProcessor.php resources/views/settings tests/Ai tests/Feature/AiSettingsTest.php tests/fixtures/ai .env.example docker/php/Dockerfile docker/worker-tools docker-compose.yml
git commit -m "feat: add console AI runner adapters"
```

## Task 7: Implement Job Detail, Progress, Retry, and Revision Runs

**Files:**
- Create: `src/Generation/Controllers/JobController.php`
- Create: `src/Generation/RevisionService.php`
- Create: `resources/views/jobs/index.php`
- Create: `resources/views/jobs/show.php`
- Create: `tests/Generation/RevisionServiceTest.php`
- Create: `tests/Feature/JobHistoryTest.php`
- Modify: `src/Http/DashboardController.php`
- Modify: `resources/views/dashboard.php`
- Modify: `public/index.php`
- Modify: `resources/views/layout.php`

**Interfaces:**
- Produces: `RevisionService::revise(string $jobId, string $instruction): JobRun`
- Produces: `RevisionService::retry(string $jobId): void` only from a safe failed boundary.
- Produces: authenticated job index/detail/status JSON endpoints.

- [ ] **Step 1: Write failing revision/history tests**

```php
public function testRevisionPreservesPreviousRunAndReferencesItsArtifact(): void
{
    $second = $this->service->revise($this->jobId, 'Perbesar logo 10 persen');

    self::assertSame(2, $second->sequence());
    self::assertFileExists($this->runOneArtifact);
    self::assertSame($this->runOneArtifact, $second->baseArtifactPath());
}
```

- [ ] **Step 2: Run tests and verify failure**

Run: `docker compose run --rm php-web vendor/bin/phpunit tests/Generation/RevisionServiceTest.php tests/Feature/JobHistoryTest.php`

Expected: FAIL because revision/history services are absent.

- [ ] **Step 3: Implement history, bounded logs, retry, and revision UI**

Poll a small status JSON endpoint from the detail page. Display stage timestamps and sanitized bounded logs. Revision instructions are required and capped in length. Retry reuses the same run only when the failed stage has no committed output; otherwise create a new run. Replace foundation dashboard placeholders with queued/running/completed/failed counts and recent jobs from `JobRepository`.

- [ ] **Step 4: Verify full pipeline with Fake AI**

Run:

```bash
AI_PROVIDER=fake docker compose run --rm php-worker php bin/worker --once
docker compose run --rm php-web vendor/bin/phpunit tests/Generation tests/Feature/JobHistoryTest.php
docker compose run --rm php-web vendor/bin/phpunit
```

Expected: queued fake job completes, revision becomes run 2, old artifact remains, and all tests PASS.

- [ ] **Step 5: Commit generation pipeline completion**

```bash
git add src/Generation resources/views/jobs public/index.php resources/views/layout.php tests/Generation tests/Feature/JobHistoryTest.php
git commit -m "feat: complete generation job workflow"
```

## Generation Pipeline Completion Gate

Run:

```bash
docker compose config --quiet
AI_PROVIDER=fake docker compose run --rm php-worker php bin/worker --once
docker compose run --rm php-web vendor/bin/phpunit
git status --short
```

Expected: full suite PASS, a fixture job completes through Fake AI, prior revisions remain intact, and the worktree is clean.
