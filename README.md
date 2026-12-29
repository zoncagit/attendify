# Attendify

Attendance tracking with face recognition, QR codes or manual entry.

A teacher creates a class and its groups. Students join with a group code. The
teacher then opens a session, and students check in by looking at the camera or
by scanning a QR code with their phone. Attendance can be corrected, absences
excused, and everything exported to Excel.

**Built with** FastAPI, Socket.IO, SQLAlchemy, PostgreSQL with pgvector, Keras,
OpenCV, and plain HTML, CSS and JavaScript.

## Run it with Docker

```sh
cp backend/.env.example backend/.env    # then set SECRET_KEY
docker compose up --build
```

Open <http://localhost:8000>. Until you configure SMTP, verification codes and
reset links appear in the log: `docker compose logs app`.

## Run it without Docker

You need Python 3.12 and PostgreSQL with
[pgvector](https://github.com/pgvector/pgvector#installation).
`docker compose up -d db` gives you the database only.

```sh
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                # then set SECRET_KEY
alembic upgrade head
uvicorn app.main:app --reload
```

The app serves the pages, the API (`/api/v1`, documented at `/docs`) and
Socket.IO, so there is no separate frontend server.

If you create the database yourself, enabling pgvector takes a superuser: run
`CREATE EXTENSION vector;` once, or let a superuser run the migration.

## Tests

Tests need a PostgreSQL database called `attendify_test`. **They erase it.** Set
`TEST_DATABASE_URL` to use another one; its name must end in `_test`.

```sh
docker compose exec db createdb -U attendify attendify_test
cd backend && pytest
```

## Changing the face model

1. Put the new file in `backend/ai/model/` and set `FACE_MODEL_PATH` in `.env`.
   Both `.keras` and HDF5 (`.h5`) files work.
2. Set the preprocessing to match how the model was trained:
   - `FACE_COLOR_ORDER`: `bgr` or `rgb`
   - `FACE_PIXEL_RANGE`: `0_1`, `-1_1` or `0_255`
3. Measure it on photos of people it was not trained on, one folder per person:

   ```sh
   python ai/scripts/evaluate_model.py path/to/photos
   ```

   Set `FACE_THRESHOLD` to the suggested value.
4. Restart the app. Everyone sets up their face again: embeddings from different
   models can't be compared, so the old ones are ignored.

The model must take one RGB or BGR face crop of any fixed size and return one
vector. Vectors are normalised and compared by L2 distance. If it uses custom
layers, register them in `load_keras_model` in `app/services/face.py`.

> **The bundled model is not accurate enough for real use.** On the public LFW
> photos it picks the right person out of 230 only 2.5% of the time. Use QR or
> manual sessions until it is replaced.

When training, feed the network the same crops as the app: OpenCV Haar
detections, normalised **once**.

## Going live

- Set `ENVIRONMENT=production`, `PUBLIC_URL` and the SMTP settings.
- Use HTTPS. Browsers only allow the camera on HTTPS or localhost.
- Change the database password in `docker-compose.yml`.
- Run a single worker: rate limits and Socket.IO connections live in memory.
- Behind a reverse proxy, forward WebSockets and the `Host` header, and start
  uvicorn with `--forwarded-allow-ips` set to the proxy's address.
- Face data is biometric data, which is specially protected by law in many
  countries. Only embeddings are stored, never photos, and people can delete
  theirs in Settings. Asking for consent is still up to you.
- There is no liveness check: someone could hold up a photo of a classmate.
  Keep face sessions supervised.

## Layout

```
backend/
  app/
    main.py          the app
    models.py        database tables
    routers/         REST API
    realtime/        Socket.IO: face setup and camera scanning
    services/        face recognition, attendance rules, email, Excel
  ai/                face model, face detector, evaluation script
  alembic/           database migrations
  frontend/          pages, scripts and styles
  tests/
```
