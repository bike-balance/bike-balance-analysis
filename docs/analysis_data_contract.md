# Analysis Data Contract

이 문서는 `bike-balance-data-pipeline`이 제공하는 수요 분석 mart의 소비자 계약입니다. 원본 계약의 관리 주체는 데이터 파이프라인 레포입니다.

## 기본 테이블

분석과 예측 학습은 `mart.station_demand_5min`을 우선 사용합니다.

| 컬럼 | 타입 | 설명 |
| --- | --- | --- |
| `station_id` | `VARCHAR(50)` | 분석 기준 대여소 ID |
| `station_name` | `VARCHAR(200)` | 대여소 이름 |
| `demand_at` | `TIMESTAMP` | 5분 집계 시각 |
| `rental_count` | `INTEGER` | 해당 대여소에서 출발한 대여 건수 |
| `return_count` | `INTEGER` | 해당 대여소로 도착한 반납 건수 |
| `net_bike_change` | `INTEGER` | `return_count - rental_count` |

## 해석 기준

- `net_bike_change`가 음수면 해당 시간대에 대여가 더 많아 자전거가 순감소한 것입니다.
- `net_bike_change`가 양수면 반납이 더 많아 자전거가 순증가한 것입니다.
- `(station_id, demand_at)` 조합은 중복되지 않습니다.
- 서울시 원본 데이터는 약 5일 지연되어 제공되므로, 현재 상태가 아니라 분석·예측 학습용 이력으로 사용합니다.

## 분석 전 확인

- 분석 기간의 시작·종료 시각과 대여소 수를 확인합니다.
- 음수 승객 수, 필수 ID·시간 결측, 원본 중복은 파이프라인 staging에서 검증됩니다.
- 파이프라인의 `sql/checks/002_bike_trip_od_quality_checks.sql` 결과를 함께 확인합니다.

서울시 원본 ZIP은 예정일보다 늦게 공개될 수 있으므로 실행일 기준 5일 전 데이터가 항상 존재한다고 가정하지 않습니다. 특정 날짜가 mart에 없으면 수요 0이 아니라 원본 미공개 또는 적재 대기 상태일 수 있습니다.

분석 시작 전 실제 최신 적재 날짜를 확인합니다.

```sql
SELECT
    MAX(demand_at)::DATE AS latest_data_date
FROM mart.station_demand_5min;
```

## 서울 시간별 관측 날씨

과거 날씨 결합 분석은 `mart.seoul_weather_hourly`을 사용합니다. 현재 기준 관측 지점은 서울 `108`입니다.

| 컬럼 | 설명 |
| --- | --- |
| `weather_at` | Asia/Seoul 기준 시간 단위 관측 시각 |
| `weather_station_id` | 기상 관측 지점 ID |
| `temperature_c` | 기온(섭씨) |
| `precipitation_mm` | 시간 강수량(mm) |
| `humidity_pct` | 상대습도(%) |
| `wind_speed_mps` | 풍속(m/s) |
| `snowfall_cm` | 적설량(cm) |
| `weather_condition` | 원본 날씨 상태 코드 |

수요 데이터와 다음 조건으로 결합합니다.

```sql
DATE_TRUNC('hour', demand_at) = weather_at
AND weather_station_id = '108'
```

강수량과 적설량의 NULL은 임의로 0으로 바꾸지 않습니다. `weather_condition`은 코드 의미표가 확인되기 전까지 모델 입력에서 제외합니다.

현재 mart는 과거 관측 날씨이므로 회고 분석과 학습에 사용합니다. 미래 수요를 운영 환경에서 예측하려면 예측 시점에 실제로 제공됐던 예보 날씨가 별도로 필요합니다.

## 서울 시간별 예보 날씨

운영 예측용 날씨는 `mart.seoul_weather_forecast_hourly`을 사용합니다. 관측 날씨 테이블과 달리 예보가 발표된 시각과 예보 대상 시각을 함께 보존합니다.

| 컬럼 | 설명 |
| --- | --- |
| `forecast_issued_at` | 예보가 발표된 시각 |
| `forecast_at` | 예보가 대상으로 하는 미래 시각 |
| `grid_x`, `grid_y` | 예보 지점 격자 좌표 |
| `temperature_c` | 예보 기온(섭씨) |
| `precipitation_mm` | 예보 강수량(mm) |
| `precipitation_probability_pct` | 강수확률(%) |
| `humidity_pct` | 예보 상대습도(%) |
| `wind_speed_mps` | 예보 풍속(m/s) |
| `snowfall_cm` | 예보 적설량(cm) |
| `sky_condition_code` | 하늘 상태 원본 코드 |
| `precipitation_type_code` | 강수 형태 원본 코드 |

같은 `forecast_at`에 여러 발표판이 존재할 수 있습니다. 모델 예측에는 `prediction_issued_at` 이후에 발표된 예보를 사용하지 않고, 그 이전에 확인 가능했던 가장 최신 발표판만 선택합니다.

```sql
SELECT DISTINCT ON (forecast_at, grid_x, grid_y)
    *
FROM mart.seoul_weather_forecast_hourly
WHERE forecast_issued_at <= :prediction_issued_at
  AND forecast_at >= :start_at
  AND forecast_at < :end_at
  AND grid_x = :grid_x
  AND grid_y = :grid_y
ORDER BY
    forecast_at,
    grid_x,
    grid_y,
    forecast_issued_at DESC;
```

강수량과 적설량의 NULL은 임의로 0으로 바꾸지 않습니다. 원본 상태 코드의 의미가 확인되지 않은 경우 모델 입력에서 제외합니다.

2026-08-10 기준 청운효자동 격자 `60/127`의 2026년 과거 발표판 backfill이 완료됐습니다. 분석 코드의 `read_seoul_hourly_forecast_as_of` 함수는 예측 대상 시각에서 지정한 예측 시차를 뺀 시각을 `prediction_issued_at`으로 두고, 그때까지 발표된 최신 예보 한 건만 선택합니다. 6·12·24시간 후보 모두 시점 누수 0건을 확인했으며, 원본 결측은 NULL로 유지합니다. 이 테이블은 일별 적재로 계속 늘어나므로 분석 실행 때 실제 최소·최대 시각과 결합률을 다시 확인합니다.
