from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import and_, case, delete, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from db.model.chat_config import ChatConfigDB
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
        # lock the parent chat row briefly to serialize claim checks across authors in one chat
        self._db.query(ChatConfigDB.chat_id).filter(
            ChatConfigDB.chat_id == scheduled.chat_id,
        ).with_for_update().first()
        database_now = self._db.execute(select(func.now())).scalar_one().replace(tzinfo = None)
        stale_before = database_now - timedelta(seconds = stale_after_s)
        # snapshot the settled addressing flag before clearing it on the row
        is_addressed = self._db.execute(
            select(ChatMessageBurstDB.is_addressed).where(
                ChatMessageBurstDB.chat_id == scheduled.chat_id,
                ChatMessageBurstDB.author_id == scheduled.author_id,
                ChatMessageBurstDB.message_count == scheduled.message_count,
            ),
        ).scalar_one_or_none()
        if is_addressed is None:
            self._db.commit()
            return None
        # unlock expired processing rows from other authors in this chat so they are not stranded
        self._db.execute(
            update(ChatMessageBurstDB).where(
                ChatMessageBurstDB.chat_id == scheduled.chat_id,
                ChatMessageBurstDB.author_id != scheduled.author_id,
                ChatMessageBurstDB.is_processing.is_(True),
                or_(
                    ChatMessageBurstDB.processing_started_at.is_(None),
                    ChatMessageBurstDB.processing_started_at < stale_before,
                ),
            ).values(
                is_processing = False,
                processing_started_at = None,
            ),
        )
        # block claiming while any author in this chat still holds an active lease
        other_burst = aliased(ChatMessageBurstDB)
        active_chat_lock = exists(
            select(1).where(
                other_burst.chat_id == scheduled.chat_id,
                other_burst.is_processing.is_(True),
                other_burst.processing_started_at.isnot(None),
                other_burst.processing_started_at >= stale_before,
            ),
        )
        # claim the burst and reset is_addressed so mid-processing arrivals accumulate fresh
        statement = update(ChatMessageBurstDB).where(
            ChatMessageBurstDB.chat_id == scheduled.chat_id,
            ChatMessageBurstDB.author_id == scheduled.author_id,
            ChatMessageBurstDB.message_count == scheduled.message_count,
            ChatMessageBurstDB.is_addressed.is_(is_addressed),
            ChatMessageBurstDB.process_after <= database_now,
            ~active_chat_lock,
        ).values(
            is_processing = True,
            processing_started_at = database_now,
            is_addressed = False,
        ).returning(
            ChatMessageBurstDB.message_count,
            ChatMessageBurstDB.last_message_sent_at,
            ChatMessageBurstDB.last_message_ingestion_order,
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
            is_addressed = is_addressed,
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
        # coordinate finalization and next-burst selection under the same per-chat row lock
        self._db.query(ChatConfigDB.chat_id).filter(
            ChatConfigDB.chat_id == claimed.chat_id,
        ).with_for_update().first()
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

        if completed is None:
            # newer messages arrived mid-processing; release the lock so this author's follow-up burst can be scheduled
            unlocked = self._db.execute(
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
                ),
            ).one_or_none()
            if unlocked is None:
                self._db.commit()
                return None

        # yield if another worker already holds an active processing lock in this chat
        has_active_processing = self._db.execute(
            select(ChatMessageBurstDB.author_id).where(
                ChatMessageBurstDB.chat_id == claimed.chat_id,
                ChatMessageBurstDB.is_processing.is_(True),
            ).limit(1),
        ).first() is not None
        if has_active_processing:
            self._db.commit()
            return None

        # hand off the earliest pending burst in this chat across any author
        next_burst = self._db.execute(
            select(
                ChatMessageBurstDB.author_id,
                ChatMessageBurstDB.message_count,
                ChatMessageBurstDB.process_after,
            ).where(
                ChatMessageBurstDB.chat_id == claimed.chat_id,
                ChatMessageBurstDB.is_processing.is_(False),
            ).order_by(
                ChatMessageBurstDB.process_after.asc(),
                ChatMessageBurstDB.last_message_sent_at.asc(),
                ChatMessageBurstDB.last_message_ingestion_order.asc(),
            ).limit(1),
        ).first()
        self._db.commit()
        if next_burst is None:
            return None

        return ScheduledChatMessageBurst(
            chat_id = claimed.chat_id,
            author_id = next_burst.author_id,
            message_count = next_burst.message_count,
            wait_seconds = max(0.0, (next_burst.process_after - database_now).total_seconds()),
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
