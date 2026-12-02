import unittest
from unittest.mock import MagicMock, AsyncMock, patch
import json
import os
import sys

# Adjust path to import main
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from main import create_jobs, redis_listener

class TestJobCreation(unittest.IsolatedAsyncioTestCase):
    async def test_listener_accepts_outbox_and_legacy_job_ready_events(self):
        async def messages():
            for event in (
                {"event_id": "1", "aggregate_id": "session-a", "event_type": "JOB_READY",
                 "payload": {"session_id": "session-a"}},
                {"type": "JOB_READY", "session_id": "session-b"},
                {"event_type": "WORKER_DONE", "payload": {"session_id": "session-c"}},
                {"event_type": "JOB_READY", "payload": []},
                [],
            ):
                yield {"type": "message", "data": json.dumps(event)}

        subscriber = MagicMock()
        subscriber.subscribe = AsyncMock()
        subscriber.listen.return_value = messages()
        client = MagicMock()
        client.pubsub.return_value = subscriber

        with patch("main.redis.Redis", return_value=client), patch(
            "main.create_jobs", new_callable=AsyncMock
        ) as create:
            await redis_listener()

        subscriber.subscribe.assert_awaited_once_with("job_queue")
        self.assertEqual([call.args for call in create.await_args_list], [
            ("session-a",), ("session-b",),
        ])

    async def test_create_jobs_fan_out(self):
        mock_pool = MagicMock()
        mock_conn = AsyncMock()
        mock_pool.acquire.return_value.__aenter__.return_value = mock_conn
        mock_conn.transaction = MagicMock(return_value=AsyncMock())
        mock_conn.fetchval.return_value = True

        with patch("main.get_db_pool", new=AsyncMock(return_value=mock_pool)):
            await create_jobs("test-session-123")

            mock_conn.transaction.assert_called_once_with(isolation="read_committed")
            self.assertIn("FOR NO KEY UPDATE", mock_conn.fetchval.await_args.args[0])
            mock_conn.execute.assert_awaited_once()
            query, session_id, workers = mock_conn.execute.await_args.args
            self.assertIn("NOT EXISTS", query)
            self.assertEqual(session_id, "test-session-123")
            self.assertCountEqual(workers, [
                "pathology_hunter", "biometric_analyst",
                "risk_calculator", "pharmacology_agent",
            ])

            mock_conn.execute.reset_mock()
            mock_conn.fetchval.return_value = None
            await create_jobs("unknown-session")
            mock_conn.execute.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()
