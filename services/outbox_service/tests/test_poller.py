import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import main


class TestOutboxPoller(unittest.TestCase):
    def run_poll(self, subscriber_count):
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
            publish.return_value = subscriber_count

            with self.assertRaises(InterruptedError):
                main()

        self.assertIn("FOR UPDATE SKIP LOCKED", cursor.execute.call_args_list[0].args[0])
        channel, message = publish.call_args_list[0].args
        self.assertEqual(channel, "job_queue")
        self.assertEqual(json.loads(message), {
            "event_id": "1",
            "aggregate_id": "session-a",
            "event_type": "JOB_READY",
            "payload": {"session_id": "session-a"},
        })
        return cursor, publish

    def test_marks_event_processed_after_publish(self):
        cursor, publish = self.run_poll(subscriber_count=1)
        self.assertEqual(publish.call_args.args[0], "healthcare_events")
        cursor.execute.assert_called_with(
            "UPDATE outbox_events SET processed = TRUE WHERE id = %s", (1,),
        )

    def test_leaves_job_ready_pending_without_subscribers(self):
        cursor, publish = self.run_poll(subscriber_count=0)
        self.assertEqual(cursor.execute.call_count, 1)
        self.assertEqual(publish.call_count, 1)
