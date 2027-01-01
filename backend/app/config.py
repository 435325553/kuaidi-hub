# -*- coding: utf-8 -*-
"""应用配置：全部从环境变量读取，密钥不落代码。"""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("KUAIDI_DATA_DIR", str(BASE_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_jwt_secret() -> str:
    env = os.environ.get("KUAIDI_JWT_SECRET")
    if env:
        return env
    # 开发环境：首次启动生成并写入 data/.jwt_secret，重启后 token 不失效
    f = DATA_DIR / ".jwt_secret"
    if f.exists():
        return f.read_text(encoding="utf-8").strip()
    s = secrets.token_urlsafe(48)
    f.write_text(s, encoding="utf-8")
    return s


class Settings:
    app_name = "快递管家"
    database_url = os.environ.get(
        "KUAIDI_DATABASE_URL",
        "sqlite:///" + (DATA_DIR / "kuaidi.db").as_posix(),
    )
    jwt_secret = _load_jwt_secret()
    jwt_alg = "HS256"
    access_ttl_min = int(os.environ.get("KUAIDI_ACCESS_TTL_MIN", "30"))
    refresh_ttl_days = int(os.environ.get("KUAIDI_REFRESH_TTL_DAYS", "14"))
    cors_origins = [
        o.strip()
        for o in os.environ.get("KUAIDI_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if o.strip()
    ]
    kuaidi100_timeout = float(os.environ.get("KUAIDI100_TIMEOUT", "15"))
    # 快递100 开放平台 API Key（可选）；不填用公开接口的每日免费额度；可在网页「查询设置」覆盖
    kuaidi100_key = os.environ.get("KUAIDI100_KEY", "").strip()
    # 快递100 个人版 API Key（微信小程序「快递100」→ 我的 → API KEY 申请，100 次/天）；网页「查询设置」可填
    kuaidi100_user_key = os.environ.get("KUAIDI100_USER_KEY", "").strip()
    # 同一单号重复查询的最小间隔（分钟）：期间重复上报/刷新走本地缓存，不消耗上游额度
    track_ttl_min = int(os.environ.get("KUAIDI_TRACK_TTL_MIN", "30"))
    # YYB 微信小程序查快递通道：YYB 服务地址 + 微信账号 ref 列表（逗号分隔，轮询使用；留空 = 关闭）
    yyb_server = os.environ.get("KUAIDI_YYB_SERVER", "").strip().rstrip("/")
    yyb_refs = os.environ.get("KUAIDI_YYB_REFS", "").strip()
    # 单用户免登录模式（默认开启）：所有请求归到本机账号，不需要注册/登录
    single_user = os.environ.get("KUAIDI_SINGLE_USER", "1") == "1"
    # 访问密码：非空即开启「单密码登录」（不要邮箱，输密码就能进）；留空则回到免登录
    auth_password = os.environ.get("KUAIDI_AUTH_PASSWORD", "").strip()
    # 单密码登录后 token 有效期（天）
    auth_ttl_days = int(os.environ.get("KUAIDI_AUTH_TTL_DAYS", "30"))
    # 容器内置定时查物流（默认每 3 小时一轮，串行低频；设 KUAIDI_AUTO_TRACK_ENABLED=0 关闭）
    auto_track_enabled = os.environ.get("KUAIDI_AUTO_TRACK_ENABLED", "1") == "1"
    auto_track_interval_hours = max(0.01, float(os.environ.get("KUAIDI_AUTO_TRACK_INTERVAL_HOURS", "3")))
    auto_track_gap_sec = max(0.0, float(os.environ.get("KUAIDI_AUTO_TRACK_GAP_SEC", "8")))
    auto_track_start_delay_sec = max(0.0, float(os.environ.get("KUAIDI_AUTO_TRACK_START_DELAY_SEC", "60")))
    login_max_failures = int(os.environ.get("KUAIDI_LOGIN_MAX_FAILURES", "10"))
    login_fail_window_sec = int(os.environ.get("KUAIDI_LOGIN_FAIL_WINDOW", "600"))
    # 网页修改密码后写入数据库的 bcrypt 哈希（启动时从 app_settings 载入），优先于环境变量里的初始密码
    password_override_hash: str | None = None

    @property
    def password_login(self) -> bool:
        return bool(self.auth_password) or bool(self.password_override_hash)


settings = Settings()
