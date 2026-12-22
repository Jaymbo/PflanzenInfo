FROM python:3.12-slim

WORKDIR /app

# Nur die für den Betrieb nötigen Dateien ins Image
COPY pflanzen_mcp.py index.html favicon.svg ./
COPY css ./css
COPY js ./js
COPY data/flora_austriaca_full.json ./data/flora_austriaca_full.json
RUN python3 -c "import gzip, pathlib; p = pathlib.Path('data/flora_austriaca_full.json'); pathlib.Path(str(p) + '.gz').write_bytes(gzip.compress(p.read_bytes(), compresslevel=6))"
COPY deploy/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Gemeinsamer Zustand + Standardliste liegen im Volume (bleiben bei Updates erhalten)
ENV PFLANZEN_STATE_FILE=/app/shared_data/shared_state.json \
    PFLANZEN_LIST_FILE=/app/shared_data/ki_liste.json

VOLUME ["/app/shared_data"]
EXPOSE 8766

ENTRYPOINT ["/entrypoint.sh"]
