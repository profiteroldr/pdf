"""Giriş denemesi sınırlaması (kaba kuvvet saldırılarına karşı).

Aynı e-posta + IP için belirli sayıda hatalı denemeden sonra hesap bir süre kilitlenir.
Sayaç Redis'te tutulur, böylece birden fazla API süreci aynı sayacı paylaşır.
"""

import hashlib

from redis.exceptions import RedisError

from app.config import get_settings
from app.queue import get_redis


def _key(email: str, ip: str) -> str:
    digest = hashlib.sha256(f"{email}|{ip}".encode()).hexdigest()[:32]
    return f"login_fail:{digest}"


def is_locked(email: str, ip: str) -> bool:
    try:
        count = get_redis().get(_key(email, ip))
    except RedisError:
        return False  # Redis yoksa girişi engelleme; sağlık kontrolü sorunu gösterir.
    return count is not None and int(count) >= get_settings().login_max_attempts


def register_failure(email: str, ip: str) -> None:
    s = get_settings()
    try:
        r = get_redis()
        key = _key(email, ip)
        pipe = r.pipeline()
        pipe.incr(key)
        pipe.expire(key, s.login_lock_minutes * 60)
        pipe.execute()
    except RedisError:
        pass


def reset(email: str, ip: str) -> None:
    try:
        get_redis().delete(_key(email, ip))
    except RedisError:
        pass
