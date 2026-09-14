# 따릉이 데이터 프로젝트 전체 흐름 쉬운 설명서

## 이 문서의 목적

이 문서는 데이터 엔지니어, 데이터 분석가, 백엔드 개발자가 따릉이 프로젝트를 함께 이해하기 위한 설명서다.

어려운 용어를 먼저 외우기보다 다음 질문에 답하는 방식으로 설명한다.

1. 데이터는 어디에서 오는가?
2. 가져온 데이터는 어디에 저장하는가?
3. 왜 Raw, Staging, Mart로 나누는가?
4. 데이터 분석은 무엇을 하는가?
5. 예측 모델은 무엇을 계산하는가?
6. 백엔드는 어떤 데이터를 화면에 전달하는가?
7. GCP에 배포하면 무엇이 계속 실행되는가?

---

## 1. 프로젝트를 한 문장으로 설명하면

서울시에서 따릉이 정보를 받아 깨끗하게 정리하고, 현재 자전거 수와 미래 예상 자전거 수를 백엔드가 사용할 수 있게 제공하는 프로젝트다.

```text
서울시 데이터
→ 수집
→ 원본에 가까운 형태로 저장
→ 검사하고 정리
→ 사용하기 좋은 표로 만들기
→ 데이터 분석과 예측
→ 백엔드
→ 사용자 화면
```

---

## 2. 학교 급식에 비유한 전체 구조

데이터 파이프라인을 학교 급식 준비 과정에 비유할 수 있다.

| 프로젝트 용어 | 급식 준비에 비유 | 하는 일 |
|---|---|---|
| 서울시 API | 식재료 공급처 | 따릉이 데이터를 제공한다 |
| Airflow | 급식 시간표 | 정해진 시각마다 작업을 시작한다 |
| Collector | 배달 담당자 | 외부에서 데이터를 가져온다 |
| Raw | 배송받은 식재료 창고 | 처음 받은 데이터를 보관한다 |
| Transformer | 재료 손질 담당자 | 숫자와 날짜를 올바른 형태로 바꾼다 |
| Staging | 손질된 재료 보관대 | 검사 결과와 함께 정제 데이터를 둔다 |
| Mart | 완성된 급식 배식대 | 백엔드와 분석가가 바로 사용한다 |
| Prediction | 다음 급식 수요 예상표 | 미래 대여·반납과 자전거 수를 예상한다 |
| Backend | 배식 담당자 | 필요한 결과를 골라 화면에 전달한다 |
| Frontend | 급식을 받는 학생 화면 | 지도와 숫자를 사용자에게 보여준다 |

Raw부터 Mart까지 모두 같은 데이터를 저장하는 것처럼 보이지만 역할이 다르다.

```text
Raw는 복구하기 위한 장소
Staging은 검사하고 정리하는 장소
Mart는 실제로 사용하기 위한 장소
```

---

## 3. Java 프로젝트와 비교하면

Java 백엔드를 공부했다면 다음처럼 이해하면 쉽다.

| 데이터 프로젝트 | Java에서 비슷한 역할 |
|---|---|
| Airflow DAG | `@Scheduled` 작업 |
| Collector | 외부 API를 호출하는 Client 또는 Controller |
| Transformer | Service의 검증 및 DTO 변환 |
| Loader | Repository 또는 DAO |
| PostgreSQL 테이블 | Entity가 저장되는 DB 테이블 |
| Quality Check | Validation과 통합 테스트 |
| 분석 모델 | 입력값으로 결과를 계산하는 별도 Service |
| 백엔드 API | Controller가 최종 응답 DTO를 반환하는 부분 |

다만 Airflow는 사용자의 HTTP 요청을 기다리는 서버가 아니다.

```text
Spring Controller
→ 사용자가 요청하면 실행

Airflow
→ 정해진 시간이 되면 자동 실행
```

---

## 4. 프로젝트에서 사용하는 데이터

### 4.1 따릉이 준실시간 상태

서울시 실시간 대여정보 API에서 가져온다.

주요 값은 다음과 같다.

```text
대여소 ID
대여소 이름
현재 대여 가능한 자전거 수
거치대 수
거치율
위도
경도
수집 시각
```

이 데이터는 현재 상태를 보여준다.

프로젝트에서는 10분마다 수집하므로 초 단위 실시간이 아니라 `준실시간 최신 상태`라고 표현한다.

### 4.2 대여·반납 수요 이력

`mart.station_demand_5min` 테이블에 대여소별 5분 수요를 저장한다.

```text
station_id
station_name
demand_at
rental_count
return_count
net_bike_change
```

예를 들어 다음과 같은 의미다.

```text
14:00~14:05
대여 3건
반납 1건
순변화 = 1 - 3 = -2
```

이 데이터는 약 5일 늦게 공개된다.

따라서 오늘의 현재 자전거 수를 보여주는 데이터가 아니다. 과거 패턴 분석과 모델 학습에 사용하는 데이터다.

### 4.3 관측 날씨

`mart.seoul_weather_hourly`에 실제로 관측된 서울 날씨를 저장한다.

관측 날씨는 다음 질문을 분석할 때 사용한다.

```text
비가 실제로 왔을 때 따릉이 이용량이 줄었는가?
기온이 높았을 때 이용량은 어떻게 달라졌는가?
```

미래를 예측하는 순간에는 아직 관측되지 않은 미래 날씨를 알 수 없으므로, 운영 예측에 미래 관측 날씨를 사용하면 안 된다.

### 4.4 예보 날씨

`mart.seoul_weather_forecast_hourly`에 기상청 예보를 저장한다.

중요한 시각이 두 개 있다.

```text
forecast_issued_at = 예보를 발표한 시각
forecast_at        = 예보가 가리키는 미래 시각
```

예측 모델은 예측을 실행한 시각 이전에 발표된 예보만 사용해야 한다.

미래에 발표될 예보를 미리 사용하면 시험 답을 보고 문제를 푸는 것과 같기 때문이다.

---

## 5. Airflow가 하는 일

Airflow는 여러 작업의 시간표와 실행 순서를 관리한다.

현재 코드에는 다음 DAG가 있다.

| DAG | 실행 주기 | 역할 | MVP 사용 여부 |
|---|---|---|---|
| `collect_bike_status` | 10분마다 | 따릉이 최신 상태 수집 | 사용 |
| `load_bike_trip_od` | 매일 03:00 | 약 5일 전 대여·반납 수요 적재 | 분석·재학습을 위해 사용 |
| `load_seoul_weather` | 매일 05:30 | 전날 관측 날씨 적재 | 분석·재학습을 위해 사용 |
| `load_seoul_weather_forecast` | 하루 8번 | 발표된 예보 날씨 적재 | 모델에서 사용할 때만 사용 |
| `predict_station_demand_hourly` | 매시간 | 6시간 뒤 시간 수요 예측 | 현재 MVP 제외 |

Airflow는 작업 순서도 지킨다.

```text
수집 성공
→ 변환 성공
→ DB 적재 성공
→ 품질 검사
```

앞 작업이 실패하면 뒤 작업을 실행하지 않도록 만들 수 있다.

---

## 6. 10분 상태 ETL의 자세한 흐름

ETL은 다음 세 단어의 앞글자다.

```text
Extract   = 가져오기
Transform = 바꾸고 검사하기
Load      = 저장하기
```

### 6.1 1단계: Airflow가 작업을 시작한다

매 시각 `00분`, `10분`, `20분`, `30분`, `40분`, `50분`에 상태 수집 DAG가 시작된다.

```text
14:00 실행
14:10 실행
14:20 실행
```

### 6.2 2단계: Collector가 서울시 API를 호출한다

한 번에 최대 1,000건씩 여러 페이지를 요청하고 서울 전체 대여소를 모은다.

```text
1~1,000번
1,001~2,000번
2,001번 이후
```

같은 대여소가 중복으로 들어오면 `station_id`를 기준으로 한 번만 남긴다.

### 6.3 3단계: Transformer가 값을 바꾼다

서울시 필드 이름을 우리 프로젝트의 필드 이름으로 바꾼다.

```text
stationId            → station_id
stationName          → station_name
parkingBikeTotCnt    → parking_bike_count
rackTotCnt           → rack_count
shared               → rack_rate
stationLatitude      → latitude
stationLongitude     → longitude
```

문자로 들어온 숫자를 정수와 실수로 바꾸고, 바꾸기 어려운 값은 안전하게 처리한다.

### 6.4 4단계: Raw에 저장한다

첫 저장 장소는 `raw.bike_station_status`다.

Raw를 보관하는 이유는 정제 코드에 문제가 생겼을 때 다시 처리하기 위해서다.

```text
Raw가 있음
→ 잘못된 변환 코드를 수정
→ Staging과 Mart를 다시 생성 가능

Raw가 없음
→ 과거 실시간 API 값을 다시 받을 수 없음
```

### 6.5 5단계: Staging에서 검사한다

`staging.bike_station_status_cleaned`에서 다음 내용을 확인한다.

```text
자전거 수가 음수인가?
거치대 수가 음수인가?
위도가 -90~90 범위인가?
경도가 -180~180 범위인가?
대여소 ID가 존재하는가?
```

검사 결과는 `is_valid`와 `validation_message`에 남긴다.

### 6.6 6단계: Mart 최신 상태를 갱신한다

검사를 통과한 값으로 `mart.latest_station_status`를 갱신한다.

이 테이블에는 대여소별 최신 상태 한 건만 필요하다.

예를 들어 같은 대여소가 여러 번 수집되어도 Mart에는 가장 최신 상태가 보인다.

```text
14:00 자전거 13대
14:10 자전거 11대
14:20 자전거 10대

Mart 최신 상태 = 14:20의 10대
```

### 6.7 7단계: 품질 검사를 한다

파이프라인은 다음 내용을 검사한다.

```text
Raw에 데이터가 있는가?
Staging에 데이터가 있는가?
Mart에 데이터가 있는가?
필수 값이 빠지지 않았는가?
중복 대여소가 없는가?
Raw가 Staging으로 빠짐없이 이동했는가?
Staging과 Mart의 대여소 수가 맞는가?
```

검사에 실패하면 Airflow 작업을 실패로 표시하고 Slack 실패 알림을 보낸다.

---

## 7. Raw, Staging, Mart를 모두 두는 이유

다음 예시를 보자.

서울시 API가 자전거 수 `13`을 보냈는데, 정제 코드의 실수로 `3`으로 바뀌었다고 가정한다.

```text
Raw      = 13
Staging  = 3
Mart     = 3
```

Raw가 있으면 정제 코드를 고친 뒤 다시 처리할 수 있다.

```text
Raw 13
→ 수정된 Transformer
→ Staging 13
→ Mart 13
```

하지만 운영 PostgreSQL에 Raw를 영원히 쌓으면 저장 공간이 계속 커진다.

MVP에서 합의한 목표는 다음과 같다.

```text
Raw 상태 데이터       = 최근 7일
Staging 상태 데이터   = 최근 7일
Mart 최신 상태        = 대여소별 최신 한 건
Prediction            = 최근 결과만 제한적으로 보관
오래된 학습 데이터    = 운영 DB가 아닌 별도 보관소
```

주의: 7일 자동 정리 기능은 현재 논의된 다음 구현 항목이며, 아직 운영 데이터에 적용하지 않았다.

---

## 8. 데이터 분석은 무엇을 하는가

데이터 분석은 단순히 그래프를 그리는 작업이 아니다.

다음 순서로 진행한다.

### 8.1 데이터가 믿을 만한지 검사한다

```text
날짜가 빠졌는가?
같은 데이터가 두 번 들어왔는가?
대여·반납 건수가 음수인가?
대여소 ID가 없는가?
하루에 있어야 할 5분 시각 288개가 모두 있는가?
```

데이터가 빠진 날짜를 수요 `0`으로 바꾸면 안 된다.

```text
데이터 없음 ≠ 이용자가 0명
```

### 8.2 패턴을 찾는다

다음과 같은 질문을 확인한다.

```text
출근 시간에 대여가 많은 대여소는 어디인가?
퇴근 시간에 반납이 많은 대여소는 어디인가?
평일과 주말은 어떻게 다른가?
비가 올 때 수요가 줄어드는가?
기온이 높을 때 이용량은 어떻게 달라지는가?
```

### 8.3 학습 데이터와 시험 데이터를 나눈다

시간 데이터는 무작위로 섞지 않는다.

과거로 공부하고 미래로 시험을 봐야 한다.

```text
1~5월 = 학습
6월   = 시험
```

6월 데이터를 보고 1~5월 모델을 만들면 미래의 답을 미리 본 것이 된다.

### 8.4 가장 단순한 기준선부터 만든다

복잡한 모델을 만들기 전에 쉬운 방법과 비교한다.

예를 들면 다음과 같다.

```text
10분 뒤에도 현재 자전거 수와 같다고 가정
7일 전 같은 시간과 같다고 가정
같은 요일과 시간대의 평균을 사용
```

새 모델이 이런 간단한 방법보다 좋아야 사용할 이유가 있다.

### 8.5 모델을 평가한다

MAE는 예측이 실제 값과 평균적으로 몇 대 차이 나는지 알려준다.

```text
MAE 0.5
→ 평균적으로 약 0.5대 차이

MAE 2.0
→ 평균적으로 약 2대 차이
```

숫자가 작을수록 좋다.

하지만 전체 MAE만 보면 부족하다.

```text
재고가 실제로 변한 구간의 오차
자전거가 2대 이하인 저재고를 찾아내는 비율
예측값이 계속 높거나 낮게 치우치는지
```

도 함께 확인한다.

---

## 9. 우리가 원하는 10분 예측

사용자가 원하는 것은 `앞으로 10분 동안 몇 대가 빌려지고 돌아올지`를 이용한 예상 재고다.

```text
10분 뒤 예상 자전거 수
= 현재 자전거 수
 - 앞으로 10분 예상 대여 건수
 + 앞으로 10분 예상 반납 건수
```

예를 들어 다음과 같다.

```text
현재 자전거: 13대
예상 대여:    6대
예상 반납:    2대

13 - 6 + 2 = 9대
```

### 9.1 예측 대상 시각

목표 제품 규칙은 다음 10분 경계를 사용한다.

```text
14:00~14:09에 요청 → 14:10 예측
14:10~14:19에 요청 → 14:20 예측
```

예를 들어 14:11에 화면을 열었다면 14:21이 아니라 14:20 예측을 보여준다.

### 9.2 현재 모델의 상태

현재 파이프라인의 `current_value_baseline`은 학습 모델이 아니다.

```text
현재 13대
→ 10분 뒤도 13대라고 예측
```

분석에서는 `현재 재고 - 대여 + 반납` 계산 구조가 실제 재고 변화를 매우 잘 설명한다는 것을 확인했다.

하지만 단순한 요일·시간 평균과 수요·날씨 학습 모델은 수요가 없는 구간을 과하게 예측해 전체 순재고 변화에서 현재값 유지 기준선을 이기지 못했다.

그다음 현재 재고와 최근 20분 재고 변화를 직접 학습하는 `HistGradientBoostingRegressor`를 만들었다. 이 모델은 8월 24~25일과 8월 27일 평가에서 현재값 유지 기준선보다 전체 MAE와 재고 변동 구간 MAE를 소폭 줄였다.

따라서 현재 상태는 다음과 같다.

```text
계산 구조 검증 완료
직접 10분 재고 학습 모델 후보 생성 완료
서로 다른 두 평가 구간에서 현재값 기준선 개선
연속 날짜 추가 검증 후 운영 채택 판단
```

현재 파이프라인이 적재하는 값은 여전히 baseline이다. 새 모델은 `direct_inventory_gradient_boosting_v1_candidate`라는 배포 후보이며 아직 운영 테이블에 연결되지 않았다.

---

## 10. 6시간 예측과 재배치 추천은 무엇인가

프로젝트를 진행하면서 다음 확장 기능도 만들어졌다.

```text
prediction.station_demand_hourly_forecast
→ 약 6시간 뒤 한 시간 동안의 대여·반납 수요

prediction.station_rebalance_recommendation
→ ADD_BIKES, REMOVE_BIKES, HOLD 규칙 추천
```

하지만 현재 백엔드 MVP의 확정 기능은 아니다.

재배치 추천도 실제 차량 경로, 작업자, 트럭 용량을 계산한 최적화 모델이 아니다. 단순 기준값으로 만든 초기 규칙이다.

MVP에서는 다음 두 테이블만 핵심으로 본다.

```text
mart.latest_station_status
prediction.station_demand_forecast
```

6시간 예측과 재배치 추천 테이블은 바로 삭제하지 않지만, GCP MVP 실행 흐름에서는 제외하는 방향이다.

주의: 코드에서 실행 흐름을 제거하는 작업은 아직 완료되지 않았다.

---

## 11. 백엔드가 하는 일

백엔드는 Raw나 Staging을 직접 조회하지 않는다.

주로 다음 두 결과를 사용한다.

### 11.1 현재 상태

`mart.latest_station_status`

```text
station_id
station_name
parking_bike_count
rack_count
rack_rate
latitude
longitude
location
collected_at
```

`latitude`, `longitude`는 지도 마커 표시가 쉽다.

PostGIS `location`은 가까운 대여소와 반경 검색에 사용한다.

### 11.2 10분 예측

`prediction.station_demand_forecast`

```text
station_id
forecast_target_at
predicted_parking_bike_count
predicted_rack_rate
source_collected_at
model_name
model_version
```

백엔드는 `station_id`로 현재 상태와 예측을 연결한다.

대여소 이름으로 연결하면 띄어쓰기나 이름 변경 때문에 잘못 연결될 수 있으므로 ID를 사용한다.

### 11.3 백엔드 응답 예시

```json
{
  "stationId": "ST-1234",
  "stationName": "강남역 2번 출구",
  "currentBikeCount": 13,
  "currentCollectedAt": "2026-08-25T14:00:00",
  "predictedBikeCount": 9,
  "forecastTargetAt": "2026-08-25T14:10:00",
  "latitude": 37.4979,
  "longitude": 127.0276
}
```

### 11.4 데이터가 오래됐을 때

백엔드는 `collected_at`을 확인해야 한다.

```text
현재 시각과 collected_at 차이가 작음
→ Mart 최신 상태 사용

20분 이상 오래됨
→ stale 상태 표시 또는 서울시 API fallback 검토
```

정확한 fallback 구현은 백엔드와 협의해야 한다.

---

## 12. 한 대여소 데이터가 이동하는 실제 예시

14시에 `ST-1234` 대여소에 자전거가 13대 있다고 가정한다.

### 서울시 API

```text
stationId = ST-1234
parkingBikeTotCnt = 13
```

### Raw

```text
station_id = ST-1234
parking_bike_count = 13
collected_at = 14:00
```

### Staging

```text
자전거 수가 음수가 아님
대여소 ID가 있음
위도·경도가 정상 범위
is_valid = true
```

### Mart

```text
ST-1234의 최신 자전거 수 = 13
```

### 미래 학습 모델

```text
앞으로 10분 예상 대여 = 6
앞으로 10분 예상 반납 = 2
예상 자전거 수 = 13 - 6 + 2 = 9
```

### Backend

```text
현재 13대
14:10 예상 9대
```

### Frontend

지도 마커에 현재 수량과 예상 수량을 보여준다.

---

## 13. 오류가 발생하면 어떻게 되는가

### 13.1 현재 구현된 대응

```text
API timeout 설정
HTTP·네트워크·JSON 오류 구분
실시간 수집 실패 시 Airflow 재시도
대여·반납 파일 미공개 시 4시간 간격 재시도
DB 개별 단계 트랜잭션
Mart UPSERT
품질 검사 실패 처리
최종 실패 Slack 알림
Docker 컨테이너 자동 재시작
PostgreSQL Docker Volume 유지
```

### 13.2 아직 필요한 대응

```text
Raw·Staging 7일 자동 정리
대여소 수 급감 시 Mart 갱신 중단
20분 이상 데이터 미수집 감지
GCP 디스크 사용량 알림
일일 디스크 스냅샷
Docker와 Airflow 자체 중단을 감지하는 외부 모니터링
중간 실패 배치를 이어서 처리하는 복구
```

Airflow가 꺼지면 Airflow 자신은 Slack 알림을 보낼 수 없다.

따라서 GCP Cloud Monitoring처럼 Airflow 밖에서 확인하는 감시가 필요하다.

---

## 14. GCP에 배포하면 어떻게 되는가

MVP 목표 구조는 다음과 같다.

```mermaid
flowchart LR
    API[서울시·기상청 API] --> VM[Compute Engine]
    VM --> AF[Docker Airflow]
    AF --> PG[Docker PostgreSQL]
    PG --> BE[백엔드]
    PG --> MON[Cloud Monitoring]
    VM --> GCS[Cloud Storage]
    SECRET[Secret Manager] --> VM
```

### 14.1 Compute Engine

한 대의 GCP 가상 컴퓨터다.

그 안에서 Docker Compose로 Airflow와 PostgreSQL을 실행하는 것이 MVP 방향이다.

검토한 기본 사양은 다음과 같다.

```text
e2-standard-2
2 vCPU
8GB 메모리
부팅 디스크 20~30GB
PostgreSQL 데이터 디스크 50GB
```

대규모 모델 학습과 전체 과거 데이터 backfill은 이 서버에서 동시에 실행하지 않는다.

### 14.2 Cloud Storage

과거 ZIP, Parquet, 모델 파일처럼 매번 DB에서 조회하지 않는 파일을 보관한다.

### 14.3 Secret Manager

다음 비밀값을 GitHub나 Docker 이미지에 넣지 않고 보관한다.

```text
서울시 API KEY
기상청 API KEY
DB 비밀번호
Slack Webhook URL
Airflow 비밀키
```

### 14.4 Cloud Monitoring

다음 문제를 외부에서 감시한다.

```text
VM이 꺼졌는가?
디스크가 80% 이상 찼는가?
10분 데이터가 20분 넘게 들어오지 않았는가?
```

### 14.5 Snapshot

PostgreSQL 데이터 디스크를 매일 백업하고 최근 7일 스냅샷을 유지한다.

---

## 15. 왜 로컬 25GB 전체를 GCP로 옮기지 않는가

현재 로컬 PostgreSQL은 약 25GB다.

대부분은 과거 분석용 데이터다.

```text
Raw 대여·반납 이력       약 12.1GB
Staging 대여·반납 이력   약 7.6GB
Mart 5분 수요 이력       약 4.4GB
```

백엔드는 이 25GB 전체를 읽지 않는다.

백엔드가 필요한 것은 최신 상태와 최신 10분 예측이다.

### GCP 운영 서버로 가져갈 것

```text
SQL 스키마
대여소 마스터 또는 ID 매핑
학습이 끝난 모델 파일
모델에 필요한 작은 기준 테이블
배포 후 새로 수집되는 데이터
```

### 가져가지 않을 것

```text
전체 Raw 대여·반납 이력
전체 Staging 대여·반납 이력
전체 분석 Mart
Jupyter Notebook 출력 데이터
기존 Docker Volume 전체
```

모델을 만들 때 사용한 데이터 전체가 아니라 학습 결과인 모델 파일을 배포한다.

Java에서 프로그램을 배포할 때 모든 테스트 데이터와 빌드 캐시를 서버에 복사하지 않고 완성된 JAR를 배포하는 것과 비슷하다.

---

## 16. 운영 DB 예상 용량

대여소 약 2,734곳을 10분마다 수집하면 다음과 같다.

```text
하루 약 39만 행
7일 약 276만 행
```

현재 실제 테이블 크기를 기준으로 계산하면 다음 정도다.

```text
Raw 7일               약 445MiB
Staging 7일           약 526MiB
Raw + Staging         약 971MiB
여유 공간 포함         약 1.2~1.5GB
```

Prediction, Airflow 로그, PostgreSQL 작업 공간까지 포함해도 MVP 초기 운영 데이터는 약 5~10GB 안쪽을 목표로 한다.

그래서 전체 25GB를 복사하지 않는 조건에서 50GB 데이터 디스크로 시작하는 계획을 세웠다.

---

## 17. 현재 완료된 것과 아직 남은 것

### 완료된 것

```text
서울 전체 따릉이 상태 API 수집
Raw → Staging → Mart 적재
10분 Airflow DAG
대여·반납 5분 수요 적재와 backfill
관측 날씨 적재
예보 날씨 적재와 과거 backfill
데이터 품질 검사
Slack 성공·실패 알림
분석용 EDA와 시간 수요 모델 실험
10분 재고 계산 구조 검증
상태 이력 기반 10분 재고 학습 모델 후보 검증
백엔드 데이터 계약 문서
```

### 현재 학습·협의 단계

```text
분석 결과를 백엔드 동료와 함께 이해하기
10분 예측의 정확한 화면 요구사항 확정
MVP에서 제외할 기능 확정
GCP에 가져갈 데이터 범위 확정
```

### 다음 개발 단계

```text
6시간 예측과 재배치 추천을 MVP 실행 흐름에서 제외
Raw·Staging 7일 보관 코드 구현
부분 API 응답으로 Mart가 줄어드는 문제 방어
20분 최신성 검사
직접 10분 재고 모델의 연속 날짜 walk-forward 검증
채택 시 모델 artifact와 fallback 추론 파이프라인 구현
GCP 인프라 생성과 Secret Manager 연결
백엔드 통합 테스트
```

---

## 18. 분석을 공부할 때 추천 순서

### 1단계: 데이터 한 행 이해하기

먼저 컬럼 하나씩 무슨 뜻인지 확인한다.

```sql
SELECT *
FROM mart.station_demand_5min
LIMIT 10;
```

### 2단계: 날짜별 데이터 개수 확인하기

```sql
SELECT
    demand_at::DATE AS demand_date,
    COUNT(*) AS row_count,
    COUNT(DISTINCT demand_at) AS time_count
FROM mart.station_demand_5min
GROUP BY demand_at::DATE
ORDER BY demand_date;
```

하루의 `time_count`가 288인지 확인한다.

### 3단계: 시간대별 평균 보기

```sql
SELECT
    EXTRACT(HOUR FROM demand_at) AS demand_hour,
    AVG(rental_count) AS average_rental_count,
    AVG(return_count) AS average_return_count
FROM mart.station_demand_5min
GROUP BY EXTRACT(HOUR FROM demand_at)
ORDER BY demand_hour;
```

### 4단계: 평일과 주말 비교하기

요일을 나누고 출근·퇴근 시간 패턴을 비교한다.

### 5단계: 날씨와 결합하기

```text
DATE_TRUNC('hour', demand_at) = weather_at
```

수요 시각을 한 시간으로 맞춰 관측 날씨와 연결한다.

### 6단계: 기준선 모델 만들기

먼저 `현재값 유지`, `7일 전`, `요일·시간 평균`처럼 쉬운 방법을 만든다.

### 7단계: 학습 모델과 비교하기

새 모델이 기준선보다 실제로 좋아졌는지 확인한다.

### 8단계: 백엔드가 사용할 수 있게 계약 만들기

모델 결과의 컬럼, 시각, 실패 상태와 fallback을 문서로 확정한다.

---

## 19. 꼭 기억해야 하는 핵심 열 가지

1. 실시간 상태와 5일 늦게 오는 수요 이력은 다른 데이터다.
2. 데이터가 없는 것은 수요가 0이라는 뜻이 아니다.
3. Raw는 문제가 생겼을 때 다시 처리하기 위한 복구 지점이다.
4. Staging은 검사와 정제 결과를 저장한다.
5. Mart는 분석가와 백엔드가 사용하기 쉽게 만든 결과다.
6. 미래 예측에는 예측 시점에 알 수 있었던 정보만 사용한다.
7. 새 모델은 단순한 기준선보다 좋아야 한다.
8. 현재 운영값은 baseline이고, 상태 이력 기반 학습 모델은 추가 검증 중인 배포 후보다.
9. 백엔드 MVP에는 최신 상태와 10분 예측만 필요하다.
10. GCP에는 분석용 25GB 전체가 아니라 운영에 필요한 작은 데이터만 배포한다.

---

## 20. 한 장으로 보는 최종 흐름

```mermaid
flowchart TD
    A[서울시 따릉이 API] --> B[Airflow가 10분마다 실행]
    B --> C[Collector가 데이터 수집]
    C --> D[Transformer가 타입 변환]
    D --> E[Raw에 최초 저장]
    E --> F[Staging에서 품질 검사]
    F --> G[Mart 최신 상태 갱신]
    G --> H[10분 예측 생성]
    H --> I[Prediction 저장]
    G --> J[백엔드 조회]
    I --> J
    J --> K[지도와 현재·예상 자전거 수 표시]

    L[대여·반납 5분 이력] --> M[EDA와 모델 학습]
    N[관측·예보 날씨] --> M
    M --> O[검증된 모델 파일]
    O --> H
```

이 프로젝트에서 데이터 엔지니어링, 분석, 백엔드는 서로 떨어진 일이 아니다.

```text
데이터 엔지니어링
→ 믿을 수 있는 데이터를 준비한다.

데이터 분석
→ 데이터의 패턴을 찾고 모델을 검증한다.

백엔드
→ 검증된 최신 결과를 사용자에게 안전하게 전달한다.
```

세 역할이 같은 컬럼 의미와 같은 시간 기준을 사용해야 전체 서비스가 올바르게 동작한다.
