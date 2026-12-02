# NeuralMedic-MultiAgent

NeuralMedic is an AI-assisted clinical intake prototype. The local pipeline supports synthetic intake, four specialist data-availability checks, a consolidated review, and follow-up on the same session. The admin console also displays seeded tasks and a sample transcript. LLM-backed specialist analysis, clinical validation, and production deployment remain separate release milestones.

## Run the local admin demo

Start Docker Desktop or another Docker Engine with the Compose plugin, then run this command from the repository root:

```sh
docker compose up --build -d --wait
```

Open [the admin console](http://localhost:3000). Sign in with the default local demo credentials `admin` and `admin123`, then open **Session Inspector**. A fresh database shows three sample tasks and session `SESS-1042`. `docker compose ps` shows the API readiness check for PostgreSQL and Redis.

Compose starts the Next.js web app, its FastAPI backend, PostgreSQL with pgvector, and Redis. The FastAPI backend is available inside the Compose network. Published ports bind to loopback. The demo uses synthetic data and requires no LLM credentials. The SQL in `scripts/init.sql` runs when PostgreSQL creates the `postgres_16_data` volume. A legacy `postgres_data` volume is preserved separately for migration.

```sh
docker compose ps
docker compose logs admin-api web
docker compose down
```

### Upgrade an existing local demo

For a PostgreSQL 16 demo volume initialized before the admin job feed was added, apply the migration before rebuilding the API. Fresh volumes apply it during initialization.

```sh
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/001_admin_job_feed.sql
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/002_outbox_events.sql
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/003_intake_context.sql
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/004_worker_results.sql
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/005_follow_up_inputs.sql
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/006_outbox_retry.sql
docker compose up --build -d --wait
```

The task dashboard shows both seeded tasks and orchestrator jobs. Pending jobs appear as queued, done jobs appear as completed, and orchestrator jobs use normal priority because their job table has no priority field.

Run `docker compose --profile pipeline up --build -d --wait` to start the local outbox poller orchestrator, and synthetic worker runner alongside the demo. Open [the synthetic intake chat](http://localhost:3000/intake) and submit two fictional replies to queue specialist jobs. The handoff expects an existing session and a `JOB_READY` outbox row with its UUID in `payload.session_id`. The outbox retries intake events until all four initial jobs exist in PostgreSQL. The synthetic workers check which inputs were collected and record any missing fields. They do not generate diagnoses or treatment recommendations.

After the four jobs finish, open **Session Inspector** to see the intake transcript, each worker’s findings, and the information the reviewer still needs to collect. Submit additional fictional information in the intake page’s follow-up form, then refresh the inspector to see the updated checks for the same session.

The local web container generates a new signing secret on startup. Set `NEURALMEDIC_ADMIN_USERNAME` and `NEURALMEDIC_ADMIN_PASSWORD` in your local Compose environment to override the demo login. The task and session APIs require an admin session.

Run the end-to-end verification against the running pipeline:

```sh
docker compose exec -T admin-api python - < scripts/smoke_pipeline.py
```

The verification exercises login, intake, event acknowledgement, four worker results, follow-up, and logout. It removes the synthetic session it creates. If you changed the demo login, pass the corresponding `SMOKE_ADMIN_USERNAME` and `SMOKE_ADMIN_PASSWORD` values to the verification process.

## Project phases

The synthetic pipeline runs through intake, worker checks, review, and follow-up. Production integrations and clinical evaluation remain open.

| Phase | Work | Checkpoint |
| --- | --- | --- |
| 1. Local baseline | Make the seeded admin console reproducible and document the current scope. | Compose starts cleanly, and the dashboard and transcript load through the API. |
| 2. Data and event contracts | Reconcile the demo and agent schemas with migrations that preserve existing data. Standardize session IDs, job state, embedding dimensions, and event payloads. Review existing feature branches for reusable work. | The console and pipeline share one supported database setup, and schema and event contract checks pass. |
| 3. Patient intake | Add the patient chat entry point, persist transcripts and extracted context, and enqueue analysis when intake completes. | A synthetic intake session appears in the console and generates one set of worker jobs. |
| 4. Specialist execution | Dispatch pathology and risk jobs. Implement the planned biometric and pharmacology workers with clear input requirements. Persist results, completion events, and retry state. | A synthetic case reaches a terminal state for every assigned job, with retry and duplicate-delivery checks. |
| 5. Synthesis and review | Combine completed findings, route low-confidence cases back for follow-up, and display summaries for clinician review. | End-to-end checks cover both a completed summary and a follow-up that resumes the same case. |
| 6. Security, evaluation, and release | Update vulnerable dependencies, replace demo authentication, enforce access controls, define retention and audit behavior, and establish staging deployment and clinical evaluation. | Staging passes deployment and privacy checks. Clinical evaluation and human review are required before real patient use. |

Publish a focused GitHub commit at each verified checkpoint. Include the checks run and any remaining blockers in the checkpoint notes.
