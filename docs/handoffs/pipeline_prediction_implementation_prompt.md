# 데이터 파이프라인 전달 프롬프트: 시간당 수요 예측 v1

아래 내용을 `bike-balance-data-pipeline` 작업에 전달합니다.

```text
너는 bike-balance-data-pipeline 레포의 데이터 엔지니어링 작업을 담당한다.

중요:
- 작업 전 반드시 AGENTS.md를 먼저 읽고 지침을 따른다.
- 실제 사용 중인 로컬 dev 브랜치와 git status를 확인한다.
- 현재 dev는 origin/dev보다 로컬 커밋이 앞설 수 있으므로 기존 로컬 커밋을 잃지 않는다.
- AGENTS.md는 수정하지 않는다.
- git add . 또는 git add -A를 사용하지 않는다.
- 변경 파일만 명시적으로 git add 한다.
- 로컬 dev 커밋까지만 진행하고 push하지 않는다.
- 실제 API KEY, DB 비밀번호, Slack Webhook을 코드·문서·로그에 쓰지 않는다.

배경:
- 분석 레포에서 전체 기존 대여소의 피크 안전 요일·시간 프로필 모델이 검증됐다.
- 6월 holdout에서 7일 전 기준선보다 전체 MAE 10.2%, 5대 이상 수요 MAE 6.7% 개선됐다.
- 전체 공통 6시간 예보 모델은 전체 MAE는 3.4% 좋아졌지만 저활동 대여소가 11.7% 악화되어 채택하지 않았다.
- v1 serving은 날씨 모델을 섞지 않고 전체 기존 대여소에 피크 안전 프로필 모델만 사용한다.

중요한 기존 계약:
- 기존 prediction.station_demand_forecast는 미래 대여 가능 자전거 수와 거치율 테이블이다.
- 이번 모델은 한 시간 동안의 대여·반납 수요를 예측한다.
- 기존 테이블과 컬럼을 변경하거나 재사용하지 않는다.

이번 작업 목표:
시간당 대여·반납 수요 예측 v1을 계산하고 별도 prediction 테이블에 멱등 적재하는 파이프라인을 구현한다.

1. 신규 SQL migration
- 현재 SQL 번호 다음 번호를 사용한다. 현재 기준 후보는 sql/012_create_station_demand_hourly_forecast.sql이다.
- 신규 테이블명은 prediction.station_demand_hourly_forecast다.
- 분석 레포 docs/prediction_serving_contract.md의 DDL과 의미를 기준으로 구현한다.
- 핵심 컬럼:
  station_id, station_name,
  prediction_issued_at, forecast_at, prediction_horizon_minutes,
  predicted_rental_count, predicted_return_count,
  predicted_net_bike_change,
  model_name, model_version, model_scope,
  prediction_status, status_reason,
  training_data_end_at, weather_forecast_issued_at,
  created_at, updated_at
- predicted_net_bike_change는 predicted_return_count - predicted_rental_count다.
- 기존 prediction.station_demand_forecast와 prediction.station_rebalance_recommendation은 변경하지 않는다.

2. v1 시간 계약
- 모든 시각은 기존 파이프라인처럼 Asia/Seoul 기준 timezone 없는 TIMESTAMP다.
- prediction_issued_at은 Airflow 논리적 정각이다.
- forecast_at은 prediction_issued_at + 6시간이다.
- prediction_horizon_minutes는 360이다.
- 예측값은 [forecast_at, forecast_at + 1시간) 구간의 예상 건수다.

3. v1 모델 규칙
- mart.station_demand_5min을 시간 단위로 합산한다.
- 날짜 완전 적재 기준은 서로 다른 demand_at 288개다.
- 대여와 반납을 각각 계산한다.
- 혼합 예측 = 7일 전 같은 시간 수요 * 0.25 + 과거 같은 요일·시간 평균 * 0.75
- 해당 방향의 7일 전 같은 시간 수요가 5 이상이면 혼합값 대신 7일 전 값을 사용한다.
- 결과는 0 미만이 되지 않게 한다.
- 완전 적재된 날짜에서 알려진 대여소의 활동 행이 없는 경우만 수요 0으로 본다.
- 날짜 자체가 미적재·불완전하면 7일 전 수요를 0으로 만들지 않는다. 4주 프로필이 정상이면 순수 요일·시간 평균을 FALLBACK_PROFILE로 사용한다.

4. 대여소와 상태
- serving 대상은 mart.latest_station_status의 유효한 station_id다. 빈 값과 X는 제외한다.
- 4주 프로필과 완전 적재된 7일 전 값이 모두 있으면 PREDICTED_PROFILE이다.
- 7일 전 날짜가 없지만 4주 프로필이 있으면 FALLBACK_PROFILE이며 순수 요일·시간 평균을 사용한다.
- 첫 유효 수요 관측일은 완전 적재일의 유효 대여소 행 중 rental_count + return_count > 0인 최초 날짜이며, 특정 수요일(Wednesday)을 뜻하지 않는다.
- 프로필 정상 조건은 첫 유효 수요 관측일부터 최신 완전 학습일까지 최소 28일이고, 같은 요일의 완전 적재일이 최소 4일인 경우다.
- 프로필 평균 분모는 대여소 첫 유효 수요 관측일 이후, prediction_issued_at 날짜 전까지의 같은 요일 완전 적재일만 사용해 개소 전 기간을 0으로 만들지 않는다.
- training_data_end_at은 해당 실행에서 cutoff를 통과한 최신 완전 적재일의 MAX(demand_at)이며, 완전 적재일이 없으면 NULL이다.
- 4주 프로필 이력은 부족하지만 완전한 7일 전 값이 있으면 FALLBACK_SAME_WEEK를 사용한다.
- 7일 전 값도 없는 신규 대여소: UNAVAILABLE_NEW_STATION, 예측값 NULL
- 신규 대여소가 아닌데 프로필과 7일 전 입력을 모두 만들 수 없는 원본 지연·불완전: UNAVAILABLE_SOURCE_DELAY, 예측값 NULL
- 정상 경로 model_name은 peak_safe_weekday_hour_profile이다. FALLBACK_PROFILE은 weekday_hour_profile_fallback, FALLBACK_SAME_WEEK는 same_week_demand_fallback을 사용한다. unavailable은 시도한 기본 모델 이름을 기록한다.
- model_version은 v1, model_scope는 ALL_KNOWN_STATIONS다.
- PREDICTED_FORECAST는 추후 날씨 모델용으로 스키마에 허용하되 v1에서 만들지 않는다.
- 현재 DB 점검에서는 2026-08-03이 미적재이고 4주 프로필 가능 대여소가 2,730곳이었다. 구현 검증 시 대부분 FALLBACK_PROFILE이 나오는 이유를 오류로 오해하지 말고, 8월 3일 backfill 필요성도 별도로 보고한다.

5. 코드 구조
- 기존 패턴을 따라 predictor, loader, quality, DAG 책임을 분리한다.
- 프로필 계산과 상태 판정은 초보자도 테스트 가능한 작은 함수로 나눈다.
- bulk upsert를 사용한다.
- 동일 station_id + prediction_issued_at + forecast_at 재실행은 모델명이나 상태가 바뀌어도 같은 serving 행을 중복 없이 갱신한다.
- 실험용 전체 공통 날씨 모델은 구현하지 않는다.

6. Airflow
- 시간당 한 번 실행하는 별도 DAG를 작성한다.
- catchup 기본값은 False로 두고 수동 logical date 실행이 가능해야 한다.
- quality task는 예측 적재 성공 후에만 실행한다.
- 성공·실패 Slack 알림은 기존 notifier 패턴을 재사용한다.
- 성공 메시지에는 table, prediction_issued_at, forecast_at, PREDICTED_PROFILE/FALLBACK_PROFILE/FALLBACK_SAME_WEEK/unavailable 상태별 행 수를 넣는다.

7. 품질 검사
- station_id + prediction_issued_at + forecast_at 키 중복 0건
- 정상·fallback 예측값 NULL과 음수 0건
- unavailable 상태의 예측값은 NULL
- net 계산 불일치 0건
- v1 horizon 360분 불일치 0건
- 현재 유효 대여소 대비 상태 행 커버리지 100%
- 동일 logical date 재실행 중복 0건

8. 테스트
- 혼합 예측
- 5대 피크 안전 규칙을 대여·반납 각각 검사
- 완전 적재일의 활동 없음은 0 처리
- 원본 날짜 불완전은 UNAVAILABLE_SOURCE_DELAY
- 신규 대여소는 UNAVAILABLE_NEW_STATION
- 동일 logical date 재실행
- 빈 입력
- DB insert 실패 메시지
- DAG import

9. 문서
- README, docs/db_schema.md, docs/backend_data_contract.md, docs/analysis_data_contract.md를 갱신한다.
- 시간당 수요가 미래 재고나 재배치 수량이 아니라는 점을 명시한다.
- 실제 환경변수 값은 문서에 쓰지 않는다.

10. 작업 후 확인
- 관련 테스트
- python compile 검사
- Airflow DAG import 오류
- git diff --check
- git status와 git log -1
- 변경 파일만 명시적으로 git add
- 로컬 dev 커밋
- push 금지

커밋 메시지:
✨ feat : 시간당 대여소 수요 예측 파이프라인 추가

완료 후 알려줄 내용:
- 변경 파일 목록
- 최종 테이블 DDL과 분석 계약 차이
- 모델 계산과 fallback 상태별 행 수
- DAG 스케줄과 logical time 예시
- 실행한 테스트
- 커밋 해시
- 분석·백엔드에 전달할 변경사항
```
