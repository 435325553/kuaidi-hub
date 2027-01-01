# -*- coding: utf-8 -*-
"""FastAPI 入口：/api/* 业务接口 + 可选托管前端构建产物（frontend/dist）。"""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .database import init_db
from .routers import accounts, auth, keys, packages, settings as settings_router, stats


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    from .database import SessionLocal
    from .models import AppSetting

    with SessionLocal() as db:
        row = db.get(AppSetting, "access_password_hash")
        settings.password_override_hash = row.value if row else None
        # 历史数据状态文案归一：已完成/已送达/已收货 → 已签收，派送中 → 待签收，拒签 → 已拒签
        from sqlalchemy import text
        db.execute(text(
            "UPDATE packages SET status_text = '已签收' "
            "WHERE status_text IN ('已完成', '已送达', '已收货', '已签收完毕')"
        ))
        db.execute(text(
            "UPDATE packages SET status_text = '待签收' "
            "WHERE status_text IN ('派送中', '派件中', '正在派送', '派件')"
        ))
        db.execute(text("UPDATE packages SET status_text = '已拒签' WHERE status_text = '拒签'"))
        db.commit()
        # 无物流单号的实物：state 不能用旧版「已完成→已签收」的错误结论，按订单状态/发货时间重算回写，
        # 否则会被「全部」视图当成已签收隐藏，也和页面显示的状态不一致
        from .models import Package
        from .services import tracking as _tk
        rows = db.query(Package).filter(
            (Package.waybill == "") | (Package.waybill.is_(None)),
            Package.order_type != "虚拟卡券",
        ).all()
        for r in rows:
            st_text, st_state = _tk.no_waybill_status(
                r.order_status or "", r.receiver_address or "", r.ship_time or "", r.status_text or ""
            )
            if (r.status_text or "") != st_text or (r.state or 0) != st_state:
                r.status_text = st_text
                r.state = st_state
        db.commit()
        # 网页「查询设置」保存的 Key 优先于环境变量
        for key, attr in (("kuaidi100_user_key", "kuaidi100_user_key"), ("kuaidi100_key", "kuaidi100_key")):
            r = db.get(AppSetting, key)
            if r is not None and (r.value or "").strip():
                setattr(settings, attr, r.value.strip())
        if settings.single_user or settings.password_login:
            from .deps import get_local_user

            get_local_user(db)
    auto_task = None
    if settings.auto_track_enabled:
        from .services.auto_track import auto_track_loop

        auto_task = asyncio.create_task(auto_track_loop())
    try:
        yield
    finally:
        if auto_task is not None:
            auto_task.cancel()
            try:
                await auto_task
            except asyncio.CancelledError:
                pass


app = FastAPI(title=settings.app_name, version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(keys.router)
app.include_router(settings_router.router)
app.include_router(packages.router)
app.include_router(accounts.router)
app.include_router(stats.router)


@app.get("/health")
def health():
    return {"status": "ok"}


# 生产模式：同一个端口托管前端 SPA（frontend/dist），无需另起静态服务器
import os

_DIST = Path(
    os.environ.get(
        "KUAIDI_FRONTEND_DIST",
        str(Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"),
    )
)
if _DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=str(_DIST / "assets")), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        # API 路径不走 SPA 回退，避免把 404 的接口错误吞掉
        if full_path.startswith(("api/", "docs", "redoc", "openapi.json")):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        target = _DIST / full_path
        if full_path and target.is_file():
            return FileResponse(str(target))
        return FileResponse(str(_DIST / "index.html"))
