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
from util.error_codes import CHAT_NOT_FOUND, DI_DEPENDENCY_NOT_MET, USER_NOT_FOUND
from util.errors import InternalError, NotFoundError


class FalseValuedStorage(RecordingAttachmentStorage):

    def __bool__(self) -> bool:
        return False


class DITest(TestCase):

    root: Path

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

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
        client = cast(BaseClient, DI(interceptor = lambda _: None).s3_client())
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

        client = DI(interceptor = lambda _: None).uploadcare_client()

        self.assertEqual(client.public_key, "public")
        self.assertEqual(client.secret_key, "private")
        self.assertEqual(client.cdn_base, "https://cdn-id.ucarecd.net/")

    def test_without_interceptor_constructs_and_caches_real_dependency(self):
        di = DI()

        self.assertIsInstance(di.telegram_domain_mapper, TelegramDomainMapper)
        self.assertIs(di.telegram_domain_mapper, di.telegram_domain_mapper)

    def test_unhandled_dependency_uses_and_caches_production_construction(self):
        requests: list[DependencyRequest] = []

        def unhandled(request: DependencyRequest) -> None:
            requests.append(request)

        di = DI(interceptor = unhandled)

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
        di = DI(db = di.db, interceptor = interceptor)

        self.assertEqual(GoogleSDKClient.__name__, XAISDKClient.__name__)
        self.assertIs(di.base_google_ai_client("unused-google-key"), google)
        self.assertIs(di.base_x_ai_client(domain.configured_tool()), x_ai)

    def test_registration_for_one_client_does_not_handle_another_client_type(self):
        replicate = ReplicateSDKClient(bearer_token = "test-replicate-key")
        interceptor = FakeInterceptor()
        interceptor.register(ReplicateSDKClient, replicate)
        self.enterContext(di_for_tests())
        di = DI(interceptor = interceptor)

        google = di.base_google_ai_client("test-google-key")
        self.addCleanup(google.close)

        self.assertIsInstance(google, GoogleSDKClient)
        self.assertIsNot(google, replicate)

    def test_context_operations_are_not_intercepted(self):
        def fail(_: DependencyRequest) -> None:
            raise InternalError("context was intercepted", DI_DEPENDENCY_NOT_MET)

        di = DI(interceptor = fail)
        user = domain.user()
        chat = domain.chat_config()

        self.assertIsNone(di.invoker_chat)
        di.inject_invoker(user)
        di.inject_invoker_chat(chat)

        self.assertIs(di.invoker, user)
        self.assertIs(di.require_invoker_chat(), chat)
        self.assertEqual(di.invoker_id, user.id.hex)
        self.assertEqual(di.require_invoker_chat_type(), chat.chat_type)

    def test_clone_rebuilds_services_and_repositories_and_retains_shared_storage(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user())
        service = di.chat_attachment_service
        storage = di.attachment_storage

        with di.new_session() as session:
            clone = di.clone(db = session, invoker_id = user.id.hex)

            self.assertIs(clone.db, session)
            self.assertIsNot(clone.user_repo, di.user_repo)
            self.assertIsNot(clone.chat_attachment_service, service)
            self.assertEqual(clone.user_repo.get(user.id).id, user.id)
            self.assertIs(clone.attachment_storage, storage)

    def test_session_injection_rejects_replacing_an_existing_session(self):
        self.enterContext(di_for_tests())
        di = DI()

        with di.new_session() as db:
            di.inject_db_session(db)

            with di.new_session() as replacement:
                with self.assertRaisesRegex(InternalError, "Database session already provided") as raised:
                    di.inject_db_session(replacement)

            self.assertEqual(raised.exception.error_code, DI_DEPENDENCY_NOT_MET)
            self.assertIs(di.db, db)

    def test_clone_uses_its_own_invoker_context(self):
        first = domain.user()
        second = domain.user(
            id = UUID("22222222-2222-4222-8222-a22222222222"),
            telegram_user_id = 2,
            whatsapp_user_id = "second-user",
            connect_key = "SECOND-USER",
        )
        di = self.enterContext(di_for_tests(invoker_id = first.id.hex))
        di.user_repo.save(first)
        di.user_repo.save(second)

        self.assertEqual(di.invoker.id, first.id)
        clone = di.clone(invoker_id = second.id.hex)

        self.assertEqual(clone.invoker.id, second.id)
        self.assertEqual(di.invoker.id, first.id)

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
        cleared_context = for_bob.clear_context()
        cleared_target = parent.clear_target()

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
        self.assertEqual(cleared_target.target, DI().target)
        self.assertIsNone(cleared_target.target.user)
        self.assertIsNone(cleared_target.target.chat)
        self.assertIs(cleared_target.context, parent.context)

    def test_scope_lookup_fails_eagerly_without_opening_a_session(self):
        self.enterContext(di_for_tests())
        user = domain.user()
        chat = domain.chat_config()
        di = DI(context = InteractionContext(InteractionType.chat, InteractionClient.telegram))

        for bind in (
            lambda: di.with_context(initiator = user.id),
            lambda: di.with_target(chat = chat.chat_id),
            lambda: di.with_context(initiator = user, origin = chat),
            lambda: DI(context = InteractionContext(InteractionType.chat, InteractionClient.telegram, initiator = user, origin = chat)),  # ruff: ignore[line-too-long]
        ):
            with self.assertRaisesRegex(InternalError, "Database session not provided") as raised:
                bind()
            self.assertEqual(raised.exception.error_code, DI_DEPENDENCY_NOT_MET)

        with di.new_session() as db:
            di.inject_db_session(db)
            for bind, error in (
                (lambda: di.with_context(initiator = user.id), USER_NOT_FOUND),
                (lambda: di.with_target(chat = chat.chat_id), CHAT_NOT_FOUND),
            ):
                with self.assertRaises(NotFoundError) as raised:
                    bind()
                self.assertEqual(raised.exception.error_code, error)

            di.user_repo.save(user)
            di.chat_config_repo.save(chat)
            resolved = di.with_context(initiator = user.id, origin = chat.chat_id)
            self.assertEqual(resolved.context.initiator.id, user.id)
            self.assertEqual(resolved.context.origin.chat_id, chat.chat_id)
            self.assertIsNone(di.context.initiator)
            self.assertIsNone(di.context.origin)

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

        refreshed = scope.refresh_context()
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
        self.assertIsNone(from_constructor.refresh_context().context.membership)
        cleared = from_constructor.clear_context()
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
        refreshed = scope.refresh_context()

        self.assertIs(refreshed.context.initiator, refreshed.target.user)
        self.assertIs(refreshed.context.origin, refreshed.target.chat)
        self.assertEqual(refreshed.target.user.full_name, "Saved update")
        self.assertEqual(refreshed.target.chat.title, "Saved title")
        self.assertTrue(refreshed.context.membership.is_admin)
        self.assertIs(scope.target.user, user)
        self.assertIs(scope.target.chat, chat)
        self.assertIsNone(scope.context.membership)

        replaced = scope.with_target(user = domain.user(id = UUID(int = 2)))
        self.assertEqual(
            replaced.with_target(user = user.id, refresh_context = True).target.user.full_name,
            "Saved update",
        )

    def test_derivation_preserves_uncommitted_writes_unless_release_is_requested(self):
        di = self.enterContext(di_for_tests())
        user = di.user_repo.save(domain.user(), commit = False)
        derived = di.with_target(user = user.id)
        updated = domain.user(id = user.id, full_name = "Committed update")
        derived.user_repo.save(updated)

        with di.new_session() as db:
            self.assertEqual(di.clone(db = db).user_repo.get(user.id).full_name, updated.full_name)

        pending = domain.user(id = user.id, full_name = "Uncommitted update")
        di.user_repo.save(pending, commit = False)
        released = derived.with_target(user = user.id, refresh_context = True, release_context = True)

        self.assertEqual(released.target.user.full_name, pending.full_name)
        self.assertFalse(di.db.in_transaction())
        self.assertIs(released.db, di.db)
        self.assertEqual(released.user_repo.get(user.id).full_name, updated.full_name)
        released.user_repo.save(pending, commit = False)
        released.release_context()
        self.assertEqual(released.user_repo.get(user.id).full_name, updated.full_name)

    def test_clone_replacement_factory_receives_clone(self):
        requests: list[DependencyRequest] = []

        def create(request: DependencyRequest) -> TelegramDomainMapper:
            requests.append(request)
            return TelegramDomainMapper()

        interceptor = FakeInterceptor()
        interceptor.register_factory(TelegramDomainMapper, create)
        di = self.enterContext(di_for_tests(interceptor = interceptor))
        parent_mapper = di.telegram_domain_mapper
        clone = di.clone()

        self.assertIsNot(clone.telegram_domain_mapper, parent_mapper)
        self.assertEqual([request.di for request in requests], [di, clone])

    def test_local_storage_factory_preserves_default_root(self):
        storage = DI().local_attachment_storage()

        self.assertTrue(storage.owns_uri(f"file://{LOCAL_ATTACHMENT_STORAGE_ROOT}/attachment.txt"))

    def test_local_storage_factory_honors_explicit_root_in_production_and_test_di(self):
        test_di = self.enterContext(di_for_tests())
        attachment = domain.chat_attachment()

        for name, di in (("production", DI()), ("test", test_di)):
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
                    DI().attachment_storage.open(attachment)

            with DI().attachment_storage.open(attachment) as stream:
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
