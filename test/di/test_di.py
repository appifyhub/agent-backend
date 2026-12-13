from dataclasses import replace
from pathlib import Path
from socket import create_connection, socket
from tempfile import TemporaryDirectory
from typing import cast
from unittest import TestCase
from uuid import UUID

from botocore.client import BaseClient
from fakes.fake_attachment_storage import RecordingAttachmentStorage
from google.genai import Client as GoogleSDKClient
from pydantic import SecretStr
from replicate import Replicate as ReplicateSDKClient
from stubs import domain
from util.di_utils import FakeInterceptor, context_local_interceptor, di_for_tests
from xai_sdk import Client as XAISDKClient

from db import sql
from di.di import DI
from di.execution_context import AuthContext, AuthType, InteractionClient, InteractionContext, InteractionTarget, InteractionType
from di.interception import DependencyRequest
from features.chat.attachment.storage.attachment_storage import AttachmentStorage
from features.chat.attachment.storage.local_attachment_storage import LOCAL_ATTACHMENT_STORAGE_ROOT, LocalAttachmentStorage
from features.chat.attachment.storage.s3_attachment_storage import S3AttachmentStorage
from features.chat.attachment.storage.uploadcare_attachment_storage import UploadcareAttachmentStorage
from features.chat.telegram.telegram_domain_mapper import TelegramDomainMapper
from features.web_browsing.web_fetcher import WebFetcher
from util.config import config
from util.error_codes import CHAT_NOT_FOUND, DI_DEPENDENCY_NOT_MET, MALFORMED_CHAT_ID, MALFORMED_USER_ID, USER_NOT_FOUND
from util.errors import InternalError, NotFoundError, ValidationError


class FalseValuedStorage(RecordingAttachmentStorage):

    def __bool__(self) -> bool:
        return False


class DITest(TestCase):

    root: Path
    context: InteractionContext

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.context = InteractionContext(InteractionType.direct, InteractionClient.internal)

    def test_s3_client_uses_configured_credentials_and_path_style_endpoint(self):
        for name, value in {
            "s3_base_url": "http://s3.invalid",
            "s3_region": "eu-central-1",
            "s3_access_key": SecretStr("access"),
            "s3_secret_key": SecretStr("secret"),
        }.items():
            self.addCleanup(setattr, config, name, getattr(config, name))
            setattr(config, name, value)
        self.enterContext(di_for_tests())
        client = cast(BaseClient, DI(context = self.context, interceptor = lambda _: None).s3_client())
        self.addCleanup(client.close)

        self.assertEqual(client.meta.endpoint_url, "http://s3.invalid")
        self.assertEqual(client.meta.region_name, "eu-central-1")
        self.assertEqual(client.meta.config.s3["addressing_style"], "path")
        self.assertEqual(client._request_signer._credentials.access_key, "access")
        self.assertEqual(client._request_signer._credentials.secret_key, "secret")

    def test_uploadcare_client_uses_configured_credentials_and_cdn(self):
        for name, value in {
            "uploadcare_public_key": "public",
            "uploadcare_private_key": SecretStr("private"),
            "uploadcare_cdn_id": "cdn-id",
        }.items():
            self.addCleanup(setattr, config, name, getattr(config, name))
            setattr(config, name, value)
        self.enterContext(di_for_tests())

        client = DI(context = self.context, interceptor = lambda _: None).uploadcare_client()

        self.assertEqual(client.public_key, "public")
        self.assertEqual(client.secret_key, "private")
        self.assertEqual(client.cdn_base, "https://cdn-id.ucarecd.net/")

    def test_without_interceptor_constructs_and_caches_real_dependency(self):
        di = DI(context = self.context)

        self.assertIsInstance(di.telegram_domain_mapper, TelegramDomainMapper)
        self.assertIs(di.telegram_domain_mapper, di.telegram_domain_mapper)

    def test_unhandled_dependency_uses_and_caches_production_construction(self):
        requests: list[DependencyRequest] = []

        def unhandled(request: DependencyRequest) -> None:
            requests.append(request)

        di = DI(context = self.context, interceptor = unhandled)

        self.assertIsInstance(di.telegram_domain_mapper, TelegramDomainMapper)
        self.assertIs(di.telegram_domain_mapper, di.telegram_domain_mapper)
        self.assertEqual(len(requests), 1)

    def test_forward_reference_replacement_is_cached_without_running_original_factory(self):
        storage = RecordingAttachmentStorage(self.root / "replacement")
        requests: list[DependencyRequest] = []

        def create(request: DependencyRequest) -> AttachmentStorage:
            requests.append(request)
            return storage

        interceptor = FakeInterceptor()
        interceptor.register_factory(AttachmentStorage, create)
        di = self.enterContext(di_for_tests(interceptor = interceptor))

        self.assertIs(di.attachment_storage, storage)
        self.assertIs(di.attachment_storage, storage)
        self.assertEqual(len(requests), 1)
        self.assertIs(requests[0].di, di)
        self.assertEqual(storage.ready_calls, 0)

    def test_false_valued_replacement_is_handled(self):
        storage = FalseValuedStorage(self.root)
        interceptor = FakeInterceptor()
        interceptor.register(AttachmentStorage, storage)
        di = self.enterContext(di_for_tests(interceptor = interceptor))

        self.assertIs(di.attachment_storage, storage)
        self.assertIs(di.attachment_storage, storage)

    def test_interceptor_exception_does_not_fall_back(self):
        error = InternalError("replacement failed", DI_DEPENDENCY_NOT_MET)

        def fail(_: DependencyRequest) -> None:
            raise error

        di = self.enterContext(di_for_tests(interceptor = fail))

        with self.assertRaises(InternalError) as raised:
            di.attachment_storage

        self.assertIs(raised.exception, error)

    def test_transient_factory_receives_context_and_bound_arguments_for_each_call(self):
        requests: list[DependencyRequest] = []

        def create(request: DependencyRequest) -> WebFetcher:
            requests.append(request)
            return WebFetcher(di = request.di, **request.arguments)

        interceptor = FakeInterceptor()
        interceptor.register_factory(WebFetcher, create)
        di = self.enterContext(di_for_tests(interceptor = interceptor))

        first = di.web_fetcher("https://first.invalid", {"Accept": "text/plain"})
        second = di.web_fetcher(url = "https://second.invalid", params = {"page": 2})

        self.assertIsNot(first, second)
        self.assertEqual(first.url, "https://first.invalid")
        self.assertEqual(second.url, "https://second.invalid")
        self.assertEqual(len(requests), 2)
        self.assertIs(requests[0].di, di)
        self.assertIs(requests[1].di, di)
        self.assertEqual(requests[0].arguments["headers"], {"Accept": "text/plain"})
        self.assertEqual(requests[1].arguments["params"], {"page": 2})
        self.assertFalse(requests[0].arguments["auto_fetch_html"])

    def test_aliased_types_with_same_short_name_resolve_independently(self):
        di = self.enterContext(di_for_tests())
        google = GoogleSDKClient(api_key = "test-google-key")
        self.addCleanup(google.close)
        x_ai = XAISDKClient(api_key = "test-x-ai-key")
        interceptor = FakeInterceptor()
        interceptor.register(GoogleSDKClient, google)
        interceptor.register(XAISDKClient, x_ai)
        di = DI(context = di.context, db = di.db, interceptor = interceptor)

        self.assertEqual(GoogleSDKClient.__name__, XAISDKClient.__name__)
        self.assertIs(di.base_google_ai_client("unused-google-key"), google)
        self.assertIs(di.base_x_ai_client(domain.configured_tool()), x_ai)

    def test_registration_for_one_client_does_not_handle_another_client_type(self):
        replicate = ReplicateSDKClient(bearer_token = "test-replicate-key")
        interceptor = FakeInterceptor()
        interceptor.register(ReplicateSDKClient, replicate)
        self.enterContext(di_for_tests())
        di = DI(context = self.context, interceptor = interceptor)

        google = di.base_google_ai_client("test-google-key")
        self.addCleanup(google.close)

        self.assertIsInstance(google, GoogleSDKClient)
        self.assertIsNot(google, replicate)

    def test_context_operations_are_not_intercepted(self):
        def fail(_: DependencyRequest) -> None:
            raise InternalError("context was intercepted", DI_DEPENDENCY_NOT_MET)

        di = DI(context = self.context, interceptor = fail)
        user = domain.user()
        chat = domain.chat_config()

        scoped = di.with_context(initiator = user).with_target(chat = chat)

        self.assertIs(scoped.context.initiator, user)
        self.assertIsNone(scoped.context.origin)
        self.assertIs(scoped.target.chat, chat)

    def test_with_session_rebuilds_services_and_repositories_and_retains_shared_storage(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user())
        service = di.chat_attachment_service
        storage = di.attachment_storage

        with di.new_session() as session:
            child = di.with_session(session)

            self.assertIs(child.db, session)
            self.assertIsNot(child.user_repo, di.user_repo)
            self.assertIsNot(child.chat_attachment_service, service)
            self.assertEqual(child.user_repo.get(user.id).id, user.id)
            self.assertIs(child.attachment_storage, storage)

    def test_with_session_rejects_none_instead_of_detaching(self):
        di = self.enterContext(di_for_tests())
        with self.assertRaises(InternalError) as raised:
            di.with_session(None)
        self.assertEqual(raised.exception.error_code, DI_DEPENDENCY_NOT_MET)

    def test_session_handoff_preserves_membership_snapshot_until_refresh(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user())
        chat = di.chat_config_repo.save(domain.chat_config())
        scoped = di.with_context(initiator = user, origin = chat).with_target(chat = chat)
        detached = scoped.without_session()
        membership = di.chat_membership_repo.save(domain.chat_membership(user_id = user.id, chat_id = chat.chat_id))

        with detached.new_session() as db:
            worker = detached.with_session(db)
            self.assertFalse(db.in_transaction())
            self.assertIsNone(worker.context.membership)
            self.assertEqual(worker.refreshed().context.membership, membership)

        self.assertIs(scoped.db, di.db)
        self.assertIsNone(scoped.context.membership)

    def test_detached_worker_keeps_verified_identity_and_membership_until_explicit_refresh(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user())
        chat = di.chat_config_repo.save(domain.chat_config())
        membership = di.chat_membership_repo.save(domain.chat_membership(is_admin = True))
        auth = AuthContext(kind = AuthType.telegram_secret)
        scope = DI(
            context = InteractionContext(InteractionType.chat, InteractionClient.telegram, auth = auth),
            db = di.db,
            initiator_id = user.id,
            origin_chat_id = chat.chat_id,
            target = InteractionTarget(chat = chat),
        )
        detached = scope.without_session()
        di.chat_membership_repo.delete(user.id, chat.chat_id)

        with di_for_tests() as unrelated, detached.new_session() as db:
            worker = detached.with_session(db)
            self.assertFalse(db.in_transaction())
            self.assertIs(worker.attachment_storage, di.attachment_storage)
            self.assertIsNot(worker.attachment_storage, unrelated.attachment_storage)
            self.assertEqual(worker.context.membership, membership)
            self.assertIs(worker.target.chat, chat)
            refreshed = worker.refreshed()
            self.assertIsNone(refreshed.context.membership)
            self.assertIs(refreshed.context.auth, auth)
            self.assertEqual(refreshed.context.initiator.id, user.id)
            self.assertIs(refreshed.context.origin, refreshed.target.chat)

        self.assertEqual(scope.context.membership, membership)
        self.assertEqual(detached.context.membership, membership)

    def test_changing_initiator_preserves_parent_context(self):
        first = domain.user()
        second = domain.user(
            id = UUID("22222222-2222-4222-8222-a22222222222"),
            telegram_user_id = 2,
            whatsapp_user_id = "second-user",
            connect_key = "SECOND-USER",
        )
        di = self.enterContext(di_for_tests())
        first = di.user_repo.save(first)
        di.user_repo.save(second)

        parent = di.with_context(initiator = first)
        child = parent.with_context(initiator = second.id)

        self.assertEqual(child.context.initiator.id, second.id)
        self.assertIs(parent.context.initiator, first)

    def test_constructor_prefers_context_objects_and_resolves_missing_bindings_from_ids(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user())
        chat = di.chat_config_repo.save(domain.chat_config())
        unknown_id = UUID(int = 1).hex

        with_user = DI(
            db = di.db,
            context = InteractionContext(InteractionType.chat, InteractionClient.telegram, initiator = user),
            initiator_id = unknown_id, origin_chat_id = chat.chat_id.hex,
        )
        self.assertIs(with_user.context.initiator, user)
        self.assertEqual(with_user.context.origin.chat_id, chat.chat_id)

        with_chat = DI(
            db = di.db,
            context = InteractionContext(InteractionType.chat, InteractionClient.telegram, origin = chat),
            initiator_id = user.id.hex, origin_chat_id = unknown_id,
        )
        self.assertIs(with_chat.context.origin, chat)
        self.assertEqual(with_chat.context.initiator.id, user.id)

    def test_constructor_resolves_four_distinct_bindings_and_uses_only_origin_membership(self):
        di = self.enterContext(di_for_tests())
        alice = di.user_repo.save(domain.user())
        bob = di.user_repo.save(domain.user(
            id = UUID("22222222-2222-4222-8222-a22222222222"), telegram_user_id = 2, telegram_chat_id = "2", telegram_username = "bob",  # ruff: ignore[line-too-long]
            whatsapp_user_id = "bob", whatsapp_phone_number = None, connect_key = "SECOND-USER",
        ))
        origin = di.chat_config_repo.save(domain.chat_config())
        destination = di.chat_config_repo.save(
            domain.chat_config(chat_id = UUID("33333333-3333-4333-8333-b33333333333"), external_id = "destination"),
        )
        member = di.chat_membership_repo.save(domain.chat_membership())
        admin = di.chat_membership_repo.save(domain.chat_membership(user_id = bob.id, chat_id = destination.chat_id, is_admin = True))  # ruff: ignore[line-too-long]
        auth = AuthContext(kind = AuthType.web_jwt, user_id = alice.id)
        context = InteractionContext(InteractionType.chat, InteractionClient.web, auth = auth, membership = admin)

        scoped = DI(
            context = context, db = di.db,
            initiator_id = alice.id.hex, origin_chat_id = origin.chat_id,
            target_user_id = bob.id, target_chat_id = destination.chat_id.hex,
        )

        self.assertEqual(scoped.context, replace(context, initiator = alice, origin = origin, membership = member))
        self.assertEqual(scoped.target, InteractionTarget(user = bob, chat = destination))
        self.assertIs(context.membership, admin)
        self.assertIsNone(scoped.with_context(initiator = bob.id).context.membership)
        self.assertEqual(scoped.with_context(initiator = bob.id, origin = destination.chat_id).context.membership, admin)
        self.assertEqual(scoped.context.membership, member)

    def test_constructor_does_not_complete_an_invocation_from_auth_or_target(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user())
        chat = di.chat_config_repo.save(domain.chat_config())
        membership = di.chat_membership_repo.save(domain.chat_membership(is_admin = True))
        auth = AuthContext(kind = AuthType.cli_jwt, user_id = user.id, cli_generation = 3, cli_hostname = "build")
        context = InteractionContext(InteractionType.direct, InteractionClient.cli, membership = membership, auth = auth)

        by_chat = DI(
            context = context, db = di.db, initiator_id = user.id,
            target = InteractionTarget(user = user), target_chat_id = chat.chat_id,
        )
        self.assertEqual(by_chat.context, replace(context, initiator = user, membership = None))
        self.assertIs(by_chat.target.user, user)
        self.assertEqual(by_chat.target.chat, chat)

        by_user = DI(
            context = context, db = di.db, origin_chat_id = chat.chat_id.hex,
            target = InteractionTarget(chat = chat), target_user_id = user.id.hex,
        )
        self.assertEqual(by_user.context, replace(context, origin = chat, membership = None))
        self.assertIs(by_user.target.chat, chat)
        self.assertEqual(by_user.target.user, user)

    def test_constructor_can_bind_supplied_snapshots_without_a_session_before_chat_is_saved(self):
        user = domain.user()
        origin = domain.chat_config(chat_id = None)
        destination = domain.chat_config()
        context = InteractionContext(InteractionType.chat, InteractionClient.telegram, initiator = user, origin = origin)

        scoped = DI(
            context = context, initiator_id = "ignored", origin_chat_id = "ignored",
            target = InteractionTarget(user = user, chat = destination),
        )

        self.assertIs(scoped.context.initiator, user)
        self.assertIs(scoped.context.origin, origin)
        self.assertIsNone(scoped.context.membership)
        self.assertIs(scoped.with_target(user = user.id, chat = destination.chat_id).target.chat, destination)
        self.assertIs(scoped.without_context().with_context(initiator = user.id).context.initiator, user)
        with self.assertRaises(InternalError) as raised:
            scoped.refreshed()
        self.assertEqual(raised.exception.error_code, DI_DEPENDENCY_NOT_MET)

    def test_constructor_rejects_malformed_ids_in_each_role_before_use(self):
        di = self.enterContext(di_for_tests())
        for field, code in (
            ("initiator_id", MALFORMED_USER_ID),
            ("origin_chat_id", MALFORMED_CHAT_ID),
            ("target_user_id", MALFORMED_USER_ID),
            ("target_chat_id", MALFORMED_CHAT_ID),
        ):
            with self.subTest(field = field):
                with self.assertRaises(ValidationError) as raised:
                    DI(context = di.context, db = di.db, **{field: "bad-id"})
                self.assertEqual(raised.exception.error_code, code)

    def test_scope_derivation_distinguishes_omission_from_clearing_and_isolates_siblings(self):
        test_di = self.enterContext(di_for_tests())
        alice = test_di.user_repo.save(domain.user())
        bob = domain.user(id = UUID(int = 2))
        chat = test_di.chat_config_repo.save(domain.chat_config())
        auth = AuthContext(kind = AuthType.cli_jwt, user_id = alice.id, cli_generation = 2)
        parent = DI(
            db = test_di.db,
            context = InteractionContext(InteractionType.direct, InteractionClient.cli, initiator = alice, auth = auth),
            target = InteractionTarget(user = alice, chat = chat),
        )

        for_bob = parent.with_target(user = bob)
        without_chat = parent.with_target(chat = None)
        cleared_context = for_bob.without_context()
        cleared_target = parent.without_target()

        self.assertIs(for_bob.target.user, bob)
        self.assertIs(for_bob.target.chat, chat)
        self.assertIs(without_chat.target.user, alice)
        self.assertIsNone(without_chat.target.chat)
        self.assertIs(parent.target.user, alice)
        self.assertIs(parent.target.chat, chat)
        self.assertIs(for_bob.context.initiator, alice)
        self.assertIsNone(cleared_context.context.initiator)
        self.assertEqual(cleared_context.context.mode, InteractionType.direct)
        self.assertEqual(cleared_context.context.client, InteractionClient.cli)
        self.assertIs(cleared_context.context.auth, auth)
        self.assertIs(cleared_context.target, for_bob.target)
        self.assertEqual(cleared_target.target, test_di.target)
        self.assertIsNone(cleared_target.target.user)
        self.assertIsNone(cleared_target.target.chat)
        self.assertIs(cleared_target.context, parent.context)

    def test_scope_lookup_fails_eagerly_without_opening_a_session(self):
        self.enterContext(di_for_tests())
        user = domain.user()
        chat = domain.chat_config()
        di = DI(context = InteractionContext(InteractionType.chat, InteractionClient.telegram))

        for bind in (
            lambda: DI(context = di.context, initiator_id = user.id),
            lambda: DI(context = di.context, origin_chat_id = chat.chat_id),
            lambda: DI(context = di.context, target_user_id = user.id),
            lambda: DI(context = di.context, target_chat_id = chat.chat_id),
            lambda: di.with_context(initiator = user.id),
            lambda: di.with_target(chat = chat.chat_id),
            lambda: di.with_context(initiator = user, origin = chat),
            lambda: DI(context = InteractionContext(InteractionType.chat, InteractionClient.telegram, initiator = user, origin = chat)),  # ruff: ignore[line-too-long]
        ):
            with self.assertRaisesRegex(InternalError, "Database session not provided") as raised:
                bind()
            self.assertEqual(raised.exception.error_code, DI_DEPENDENCY_NOT_MET)

        with di.new_session() as db:
            session_di = di.with_session(db)
            for bind, error in (
                (lambda: session_di.with_context(initiator = user.id), USER_NOT_FOUND),
                (lambda: session_di.with_target(chat = chat.chat_id), CHAT_NOT_FOUND),
                (lambda: DI(db = db, context = di.context, initiator_id = user.id.hex), USER_NOT_FOUND),
                (lambda: DI(db = db, context = di.context, origin_chat_id = chat.chat_id.hex), CHAT_NOT_FOUND),
                (lambda: DI(db = db, context = di.context, target_user_id = user.id), USER_NOT_FOUND),
                (lambda: DI(db = db, context = di.context, target_chat_id = chat.chat_id), CHAT_NOT_FOUND),
            ):
                with self.assertRaises(NotFoundError) as raised:
                    bind()
                self.assertEqual(raised.exception.error_code, error)

            session_di.user_repo.save(user)
            session_di.chat_config_repo.save(chat)
            resolved = session_di.with_context(initiator = user.id, origin = chat.chat_id).with_target(chat = chat.chat_id)
            self.assertEqual(resolved.context.initiator.id, user.id)
            self.assertEqual(resolved.context.origin.chat_id, chat.chat_id)
            with di.new_session() as next_db:
                rebound = resolved.with_session(next_db)
                self.assertIs(rebound.db, next_db)
                self.assertIs(rebound.context, resolved.context)
                self.assertIs(rebound.target, resolved.target)
            self.assertIs(resolved.db, db)
            self.assertIsNone(di.context.initiator)
            self.assertIsNone(di.context.origin)
            with self.assertRaisesRegex(InternalError, "Database session not provided"):
                _ = di.db

    def test_membership_is_bound_eagerly_and_reused_until_pair_changes_or_refreshes(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user())
        origin = di.chat_config_repo.save(domain.chat_config())
        other_chat = di.chat_config_repo.save(
            domain.chat_config(chat_id = UUID("22222222-2222-4222-8222-c22222222222"), external_id = "other-chat"),
        )
        other_user = domain.user(id = UUID(int = 3))
        scope = di.with_context(initiator = user, origin = origin)

        self.assertIsNone(di.chat_membership_repo.get(user.id, origin.chat_id))
        membership = di.chat_membership_repo.save(domain.chat_membership(user_id = user.id, chat_id = origin.chat_id))
        self.assertIsNone(scope.context.membership)
        self.assertIsNone(scope.with_target(chat = other_chat).context.membership)

        refreshed = scope.refreshed()
        self.assertEqual(refreshed.context.membership, membership)
        moved = refreshed.with_context(origin = other_chat)
        self.assertIsNone(moved.context.membership)
        self.assertEqual(moved.with_context(origin = origin).context.membership, membership)
        self.assertIsNone(refreshed.with_context(initiator = other_user).context.membership)
        self.assertEqual(refreshed.context.membership, membership)
        self.assertIs(refreshed.with_target().context, refreshed.context)

        from_constructor = DI(db = di.db, context = scope.context)
        di.chat_membership_repo.delete(user.id, origin.chat_id)
        self.assertEqual(from_constructor.context.membership, membership)
        self.assertIsNone(from_constructor.refreshed().context.membership)
        self.assertIsNone(DI(context = from_constructor.context, db = di.db).context.membership)
        cleared = from_constructor.without_context()
        self.assertIsNone(cleared.context.origin)
        self.assertIsNone(cleared.context.membership)

    def test_refresh_reuses_resulting_identity_across_context_and_target(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user())
        chat = di.chat_config_repo.save(domain.chat_config())
        scope = di.with_context(initiator = user, origin = chat).with_target(user = user.id, chat = chat.chat_id)
        self.assertIs(scope.context.initiator, scope.target.user)
        self.assertIs(scope.context.origin, scope.target.chat)

        di.user_repo.save(domain.user(id = user.id, full_name = "Saved update"))
        di.chat_config_repo.save(domain.chat_config(chat_id = chat.chat_id, title = "Saved title"))
        di.chat_membership_repo.save(domain.chat_membership(user_id = user.id, chat_id = chat.chat_id, is_admin = True))
        refreshed = scope.refreshed()

        self.assertIs(refreshed.context.initiator, refreshed.target.user)
        self.assertIs(refreshed.context.origin, refreshed.target.chat)
        self.assertEqual(refreshed.context.initiator.id, user.id)
        self.assertEqual(refreshed.context.origin.chat_id, chat.chat_id)
        self.assertEqual(refreshed.target.user.full_name, "Saved update")
        self.assertEqual(refreshed.target.chat.title, "Saved title")
        self.assertTrue(refreshed.context.membership.is_admin)
        self.assertIs(scope.target.user, user)
        self.assertIs(scope.target.chat, chat)
        self.assertIsNone(scope.context.membership)

        replaced = scope.with_target(user = domain.user(id = UUID(int = 2)))
        self.assertEqual(
            replaced.with_target(user = user.id).refreshed().target.user.full_name,
            "Saved update",
        )

    def test_refresh_rejects_a_deleted_target_but_retargeting_does_not_reload_it(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user())
        chat = di.chat_config_repo.save(domain.chat_config())
        scope = DI(context = di.context, db = di.db, initiator_id = user.id, target_chat_id = chat.chat_id)
        di.chat_config_repo.delete(chat.chat_id)

        with self.assertRaises(NotFoundError) as raised:
            scope.refreshed()
        self.assertEqual(raised.exception.error_code, CHAT_NOT_FOUND)

        replacement = di.chat_config_repo.save(
            domain.chat_config(chat_id = UUID("44444444-4444-4444-8444-b44444444444"), external_id = "new-chat"),
        )
        moved = scope.with_target(chat = replacement.chat_id).refreshed()
        self.assertEqual(moved.target.chat, replacement)
        self.assertEqual(moved.context.initiator, user)
        self.assertEqual(scope.target.chat, chat)

    def test_derivation_preserves_uncommitted_writes_unless_release_is_requested(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user(), commit = False)
        derived = di.with_target(user = user.id)
        updated = domain.user(id = user.id, full_name = "Committed update")
        derived.user_repo.save(updated)

        with di.new_session() as db:
            self.assertEqual(di.with_session(db).user_repo.get(user.id).full_name, updated.full_name)

        pending = domain.user(id = user.id, full_name = "Uncommitted update")
        di.user_repo.save(pending, commit = False)
        released = derived.with_target(user = user.id).refreshed()
        released.release_context()

        self.assertEqual(released.target.user.full_name, pending.full_name)
        self.assertFalse(di.db.in_transaction())
        self.assertIs(released.db, di.db)
        self.assertEqual(released.user_repo.get(user.id).full_name, updated.full_name)
        released.user_repo.save(pending, commit = False)
        released.release_context()
        self.assertEqual(released.user_repo.get(user.id).full_name, updated.full_name)

    def test_replacement_factory_receives_derived_scope(self):
        requests: list[DependencyRequest] = []

        def create(request: DependencyRequest) -> TelegramDomainMapper:
            requests.append(request)
            return TelegramDomainMapper()

        interceptor = FakeInterceptor()
        interceptor.register_factory(TelegramDomainMapper, create)
        di = self.enterContext(di_for_tests(interceptor = interceptor))
        parent_mapper = di.telegram_domain_mapper
        child = di.without_session()

        self.assertIsNot(child.telegram_domain_mapper, parent_mapper)
        self.assertEqual([request.di for request in requests], [di, child])

    def test_local_storage_factory_preserves_default_root(self):
        storage = DI(context = self.context).local_attachment_storage()

        self.assertTrue(storage.owns_uri(f"file://{LOCAL_ATTACHMENT_STORAGE_ROOT}/attachment.txt"))

    def test_local_storage_factory_honors_explicit_root_in_production_and_test_di(self):
        test_di = self.enterContext(di_for_tests())
        attachment = domain.chat_attachment()

        for name, di in (("production", DI(context = self.context)), ("test", test_di)):
            with self.subTest(di = name):
                root = self.root / name
                storage = di.local_attachment_storage(root = root)
                locator = storage.put(attachment, b"custom root")

                self.assertEqual(locator, f"file://{root}/{attachment.uri}")
                self.assertEqual((root / attachment.uri).read_bytes(), b"custom root")

    def test_environments_do_not_share_database_or_storage(self):
        with di_for_tests() as first:
            user = first.user_repo.save(domain.user())
            attachment = domain.chat_attachment()
            locator = first.attachment_storage.put(attachment, b"first only")

            with di_for_tests() as second:
                self.assertIsNone(second.user_repo.get(user.id))
                with self.assertRaises(FileNotFoundError):
                    DI(context = self.context).attachment_storage.open(attachment)

            with DI(context = self.context).attachment_storage.open(attachment) as stream:
                self.assertEqual(stream.read(), b"first only")

        self.assertFalse(Path(locator.removeprefix("file://")).exists())

    def test_helper_leaves_production_database_globals_unchanged(self):
        before = {name: getattr(sql, name, None) for name in ("engine", "LocalSession")}

        with di_for_tests() as di:
            di.user_repo.save(domain.user())

        for name, value in before.items():
            self.assertIs(getattr(sql, name, None), value)

    def test_di_environments_preserve_test_configuration(self):
        self.addCleanup(setattr, config, "user_agent", config.user_agent)
        config.user_agent = "test setting before DI"
        with di_for_tests():
            self.assertEqual(config.user_agent, "test setting before DI")
            with di_for_tests():
                self.assertEqual(config.user_agent, "test setting before DI")
                config.user_agent = "updated test setting"
            self.assertEqual(config.user_agent, "updated test setting")

        self.assertEqual(config.user_agent, "updated test setting")

    def test_network_guard_blocks_connections_and_name_resolution_and_is_restored(self):
        connect = socket.connect

        with di_for_tests():
            with socket() as connection:
                with self.assertRaisesRegex(InternalError, "Live network access is disabled"):
                    connection.connect(("127.0.0.1", 9))
            with self.assertRaisesRegex(InternalError, "Live network access is disabled"):
                create_connection(("must-not-resolve.invalid", 443))

        self.assertIs(socket.connect, connect)

    def test_failure_cleans_up_storage_and_database_without_resetting_configuration(self):
        self.addCleanup(setattr, config, "user_agent", config.user_agent)
        enclosing_interceptor = context_local_interceptor.get()
        original_init = DI.__init__
        database_path: Path | None = None
        storage_path: Path | None = None

        with self.assertRaisesRegex(InternalError, "consumer failed"):
            with di_for_tests() as di:
                database_path = Path(di.db.get_bind().engine.url.database)
                locator = di.attachment_storage.put(domain.chat_attachment(), b"temporary")
                storage_path = Path(locator.removeprefix("file://"))
                config.user_agent = "temporary setting"
                raise InternalError("consumer failed", DI_DEPENDENCY_NOT_MET)

        self.assertIsNotNone(database_path)
        self.assertIsNotNone(storage_path)
        self.assertFalse(database_path.exists())
        self.assertFalse(storage_path.exists())
        self.assertEqual(config.user_agent, "temporary setting")
        self.assertIs(context_local_interceptor.get(), enclosing_interceptor)
        self.assertIs(DI.__init__, original_init)


class DIAttachmentStorageTest(TestCase):

    di: DI
    storages: dict[str, RecordingAttachmentStorage]

    def setUp(self):
        for name in (
            "s3_base_url", "s3_access_key", "s3_secret_key",
            "uploadcare_public_key", "uploadcare_private_key", "uploadcare_cdn_id",
        ):
            self.addCleanup(setattr, config, name, getattr(config, name))
        root = Path(self.enterContext(TemporaryDirectory()))
        self.storages = {
            "s3": RecordingAttachmentStorage(root / "s3"),
            "uploadcare": RecordingAttachmentStorage(root / "uploadcare"),
            "local": RecordingAttachmentStorage(root / "local"),
        }
        interceptor = FakeInterceptor()
        interceptor.register_factory(AttachmentStorage, lambda request: request.factory(request.di))
        interceptor.register(S3AttachmentStorage, self.storages["s3"])
        interceptor.register(UploadcareAttachmentStorage, self.storages["uploadcare"])
        interceptor.register(LocalAttachmentStorage, self.storages["local"])
        self.di = self.enterContext(di_for_tests(interceptor = interceptor))

    def test_selects_s3_when_full_s3_config_present(self):
        self.__configure(s3 = True, uploadcare = True)
        self.__assert_selected("s3")

    def test_selects_uploadcare_when_s3_incomplete_but_uploadcare_full(self):
        self.__configure(s3 = False, uploadcare = True)
        self.__assert_selected("uploadcare")

    def test_falls_back_to_local_when_s3_only_has_base_url(self):
        self.__configure(s3 = False, uploadcare = False)
        config.s3_base_url = "http://s3.invalid"
        self.__assert_selected("local")

    def test_falls_back_to_local_when_uploadcare_config_partial(self):
        self.__configure(s3 = False, uploadcare = False)
        config.uploadcare_public_key = "public-only"
        self.__assert_selected("local")

    def test_falls_back_to_local_when_nothing_configured(self):
        self.__configure(s3 = False, uploadcare = False)
        self.__assert_selected("local")

    def __assert_selected(self, expected: str) -> None:
        self.assertIs(self.di.attachment_storage, self.storages[expected])
        self.assertIs(self.di.attachment_storage, self.storages[expected])
        for name, storage in self.storages.items():
            self.assertEqual(storage.ready_calls, 1 if name == expected else 0)

    def __configure(self, s3: bool, uploadcare: bool) -> None:
        config.s3_base_url = "http://s3.invalid" if s3 else ""
        config.s3_access_key = SecretStr("access" if s3 else "")
        config.s3_secret_key = SecretStr("secret" if s3 else "")
        config.uploadcare_public_key = "public" if uploadcare else ""
        config.uploadcare_private_key = SecretStr("private" if uploadcare else "")
        config.uploadcare_cdn_id = "cdn-id" if uploadcare else ""
