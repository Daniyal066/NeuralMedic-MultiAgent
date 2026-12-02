# NeuralMedic-MultiAgent

NeuralMedic is an AI-assisted clinical intake prototype. The local workflow collects fictional symptoms and medical history, runs four specialist data-availability checks, and gives a reviewer a consolidated view of the transcript, findings, and missing information.

## Current readiness

**Ready for a local demo with fictional data. Clinical use and production deployment are pending.**

| Area | Current progress |
| --- | --- |
| Local setup | Docker Compose starts the web app, FastAPI admin API, PostgreSQL with pgvector, and Redis. The admin console includes sample tasks and a sample transcript. |
| Intake and job handoff | The synthetic interview saves a transcript and extracted context. The outbox retries the intake event until all four specialist jobs are persisted. Repeated intake events leave one initial set of jobs per session. |
| Specialist checks | Pathology, risk, biometric, and pharmacology checks record which inputs are present and which are missing. The checks currently operate on synthetic intake data. |
| Review and follow-up | The Session Inspector shows the transcript and all four findings. Submitting the missing information reruns the same four jobs and moves the case to **Ready for review** when the required fields are present. This status describes input completeness. |
| Admin access | Admin pages and task and session APIs use signed sessions. The local login can be overridden in the Compose environment. |

Clinical release work includes validated LLM-backed specialist analysis, production identity and access controls, patient-data handling and retention, audit logging, and a verified staging deployment. Clinical evaluation and human review are required before real patient use.

## Run the local demo

Start Docker Desktop or another Docker Engine with the Compose plugin, then run this command from the repository root:

```sh
docker compose --profile pipeline up --build -d --wait
```

1. Open [the synthetic intake chat](http://localhost:3000/intake) and submit two fictional replies.
2. Sign in to [the admin console](http://localhost:3000/admin) with the default local demo credentials `admin` and `admin123`. The task feed shows the four specialist jobs alongside any seeded demo tasks.
3. Open **Session Inspector** to see the transcript, worker findings, and missing fields. Submit additional fictional information from the intake page’s follow-up form and refresh the inspector to see the updated review for the same session.

The `pipeline` profile starts the interview agent, orchestrator, outbox poller, and synthetic workers. Run `docker compose up --build -d --wait` for the seeded admin console alone. Published ports bind to loopback, and the synthetic demo requires no LLM credentials. Set `NEURALMEDIC_ADMIN_USERNAME` and `NEURALMEDIC_ADMIN_PASSWORD` in your local Compose environment to override the demo login.

```sh
docker compose --profile pipeline ps
docker compose logs admin-api web
docker compose --profile pipeline down
```

### Upgrade an existing local demo

Apply any missing migrations before rebuilding an existing PostgreSQL 16 demo. Fresh volumes run the seed script and migrations automatically. A legacy `postgres_data` volume is preserved separately from `postgres_16_data`.

```sh
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/001_admin_job_feed.sql
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/002_outbox_events.sql
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/003_intake_context.sql
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/004_worker_results.sql
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/005_follow_up_inputs.sql
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U neuralmedic_user -d neuralmedic_db < scripts/migrations/006_outbox_retry.sql
docker compose --profile pipeline up --build -d --wait
```

## Verification

The local release checkpoint passed the end-to-end smoke test, the Next.js production build with Webpack, and the npm dependency audit. Run the smoke test against the running pipeline:

```sh
docker compose exec -T admin-api python - < scripts/smoke_pipeline.py
```

The test checks that unauthenticated admin requests are rejected and exercises login, intake, event acknowledgment, four worker results, follow-up, and logout. It removes the synthetic session it creates. If you changed the demo login, pass the corresponding `SMOKE_ADMIN_USERNAME` and `SMOKE_ADMIN_PASSWORD` values to the verification process.
