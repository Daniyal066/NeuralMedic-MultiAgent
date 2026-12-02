import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import main


class TestOutboxPoller(unittest.TestCase):
    def run_poll(self, created_jobs):
        with (
            patch("main.connect_db") as connect_db,
            patch("main.redis.Redis") as redis_client,
            patch("main.time.sleep", side_effect=InterruptedError),
        ):
            connection = connect_db.return_value
            cursor = connection.cursor.return_value.__enter__.return_value
            cursor.fetchall.return_value = [{
                "id": 1,
                "aggregate_id": "session-a",
                "event_type": "JOB_READY",
                "payload": {"session_id": "session-a"},
            }]
            publish = redis_client.return_value.publish
            cursor.fetchone.return_value = {"jobs": created_jobs}

            with self.assertRaises(InterruptedError):
                main()

        self.assertIn("FOR UPDATE SKIP LOCKED", cursor.execute.call_args_list[0].args[0])
        channel, message = publish.call_args_list[0].args
        self.assertEqual(channel, "healthcare_events" if created_jobs == 4 else "job_queue")
        self.assertEqual(json.loads(message), {
            "event_id": "1",
            "aggregate_id": "session-a",
            "event_type": "JOB_READY",
            "payload": {"session_id": "session-a"},
        })
        return cursor, publish

    def test_marks_event_processed_after_jobs_exist(self):
        cursor, publish = self.run_poll(created_jobs=4)
        self.assertEqual(publish.call_args.args[0], "healthcare_events")
        cursor.execute.assert_called_with(
            "UPDATE outbox_events SET processed = TRUE WHERE id = %s", (1,),
        )

    def test_retries_until_jobs_exist(self):
        cursor, publish = self.run_poll(created_jobs=0)
        self.assertIn("SET next_attempt_at", cursor.execute.call_args.args[0])
        self.assertEqual(publish.call_count, 1)
