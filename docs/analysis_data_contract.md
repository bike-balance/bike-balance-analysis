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
