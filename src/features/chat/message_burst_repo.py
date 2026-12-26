from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import and_, case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from db.model.chat_message_burst import ChatMessageBurstDB
from features.chat.message.chat_message import ChatMessage
from features.chat.message_burst import ClaimedChatMessageBurst, ScheduledChatMessageBurst
from util.error_codes import UNEXPECTED_ERROR
from util.errors import InternalError


class ChatMessageBurstRepository:

    _db: Session

    def __init__(self, db_session: Session):
        self._db = db_session

    def record_message(
        self,
        message: ChatMessage,
        is_addressed: bool,
        quiet_period_s: float,
    ) -> ScheduledChatMessageBurst:
        if message.author_id is None or message.ingestion_order is None:
            raise InternalError("Stored burst messages require an author and ingestion order", UNEXPECTED_ERROR)

        # use the DB clock so process_after stays consistent across replicas and timezones
        database_now = self._db.execute(select(func.now())).scalar_one().replace(tzinfo = None)
        process_after = database_now + timedelta(seconds = quiet_period_s)
        insert_statement = insert(ChatMessageBurstDB).values(
            chat_id = message.chat_id,
            author_id = message.author_id,
            message_count = 1,
            process_after = process_after,
            last_message_sent_at = message.sent_at,
            last_message_ingestion_order = message.ingestion_order,
            is_addressed = is_addressed,
            is_processing = False,
            processing_started_at = None,
        )
        excluded = insert_statement.excluded
        # keep the newest message metadata even if webhook deliveries arrive out of order
        last_message_is_newer = or_(
            excluded.last_message_sent_at > ChatMessageBurstDB.last_message_sent_at,
            and_(
                excluded.last_message_sent_at == ChatMessageBurstDB.last_message_sent_at,
                excluded.last_message_ingestion_order > ChatMessageBurstDB.last_message_ingestion_order,
            ),
        )
        # upsert without touching is_processing/processing_started_at so retries cannot reset a stuck lock
        statement = insert_statement.on_conflict_do_update(
            index_elements = [ChatMessageBurstDB.chat_id, ChatMessageBurstDB.author_id],
            set_ = {
                "message_count": ChatMessageBurstDB.message_count + 1,
                "process_after": excluded.process_after,
                "last_message_sent_at": case(
                    (last_message_is_newer, excluded.last_message_sent_at),
                    else_ = ChatMessageBurstDB.last_message_sent_at,
                ),
                "last_message_ingestion_order": case(
                    (last_message_is_newer, excluded.last_message_ingestion_order),
                    else_ = ChatMessageBurstDB.last_message_ingestion_order,
                ),
                "is_addressed": or_(
                    ChatMessageBurstDB.is_addressed,
                    excluded.is_addressed,
                ),
            },
        ).returning(
            ChatMessageBurstDB.chat_id,
            ChatMessageBurstDB.author_id,
            ChatMessageBurstDB.message_count,
        )
        row = self._db.execute(statement).one()
        self._db.commit()
        return ScheduledChatMessageBurst(
            chat_id = row.chat_id,
            author_id = row.author_id,
            message_count = row.message_count,
            wait_seconds = quiet_period_s,
        )

    def claim(self, scheduled: ScheduledChatMessageBurst, stale_after_s: float) -> ClaimedChatMessageBurst | None:
        database_now = self._db.execute(select(func.now())).scalar_one().replace(tzinfo = None)
        stale_before = database_now - timedelta(seconds = stale_after_s)
        # claim only if quiet period elapsed, no newer message arrived, and lock is free or expired
        statement = update(ChatMessageBurstDB).where(
            ChatMessageBurstDB.chat_id == scheduled.chat_id,
            ChatMessageBurstDB.author_id == scheduled.author_id,
            ChatMessageBurstDB.message_count == scheduled.message_count,
            ChatMessageBurstDB.process_after <= database_now,
            or_(
                ChatMessageBurstDB.is_processing.is_(False),
                ChatMessageBurstDB.processing_started_at.is_(None),
                ChatMessageBurstDB.processing_started_at < stale_before,
            ),
        ).values(
            is_processing = True,
            processing_started_at = database_now,
        ).returning(
            ChatMessageBurstDB.message_count,
            ChatMessageBurstDB.last_message_sent_at,
            ChatMessageBurstDB.last_message_ingestion_order,
            ChatMessageBurstDB.is_addressed,
            ChatMessageBurstDB.processing_started_at,
        )
        row = self._db.execute(statement).one_or_none()
        self._db.commit()
        if row is None:
            return None
        return ClaimedChatMessageBurst(
            chat_id = scheduled.chat_id,
            author_id = scheduled.author_id,
            message_count = row.message_count,
            last_message_sent_at = row.last_message_sent_at,
            last_message_ingestion_order = row.last_message_ingestion_order,
            is_addressed = row.is_addressed,
            processing_started_at = row.processing_started_at,
        )

    def renew_processing_lease(self, claimed: ClaimedChatMessageBurst) -> ClaimedChatMessageBurst | None:
        # refresh the lease timestamp only if this worker still owns the active lock
        database_now = self._db.execute(select(func.now())).scalar_one().replace(tzinfo = None)
        renewed_at = self._db.execute(
            update(ChatMessageBurstDB).where(
                ChatMessageBurstDB.chat_id == claimed.chat_id,
                ChatMessageBurstDB.author_id == claimed.author_id,
                ChatMessageBurstDB.is_processing.is_(True),
                ChatMessageBurstDB.processing_started_at == claimed.processing_started_at,
            ).values(
                processing_started_at = database_now,
            ).returning(
                ChatMessageBurstDB.processing_started_at,
            ),
        ).scalar_one_or_none()
        self._db.commit()
        if renewed_at is None:
            return None
        return replace(claimed, processing_started_at = renewed_at)

    def finalize(self, claimed: ClaimedChatMessageBurst) -> ScheduledChatMessageBurst | None:
        database_now = self._db.execute(select(func.now())).scalar_one().replace(tzinfo = None)
        # fence all writes on our lease timestamp so a superseded worker cannot touch a newer claim
        ownership_match = ChatMessageBurstDB.processing_started_at == claimed.processing_started_at
        # delete the burst if no newer messages arrived while processing (or if cleanup already unlocked it)
        completed = self._db.execute(
            delete(ChatMessageBurstDB).where(
                ChatMessageBurstDB.chat_id == claimed.chat_id,
                ChatMessageBurstDB.author_id == claimed.author_id,
                ChatMessageBurstDB.message_count == claimed.message_count,
                ChatMessageBurstDB.last_message_ingestion_order == claimed.last_message_ingestion_order,
                or_(
                    and_(
                        ChatMessageBurstDB.is_processing.is_(True),
                        ownership_match,
                    ),
                    ChatMessageBurstDB.is_processing.is_(False),
                ),
            ).returning(ChatMessageBurstDB.message_count),
        ).one_or_none()

        if completed is not None:
            self._db.commit()
            return None

        # newer messages arrived mid-processing; release the lock and reschedule the follow-up burst
        queued = self._db.execute(
            update(ChatMessageBurstDB).where(
                ChatMessageBurstDB.chat_id == claimed.chat_id,
                ChatMessageBurstDB.author_id == claimed.author_id,
                ChatMessageBurstDB.is_processing.is_(True),
                ownership_match,
            ).values(
                is_processing = False,
                processing_started_at = None,
            ).returning(
                ChatMessageBurstDB.message_count,
                ChatMessageBurstDB.process_after,
            ),
        ).one_or_none()

        self._db.commit()
        if queued is None:
            return None

        return ScheduledChatMessageBurst(
            chat_id = claimed.chat_id,
            author_id = claimed.author_id,
            message_count = queued.message_count,
            wait_seconds = max(
                0.0,
                (queued.process_after - database_now).total_seconds(),
            ),
        )

    def delete_older_than(self, cutoff: datetime) -> int:
        deleted_count = self._db.query(ChatMessageBurstDB).filter(
            ChatMessageBurstDB.process_after < cutoff,
        ).delete(synchronize_session = False)
        self._db.commit()
        return deleted_count

    def reset_stuck_processing(self, stale_after_s: float) -> int:
        database_now = self._db.execute(select(func.now())).scalar_one().replace(tzinfo = None)
        cutoff = database_now - timedelta(seconds = stale_after_s)
        # unlock rows whose lease expired or never recorded a start timestamp
        reset_count = self._db.query(ChatMessageBurstDB).filter(
            ChatMessageBurstDB.is_processing.is_(True),
            or_(
                ChatMessageBurstDB.processing_started_at.is_(None),
                ChatMessageBurstDB.processing_started_at < cutoff,
            ),
        ).update(
            {
                "is_processing": False,
                "processing_started_at": None,
            },
            synchronize_session = False,
        )
        self._db.commit()
        return reset_count
