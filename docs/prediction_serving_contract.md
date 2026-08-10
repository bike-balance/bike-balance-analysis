# 시간당 대여소 수요 예측 Serving 계약

기준일: 2026-08-10

상태: 분석 검증 및 파이프라인 구현 완료, serving 계약 v1

## 목적

이 문서는 분석에서 검증한 시간당 대여·반납 수요 예측을 데이터 파이프라인과 백엔드가 같은 의미로 구현하도록 테이블, 시간, 모델, fallback 계약을 정의합니다.

## 기존 예측 테이블과 분리

파이프라인에는 이미 `prediction.station_demand_forecast`가 있습니다. 이 테이블은 이름과 달리 미래 **대여 가능 자전거 수와 거치율**을 저장합니다.

| 구분 | 기존 테이블 | 신규 구현 테이블 |
|---|---|---|
| 테이블 | `prediction.station_demand_forecast` | `prediction.station_demand_hourly_forecast` |
| 예측 대상 | 미래 대여 가능 자전거 수·거치율 | 한 시간 동안 발생할 대여·반납 건수 |
| 입력 중심 | 준실시간 최신 상태 | 과거 수요 이력과 요일·시간 프로필 |
| 백엔드 표시 | 미래 재고 후보 | 예상 대여·반납 수요 |

기존 테이블의 이름이나 컬럼을 변경하지 않습니다. 시간당 대여 건수를 대여 가능 자전거 수로 해석하거나 두 테이블을 합치지 않습니다.

## v1 Serving 결정

| 항목 | v1 값 |
|---|---|
| 운영 모델 | 피크 안전 요일·시간 프로필 |
| `model_name` | `peak_safe_weekday_hour_profile` |
| `model_version` | `v1` |
| `model_scope` | `ALL_KNOWN_STATIONS` |
| 예측 단위 | 대여소 한 곳의 한 시간 수요 |
| 예측 시차 | 6시간 |
| `prediction_horizon_minutes` | `360` |
| 기본 상태 | `PREDICTED_PROFILE` |

상위 200개 6시간 예보 날씨 모델은 검증된 부분 범위 후보지만 v1 serving에는 섞지 않습니다. 전체 공통 예보 모델은 저활동 대여소 MAE가 11.7% 악화되어 채택하지 않았습니다.

## 시간 의미

- 모든 시각은 기존 파이프라인과 동일하게 **Asia/Seoul 기준 timezone 정보 없는 `TIMESTAMP`**를 사용합니다.
- `prediction_issued_at`은 Airflow가 사용하는 정각 기준 논리적 예측 시각입니다.
- `forecast_at`은 예측 대상 한 시간 구간의 시작 시각입니다.
- 예측 구간은 `[forecast_at, forecast_at + 1시간)`입니다.
- v1은 `forecast_at = prediction_issued_at + 6시간`입니다.
- 실제 DB 적재 시각은 `created_at`, 재실행 갱신 시각은 `updated_at`으로 구분합니다.

예를 들어 `prediction_issued_at = 2026-08-10 09:00:00`이면 `forecast_at = 2026-08-10 15:00:00`이고, 15시부터 16시 직전까지의 대여·반납 건수를 예측합니다.

## v1 예측 규칙

대여와 반납을 각각 같은 규칙으로 계산합니다.

```text
혼합 예측 = 7일 전 같은 시간 수요 × 0.25
          + 과거 같은 요일·시간 평균 × 0.75

7일 전 같은 시간 수요가 5대 이상이면
    혼합 예측 대신 7일 전 수요를 그대로 사용
```

- `mart.station_demand_5min`을 시간 단위로 합산합니다.
- 날짜가 완전 적재됐다는 기준은 해당 날짜에 서로 다른 `demand_at`이 288개 존재하는 것입니다.
- 완전 적재된 날짜 안에서 알려진 대여소의 활동 행이 없을 때만 해당 시간 수요를 0으로 해석합니다.
- 날짜 자체가 미적재 또는 불완전하면 7일 전 수요를 0으로 만들지 않습니다. 프로필 이력이 충분하면 순수 요일·시간 평균을 `FALLBACK_PROFILE`로 사용하고 원본 지연 원인을 상태에 남깁니다.
- 대여와 반납 각각에 5대 피크 안전 기준을 독립적으로 적용합니다.
- 예측값은 0 미만으로 내려가지 않게 합니다.

## 대여소 범위

백엔드가 사용하는 현재 대여소 범위와 맞추기 위해 `mart.latest_station_status`의 유효한 `station_id`를 serving 대상 목록으로 사용합니다.

- `station_id`가 빈 값 또는 `X`인 행은 제외합니다.
- 대여소의 첫 유효 수요 관측일은 완전 적재일에 속한 유효 대여소 행 중 `rental_count + return_count > 0`인 최초 날짜입니다. 특정 수요일(Wednesday)을 뜻하지 않습니다.
- 프로필 정상 경로는 첫 유효 수요 관측일부터 최신 완전 학습일까지 최소 28일이고, 해당 기간에 예측 대상과 같은 요일의 완전 적재일이 최소 4일일 때 사용합니다.
- 이 4주 기준은 신규 대여소를 너무 이르게 기존 대여소 모델에 넣지 않기 위한 운영 안전 기준이며, 성능이 별도로 검증된 튜닝값은 아닙니다.
- 프로필 평균의 분모에는 대여소 첫 유효 수요 관측일 이후의 완전 적재일만 포함해 개소 전 기간을 수요 0으로 계산하지 않습니다.
- 현재 상태에는 있지만 위 이력이 부족한 신규 대여소도 행은 남깁니다. 완전 적재된 7일 전 값이 있으면 `FALLBACK_SAME_WEEK`, 그것도 없으면 `UNAVAILABLE_NEW_STATION`으로 표시합니다.
- 예측값이 없는 대여소를 목록에서 조용히 제거하거나 0으로 응답하지 않습니다.

### 프로필 학습 cutoff

- 논리 실행별 cutoff는 `prediction_issued_at`이며, `demand_date < prediction_issued_at::DATE`인 완전 적재일만 학습 후보로 사용합니다.
- 예측 대상과 같은 요일 및 같은 시간의 수요만 프로필 합계에 사용합니다.
- 대여소별 첫 유효 수요 관측일부터 cutoff 이전까지의 서로 다른 완전 적재일 수를 분모로 사용합니다.
- 완전 적재일에 대여소 활동 행이 없으면 해당 시간 수요를 0으로 포함하지만, 미적재 또는 불완전 날짜는 합계와 분모에서 모두 제외합니다.
- `training_data_end_at`은 해당 실행에서 cutoff를 통과한 완전 적재일 중 가장 최신 날짜의 `MAX(demand_at)`입니다. 완전 적재일이 없으면 `NULL`이며, 실행 시각이나 DB 적재 시각을 넣지 않습니다.

## 구현 테이블

파이프라인은 `sql/012_create_station_demand_hourly_forecast.sql`로 아래 DDL을 구현했습니다.

```sql
CREATE TABLE IF NOT EXISTS prediction.station_demand_hourly_forecast (
    id BIGSERIAL PRIMARY KEY,
    station_id VARCHAR(50) NOT NULL,
    station_name VARCHAR(200),
    prediction_issued_at TIMESTAMP NOT NULL,
    forecast_at TIMESTAMP NOT NULL,
    prediction_horizon_minutes INTEGER NOT NULL CHECK (
        prediction_horizon_minutes > 0
    ),
    predicted_rental_count NUMERIC(10, 2) CHECK (
        predicted_rental_count IS NULL
        OR predicted_rental_count >= 0
    ),
    predicted_return_count NUMERIC(10, 2) CHECK (
        predicted_return_count IS NULL
        OR predicted_return_count >= 0
    ),
    predicted_net_bike_change NUMERIC(10, 2)
        GENERATED ALWAYS AS (
            predicted_return_count - predicted_rental_count
        ) STORED,
    model_name VARCHAR(100) NOT NULL,
    model_version VARCHAR(50) NOT NULL,
    model_scope VARCHAR(40) NOT NULL CHECK (
        model_scope IN ('ALL_KNOWN_STATIONS', 'TOP_200_STATIONS')
    ),
    prediction_status VARCHAR(40) NOT NULL CHECK (
        prediction_status IN (
            'PREDICTED_PROFILE',
            'PREDICTED_FORECAST',
            'FALLBACK_PROFILE',
            'FALLBACK_SAME_WEEK',
            'UNAVAILABLE_NEW_STATION',
            'UNAVAILABLE_SOURCE_DELAY'
        )
    ),
    status_reason TEXT,
    training_data_end_at TIMESTAMP,
    weather_forecast_issued_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_station_demand_hourly_forecast_time_order CHECK (
        forecast_at > prediction_issued_at
    ),
    CONSTRAINT ck_station_demand_hourly_forecast_values_by_status CHECK (
        (
            prediction_status IN (
                'UNAVAILABLE_NEW_STATION',
                'UNAVAILABLE_SOURCE_DELAY'
            )
            AND predicted_rental_count IS NULL
            AND predicted_return_count IS NULL
        )
        OR
        (
            prediction_status NOT IN (
                'UNAVAILABLE_NEW_STATION',
                'UNAVAILABLE_SOURCE_DELAY'
            )
            AND predicted_rental_count IS NOT NULL
            AND predicted_return_count IS NOT NULL
        )
    ),
    CONSTRAINT uq_station_demand_hourly_forecast UNIQUE (
        station_id,
        prediction_issued_at,
        forecast_at
    )
);

CREATE INDEX IF NOT EXISTS idx_station_demand_hourly_forecast_station_target
    ON prediction.station_demand_hourly_forecast (
        station_id,
        forecast_at DESC
    );

CREATE INDEX IF NOT EXISTS idx_station_demand_hourly_forecast_issue_target
    ON prediction.station_demand_hourly_forecast (
        prediction_issued_at DESC,
        forecast_at
    );

CREATE INDEX IF NOT EXISTS idx_station_demand_hourly_forecast_status
    ON prediction.station_demand_hourly_forecast (prediction_status);
```

파이프라인 레포의 구현 커밋은 `955978c`이며, 분석 계약 DDL과 차이가 없습니다. 이후 SQL은 파이프라인 레포가 최종 Source of Truth가 됩니다. 타입이나 제약을 바꿔야 하면 분석·백엔드와 먼저 의미를 확인합니다.

## 컬럼 계약

| 컬럼 | 의미 | NULL |
|---|---|---|
| `station_id` | 따릉이 대여소 ID | 불가 |
| `station_name` | 최신 상태에서 확인한 대여소명 | 가능 |
| `prediction_issued_at` | 예측에 사용할 수 있는 정보의 기준 시각 | 불가 |
| `forecast_at` | 예측 대상 한 시간 구간 시작 | 불가 |
| `prediction_horizon_minutes` | 두 시각 사이의 분 단위 차이. v1은 360 | 불가 |
| `predicted_rental_count` | 해당 한 시간의 예상 대여 건수 | unavailable 상태만 가능 |
| `predicted_return_count` | 해당 한 시간의 예상 반납 건수 | unavailable 상태만 가능 |
| `predicted_net_bike_change` | 예상 반납 minus 예상 대여 | 파생값 |
| `model_name` | 최종 값을 계산한 모델 이름. unavailable은 시도한 기본 모델 이름 | 불가 |
| `model_version` | 최종 계산 규칙 버전 | 불가 |
| `model_scope` | 모델이 검증된 대여소 범위 | 불가 |
| `prediction_status` | 정상 예측, fallback, 미생성 원인 | 불가 |
| `status_reason` | 운영자가 원인을 확인할 수 있는 설명 | 가능 |
| `training_data_end_at` | 모델 입력으로 사용한 수요 데이터의 최신 시각 | 가능 |
| `weather_forecast_issued_at` | 사용한 날씨 예보 발표시각. v1은 NULL | 가능 |

## 상태와 fallback

| 상태 | 예측값 | 사용 조건 |
|---|---|---|
| `PREDICTED_PROFILE` | 있음 | v1 프로필 모델 정상 실행 |
| `PREDICTED_FORECAST` | 있음 | 추후 검증된 날씨 모델 정상 실행 |
| `FALLBACK_PROFILE` | 있음 | 7일 전 날짜 또는 추후 날씨 입력이 없지만 4주 프로필은 정상 |
| `FALLBACK_SAME_WEEK` | 있음 | 4주 프로필 이력은 부족하지만 완전 적재된 7일 전 값은 존재 |
| `UNAVAILABLE_NEW_STATION` | NULL | 현재 대여소지만 7일 전 값과 4주 프로필 이력이 부족 |
| `UNAVAILABLE_SOURCE_DELAY` | NULL | 기존 대여소지만 프로필과 7일 전 입력을 모두 만들 수 없을 만큼 원본이 지연·불완전 |

v1의 정상 경로는 `PREDICTED_PROFILE`입니다. 7일 전 날짜가 빠졌지만 프로필이 정상이면 `FALLBACK_PROFILE`을 사용합니다. 추후 날씨 모델 serving에서도 예보 발표판이 없을 때 같은 상태를 사용하며 `status_reason`으로 fallback 원인을 구분합니다.

## 프로필 fallback 검증과 운영 상태

6월 holdout에서 7일 전 값 없이 과거 요일·시간 평균만 사용한 fallback을 추가 확인했습니다.

| 평가 구간 | 7일 전 기준 MAE | 프로필 단독 fallback MAE |
|---|---:|---:|
| 전체 행 | 1.3852 | 1.1884 |
| 수요 발생 행 | 1.7684 | 1.5375 |
| 5대 이상 수요 행 | 3.2739 | 3.3527 |

전체·수요 발생 행은 7일 전 기준보다 좋았지만 5대 이상 구간은 2.4% 나빴습니다. 따라서 프로필 단독값은 정상 피크 안전 모델을 교체하지 않고, 필요한 lag 날짜가 없을 때만 `FALLBACK_PROFILE`로 사용하며 고수요 오차를 별도 모니터링합니다.

2026-08-10 최초 점검에서는 8월 3일이 누락되어 대부분 `FALLBACK_PROFILE`이었으나, 서울시 원본 공개 확인 후 날짜 지정 backfill과 품질 검사를 완료했습니다.

| 2026-08-03 복구 항목 | 결과 |
|---|---:|
| raw 행 | 217,354 |
| staging 행 | 217,354 |
| mart 행 | 155,528 |
| 서로 다른 `demand_at` | 288 |
| 중복·음수·필수값·집계 오류 | 0 |

`prediction_issued_at = 2026-08-10 09:00:00`, `forecast_at = 2026-08-10 15:00:00` 실행의 상태 변화는 다음과 같습니다.

| 상태 | 복구 전 | 복구 후 |
|---|---:|---:|
| `PREDICTED_PROFILE` | 0 | 2,731 |
| `FALLBACK_PROFILE` | 2,730 | 0 |
| `FALLBACK_SAME_WEEK` | 0 | 3 |
| `UNAVAILABLE_NEW_STATION` | 3 | 0 |
| `UNAVAILABLE_SOURCE_DELAY` | 1 | 0 |

최종 2,734개 유효 대여소가 모두 포함됐고 `training_data_end_at`은 `2026-08-05 23:55:00`입니다. 동일 논리 시각을 다시 실행해도 총 2,734행으로 유지되어 멱등성이 확인됐습니다.

Airflow DAG는 `predict_station_demand_hourly`, 스케줄은 매시 정각(`0 * * * *`)입니다. 현재 신규 DAG는 `paused=True`이므로 운영 자동 실행 전 unpause가 필요합니다.

## 상태 결정 순서

1. 4주 프로필과 완전 적재된 7일 전 값이 모두 있으면 `PREDICTED_PROFILE`을 사용합니다.
2. 7일 전 날짜가 없지만 4주 프로필이 있으면 `FALLBACK_PROFILE`을 사용합니다.
3. 4주 프로필은 없지만 완전 적재된 7일 전 값이 있으면 `FALLBACK_SAME_WEEK`을 사용합니다.
4. 개소 후 28일 미만이거나 같은 요일 이력이 4일 미만이고 7일 전 값도 없으면 `UNAVAILABLE_NEW_STATION`입니다.
5. 신규 대여소가 아닌데 원본 지연·불완전 때문에 두 입력을 모두 만들 수 없으면 `UNAVAILABLE_SOURCE_DELAY`입니다.

fallback 행의 `model_name`은 `FALLBACK_PROFILE`일 때 `weekday_hour_profile_fallback`, `FALLBACK_SAME_WEEK`일 때 `same_week_demand_fallback`을 사용합니다.

## 멱등성과 이력

- 동일한 대여소·논리적 발표시각·대상시각을 재실행하면 같은 serving 행을 upsert합니다.
- 원본 공개 지연이 해소되어 unavailable이 정상 예측으로 바뀌어도 같은 키를 갱신합니다.
- `prediction_issued_at`이 다르면 별도 예측 이력으로 보존합니다.
- 분석용 실험 모델 결과는 serving 테이블에 적재하지 않습니다.
- 모델 교체 이력은 이후 `prediction_issued_at`의 `model_name`과 `model_version`으로 추적합니다. 같은 논리적 실행에 여러 모델 결과를 보존해야 한다면 serving 테이블이 아닌 별도 실험 테이블을 사용합니다.

## Backend 조회 계약

동일한 `forecast_at`에 여러 발표 이력이 있으면 가장 최근 `prediction_issued_at`을 선택합니다.

```sql
SELECT DISTINCT ON (station_id, forecast_at)
    station_id,
    station_name,
    prediction_issued_at,
    forecast_at,
    prediction_horizon_minutes,
    predicted_rental_count,
    predicted_return_count,
    predicted_net_bike_change,
    model_name,
    model_version,
    model_scope,
    prediction_status
FROM prediction.station_demand_hourly_forecast
WHERE forecast_at >= :from_at
  AND forecast_at < :to_at
ORDER BY
    station_id,
    forecast_at,
    prediction_issued_at DESC,
    updated_at DESC;
```

권장 API 응답 예시:

```json
{
  "stationId": "ST-10",
  "stationName": "대여소명",
  "predictionIssuedAt": "2026-08-10T09:00:00",
  "forecastAt": "2026-08-10T15:00:00",
  "predictionHorizonMinutes": 360,
  "predictedRentalCount": 2.4,
  "predictedReturnCount": 3.1,
  "predictedNetBikeChange": 0.7,
  "modelName": "peak_safe_weekday_hour_profile",
  "modelVersion": "v1",
  "modelScope": "ALL_KNOWN_STATIONS",
  "predictionStatus": "PREDICTED_PROFILE"
}
```

백엔드는 `predicted_net_bike_change`를 미래 재고 또는 재배치 필요 자전거 수로 표현하지 않습니다. 현재 재고, 운영 재배치와 사용자 이동이 별도로 존재하므로 화면에서는 예상 순유입·순유출로 설명합니다.

## 품질 기준

- `(station_id, prediction_issued_at, forecast_at)` 중복 0건
- 정상·fallback 상태의 대여·반납 예측값 NULL 0건 및 음수 0건
- unavailable 상태의 예측값은 모두 NULL
- `predicted_net_bike_change = predicted_return_count - predicted_rental_count`
- `forecast_at - prediction_issued_at = 360분`인 v1 행 100%
- 현재 대여소 목록과 예측·fallback·unavailable 상태 행의 커버리지 100%
- `PREDICTED_PROFILE`, `FALLBACK_PROFILE`, `FALLBACK_SAME_WEEK`, unavailable 상태별 행 수 기록
- `FALLBACK_PROFILE`의 고수요 오차를 후속 검증에서 별도 확인
- 미래 정보 사용 0건
- 동일 논리적 실행 재시도 후 중복 0건

## 이번 단계에서 하지 않는 일

- 전체 공통 예보 날씨 모델을 serving 모델로 채택하지 않습니다.
- 6월 결과를 보고 만든 저활동·중고활동 라우팅을 운영 규칙으로 확정하지 않습니다.
- 수요 예측만으로 미래 대여 가능 자전거 수나 재배치 수량을 계산하지 않습니다.
- 백엔드가 모델 계산이나 결측치 보정을 담당하지 않습니다.

## 근거

- [전체 대여소 수요 프로필 모델](all_station_profile_model.md)
- [전체 대여소 6시간 예보 날씨 모델 검증](all_station_forecast_model.md)
- [예보 수요 모델 운영 적용 범위](forecast_model_operational_scope.md)
- [전체 대여소 수요 프로필 모델 노트북](../notebooks/21_all_station_profile_model.ipynb)
- [전체 대여소 예보 모델 노트북](../notebooks/22_all_station_forecast_model.ipynb)
