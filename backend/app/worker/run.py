"""Worker'ı başlatır: python -m app.worker.run

Worker kuyruktaki işleri çalıştırır. Ayrıca ayrı bir süreçte küçük bir zamanlayıcı
çalışır: otomatik yedek alır ve süresi dolan dışa aktarma dosyalarını siler.
Birden fazla worker çalışsa da Redis kilidi sayesinde bu işler bir kez yapılır.

Zamanlayıcı bilerek iş parçacığı (thread) değil ayrı süreçtir: RQ her işi
fork ile yeni bir süreçte çalıştırır; fork anında başka bir iş parçacığının
tuttuğu kilit (ör. içe aktarma kilidi) yeni süreçte sonsuza kadar kilitli kalır
ve iş donar.
"""

import logging
import multiprocessing
import os
import time
from datetime import UTC, datetime, timedelta

from redis.exceptions import RedisError
from rq import Worker

from app.config import get_settings
from app.queue import get_queue, get_redis

log = logging.getLogger("zamanlayici")
TICK_SECONDS = 600
LAST_BACKUP_KEY = "tarama:son_otomatik_yedek"


def cleanup_exports() -> int:
    """Süresi dolan dışa aktarma dosyalarını siler."""
    from app import storage

    limit = time.time() - get_settings().export_keep_days * 86400
    removed = 0
    docs = storage.absolute("documents")
    if not docs.exists():
        return 0
    for f in docs.glob("*/exports/*"):
        if f.is_file() and f.stat().st_mtime < limit:
            f.unlink(missing_ok=True)
            removed += 1
    return removed


def maybe_backup() -> bool:
    """Son otomatik yedekten bu yana yeterli süre geçtiyse yedek işi gönderir."""
    from app.db import SessionLocal
    from app.worker.jobs import enqueue_from_worker

    s = get_settings()
    if s.backup_interval_hours <= 0:
        return False
    r = get_redis()
    last = r.get(LAST_BACKUP_KEY)
    now = datetime.now(UTC)
    if last and now - datetime.fromisoformat(last.decode()) < timedelta(hours=s.backup_interval_hours):
        return False
    # Aynı anda birden fazla worker yedek başlatmasın
    if not r.set("tarama:yedek_kilidi", "1", nx=True, ex=3600):
        return False
    r.set(LAST_BACKUP_KEY, now.isoformat())
    with SessionLocal() as db:
        enqueue_from_worker(db, "backup", timeout=6 * 3600, params={"automatic": True})
    log.info("Otomatik yedek kuyruğa eklendi.")
    return True


def scheduler_main(parent_pid: int) -> None:
    """Ayrı süreçte çalışan zamanlayıcı; ana worker kapanınca kendisi de kapanır."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    delay = 30  # ilk kontrol worker açıldıktan kısa süre sonra
    while True:
        end = time.monotonic() + delay
        while time.monotonic() < end:
            if os.getppid() != parent_pid:
                return
            time.sleep(2)
        delay = TICK_SECONDS
        try:
            maybe_backup()
            removed = cleanup_exports()
            if removed:
                log.info("%d eski dışa aktarma dosyası silindi.", removed)
        except (RedisError, OSError) as exc:
            log.warning("Zamanlayıcı hatası: %s", exc)
        except Exception:
            log.exception("Zamanlayıcı hatası")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    s = get_settings()
    s.storage_dir.mkdir(parents=True, exist_ok=True)
    # "spawn": temiz bir Python süreci; worker'ın durumunu (kilitler, bağlantılar) devralmaz.
    scheduler = multiprocessing.get_context("spawn").Process(
        target=scheduler_main, args=(os.getpid(),), name="zamanlayici", daemon=True
    )
    scheduler.start()
    try:
        Worker([get_queue()], connection=get_redis()).work(with_scheduler=False)
    finally:
        scheduler.terminate()


if __name__ == "__main__":
    main()
