#!/bin/sh
# Konteyner başlangıcı. Kullanım: entrypoint.sh api | worker | <herhangi bir komut>
set -e

case "$1" in
  api)
    # Migration'lar yalnızca API başlarken çalışır; worker API sağlıklı olunca başlar.
    alembic upgrade head
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 \
      --workers "${API_WORKERS:-2}" \
      --proxy-headers --forwarded-allow-ips="*"
    ;;
  worker)
    exec python -m app.worker.run
    ;;
  *)
    exec "$@"
    ;;
esac
