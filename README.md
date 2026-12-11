# Citizen-MS Integration

Oracle bazasındakı **FIN** və **doğum tarixi** məlumatlarını oxuyur, onları yoxlayır və Citizen-MS servisinə sorğu göndərərək hər qeydin nəticəsini izləyir.

## İş prinsipi

```
Oracle → FIN/DOB oxuma & validation → Citizen-MS sorğuları (batch) → progress izləmə
```

1. **Validation** — "Bazadan yüklə" düyməsi ilə FIN və DOB bazadan oxunur, etibarlı və etibarsız qeydlər ayrılır. Citizen-MS-ə sorğu getmir.
2. **Processing** — yalnız etibarlı qeydlər Citizen-MS-ə göndərilir. Sorğular background job kimi işləyir.
3. **Status** — job-un gedişatı `job_id` ilə izlənilir (hansı batch, nə qədər qalıb, faiz).

## Məlumat mənbəyi

Qeydlər `CITIZEN_DB_TABLE` cədvəlindən oxunur (`SELECT * FROM <cədvəl>`). FIN və doğum tarixi sütunları adına görə avtomatik tapılır (böyük/kiçik hərf fərqi yoxdur):

| Sahə | Qəbul olunan sütun adları |
|------|---------------------------|
| FIN | `FIN`, `FIN_CODE`, `PIN`, `PIN_NO`, `PIN_CODE` |
| Doğum tarixi | `DOB`, `BIRTH_DATE` |

Lazım olsa `CITIZEN_DB_QUERY` ilə öz sorğunuzu verə bilərsiniz (məs. `SELECT FIN_CODE, BIRTH_DATE FROM ... WHERE ...`).
`row` — sorğu nəticəsindəki sıra nömrəsidir (1-dən başlayır).

Validation qaydaları:

- **FIN** — dəqiq 7 simvol, yalnız hərf və rəqəm, boşluq olmadan
- **DOB** — boş olmamalı, gələcək tarix və 1900-dən əvvəl olmamalı
- **Təkrar FIN** — ikinci dəfə rast gəlinən FIN etibarsız sayılır

Etibarsız qeydlər səbəbinə görə qruplaşdırılır: `FIN`, `DOB`, `FIN_DOB`.

Limit: maksimum **5000** qeyd.

## API

Base URL: `http://127.0.0.1:8000`

| Metod | Endpoint | Təyinat |
|-------|----------|---------|
| POST | `/citizen/validate` | Bazadakı qeydləri yoxlayır, statistika və etibarsız qeydləri qaytarır |
| POST | `/citizen/process` | Processing job başladır, `job_id` qaytarır |
| GET | `/citizen/status/{job_id}` | Job-un gedişatını qaytarır |

Batch ölçüsü **100**, hər batch daxilində **5** paralel sorğu, sorğu timeout-u **10 saniyə**.

## Quraşdırma

`.env` faylı layihənin kök qovluğunda olmalıdır (nümunə: `.env.example`, git-ə commit edilmir):

```env
CITIZEN_SERVICE_URL=...
CITIZEN_AUTH_USERNAME=...
CITIZEN_AUTH_PASSWORD=...

ORACLE_USER=...
ORACLE_PASSWORD=...
ORACLE_HOST=...
ORACLE_PORT=1521
ORACLE_SERVICE_NAME=...
CITIZEN_DB_TABLE=SCHEMA.TABLE_NAME
# optional — CITIZEN_DB_TABLE əvəzinə
CITIZEN_DB_QUERY=SELECT ...
```

DB dəyişənlərindən biri yoxdursa və ya bazaya qoşulmaq alınmırsa, `/citizen/validate` və `/citizen/process` **503** qaytarır.

Bu dəyişənlərdən biri yoxdursa, `/citizen/process` **503** qaytarır.

### Backend

```bash
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Swagger: http://127.0.0.1:8000/docs

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Website: http://localhost:5173 (`/citizen` sorğuları Vite tərəfindən backend-ə yönləndirilir)

## Deploy (Docker / Kubernetes)

Bir image həm saytı, həm API-ni təqdim edir (port **8000**). `.env` image-ə daxil edilmir — dəyişənlər Kubernetes Secret-dən gəlir.

```bash
# 1. Image
docker build -t <registry>/citizen-ms:<versiya> .
docker push <registry>/citizen-ms:<versiya>

# 2. Secret (.env faylından)
kubectl create secret generic citizen-ms-secrets --from-env-file=.env

# 3. Deployment + Service (k8s/deployment.yaml-da image-i dəyişin)
kubectl apply -f k8s/deployment.yaml
```

- Sayt: `/`, API: `/citizen/*`, Swagger: `/docs`, health: `/health`
- **replicas: 1** saxlanmalıdır — job progress pod-un yaddaşında saxlanılır.
- Pod-un Oracle (`1521`) və Citizen-MS hostlarına şəbəkə çıxışı olmalıdır.
- Lokal yoxlama: `docker run --env-file .env -p 8080:8000 citizen-ms` → http://localhost:8080

## Texnologiyalar

**Backend** — FastAPI, Oracle (python-oracledb), Pandas, OpenPyXL, Requests, Pydantic
**Frontend** — React 19, Vite
