# Bike Balance Analysis

`bike-balance-data-pipeline`이 적재한 따릉이 데이터를 분석하는 레포입니다.

이 레포는 ETL과 Airflow를 실행하지 않습니다. PostgreSQL의 `mart` 테이블을 읽어 EDA, 시각화, 분석 리포트를 만드는 역할만 담당합니다.

## 현재 단계

현재 단계에서는 아래 수요 분석 환경을 준비합니다.

- PostgreSQL 연결 설정
- 5분 수요 mart 조회 함수
- 데이터 품질과 수요 패턴을 확인하는 Jupyter Notebook
- 분석 결과를 저장할 `reports/` 폴더

현재 기준 조회 테이블은 `mart.station_demand_5min`입니다. 이 테이블은 대여소별 5분 단위 대여·반납 건수를 제공하며, 과거 분석과 예측 학습에 사용합니다. 서울시 원본 데이터는 약 5일 지연되어 제공됩니다.

## 폴더 구조

```text
bike-balance-analysis/
├─ docs/
│  └─ analysis_data_contract.md
├─ notebooks/
│  ├─ 01_demand_data_quality.ipynb
│  └─ 02_demand_patterns.ipynb
├─ reports/
├─ src/
│  ├─ config/
│  │  └─ settings.py
│  └─ data/
│     ├─ demand_reader.py
│     └─ postgres_reader.py
├─ .env.example
├─ .gitignore
├─ requirements.txt
└─ README.md
```

## 실행 준비

Python 3.11을 사용합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
Copy-Item .env.example .env
```

`.env.example`에는 안전한 로컬 연결 기본값만 들어 있습니다. DB 이름, 사용자, 비밀번호는 빈 값으로 제공되므로 복사한 `.env` 파일에서만 입력합니다. `.env` 파일은 Git에 올리지 않습니다.

파이프라인 레포의 PostGIS 컨테이너가 실행 중이어야 합니다.

```powershell
cd C:\path\to\bike-balance-data-pipeline
docker compose up -d postgres
```

분석 레포로 돌아와 Jupyter를 실행합니다.

```powershell
cd C:\path\to\bike-balance-analysis
jupyter lab
```

아래 순서로 노트북을 열고 위에서부터 실행합니다.

1. `notebooks/01_demand_data_quality.ipynb`
2. `notebooks/02_demand_patterns.ipynb`

테이블과 컬럼 기준은 [분석 데이터 계약](docs/analysis_data_contract.md)을 확인합니다.

시간대 패턴은 하루치 데이터로도 확인할 수 있습니다. 요일별 패턴은 최소 7일, 안정적인 수요 분석과 예측은 가능한 한 몇 개월의 backfill 데이터가 쌓인 뒤 진행하는 것을 권장합니다.

## 향후 분석 단계

1. 시간대, 요일, 대여소별 대여·반납 패턴을 분석합니다.
2. 순감소 대여소와 반납 집중 후보를 확인합니다.
3. 비, 기온, 습도 같은 날씨 데이터를 결합해 영향도를 검증합니다.
4. 분석 결과를 리포트와 시각화로 정리합니다.
5. 검증된 변수를 예측 모델의 입력값으로 연결합니다.
