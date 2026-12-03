"""Lysmor Desktop —— 本地账号与会话（纯 Python 3.12 标准库）。

设计要点
--------
* **本机应用锁，不是云账号**：账号只存在本机 ``auth.db``，密码只存
  ``hashlib.scrypt(n=2**14, r=8, p=1)`` + 16 字节随机盐的摘要，不存明文，
  也不上传任何内容。
* **自动登录**：登录成功后生成 32 字节随机 token，数据库 ``sessions`` 表只存
  ``sha256(token)``；token 本身经 Windows DPAPI 加密后原子写入
  ``<data_dir>/session.bin``。下次启动由 :meth:`LocalAuth.auto_login` 读取、
  解密、比对哈希。DPAPI 不可用时显式降级（返回 ``auto_login=False`` 与
  ``warning``），绝不写明文 token。
* **会话有效期**：登录时在 ``sessions`` 表写入 ``expires_at``（UTC ISO 时间），
  默认 TTL 30 天；:meth:`LocalAuth.auto_login` 读到过期会话时会同时删除
  ``session.bin`` 和数据库会话行并返回 ``None``。``logout`` 只吊销当前 token
  对应的会话；``change_password`` 吊销该账号的全部会话并要求重新登录。
* **旧库迁移**：已存在的 ``auth.db`` 若 ``sessions`` 表缺少 ``expires_at``，
  初始化时用 ``ALTER TABLE`` 补充，并按 ``created_at + 30 天`` 回填旧会话，
  迁移前自动备份 ``auth.db.bak``；旧库不会因缺列直接崩溃。
* **安全**：SQLite 参数化查询；原子文件写入；错误信息不区分“用户不存在 /
  密码错误”，不包含密码或哈希；日志不打印密码、token。

接口（供 ``app.py`` 调用）::

    auth = LocalAuth(data_dir)
    auth.has_account() -> bool
    auth.register(username, password) -> {"ok", "error", "user"}
    auth.login(username, password) -> {"ok", "error", "user"}
    auth.auto_login() -> user dict | None
    auth.auto_login_enabled() -> bool
    auth.logout() -> None
    auth.current_user() -> user dict | None
    auth.set_auto_login(enabled: bool) -> None
    auth.change_password(old, new) -> {"ok", "error", "user"}
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from typing import Optional

try:  # 作为 backend.auth 导入（app.py 的常规方式）
    from . import secure_store
except ImportError:  # pragma: no cover - 允许把 backend/ 加进 sys.path 后直接导入
    import secure_store  # type: ignore[no-redef]

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 常量（测试会直接引用，改名会破坏兼容性）
# ---------------------------------------------------------------------------

DB_FILENAME = "auth.db"
SESSION_FILENAME = "session.bin"
DB_BACKUP_SUFFIX = ".bak"

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SALT_BYTES = 16
HASH_BYTES = 64
TOKEN_BYTES = 32

# 本地会话有效期：登录签发的会话 30 天后过期，auto_login 不再信任。
SESSION_TTL_DAYS = 30
SESSION_TTL_SECONDS = SESSION_TTL_DAYS * 24 * 60 * 60

# 旧库迁移时 created_at 无法解析的会话：按“早已过期”处理，绝不无限期信任。
_EXPIRED_TIMESTAMP = "1970-01-01T00:00:00+00:00"

USERNAME_MAX_LENGTH = 64
PASSWORD_MAX_LENGTH = 256

DEFAULT_AUTO_LOGIN = True

# 会话文件的容器格式：魔数 + DPAPI 密文（魔数是元数据，不是 token 明文）。
_SESSION_MAGIC = b"LYSMOR-DESKTOP-SESSION:v1\n"
# 附加熵：把密文绑定到“本应用的本地会话”这个用途，降低串用风险。
_SESSION_ENTROPY = b"LysmorDesktop::LocalAuthSession::v1"

_AUTO_LOGIN_SETTING = "auto_login"

# 用户不存在时也做一次等量 scrypt，避免通过响应时间枚举用户名。
_DUMMY_SALT = b"\x00" * SALT_BYTES

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    username            TEXT    NOT NULL COLLATE NOCASE UNIQUE,
    password_hash       BLOB    NOT NULL,
    password_salt       BLOB    NOT NULL,
    created_at          TEXT    NOT NULL,
    password_changed_at TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash   TEXT    NOT NULL UNIQUE,
    created_at   TEXT    NOT NULL,
    expires_at   TEXT    NOT NULL,
    last_used_at TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
"""


def _utcnow() -> str:
    """返回 UTC ISO-8601 时间字符串（精确到秒）。"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _utcnow_dt() -> datetime:
    """当前 UTC 时间（带时区），用于计算会话过期时间。"""
    return datetime.now(timezone.utc)


def _format_utc(moment: datetime) -> str:
    """把 datetime 统一格式化为带 UTC 时区的 ISO-8601 字符串。"""
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse_utc(value: object) -> Optional[datetime]:
    """解析 ISO-8601 时间；无时区按 UTC 处理，非法值返回 None。"""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _session_expiry(now: Optional[datetime] = None) -> str:
    """新会话的过期时间：现在 + ``SESSION_TTL_DAYS`` 天（UTC ISO）。"""
    base = now if now is not None else _utcnow_dt()
    return _format_utc(base + timedelta(days=SESSION_TTL_DAYS))


def _session_expiry_from_created(created_at: object) -> str:
    """旧会话回填：创建时间 + TTL；创建时间不可解析时按已过期处理。"""
    created = _parse_utc(created_at)
    if created is None:
        return _EXPIRED_TIMESTAMP
    return _format_utc(created + timedelta(days=SESSION_TTL_DAYS))


def _is_session_expired(expires_at: object, *, now: Optional[datetime] = None) -> bool:
    """会话是否已过期；缺失/非法时间一律视为过期（安全默认）。"""
    expiry = _parse_utc(expires_at)
    if expiry is None:
        return True
    return expiry <= (now if now is not None else _utcnow_dt())


def _token_hash(token: bytes) -> str:
    """会话 token 的数据库摘要（只有摘要落库，token 本身不落库）。"""
    return hashlib.sha256(token).hexdigest()


def _hash_password(password: str, salt: bytes) -> bytes:
    """scrypt 口令摘要；参数固定为 n=2^14, r=8, p=1，输出 64 字节。"""
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=HASH_BYTES,
    )


def _fail(error: str, *, user: Optional[dict] = None) -> dict:
    return {"ok": False, "error": error, "user": user}


def _user_from_row(row: sqlite3.Row) -> dict:
    return {
        "id": int(row["id"]),
        "username": row["username"],
        "created_at": row["created_at"],
    }


class LocalAuth:
    """本地账号 / 会话管理器（线程安全，单进程内使用）。"""

    def __init__(self, data_dir: str):
        self._data_dir = os.path.abspath(os.fspath(data_dir))
        os.makedirs(self._data_dir, exist_ok=True)
        self._db_path = os.path.join(self._data_dir, DB_FILENAME)
        self._session_path = os.path.join(self._data_dir, SESSION_FILENAME)
        self._lock = threading.RLock()
        self._current_user: Optional[dict] = None
        self._current_token: Optional[bytes] = None
        # 最近一次自动登录凭据写入失败的原因（None 表示正常）；
        # 供 app/UI 显式展示降级状态，失败时绝不会写明文。
        self.last_auto_login_error: Optional[str] = None
        self._init_db()

    # ------------------------------------------------------------------
    # 数据库基础
    # ------------------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA synchronous = NORMAL")
                conn.executescript(_SCHEMA)
                conn.commit()
                # 旧版 auth.db 的 sessions 表没有 expires_at：升级前先备份，
                # 再用 ALTER TABLE 补齐并回填旧会话，不能让旧库直接崩。
                self._migrate_sessions_schema(conn)
                conn.commit()
            finally:
                conn.close()

    def _migrate_sessions_schema(self, conn: sqlite3.Connection) -> None:
        """把旧版 ``sessions`` 表迁移到带 ``expires_at`` 的结构。

        * 只在新列缺失时 ``ALTER TABLE``（幂等，可重复启动）；
        * 旧会话的过期时间按 ``created_at + 30 天`` 回填；
        * created_at 不可解析时回填为“已过期”，避免旧会话被无限期信任；
        * 迁移失败只记错误并降级（不抛异常），旧库仍能打开。
        """
        try:
            columns = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(sessions)")
            }
            if "expires_at" not in columns:
                self._backup_db()
                conn.execute("ALTER TABLE sessions ADD COLUMN expires_at TEXT")
                logger.info(
                    "auth: 旧 auth.db 已迁移，sessions 表新增 expires_at"
                )

            pending = conn.execute(
                "SELECT id, created_at FROM sessions "
                "WHERE expires_at IS NULL OR TRIM(expires_at) = ''"
            ).fetchall()
            for row in pending:
                conn.execute(
                    "UPDATE sessions SET expires_at = ? WHERE id = ?",
                    (_session_expiry_from_created(row["created_at"]), int(row["id"])),
                )
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            logger.error(
                "auth: sessions 表迁移失败（%s），已降级为不信任旧会话",
                type(exc).__name__,
            )

    def _backup_db(self) -> None:
        """把 auth.db 备份为 auth.db.bak（SQLite backup API + 原子替换）。

        失败只记警告，不影响主流程。
        """
        backup_path = self._db_path + DB_BACKUP_SUFFIX
        fd, tmp_path = tempfile.mkstemp(
            prefix=".auth-db-", suffix=".bak.tmp", dir=self._data_dir
        )
        os.close(fd)
        try:
            source = self._connect()
            try:
                target = sqlite3.connect(tmp_path)
                try:
                    source.backup(target)
                finally:
                    target.close()
            finally:
                source.close()
            os.replace(tmp_path, backup_path)
        except (OSError, sqlite3.Error) as exc:
            logger.warning("auth: 备份本地账号数据库失败（%s）", type(exc).__name__)
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    def _get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row is not None else default
        finally:
            conn.close()

    def _set_setting(self, key: str, value: str) -> None:
        conn = self._connect()
        try:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            conn.commit()
        finally:
            conn.close()

    def _fetch_user_by_name(self, username: str) -> Optional[sqlite3.Row]:
        conn = self._connect()
        try:
            return conn.execute(
                "SELECT id, username, password_hash, password_salt, created_at "
                "FROM users WHERE username = ?",
                (username,),
            ).fetchone()
        finally:
            conn.close()

    def _fetch_user_by_id(self, user_id: int) -> Optional[sqlite3.Row]:
        conn = self._connect()
        try:
            return conn.execute(
                "SELECT id, username, password_hash, password_salt, created_at "
                "FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # 密码 / 用户名校验
    # ------------------------------------------------------------------
    @staticmethod
    def _clean_username(username: object) -> tuple[str, Optional[str]]:
        if not isinstance(username, str):
            return "", "用户名格式不正确"
        cleaned = username.strip()
        if not cleaned:
            return "", "用户名不能为空"
        if len(cleaned) > USERNAME_MAX_LENGTH:
            return "", f"用户名不能超过 {USERNAME_MAX_LENGTH} 个字符"
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return "", "用户名包含非法字符"
        return cleaned, None

    @staticmethod
    def _check_password(password: object) -> Optional[str]:
        if not isinstance(password, str) or not password:
            return "密码不能为空"
        if len(password) > PASSWORD_MAX_LENGTH:
            return f"密码不能超过 {PASSWORD_MAX_LENGTH} 个字符"
        return None

    # ------------------------------------------------------------------
    # 自动登录凭据文件（DPAPI 密文）
    # ------------------------------------------------------------------
    def _auto_login_enabled(self) -> bool:
        return self._get_setting(_AUTO_LOGIN_SETTING, "1") != "0"

    def auto_login_enabled(self) -> bool:
        """是否启用“启动时自动登录”。

        返回 ``False`` 表示启动时要求输入密码（供 app / api 读取设置）。
        这是 :meth:`_auto_login_enabled` 的公开只读接口，不改变任何状态。
        """
        with self._lock:
            return self._auto_login_enabled()

    def _remove_session_file(self) -> None:
        try:
            os.remove(self._session_path)
        except FileNotFoundError:
            return
        except OSError as exc:
            logger.warning("auth: 清除自动登录凭据失败（%s）", type(exc).__name__)
            return
        logger.info("auth: 已清除自动登录凭据")

    def _write_session_file(self, token: bytes) -> bool:
        """把 token 经 DPAPI 加密后原子写入 session.bin。

        返回 False 表示 DPAPI 不可用或写入失败（已显式降级，不写明文）。
        """
        try:
            ciphertext = secure_store.protect(
                token,
                entropy=_SESSION_ENTROPY,
                description="Lysmor local auto-login token",
            )
            secure_store.atomic_write_bytes(
                self._session_path, _SESSION_MAGIC + ciphertext
            )
        except (secure_store.SecureStoreError, OSError) as exc:
            self.last_auto_login_error = (
                "自动登录凭据写入失败（DPAPI 不可用或本机不安全），"
                "已降级为不自动登录，不会写明文"
            )
            logger.warning(
                "auth: 自动登录凭据写入失败，已降级为不自动登录（%s）",
                type(exc).__name__,
            )
            self._remove_session_file()
            return False
        self.last_auto_login_error = None
        return True

    def _read_session_file(self) -> Optional[bytes]:
        """读取并解密 session.bin；任何异常都返回 None 并清除无效凭据。"""
        try:
            raw = secure_store.read_bytes(self._session_path)
        except FileNotFoundError:
            return None
        except OSError as exc:
            logger.warning("auth: 读取自动登录凭据失败（%s）", type(exc).__name__)
            return None

        if not raw.startswith(_SESSION_MAGIC):
            logger.warning("auth: 自动登录凭据格式无效，已清除")
            self._remove_session_file()
            return None

        ciphertext = raw[len(_SESSION_MAGIC):]
        try:
            return secure_store.unprotect(
                ciphertext, entropy=_SESSION_ENTROPY
            )
        except secure_store.SecureStoreError as exc:
            logger.warning(
                "auth: 自动登录凭据无法解密（DPAPI 不可用或非本机用户），已清除（%s）",
                type(exc).__name__,
            )
            self._remove_session_file()
            return None

    # ------------------------------------------------------------------
    # 公开接口
    # ------------------------------------------------------------------
    def has_account(self) -> bool:
        """本机是否已注册过账号。"""
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT 1 FROM users LIMIT 1"
                ).fetchone()
                return row is not None
            finally:
                conn.close()

    def register(self, username, password) -> dict:
        """注册本地账号；用户名唯一（大小写不敏感）。"""
        name, name_error = self._clean_username(username)
        if name_error is not None:
            return _fail(name_error)
        password_error = self._check_password(password)
        if password_error is not None:
            return _fail(password_error)

        salt = secrets.token_bytes(SALT_BYTES)
        digest = _hash_password(password, salt)
        now = _utcnow()

        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO users"
                    "(username, password_hash, password_salt, created_at, password_changed_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (name, digest, salt, now, now),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                conn.rollback()
                return _fail("该用户名已存在")
            except sqlite3.Error as exc:
                conn.rollback()
                logger.error(
                    "auth: 创建本地账号失败（%s）", type(exc).__name__
                )
                return _fail("创建本地账号失败，请重试")
            finally:
                conn.close()

            row = self._fetch_user_by_name(name)
            if row is None:  # pragma: no cover - 插入成功后不应发生
                return _fail("创建本地账号失败，请重试")
            user = _user_from_row(row)
            self._backup_db()

        logger.info("auth: 本地账号已创建")
        return {"ok": True, "error": None, "user": user}

    def login(self, username, password) -> dict:
        """校验账号密码；成功后会建立本地会话并按设置写自动登录凭据。"""
        name, name_error = self._clean_username(username)
        password_error = self._check_password(password)
        if name_error is not None or password_error is not None:
            # 与用户不存在/密码错误使用同一文案，避免枚举。
            self._hash_dummy(password if isinstance(password, str) else "")
            return _fail("用户名或密码错误")

        with self._lock:
            row = self._fetch_user_by_name(name)
            if row is None:
                # 等量 scrypt，减少通过响应时间枚举用户名的可能。
                self._hash_dummy(password)
                return _fail("用户名或密码错误")

            digest = _hash_password(password, bytes(row["password_salt"]))
            if not hmac.compare_digest(digest, bytes(row["password_hash"])):
                return _fail("用户名或密码错误")

            user = _user_from_row(row)
            token = secrets.token_bytes(TOKEN_BYTES)
            session_stored = self._store_session(user["id"], token)

            self._current_user = user
            self._current_token = token

            result = {"ok": True, "error": None, "user": dict(user)}
            if not session_stored:
                result["auto_login"] = False
                result["warning"] = (
                    "会话无法写入本地数据库，本次登录仅对当前运行有效"
                )
            elif self._auto_login_enabled():
                if not self._write_session_file(token):
                    result["auto_login"] = False
                    result["warning"] = (
                        "自动登录凭据写入失败（DPAPI 不可用或本机不安全），"
                        "本次登录仅对当前运行有效"
                    )
            else:
                self._remove_session_file()

            self._backup_db()
            logger.info("auth: 本地账号登录成功")
            return result

    @staticmethod
    def _hash_dummy(password: str) -> None:
        """用户不存在时跑一次 scrypt，保持与真实校验相近的耗时。"""
        try:
            _hash_password(password, _DUMMY_SALT)
        except (ValueError, UnicodeError):  # pragma: no cover - 极端输入
            pass

    def _store_session(self, user_id: int, token: bytes) -> bool:
        """会话摘要写入 sessions 表；失败返回 False（显式降级）。"""
        now_dt = _utcnow_dt()
        now = _format_utc(now_dt)
        expires_at = _session_expiry(now_dt)
        conn = self._connect()
        try:
            conn.execute(
                "INSERT INTO sessions"
                "(user_id, token_hash, created_at, expires_at, last_used_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, _token_hash(token), now, expires_at, now),
            )
            conn.commit()
            return True
        except sqlite3.Error as exc:
            conn.rollback()
            logger.error(
                "auth: 写入本地会话失败（%s）", type(exc).__name__
            )
            return False
        finally:
            conn.close()

    def auto_login(self) -> Optional[dict]:
        """尝试用 session.bin 恢复登录；成功返回 user dict，否则 None。

        - 自动登录被关闭时返回 None（并清除凭据文件）；
        - 会话已过期（``expires_at`` 到点）：同时删除 session.bin 与数据库
          会话行，返回 None；
        - DPAPI 不可用 / 凭据损坏 / 已被注销 / 已改密吊销时返回 None（显式
          降级，不崩溃）；数据库暂时不可读时也不删除凭据，返回 None。
        """
        with self._lock:
            if not self._auto_login_enabled():
                self._remove_session_file()
                return None

            if self._current_user is not None:
                return dict(self._current_user)

            token = self._read_session_file()
            if token is None:
                return None

            token_hash = _token_hash(token)
            row = None
            expired = False
            db_error = False
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT s.id AS session_id, s.expires_at AS expires_at, "
                    "u.id AS user_id, u.username AS username, "
                    "u.created_at AS created_at "
                    "FROM sessions s JOIN users u ON u.id = s.user_id "
                    "WHERE s.token_hash = ?",
                    (token_hash,),
                ).fetchone()
                if row is None:
                    # 数据库里没有对应会话（已 logout / 改密码吊销），凭据作废。
                    pass
                elif _is_session_expired(row["expires_at"]):
                    # 过期会话：吊销数据库行，随后一并删除本机凭据文件。
                    conn.execute(
                        "DELETE FROM sessions WHERE id = ?",
                        (row["session_id"],),
                    )
                    conn.commit()
                    expired = True
                else:
                    conn.execute(
                        "UPDATE sessions SET last_used_at = ? WHERE id = ?",
                        (_utcnow(), row["session_id"]),
                    )
                    conn.commit()
            except sqlite3.Error as exc:
                # 旧库迁移失败等极端情况：不要让应用启动直接崩溃。
                conn.rollback()
                db_error = True
                logger.warning(
                    "auth: 读取本地会话失败，已跳过本次自动登录（%s）",
                    type(exc).__name__,
                )
            finally:
                conn.close()

            if db_error:
                return None
            if row is None:
                self._remove_session_file()
                return None
            if expired:
                self._remove_session_file()
                logger.info("auth: 本地会话已过期，已清除自动登录凭据")
                return None

            user = {
                "id": int(row["user_id"]),
                "username": row["username"],
                "created_at": row["created_at"],
            }
            self._current_user = user
            self._current_token = token
            logger.info("auth: 自动登录成功")
            return dict(user)

    def logout(self) -> None:
        """退出登录：吊销当前 token 对应的数据库会话，再删除自动登录凭据。

        只删除当前 token 命中的 ``sessions`` 行（其他设备/旧会话不受影响），
        不是“只删 session.bin 文件”。
        """
        with self._lock:
            token = self._current_token
            if token is not None:
                conn = self._connect()
                try:
                    conn.execute(
                        "DELETE FROM sessions WHERE token_hash = ?",
                        (_token_hash(token),),
                    )
                    conn.commit()
                except sqlite3.Error as exc:
                    conn.rollback()
                    logger.error(
                        "auth: 注销本地会话失败（%s）", type(exc).__name__
                    )
                finally:
                    conn.close()
            self._current_user = None
            self._current_token = None
            self._remove_session_file()
            logger.info("auth: 已退出登录")

    def current_user(self) -> Optional[dict]:
        """当前登录用户（未登录返回 None）。"""
        with self._lock:
            return dict(self._current_user) if self._current_user else None

    def set_auto_login(self, enabled: bool) -> None:
        """开启/关闭自动登录，并同步 session.bin。

        - 关闭：删除 session.bin（当前内存会话保留）；
        - 开启且当前已登录：立即用内存中的 token 重新生成凭据；
        - DPAPI 不可用导致凭据写不进去时**显式降级**：记日志、写入
          ``last_auto_login_error`` 并保持无凭据文件，不抛异常（避免走
          ``app.py`` 的登录接口时变成 500），也绝不写明文。
        """
        if not isinstance(enabled, bool):
            raise TypeError("enabled 必须是 bool")

        with self._lock:
            if not enabled:
                self._set_setting(_AUTO_LOGIN_SETTING, "0")
                self._remove_session_file()
                self.last_auto_login_error = None
                self._backup_db()
                logger.info("auth: 已关闭自动登录")
                return

            token = self._current_token
            if token is not None:
                self._write_session_file(token)
            self._set_setting(_AUTO_LOGIN_SETTING, "1")
            self._backup_db()
            logger.info("auth: 已开启自动登录")

    def change_password(self, old, new) -> dict:
        """修改当前登录账号的密码；成功后吊销该账号的全部本地会话。

        包括当前会话在内，所有 ``sessions`` 行都会被删除，``session.bin`` 也会
        删除，``current_user()`` 变为 ``None``，调用方必须要求用户重新登录。

        旧密码错误时返回 ``{"ok": False, "error": "原密码不正确"}``；
        未登录时返回 ``{"ok": False, "error": "请先登录"}``。
        """
        if not isinstance(old, str) or not old:
            return _fail("原密码不能为空")
        new_error = self._check_password(new)
        if new_error is not None:
            return _fail(new_error)

        with self._lock:
            if self._current_user is None:
                return _fail("请先登录")

            row = self._fetch_user_by_id(int(self._current_user["id"]))
            if row is None:  # pragma: no cover - 账号被外部删除
                self._current_user = None
                self._current_token = None
                self._remove_session_file()
                return _fail("本地账号不存在，请重新登录")

            old_digest = _hash_password(old, bytes(row["password_salt"]))
            if not hmac.compare_digest(
                old_digest, bytes(row["password_hash"])
            ):
                return _fail("原密码不正确")

            salt = secrets.token_bytes(SALT_BYTES)
            digest = _hash_password(new, salt)
            now = _utcnow()
            user_id = int(row["id"])
            user = dict(self._current_user)

            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE users SET password_hash = ?, password_salt = ?, "
                    "password_changed_at = ? WHERE id = ?",
                    (digest, salt, now, user_id),
                )
                # 改密码后吊销该账号全部会话（含当前会话），旧 token 一律作废。
                conn.execute(
                    "DELETE FROM sessions WHERE user_id = ?", (user_id,)
                )
                conn.commit()
            except sqlite3.Error as exc:
                conn.rollback()
                logger.error(
                    "auth: 修改密码失败（%s）", type(exc).__name__
                )
                return _fail("修改密码失败，请重试")
            finally:
                conn.close()

            # 改密成功：内存会话与自动登录凭据一并清除，强制重新登录。
            self._current_user = None
            self._current_token = None
            self._remove_session_file()
            self.last_auto_login_error = None
            self._backup_db()

        logger.info("auth: 本地账号密码已修改，全部本地会话已吊销")
        return {"ok": True, "error": None, "user": user}
