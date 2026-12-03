"""Lysmor Desktop 本地账号 / 自动登录测试（纯标准库 unittest）。

覆盖：
* 注册、重复注册、错误密码、正确登录；
* 自动登录（默认开启）、logout 后 auto_login 为空、删除/损坏凭据文件；
* 会话有效期：登录写入 30 天 TTL，过期会话 auto_login 失败并清理凭据 + DB；
* 改密码后旧密码失效、全部会话（含当前会话）被吊销、必须重新登录；
* logout 只吊销当前 token 对应的会话，其余会话保留；
* 旧版 auth.db（sessions 无 expires_at）迁移：补齐列、按创建时间 +30 天回填；
* 密码哈希不是明文（含 scrypt 参数校验）；
* DPAPI 加解密与不可用时的显式降级；
* 原子写入与日志/错误信息不泄露密码、token。

运行::

    python desktop/tests/test_auth.py -v
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

_DESKTOP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _DESKTOP_DIR not in sys.path:
    sys.path.insert(0, _DESKTOP_DIR)

from backend import auth as auth_module  # noqa: E402
from backend import secure_store  # noqa: E402
from backend.auth import LocalAuth  # noqa: E402

USERNAME = "Fish"
PASSWORD = "correct horse battery staple"
NEW_PASSWORD = "另一匹更长的马 battery staple 2"
DPAPI_AVAILABLE = secure_store.dpapi_available()


def _db_path(data_dir: str) -> str:
    return os.path.join(data_dir, auth_module.DB_FILENAME)


def _session_path(data_dir: str) -> str:
    return os.path.join(data_dir, auth_module.SESSION_FILENAME)


def _scalar(data_dir: str, sql: str, params: tuple = ()):
    conn = sqlite3.connect(_db_path(data_dir))
    try:
        row = conn.execute(sql, params).fetchone()
        return None if row is None else row[0]
    finally:
        conn.close()


def _row(data_dir: str, sql: str, params: tuple = ()):
    conn = sqlite3.connect(_db_path(data_dir))
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def _session_columns(data_dir: str) -> list[str]:
    conn = sqlite3.connect(_db_path(data_dir))
    try:
        return [str(row[1]) for row in conn.execute("PRAGMA table_info(sessions)")]
    finally:
        conn.close()


# 旧版 auth.db 的固定测试数据（合成值，不是真实账号/token）。
_LEGACY_CREATED_AT = "2026-01-02T03:04:05+00:00"
_LEGACY_BAD_CREATED_AT = "not-a-timestamp"
_LEGACY_TOKEN_HASH = "a" * 64
_LEGACY_BAD_TOKEN_HASH = "b" * 64


def _write_legacy_auth_db(path: str) -> None:
    """造一个“加固前”的 auth.db：sessions 表还没有 expires_at。"""
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            CREATE TABLE users (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                username            TEXT    NOT NULL COLLATE NOCASE UNIQUE,
                password_hash       BLOB    NOT NULL,
                password_salt       BLOB    NOT NULL,
                created_at          TEXT    NOT NULL,
                password_changed_at TEXT    NOT NULL
            );

            CREATE TABLE sessions (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                token_hash   TEXT    NOT NULL UNIQUE,
                created_at   TEXT    NOT NULL,
                last_used_at TEXT    NOT NULL
            );

            CREATE TABLE settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE INDEX idx_sessions_user_id ON sessions(user_id);
            """
        )
        conn.execute(
            "INSERT INTO users"
            "(username, password_hash, password_salt, created_at, password_changed_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                "legacy",
                b"\x00" * auth_module.HASH_BYTES,
                b"\x00" * auth_module.SALT_BYTES,
                _LEGACY_CREATED_AT,
                _LEGACY_CREATED_AT,
            ),
        )
        for token_hash, created_at in (
            (_LEGACY_TOKEN_HASH, _LEGACY_CREATED_AT),
            (_LEGACY_BAD_TOKEN_HASH, _LEGACY_BAD_CREATED_AT),
        ):
            conn.execute(
                "INSERT INTO sessions"
                "(user_id, token_hash, created_at, last_used_at) "
                "VALUES (1, ?, ?, ?)",
                (token_hash, created_at, created_at),
            )
        conn.commit()
    finally:
        conn.close()


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


class LocalAuthTests(unittest.TestCase):
    """每个用例独立临时目录，互不污染。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="lysmor-auth-test-")
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = self._tmp.name
        self.auth = LocalAuth(self.data_dir)

    # ------------------------------------------------------------------
    # 小工具
    # ------------------------------------------------------------------
    def _register(self, username: str = USERNAME, password: str = PASSWORD) -> dict:
        result = self.auth.register(username, password)
        self.assertTrue(result["ok"], msg=result.get("error"))
        return result

    def _login(self, username: str = USERNAME, password: str = PASSWORD) -> dict:
        result = self.auth.login(username, password)
        self.assertTrue(result["ok"], msg=result.get("error"))
        return result

    # ------------------------------------------------------------------
    # 注册 / 登录
    # ------------------------------------------------------------------
    def test_data_dir_created_automatically(self) -> None:
        nested = os.path.join(self.data_dir, "deep", "nested", "data")
        auth = LocalAuth(nested)
        self.assertTrue(os.path.isdir(nested))
        self.assertFalse(auth.has_account())
        self.assertTrue(os.path.isfile(_db_path(nested)))

    def test_migrates_legacy_sessions_table(self) -> None:
        """旧 auth.db 的 sessions 表没有 expires_at：自动迁移且不崩溃。"""
        legacy_dir = os.path.join(self.data_dir, "legacy")
        os.makedirs(legacy_dir)
        _write_legacy_auth_db(_db_path(legacy_dir))

        auth = LocalAuth(legacy_dir)  # 缺列/迁移失败都不应抛异常
        self.assertIn("expires_at", _session_columns(legacy_dir))

        # 旧会话按 created_at + 30 天回填（UTC ISO 时间）
        row = _row(
            legacy_dir,
            "SELECT created_at, expires_at FROM sessions WHERE token_hash = ?",
            (_LEGACY_TOKEN_HASH,),
        )
        self.assertIsNotNone(row)
        created = _parse_utc(row[0])
        expires = _parse_utc(row[1])
        self.assertGreater(expires, created)
        self.assertEqual(
            expires - created, timedelta(days=auth_module.SESSION_TTL_DAYS)
        )

        # 创建时间不可解析的旧会话按“已过期”处理，绝不无限期信任
        bad = _row(
            legacy_dir,
            "SELECT expires_at FROM sessions WHERE token_hash = ?",
            (_LEGACY_BAD_TOKEN_HASH,),
        )
        self.assertIsNotNone(bad)
        self.assertTrue(auth_module._is_session_expired(bad[0]))

        # 迁移幂等：再次打开同一旧库不应报错
        LocalAuth(legacy_dir)
        self.assertIn("expires_at", _session_columns(legacy_dir))
        # 迁移前自动备份旧库
        backup = _db_path(legacy_dir) + auth_module.DB_BACKUP_SUFFIX
        self.assertTrue(os.path.isfile(backup))
        # 旧账号本身仍然可用
        self.assertTrue(auth.has_account())
        # 启动路径（auto_login）遇到旧库也不能崩：没有凭据文件就是未登录
        self.assertIsNone(auth.auto_login())

    def test_register_creates_local_account(self) -> None:
        self.assertFalse(self.auth.has_account())
        result = self._register()
        self.assertIsInstance(result["user"], dict)
        self.assertEqual(result["user"]["username"], USERNAME)
        self.assertTrue(self.auth.has_account())
        # 返回的 user 里不能带任何密码字段
        self.assertNotIn("password", result["user"])
        self.assertNotIn("password_hash", result["user"])
        # 注册不等于登录：此时没有会话凭据
        self.assertIsNone(self.auth.current_user())
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))
        # 另一个实例也能看到账号
        self.assertTrue(LocalAuth(self.data_dir).has_account())

    def test_register_rejects_empty_fields(self) -> None:
        self.assertFalse(self.auth.register("", PASSWORD)["ok"])
        self.assertFalse(self.auth.register("   ", PASSWORD)["ok"])
        self.assertFalse(self.auth.register(USERNAME, "")["ok"])
        self.assertFalse(self.auth.has_account())

    def test_duplicate_username_rejected(self) -> None:
        self._register()
        duplicate = self.auth.register(USERNAME, "another password")
        self.assertFalse(duplicate["ok"])
        self.assertTrue(duplicate["error"])
        self.assertIsNone(duplicate["user"])
        self.assertEqual(_scalar(self.data_dir, "SELECT COUNT(*) FROM users"), 1)
        # 大小写不敏感：同一个人不能注册两次
        case_duplicate = self.auth.register(USERNAME.upper(), PASSWORD)
        self.assertFalse(case_duplicate["ok"])
        self.assertEqual(_scalar(self.data_dir, "SELECT COUNT(*) FROM users"), 1)

    def test_wrong_password_rejected_without_session(self) -> None:
        self._register()
        result = self.auth.login(USERNAME, "definitely-wrong-password")
        self.assertFalse(result["ok"])
        self.assertTrue(result["error"])
        self.assertIsNone(result["user"])
        self.assertIsNone(self.auth.current_user())
        self.assertEqual(_scalar(self.data_dir, "SELECT COUNT(*) FROM sessions"), 0)
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))

        # 用户不存在与密码错误必须使用同一文案（防用户名枚举）
        unknown = self.auth.login("nobody-here", PASSWORD)
        self.assertFalse(unknown["ok"])
        self.assertEqual(result["error"], unknown["error"])

    def test_login_success_and_current_user(self) -> None:
        self._register()
        result = self._login()
        self.assertTrue(result["ok"])
        self.assertEqual(result["user"]["username"], USERNAME)
        current = self.auth.current_user()
        self.assertIsNotNone(current)
        self.assertEqual(current["username"], USERNAME)
        self.assertEqual(current["id"], result["user"]["id"])

        token_hash = _scalar(self.data_dir, "SELECT token_hash FROM sessions")
        self.assertIsInstance(token_hash, str)
        self.assertEqual(len(token_hash), 64)
        self.assertEqual(token_hash, token_hash.lower())
        # 摘要里不应该出现密码
        self.assertNotIn(PASSWORD, token_hash)
        # 默认开启自动登录：凭据文件应已生成
        self.assertTrue(os.path.exists(_session_path(self.data_dir)))
        self.assertGreater(os.path.getsize(_session_path(self.data_dir)), 0)

    def test_login_sets_session_expiry_thirty_days(self) -> None:
        """登录创建的会话必须有 30 天 UTC TTL。"""
        self._register()
        self._login()
        self.assertEqual(auth_module.SESSION_TTL_DAYS, 30)
        row = _row(self.data_dir, "SELECT created_at, expires_at FROM sessions")
        self.assertIsNotNone(row)
        created = _parse_utc(row[0])
        expires = _parse_utc(row[1])
        self.assertIsNotNone(created.tzinfo)
        self.assertIsNotNone(expires.tzinfo)
        self.assertGreater(expires, created)
        self.assertEqual(expires - created, timedelta(days=30))
        # 存储为 UTC ISO 时间（带 +00:00 偏移）
        self.assertTrue(row[1].endswith("+00:00"), msg="expires_at 必须是 UTC ISO")

    def test_login_error_does_not_leak_password(self) -> None:
        self._register()
        secret_attempt = "hunter2-wrong-attempt"
        result = self.auth.login(USERNAME, secret_attempt)
        text = repr(result)
        self.assertNotIn(secret_attempt, text)
        self.assertNotIn(PASSWORD, text)
        self.assertNotIn("password", text.lower().replace("password_", ""))

    # ------------------------------------------------------------------
    # 自动登录
    # ------------------------------------------------------------------
    def test_auto_login_default_enabled(self) -> None:
        self._register()
        self._login()
        fresh = LocalAuth(self.data_dir)
        user = fresh.auto_login()
        self.assertIsNotNone(user)
        self.assertEqual(user["username"], USERNAME)
        self.assertEqual(fresh.current_user(), user)
        # 幂等：再次调用仍返回同一用户
        self.assertEqual(fresh.auto_login(), user)

    def test_auto_login_rejects_expired_session_and_cleans_up(self) -> None:
        """过期会话：auto_login 返回 None，并删除 session.bin + DB 会话行。"""
        self._register()
        self._login()
        self.assertTrue(os.path.exists(_session_path(self.data_dir)))

        # 模拟 30 天 TTL 已到点（直接改成过去时间）
        conn = sqlite3.connect(_db_path(self.data_dir))
        try:
            conn.execute(
                "UPDATE sessions SET expires_at = ?",
                ("2000-01-01T00:00:00+00:00",),
            )
            conn.commit()
        finally:
            conn.close()

        fresh = LocalAuth(self.data_dir)
        self.assertIsNone(fresh.auto_login())
        self.assertIsNone(fresh.current_user())
        # 过期会话必须同时清理本地凭据与数据库会话行
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))
        self.assertEqual(_scalar(self.data_dir, "SELECT COUNT(*) FROM sessions"), 0)
        # 再调一次也安全（不抛异常）
        self.assertIsNone(fresh.auto_login())

    def test_auto_login_returns_none_without_session_file(self) -> None:
        self._register()
        self._login()
        os.remove(_session_path(self.data_dir))
        self.assertIsNone(LocalAuth(self.data_dir).auto_login())

    def test_corrupt_session_file_is_cleared(self) -> None:
        self._register()
        self._login()
        with open(_session_path(self.data_dir), "wb") as handle:
            handle.write(b"not-a-valid-dpapi-blob")
        self.assertIsNone(LocalAuth(self.data_dir).auto_login())
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))

    @unittest.skipUnless(DPAPI_AVAILABLE, "当前环境 DPAPI 不可用，跳过加密断言")
    def test_auto_login_token_is_dpapi_encrypted(self) -> None:
        self._register()
        token = b"\x5a" * auth_module.TOKEN_BYTES
        with mock.patch.object(
            auth_module.secrets, "token_bytes", return_value=token
        ):
            self._login()

        raw = secure_store.read_bytes(_session_path(self.data_dir))
        # 明文 token（字节与十六进制）都不允许出现在磁盘上
        self.assertNotIn(token, raw)
        self.assertNotIn(token.hex().encode("ascii"), raw)
        self.assertNotIn(PASSWORD.encode("utf-8"), raw)
        # DPAPI 密文带额外头部，应比明文长
        self.assertGreater(len(raw), len(token))
        # 解密 + 哈希比对链路可用
        self.assertEqual(
            LocalAuth(self.data_dir).auto_login()["username"], USERNAME
        )

    def test_logout_clears_auto_login(self) -> None:
        self._register()
        self._login()
        self.auth.logout()
        self.assertIsNone(self.auth.current_user())
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))
        self.assertIsNone(LocalAuth(self.data_dir).auto_login())
        self.assertEqual(_scalar(self.data_dir, "SELECT COUNT(*) FROM sessions"), 0)
        # 账号本身还在
        self.assertTrue(self.auth.has_account())

    def test_logout_revokes_only_current_session(self) -> None:
        """logout 必须删数据库会话，且只删当前 token 对应的那一条。"""
        self._register()
        first = b"\x11" * auth_module.TOKEN_BYTES
        second = b"\x22" * auth_module.TOKEN_BYTES
        with mock.patch.object(
            auth_module.secrets, "token_bytes", return_value=first
        ):
            self._login()
        with mock.patch.object(
            auth_module.secrets, "token_bytes", return_value=second
        ):
            self._login()
        self.assertEqual(_scalar(self.data_dir, "SELECT COUNT(*) FROM sessions"), 2)

        self.auth.logout()
        self.assertIsNone(self.auth.current_user())
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))
        # 只吊销当前 token 对应的会话，第一次登录的会话仍在
        self.assertEqual(_scalar(self.data_dir, "SELECT COUNT(*) FROM sessions"), 1)
        remaining = _scalar(self.data_dir, "SELECT token_hash FROM sessions")
        self.assertEqual(remaining, auth_module._token_hash(first))
        self.assertNotEqual(remaining, auth_module._token_hash(second))

    def test_set_auto_login_toggle(self) -> None:
        self._register()
        self._login()
        self.assertTrue(os.path.exists(_session_path(self.data_dir)))

        # 关闭：删除凭据，新实例无法自动登录
        self.auth.set_auto_login(False)
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))
        self.assertIsNone(LocalAuth(self.data_dir).auto_login())

        # 关闭状态下重新登录，不应生成凭据
        self._login()
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))
        self.assertIsNone(LocalAuth(self.data_dir).auto_login())

        # 已登录时重新开启：立即用内存 token 写出凭据
        self.auth.set_auto_login(True)
        self.assertTrue(os.path.exists(_session_path(self.data_dir)))
        self.assertEqual(
            LocalAuth(self.data_dir).auto_login()["username"], USERNAME
        )

        # 再关闭，长尾清理
        self.auth.set_auto_login(False)
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))
        self.assertIsNone(LocalAuth(self.data_dir).auto_login())
        with self.assertRaises(TypeError):
            self.auth.set_auto_login("yes")  # type: ignore[arg-type]

    def test_auto_login_enabled_exposes_public_readonly_api(self) -> None:
        """app/api 需要公开读取“启动时要求密码”设置。"""
        self.assertTrue(callable(self.auth.auto_login_enabled))
        self.assertTrue(self.auth.auto_login_enabled())  # 默认开启
        self._register()
        self._login()
        self.auth.set_auto_login(False)
        self.assertFalse(self.auth.auto_login_enabled())
        # 与内部实现一致（api.py 可直接读取公开方法）
        self.assertEqual(
            self.auth.auto_login_enabled(), self.auth._auto_login_enabled()
        )
        self.auth.set_auto_login(True)
        self.assertTrue(self.auth.auto_login_enabled())
        # 只读：连续调用不会改动设置
        self.assertTrue(self.auth.auto_login_enabled())

    def test_login_degrades_explicitly_when_dpapi_unavailable(self) -> None:
        self._register()
        failure = secure_store.SecureStoreError("模拟 DPAPI 不可用")
        with mock.patch.object(secure_store, "protect", side_effect=failure):
            result = self._login()

        # 登录本身仍然成功，但必须明确告知自动登录已降级
        self.assertTrue(result["ok"])
        self.assertFalse(result.get("auto_login", True))
        self.assertTrue(result.get("warning"))
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))
        self.assertEqual(self.auth.current_user()["username"], USERNAME)
        self.assertNotIn(PASSWORD, repr(result))
        # 没有明文 token 落盘
        for name in os.listdir(self.data_dir):
            path = os.path.join(self.data_dir, name)
            if os.path.isfile(path):
                with open(path, "rb") as handle:
                    self.assertNotIn(PASSWORD.encode("utf-8"), handle.read())

    def test_set_auto_login_degrades_without_raising(self) -> None:
        """DPAPI 不可用时开启自动登录只降级记录，不抛异常（避免 API 500）。"""
        self._register()
        failure = secure_store.SecureStoreError("模拟 DPAPI 不可用")
        with mock.patch.object(secure_store, "protect", side_effect=failure):
            result = self._login()
            self.assertTrue(result["ok"])
            self.auth.set_auto_login(True)  # 不应抛出
            self.assertIsNotNone(self.auth.last_auto_login_error)
            self.assertFalse(os.path.exists(_session_path(self.data_dir)))

        # DPAPI 恢复后，再次开启应成功并清除错误标记
        self.auth.set_auto_login(True)
        self.assertIsNone(self.auth.last_auto_login_error)
        self.assertTrue(os.path.exists(_session_path(self.data_dir)))
        self.assertEqual(
            LocalAuth(self.data_dir).auto_login()["username"], USERNAME
        )

    def test_logs_do_not_leak_password_or_token(self) -> None:
        self._register()
        token = b"\x7e" * auth_module.TOKEN_BYTES
        with self.assertLogs("backend.auth", level="DEBUG") as captured:
            with mock.patch.object(
                auth_module.secrets, "token_bytes", return_value=token
            ):
                self._login()
        logs = "\n".join(captured.output)
        self.assertNotIn(PASSWORD, logs)
        self.assertNotIn(token.hex(), logs)
        self.assertNotIn(NEW_PASSWORD, logs)

    # ------------------------------------------------------------------
    # 改密码
    # ------------------------------------------------------------------
    def test_change_password_invalidates_old_password(self) -> None:
        self._register()
        old_token = b"\x3c" * auth_module.TOKEN_BYTES
        with mock.patch.object(
            auth_module.secrets, "token_bytes", return_value=old_token
        ):
            self._login()

        changed = self.auth.change_password(PASSWORD, NEW_PASSWORD)
        self.assertTrue(changed["ok"], msg=changed.get("error"))
        self.assertIn("user", changed)

        # 改密后必须重新登录：内存会话清空、凭据文件删除、全部会话吊销
        self.assertIsNone(self.auth.current_user())
        self.assertFalse(os.path.exists(_session_path(self.data_dir)))
        self.assertEqual(_scalar(self.data_dir, "SELECT COUNT(*) FROM sessions"), 0)
        self.assertIsNone(LocalAuth(self.data_dir).auto_login())

        # 旧 token 的自动登录凭据即使被放回磁盘，也因 DB 会话吊销而失败
        if DPAPI_AVAILABLE:
            self.assertTrue(self.auth._write_session_file(old_token))
            restored = LocalAuth(self.data_dir)
            self.assertIsNone(restored.auto_login())
            self.assertFalse(os.path.exists(_session_path(self.data_dir)))

        # 旧密码失效，新密码可以重新登录
        self.assertFalse(self.auth.login(USERNAME, PASSWORD)["ok"])
        self.assertTrue(self.auth.login(USERNAME, NEW_PASSWORD)["ok"])
        self.assertEqual(self.auth.current_user()["username"], USERNAME)

    def test_change_password_requires_correct_old_password(self) -> None:
        self._register()
        self._login()
        wrong = self.auth.change_password("not-the-old-password", NEW_PASSWORD)
        self.assertFalse(wrong["ok"])
        self.assertTrue(wrong["error"])
        self.assertNotIn("not-the-old-password", repr(wrong))
        # 改密失败不能影响当前会话
        self.assertIsNotNone(self.auth.current_user())
        self.assertTrue(os.path.exists(_session_path(self.data_dir)))
        self.assertEqual(_scalar(self.data_dir, "SELECT COUNT(*) FROM sessions"), 1)
        # 旧密码仍然有效，新密码还没有生效
        self.auth.logout()
        self.assertTrue(self.auth.login(USERNAME, PASSWORD)["ok"])
        self.assertFalse(self.auth.login(USERNAME, NEW_PASSWORD)["ok"])

    # ------------------------------------------------------------------
    # 存储安全
    # ------------------------------------------------------------------
    def test_password_hash_is_not_plaintext(self) -> None:
        self._register()
        conn = sqlite3.connect(_db_path(self.data_dir))
        try:
            row = conn.execute(
                "SELECT password_hash, password_salt FROM users WHERE username = ?",
                (USERNAME,),
            ).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(row)
        digest, salt = row
        self.assertIsInstance(digest, bytes)
        self.assertIsInstance(salt, bytes)
        self.assertEqual(len(salt), auth_module.SALT_BYTES)
        self.assertEqual(len(digest), auth_module.HASH_BYTES)
        self.assertNotIn(PASSWORD.encode("utf-8"), digest)
        self.assertNotIn(PASSWORD.encode("utf-8"), salt)
        self.assertNotEqual(digest, PASSWORD.encode("utf-8"))

        # 用规格参数重算，确认 scrypt(n=2**14, r=8, p=1) 真的是生成方式
        recomputed = _hash_with_spec(PASSWORD, salt)
        self.assertEqual(recomputed, digest)
        # 换个密码不能比中
        self.assertNotEqual(_hash_with_spec("wrong", salt), digest)

        # 整个库文件里也不能出现明文密码
        conn = sqlite3.connect(_db_path(self.data_dir))
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()
        with open(_db_path(self.data_dir), "rb") as handle:
            database_bytes = handle.read()
        self.assertNotIn(PASSWORD.encode("utf-8"), database_bytes)

    # ------------------------------------------------------------------
    # secure_store
    # ------------------------------------------------------------------
    def test_atomic_write_bytes(self) -> None:
        target_dir = os.path.join(self.data_dir, "atomic")
        target = os.path.join(target_dir, "blob.bin")
        secure_store.atomic_write_bytes(target, b"first payload")
        self.assertEqual(secure_store.read_bytes(target), b"first payload")
        secure_store.atomic_write_bytes(target, b"second")
        self.assertEqual(secure_store.read_bytes(target), b"second")
        secure_store.atomic_write_text(target, "文本内容")
        self.assertEqual(secure_store.read_bytes(target), "文本内容".encode("utf-8"))
        leftovers = [
            name
            for name in os.listdir(target_dir)
            if name.endswith(secure_store._TMP_SUFFIX)
        ]
        self.assertEqual(leftovers, [])
        with self.assertRaises(TypeError):
            secure_store.atomic_write_bytes(target, "not-bytes")  # type: ignore[arg-type]

    def test_non_windows_raises_instead_of_plaintext(self) -> None:
        with mock.patch.object(secure_store, "_IS_WINDOWS", False):
            self.assertFalse(secure_store.dpapi_available())
            with self.assertRaises(secure_store.SecureStoreError):
                secure_store.protect(b"secret")
            with self.assertRaises(secure_store.SecureStoreError):
                secure_store.unprotect(b"whatever")

    def test_secure_store_provides_config_contract(self) -> None:
        """config.py 依赖 secure_store.protect_text / unprotect_text。"""
        self.assertTrue(callable(secure_store.protect_text))
        self.assertTrue(callable(secure_store.unprotect_text))
        self.assertIn("protect_text", secure_store.__all__)
        self.assertIn("unprotect_text", secure_store.__all__)
        with self.assertRaises(TypeError):
            secure_store.protect_text(b"not-a-str")  # type: ignore[arg-type]

    @unittest.skipUnless(DPAPI_AVAILABLE, "当前环境 DPAPI 不可用，跳过加密断言")
    def test_dpapi_text_roundtrip(self) -> None:
        text = "sk-test-DeepSeek-Key-\u4e2d\u6587"
        ciphertext = secure_store.protect_text(text)
        self.assertNotEqual(ciphertext, text.encode("utf-8"))
        self.assertNotIn(text.encode("utf-8"), ciphertext)
        self.assertEqual(secure_store.unprotect_text(ciphertext), text)

    @unittest.skipUnless(DPAPI_AVAILABLE, "当前环境 DPAPI 不可用，跳过加密断言")
    def test_dpapi_roundtrip(self) -> None:
        entropy = b"lysmor-test-entropy"
        plain = b"session-token-\x00\x01\x02"
        ciphertext = secure_store.protect(
            plain, entropy=entropy, description="unit test"
        )
        self.assertNotEqual(ciphertext, plain)
        self.assertNotIn(plain, ciphertext)
        self.assertEqual(
            secure_store.unprotect(ciphertext, entropy=entropy), plain
        )
        # entropy 不匹配必须失败
        with self.assertRaises(secure_store.SecureStoreError):
            secure_store.unprotect(ciphertext, entropy=b"wrong-entropy")

    @unittest.skipUnless(DPAPI_AVAILABLE, "当前环境 DPAPI 不可用，跳过加密断言")
    def test_dpapi_rejects_corrupted_blob(self) -> None:
        ciphertext = bytearray(secure_store.protect(b"payload"))
        ciphertext[len(ciphertext) - 1] ^= 0xFF
        with self.assertRaises(secure_store.SecureStoreError):
            secure_store.unprotect(bytes(ciphertext))

    def test_dpapi_available_returns_bool(self) -> None:
        self.assertIsInstance(secure_store.dpapi_available(), bool)


def _hash_with_spec(password: str, salt: bytes) -> bytes:
    """按 SPEC 写死的参数重算摘要，防止实现悄悄改参数。"""
    import hashlib

    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=64,
    )


if __name__ == "__main__":
    unittest.main(verbosity=2)
