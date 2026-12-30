# -*- coding: utf-8 -*-
import re

from sqlalchemy import Integer, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

_is_sqlite = settings.database_url.startswith("sqlite")

engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False, "timeout": 30} if _is_sqlite else {},
    pool_pre_ping=True,
)

if _is_sqlite:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - 驱动层回调
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401  确保模型已注册

    Base.metadata.create_all(engine)
    _migrate_packages()


# 旧库补列：create_all 不会给已存在的表加列，这里做幂等的 ALTER TABLE
_PKG_NEW_COLS = {
    "platform": "VARCHAR(32) DEFAULT ''",
    "item_name": "VARCHAR(128) DEFAULT ''",
    "order_no": "VARCHAR(64) DEFAULT ''",
    "order_status": "VARCHAR(32) DEFAULT ''",
    "order_source": "VARCHAR(32) DEFAULT ''",
    "order_time": "VARCHAR(32) DEFAULT ''",
    "cost": "VARCHAR(64) DEFAULT ''",
    "delivery_method": "VARCHAR(32) DEFAULT ''",
    "ship_time": "VARCHAR(32) DEFAULT ''",
    "receiver_name": "VARCHAR(64) DEFAULT ''",
    "receiver_phone": "VARCHAR(32) DEFAULT ''",
    "receiver_address": "VARCHAR(255) DEFAULT ''",
    "source_app": "VARCHAR(64) DEFAULT ''",
    "source_package": "VARCHAR(128) DEFAULT ''",
    "source_account": "VARCHAR(128) DEFAULT ''",
    "order_type": "VARCHAR(16) DEFAULT ''",
    "device_id": "VARCHAR(64) DEFAULT ''",
    "report_time": "VARCHAR(32) DEFAULT ''",
    "amount_fen": "INTEGER DEFAULT 0",
    "card_brand": "VARCHAR(64) DEFAULT ''",
    "card_face_value": "VARCHAR(32) DEFAULT ''",
    "card_no": "VARCHAR(128) DEFAULT ''",
    "card_pin": "VARCHAR(128) DEFAULT ''",
    "card_validity": "VARCHAR(32) DEFAULT ''",
    "dedupe_key": "VARCHAR(96) DEFAULT ''",
    "last_tracked_at": "DATETIME",
}


def _migrate_packages() -> None:
    if not _is_sqlite:
        return
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(packages)")}
        if not cols:
            return
        if "dedupe_key" not in cols:
            # 唯一约束从 (user_id, waybill) 改成 (user_id, dedupe_key)：SQLite 只能重建表
            _rebuild_packages(conn)
        else:
            for name, ddl in _PKG_NEW_COLS.items():
                if name not in cols:
                    conn.exec_driver_sql(f"ALTER TABLE packages ADD COLUMN {name} {ddl}")
        # 老数据去重键规整：实物 单号 -> 公司|单号（公司未知用 ?），卡券 CARD:订单号 保持不动
        _migrate_dedupe_keys(conn)


def _migrate_dedupe_keys(conn) -> None:
    """幂等去重键升级：
    - 实物快递：老键（纯单号）-> `公司|单号`
    - 虚拟卡券：老键 `CARD:订单号` -> `CARD:来源App|订单号`
    """
    from .services.packages import norm_company_key

    rows = conn.exec_driver_sql(
        "SELECT id, user_id, dedupe_key, waybill, company_code, company_name, source_app, order_no "
        "FROM packages"
    ).fetchall()
    for pid, uid, key, wb, code, name, app, order_no in rows:
        key = key or ""
        if key.startswith("CARD:"):
            if "|" in key:
                continue
            app_key = re.sub(r"\s+", "", app or "").lower() or "_"
            new_key = f"CARD:{app_key}|{(order_no or key[5:]).strip()}"
        elif wb:
            ck = norm_company_key(code or "", name or "") or "?"
            new_key = f"{ck}|{wb}"
        else:
            continue
        if new_key == key:
            continue
        exists = conn.exec_driver_sql(
            "SELECT id FROM packages WHERE user_id = ? AND dedupe_key = ? AND id <> ?", (uid, new_key, pid)
        ).first()
        if exists:
            # 撞键（同键重复记录）：给个独立后缀保留数据，后续上报会自动合并
            new_key = f"{new_key}#{pid}"
        conn.exec_driver_sql("UPDATE packages SET dedupe_key = ? WHERE id = ?", (new_key, pid))


def _rebuild_packages(conn) -> None:
    from sqlalchemy.schema import CreateIndex, CreateTable

    from .models import Package

    tbl = Package.__table__
    old_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(packages)")}
    conn.exec_driver_sql("ALTER TABLE packages RENAME TO packages__old")
    ddl = str(CreateTable(tbl).compile(dialect=engine.dialect))
    ddl = ddl.replace("CREATE TABLE packages ", "CREATE TABLE packages__new ", 1)
    conn.exec_driver_sql(ddl)
    shared = [c.name for c in tbl.columns if c.name in old_cols]
    # 旧表没有的新列必须显式给值（模型列都是 NOT NULL，默认值只在 Python 侧生效）
    ins_cols: list[str] = []
    sel_exprs: list[str] = []
    for c in tbl.columns:
        if c.name in old_cols:
            ins_cols.append(c.name)
            sel_exprs.append(c.name)
        elif c.name == "dedupe_key":
            ins_cols.append(c.name)
            sel_exprs.append("waybill")
        elif c.nullable:
            ins_cols.append(c.name)
            sel_exprs.append("NULL")
        else:
            ins_cols.append(c.name)
            sel_exprs.append("0" if isinstance(c.type, Integer) else "''")
    conn.exec_driver_sql(
        f"INSERT INTO packages__new ({', '.join(ins_cols)}) SELECT {', '.join(sel_exprs)} FROM packages__old"
    )
    conn.exec_driver_sql("UPDATE packages__new SET dedupe_key = waybill WHERE dedupe_key IS NULL OR dedupe_key = ''")
    conn.exec_driver_sql("DROP TABLE packages__old")
    conn.exec_driver_sql("ALTER TABLE packages__new RENAME TO packages")
    for idx in tbl.indexes:
        conn.exec_driver_sql(str(CreateIndex(idx).compile(dialect=engine.dialect)))
