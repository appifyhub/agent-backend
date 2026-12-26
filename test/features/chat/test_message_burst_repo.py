import unittest
from dataclasses import replace
from datetime import datetime, timedelta

import stubs
from util.di_utils import di_for_tests

from db.model.chat_message_burst import ChatMessageBurstDB
from di.di import DI
from features.chat.message.chat_message_repo import ChatMessageRepository
from features.chat.message_burst_repo import ChatMessageBurstRepository


class ChatMessageBurstRepositoryTest(unittest.TestCase):

    di: DI
    message_repo: ChatMessageRepository
    repo: ChatMessageBurstRepository

    def setUp(self):
        self.di = self.enterContext(di_for_tests())
        self.message_repo = self.di.chat_message_repo
        self.repo = self.di.chat_message_burst_repo

    def test_claim_and_finalization_preserve_newer_messages(self):
        chat = self.di.chat_config_repo.save(
            stubs.domain.chat_config(
                chat_id = None,
            ),
        )
        author = self.di.user_repo.save(stubs.domain.user())
        first_message = self.message_repo.save(
            stubs.domain.chat_message(
                chat_id = chat.chat_id,
                message_id = "message1",
                author_id = author.id,
                sent_at = datetime(2026, 1, 2, 12, 0, 0),
                text = "First",
            ),
        )
        first_scheduled = self.repo.record_message(
            first_message,
            is_addressed = False,
            quiet_period_s = 0,
        )

        first_claim = self.repo.claim(first_scheduled, stale_after_s = 60)

        self.assertIsNotNone(first_claim)
        self.assertIsNone(self.repo.claim(first_scheduled, stale_after_s = 60))

        second_message = self.message_repo.save(
            stubs.domain.chat_message(
                chat_id = chat.chat_id,
                message_id = "message2",
                ingestion_order = 2,
                author_id = author.id,
                sent_at = first_message.sent_at,
                text = "Second",
            ),
        )
        second_scheduled = self.repo.record_message(
            second_message,
            is_addressed = True,
            quiet_period_s = 0,
        )

        next_scheduled = self.repo.finalize(first_claim)

        self.assertEqual(next_scheduled, second_scheduled)
        second_claim = self.repo.claim(second_scheduled, stale_after_s = 60)
        self.assertIsNotNone(second_claim)
        self.assertTrue(second_claim.is_addressed)
        self.assertEqual(second_claim.last_message_ingestion_order, second_message.ingestion_order)

        completed = self.repo.finalize(second_claim)

        self.assertIsNone(completed)
        self.assertEqual(self.di.db.query(ChatMessageBurstDB).count(), 0)

    def test_delete_older_than_uses_strict_cutoff(self):
        chat = self.di.chat_config_repo.save(
            stubs.domain.chat_config(
                chat_id = None,
            ),
        )
        author = self.di.user_repo.save(stubs.domain.user())
        message = self.message_repo.save(
            stubs.domain.chat_message(
                chat_id = chat.chat_id,
                message_id = "message1",
                author_id = author.id,
                text = "Message",
            ),
        )
        self.repo.record_message(
            message,
            is_addressed = False,
            quiet_period_s = 0,
        )
        process_after = self.di.db.query(ChatMessageBurstDB.process_after).scalar()

        boundary_count = self.repo.delete_older_than(process_after)
        deleted_count = self.repo.delete_older_than(process_after + timedelta(seconds = 1))

        self.assertEqual(boundary_count, 0)
        self.assertEqual(deleted_count, 1)
        self.assertEqual(self.di.db.query(ChatMessageBurstDB).count(), 0)

    def test_finalize_preserves_remaining_quiet_period_for_newer_messages(self):
        chat = self.di.chat_config_repo.save(stubs.domain.chat_config())
        author = self.di.user_repo.save(stubs.domain.user())
        first = self.message_repo.save(stubs.domain.chat_message(
            chat_id = chat.chat_id,
            author_id = author.id,
            message_id = "first",
        ))
        scheduled = self.repo.record_message(first, is_addressed = False, quiet_period_s = 0)
        claim = self.repo.claim(scheduled, stale_after_s = 60)
        second = self.message_repo.save(stubs.domain.chat_message(
            chat_id = chat.chat_id,
            author_id = author.id,
            message_id = "second",
            ingestion_order = 2,
        ))
        self.repo.record_message(second, is_addressed = True, quiet_period_s = 60)

        waiting = self.repo.finalize(claim)

        self.assertIsNotNone(waiting)
        self.assertEqual(waiting.message_count, 2)
        self.assertGreater(waiting.wait_seconds, 0)
        self.assertLessEqual(waiting.wait_seconds, 60)
        self.assertIsNone(self.repo.claim(waiting, stale_after_s = 60))

    def test_new_message_count_supersedes_old_schedule_before_claim(self):
        chat = self.di.chat_config_repo.save(
            stubs.domain.chat_config(
                chat_id = None,
            ),
        )
        author = self.di.user_repo.save(stubs.domain.user())
        first = self.message_repo.save(
            stubs.domain.chat_message(
                chat_id = chat.chat_id,
                message_id = "first",
                author_id = author.id,
                text = "First",
            ),
        )
        second = self.message_repo.save(
            stubs.domain.chat_message(
                chat_id = chat.chat_id,
                message_id = "second",
                ingestion_order = 2,
                author_id = author.id,
                text = "Second",
            ),
        )
        first_scheduled = self.repo.record_message(
            first,
            is_addressed = True,
            quiet_period_s = 0,
        )
        second_scheduled = self.repo.record_message(
            second,
            is_addressed = False,
            quiet_period_s = 0,
        )

        self.assertIsNone(self.repo.claim(first_scheduled, stale_after_s = 60))
        claim = self.repo.claim(second_scheduled, stale_after_s = 60)
        self.assertIsNotNone(claim)
        self.assertTrue(claim.is_addressed)

    def test_reset_stuck_processing_resets_old_stuck_rows(self):
        chat = self.di.chat_config_repo.save(stubs.domain.chat_config(chat_id = None))
        author = self.di.user_repo.save(stubs.domain.user())
        message = self.message_repo.save(stubs.domain.chat_message(chat_id = chat.chat_id, author_id = author.id))
        scheduled = self.repo.record_message(message, is_addressed = True, quiet_period_s = 0)
        claimed = self.repo.claim(scheduled, stale_after_s = 60)
        self.assertIsNotNone(claimed)
        stuck_row = self.di.db.query(ChatMessageBurstDB).one()
        self.assertTrue(stuck_row.is_processing)
        stuck_row.processing_started_at = claimed.processing_started_at - timedelta(minutes = 2)
        self.di.db.commit()

        reset = self.repo.reset_stuck_processing(stale_after_s = 60)

        self.assertEqual(reset, 1)
        self.assertFalse(self.di.db.query(ChatMessageBurstDB).one().is_processing)

    def test_reset_stuck_processing_ignores_recent_rows(self):
        chat = self.di.chat_config_repo.save(stubs.domain.chat_config(chat_id = None))
        author = self.di.user_repo.save(stubs.domain.user())
        message = self.message_repo.save(stubs.domain.chat_message(chat_id = chat.chat_id, author_id = author.id))
        scheduled = self.repo.record_message(message, is_addressed = True, quiet_period_s = 0)
        claimed = self.repo.claim(scheduled, stale_after_s = 60)
        self.assertIsNotNone(claimed)

        reset = self.repo.reset_stuck_processing(stale_after_s = 60)
        self.assertEqual(reset, 0)
        self.assertTrue(self.di.db.query(ChatMessageBurstDB).one().is_processing)

    def test_reset_stuck_processing_resets_stuck_burst_after_retry_updates_process_after(self):
        chat = self.di.chat_config_repo.save(stubs.domain.chat_config(chat_id = None))
        author = self.di.user_repo.save(stubs.domain.user())
        first = self.message_repo.save(stubs.domain.chat_message(
            chat_id = chat.chat_id,
            author_id = author.id,
            message_id = "first",
            ingestion_order = 1,
        ))
        retry = self.message_repo.save(stubs.domain.chat_message(
            chat_id = chat.chat_id,
            author_id = author.id,
            message_id = "retry",
            ingestion_order = 2,
        ))
        scheduled = self.repo.record_message(first, is_addressed = True, quiet_period_s = 0)
        self.assertIsNotNone(self.repo.claim(scheduled, stale_after_s = 60))
        stuck_row = self.di.db.query(ChatMessageBurstDB).one()
        started_at = stuck_row.processing_started_at
        stuck_row.processing_started_at = started_at - timedelta(minutes = 10)
        self.di.db.commit()

        self.repo.record_message(retry, is_addressed = True, quiet_period_s = 1)
        reset = self.repo.reset_stuck_processing(stale_after_s = 60)

        self.assertEqual(reset, 1)
        self.assertFalse(self.di.db.query(ChatMessageBurstDB).one().is_processing)

    def test_claim_reclaims_stale_processing_lock_and_fences_superseded_finalize(self):
        chat = self.di.chat_config_repo.save(stubs.domain.chat_config(chat_id = None))
        author = self.di.user_repo.save(stubs.domain.user())
        first = self.message_repo.save(stubs.domain.chat_message(
            chat_id = chat.chat_id,
            author_id = author.id,
            message_id = "first",
            ingestion_order = 1,
        ))
        second = self.message_repo.save(stubs.domain.chat_message(
            chat_id = chat.chat_id,
            author_id = author.id,
            message_id = "second",
            ingestion_order = 2,
        ))
        third = self.message_repo.save(stubs.domain.chat_message(
            chat_id = chat.chat_id,
            author_id = author.id,
            message_id = "third",
            ingestion_order = 3,
        ))
        first_scheduled = self.repo.record_message(first, is_addressed = True, quiet_period_s = 0)
        first_claim = self.repo.claim(first_scheduled, stale_after_s = 60)
        self.assertIsNotNone(first_claim)
        stale_started_at = first_claim.processing_started_at - timedelta(minutes = 10)
        first_claim = replace(first_claim, processing_started_at = stale_started_at)
        stuck_row = self.di.db.query(ChatMessageBurstDB).one()
        stuck_row.processing_started_at = stale_started_at
        self.di.db.commit()

        second_scheduled = self.repo.record_message(second, is_addressed = True, quiet_period_s = 0)
        second_claim = self.repo.claim(second_scheduled, stale_after_s = 60)

        self.assertIsNotNone(second_claim)
        self.assertEqual(second_claim.message_count, 2)

        third_scheduled = self.repo.record_message(third, is_addressed = True, quiet_period_s = 0)
        self.assertIsNone(self.repo.finalize(first_claim))
        self.assertTrue(self.di.db.query(ChatMessageBurstDB).one().is_processing)
        self.assertEqual(self.repo.finalize(second_claim), third_scheduled)

    def test_finalize_deletes_long_running_burst_after_cleanup_reset_when_no_newer_message_arrived(self):
        chat = self.di.chat_config_repo.save(stubs.domain.chat_config(chat_id = None))
        author = self.di.user_repo.save(stubs.domain.user())
        first = self.message_repo.save(stubs.domain.chat_message(
            chat_id = chat.chat_id,
            author_id = author.id,
            message_id = "first",
            ingestion_order = 1,
        ))
        scheduled = self.repo.record_message(first, is_addressed = True, quiet_period_s = 0)
        claimed = self.repo.claim(scheduled, stale_after_s = 60)
        self.assertIsNotNone(claimed)
        row = self.di.db.query(ChatMessageBurstDB).one()
        row.processing_started_at = claimed.processing_started_at - timedelta(minutes = 2)
        self.di.db.commit()
        self.assertEqual(self.repo.reset_stuck_processing(stale_after_s = 60), 1)

        self.assertIsNone(self.repo.finalize(claimed))
        self.assertEqual(self.di.db.query(ChatMessageBurstDB).count(), 0)

    def test_renew_processing_lease_refreshes_owned_lock_and_rejects_superseded_token(self):
        chat = self.di.chat_config_repo.save(stubs.domain.chat_config(chat_id = None))
        author = self.di.user_repo.save(stubs.domain.user())
        first = self.message_repo.save(stubs.domain.chat_message(
            chat_id = chat.chat_id,
            author_id = author.id,
            message_id = "first",
            ingestion_order = 1,
        ))
        scheduled = self.repo.record_message(first, is_addressed = True, quiet_period_s = 0)
        claimed = self.repo.claim(scheduled, stale_after_s = 60)
        self.assertIsNotNone(claimed)

        older_started_at = claimed.processing_started_at - timedelta(seconds = 50)
        row = self.di.db.query(ChatMessageBurstDB).one()
        row.processing_started_at = older_started_at
        self.di.db.commit()
        stale_token = replace(claimed, processing_started_at = older_started_at)

        renewed = self.repo.renew_processing_lease(stale_token)
        self.assertIsNotNone(renewed)
        self.assertGreater(renewed.processing_started_at, older_started_at)
        self.assertIsNone(self.repo.renew_processing_lease(stale_token))
        self.assertIsNone(self.repo.finalize(renewed))
        self.assertEqual(self.di.db.query(ChatMessageBurstDB).count(), 0)
