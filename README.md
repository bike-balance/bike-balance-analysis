# Bike Balance Analysis

`bike-balance-data-pipeline`이 적재한 따릉이 데이터를 분석하는 레포입니다.

이 레포는 ETL과 Airflow를 실행하지 않습니다. PostgreSQL의 `mart` 테이블을 읽어 EDA, 시각화, 분석 리포트를 만드는 역할만 담당합니다.

## 현재 단계

현재 단계에서는 아래 수요 분석을 실행할 수 있습니다.

- PostgreSQL 연결 설정
- 5분 수요 mart 조회 함수
- 전체 적재 기간의 중복, 결측, 음수 값, 날짜 누락을 확인하는 Jupyter Notebook
- 관측일 기준 시간대·요일 평균 수요와 대여소별 순증감 후보 분석
- 평일 출근·퇴근 시간의 대여소별 유출·유입 압력과 반복 비율 분석
- 월별 데이터 적재율과 대여소 불균형 후보의 순위 안정성 분석
- 상위 활동 대여소 200곳의 시간 수요 예측 기준선과 시간 순서 기반 평가
- 대여소·시간·요일·7일 전 수요를 사용하는 날씨 없는 첫 학습 모델
- 고정 대여소 200곳을 대상으로 한 3~6월 walk-forward 안정성 검증
- 서울 108 시간별 관측 날씨 결합과 날씨 모델 walk-forward 비교
- 기온·강수·습도와 서울 전체 시간 수요의 관계를 설명하는 한국어 분석
- 날씨 없는 모델의 대여소·시간대·수요 크기별 오차 진단
- 1~2월 수요 흐름으로 고정한 대여소 유형별 3~6월 모델 오차 진단
- 3~5월 후보 선택과 6월 holdout을 분리한 피크 가중 모델 실험
- 6월 holdout의 대여소 유형별 기본·피크 가중 모델 성능 비교
- 주말 주간형에서 피크 가중 모델로 오차가 커진 7개 대여소의 시간대별 진단
- 악화 대여소 7곳의 1~5월·5월·6월 실제 수요 프로필 변화 진단
- 악화 대여소 7곳의 6월 수요 변화와 관측 날씨·공휴일 결합 진단
- 악화 대여소 7곳의 날씨 없음·관측 날씨 모델 구간별 비교
- 공식 2026년 상반기 공휴일 수요 비교와 공휴일 특성 모델 실험
- 예측 시점 이전 발표판만 사용하는 6·12·24시간 예보 모델 비교와 6월 holdout 검증
- 상위 200개 예보 모델의 서울 전체 대여소·수요 적용 범위 감사
- 7일 전 수요와 요일·시간 프로필을 사용하는 전체 대여소 기본 모델 검증
- 전체 대여소 공통 6시간 예보 모델의 순차 검증과 저활동 대여소 안전성 평가
- 시간당 대여·반납 수요 예측 serving 계약과 파이프라인·백엔드 인계 문서
- 고정 10분 경계의 대여·반납 분해식과 재고 예측 기준선 검증
- 최근 20분 상태 변화로 10분 뒤 재고를 직접 예측하는 Gradient Boosting 배포 후보
- 분석 결과를 저장할 `reports/` 폴더
- 운영 기준과 예보 날씨 후보의 채택 조건을 정리한 모델 권고안

현재 기준 조회 테이블은 `mart.station_demand_5min`입니다. 이 테이블은 대여소별 5분 단위 대여·반납 건수를 제공하며, 과거 분석과 예측 학습에 사용합니다. 서울시 원본 데이터는 약 5일 지연되어 제공됩니다.

지금까지의 데이터 품질, 수요 패턴, 불균형, 모델, 날씨와 공휴일 실험 결과는 [2026년 상반기 따릉이 수요 분석 리포트](reports/2026_h1_bike_demand_analysis.md)에 정리돼 있습니다. 현재 운영 비교 기준과 예보 날씨 모델의 채택 조건은 [따릉이 수요 예측 모델 권고안](reports/model_recommendation.md)을 확인합니다.

데이터 수집부터 분석, 예측, 백엔드 조회와 GCP 배포까지의 전체 흐름을 처음 공부한다면 [따릉이 데이터 프로젝트 전체 흐름 쉬운 설명서](docs/bike_balance_end_to_end_guide.md)를 먼저 읽습니다.

## 폴더 구조

```text
bike-balance-analysis/
├─ docs/
│  ├─ analysis_data_contract.md
│  ├─ forecast_model_operational_scope.md
│  ├─ all_station_profile_model.md
│  ├─ all_station_forecast_model.md
│  ├─ prediction_serving_contract.md
│  ├─ ten_minute_inventory_forecast.md
│  ├─ direct_ten_minute_inventory_model.md
│  └─ handoffs/
│     └─ pipeline_prediction_implementation_prompt.md
├─ notebooks/
│  ├─ 01_demand_data_quality.ipynb
│  ├─ 02_demand_patterns.ipynb
│  ├─ 03_station_imbalance_patterns.ipynb
│  ├─ 04_station_imbalance_stability.ipynb
│  ├─ 05_hourly_demand_baseline.ipynb
│  ├─ 06_hourly_demand_model.ipynb
│  ├─ 07_hourly_demand_walk_forward.ipynb
│  ├─ 08_weather_model_comparison.ipynb
│  ├─ 09_observed_weather_demand_impact.ipynb
│  ├─ 10_no_weather_model_error_diagnostics.ipynb
│  ├─ 11_peak_weighted_model_experiment.ipynb
│  ├─ 12_public_holiday_model_experiment.ipynb
│  ├─ 13_station_type_error_diagnostics.ipynb
│  ├─ 14_station_type_peak_weighted_model_comparison.ipynb
│  ├─ 15_weekend_daytime_weighted_model_station_diagnostics.ipynb
│  ├─ 16_worsened_station_demand_profile_drift.ipynb
│  ├─ 17_worsened_station_weather_holiday_diagnostics.ipynb
│  ├─ 18_worsened_station_observed_weather_model_comparison.ipynb
│  ├─ 19_forecast_weather_model_comparison.ipynb
│  ├─ 20_forecast_model_station_coverage.ipynb
│  ├─ 21_all_station_profile_model.ipynb
│  ├─ 22_all_station_forecast_model.ipynb
│  ├─ 23_ten_minute_inventory_forecast.ipynb
│  └─ 24_direct_ten_minute_inventory_model.ipynb
├─ reports/
│  ├─ assets/
│  ├─ 2026_h1_bike_demand_analysis.md
│  └─ model_recommendation.md
├─ src/
│  ├─ config/
│  │  └─ settings.py
│  ├─ data/
│  │  ├─ demand_reader.py
│  │  ├─ postgres_reader.py
│  │  ├─ ten_minute_demand_reader.py
│  │  ├─ ten_minute_inventory_reader.py
│  │  ├─ ten_minute_status_reader.py
│  │  └─ weather_reader.py
│  ├─ features/
│  │  └─ calendar.py
│  ├─ models/
│  │  ├─ baseline.py
│  │  ├─ hourly_demand_model.py
│  │  ├─ all_station_forecast_model.py
│  │  ├─ ten_minute_demand_model.py
│  │  ├─ ten_minute_inventory_model.py
│  │  └─ direct_inventory_model.py
│  ├─ direct_inventory_training.py
│  ├─ ten_minute_demand_training.py
│  └─ ten_minute_inventory_analysis.py
├─ tests/
│  ├─ test_direct_inventory_model.py
│  ├─ test_ten_minute_demand_model.py
│  └─ test_ten_minute_inventory_model.py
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
3. `notebooks/03_station_imbalance_patterns.ipynb`
4. `notebooks/04_station_imbalance_stability.ipynb`
5. `notebooks/05_hourly_demand_baseline.ipynb`
6. `notebooks/06_hourly_demand_model.ipynb`
7. `notebooks/07_hourly_demand_walk_forward.ipynb`
8. `notebooks/08_weather_model_comparison.ipynb`
9. `notebooks/09_observed_weather_demand_impact.ipynb`
10. `notebooks/10_no_weather_model_error_diagnostics.ipynb`
11. `notebooks/11_peak_weighted_model_experiment.ipynb`
12. `notebooks/12_public_holiday_model_experiment.ipynb`
13. `notebooks/13_station_type_error_diagnostics.ipynb`
14. `notebooks/14_station_type_peak_weighted_model_comparison.ipynb`
15. `notebooks/15_weekend_daytime_weighted_model_station_diagnostics.ipynb`
16. `notebooks/16_worsened_station_demand_profile_drift.ipynb`
17. `notebooks/17_worsened_station_weather_holiday_diagnostics.ipynb`
18. `notebooks/18_worsened_station_observed_weather_model_comparison.ipynb`
19. `notebooks/19_forecast_weather_model_comparison.ipynb`
20. `notebooks/20_forecast_model_station_coverage.ipynb`
21. `notebooks/21_all_station_profile_model.ipynb`
22. `notebooks/22_all_station_forecast_model.ipynb`
23. `notebooks/23_ten_minute_inventory_forecast.ipynb`
24. `notebooks/24_direct_ten_minute_inventory_model.ipynb`

테이블과 컬럼 기준은 [분석 데이터 계약](docs/analysis_data_contract.md)을 확인합니다.

시간대 패턴은 하루치 데이터로도 확인할 수 있습니다. 요일별 패턴은 최소 7일, 안정적인 수요 분석과 예측은 가능한 한 몇 개월의 backfill 데이터가 쌓인 뒤 진행하는 것을 권장합니다.

원본에서 `station_id='X'`로 제공되는 미확인 대여소는 실제 대여소 순위에서 제외합니다. 유효한 ID에 대여소명만 누락된 경우에는 같은 ID에서 확인되는 이름으로 보완해 수요 집계에 포함합니다.

서울시 원본 ZIP은 예정된 날짜보다 늦게 공개될 수 있습니다. 분석 전 `mart.station_demand_5min`의 최신 `demand_at`과 날짜별 적재 여부를 확인하고, 적재되지 않은 날짜를 수요 0으로 채우지 않습니다. 월별 안정성 분석은 달력 날짜 대비 관측 날짜가 80% 이상인 달만 기본 비교 대상으로 사용합니다.

시간 수요 기준선은 학습 기간 활동량 상위 200개 대여소를 대상으로 평가합니다. 원본이 정상 적재된 날짜만 24시간 격자로 확장하며, 그 안에서 기록이 없는 대여소·시간만 실제 수요 0으로 처리합니다. 최근 정상 월을 테스트 기간으로 분리해 미래 수요가 학습 데이터에 섞이지 않도록 합니다.

첫 학습 모델은 `HistGradientBoostingRegressor`를 사용합니다. 대여소, 시간, 요일, 계절 흐름과 각 예측 시점에 이미 확인 가능한 7일 전 대여·반납 수요를 입력값으로 사용하며, 대여와 반납을 별도로 예측합니다.

Walk-forward 검증은 2026년 1~2월에서 선택한 동일한 대여소 200곳을 유지합니다. 3월부터 6월까지 매달 테스트 월 이전 데이터로 모델을 다시 학습하며, 모델과 기준선은 7일 전 수요가 존재하는 동일한 행에서 비교합니다.

날씨 없는 모델의 오차 진단은 같은 3~6월 평가 행을 사용합니다. 대여소와 시간대별 MAE, WAPE, 과대·과소 예측을 함께 확인하며, 이용량이 많은 곳에서 절대 오차가 자연스럽게 커지는 점을 분리해 해석합니다.

대여소 유형별 오차 진단은 평가 기간보다 앞선 1~2월 수요 흐름만으로 200곳을 방향 전환형, 아침 유출형, 아침 유입형, 주말 주간형과 기타형으로 고정합니다. 3~6월에는 같은 walk-forward 예측 행에서 유형별 MAE, WAPE와 반복 고오차 구성을 비교합니다. 주말 주간형은 이용 시간 특성을 나타내는 이름이며 관광·여가 목적을 직접 의미하지 않습니다.

피크 가중 모델 실험은 학습 수요 상위 10% 행의 가중치를 높입니다. 3~5월에서 후보를 선택하고 6월을 holdout으로 남겨 전체 MAE와 21대 이상 수요의 MAE·편향을 비교합니다. 현재 선택된 가중치 2.0은 추가 계절 검증 전까지 운영 확정 모델이 아닌 실험 후보입니다.

유형별 피크 가중 비교에서도 6월은 후보 선택에 사용하지 않습니다. 가중치 2.0은 다섯 유형 모두의 21대 이상 MAE를 5.7~8.6% 줄였지만, 주말 주간형은 전체 MAE가 0.2% 나빠지고 평일 아침 피크 MAE가 7.9% 증가했습니다. 이 유형은 16곳 중 9곳만 개선돼 대여소별 부작용을 추가로 확인해야 합니다.

주말 주간형 대여소별 진단에서는 전체 MAE가 악화된 7곳을 따로 확인합니다. 이들을 합치면 평일 아침 피크 MAE는 0.347대 증가한 반면 저녁 피크는 0.022대 감소했습니다. 12시는 7곳 모두 악화돼 가중 모델이 이미 높던 아침·낮 예측값을 더 높인 영향이 핵심이었습니다. 이 7곳은 6월 결과로 선택했으므로 같은 6월에서 만든 대응 규칙을 최종 성능으로 평가하지 않습니다.

악화 대여소의 실제 수요 프로필을 비교하면 6월은 1~5월 평균보다 대여소별 전체 수요가 30.9~46.1% 높았습니다. 다만 직전 5월보다 평일 낮과 주말 주간 수요는 약 34%, 저녁은 10.0% 줄었고 아침은 11.6% 늘었습니다. 최근 수요 조정과 시간대를 구분하지 않은 일괄 가중치가 함께 부작용에 영향을 준 후보이며, 인과관계로 단정하지 않습니다.

날씨·공휴일 결합 진단은 5월의 같은 대여소·요일·시간 평균을 6월 기준 수요로 사용했습니다. 6월 양의 강수 시간은 32시간으로 5월 75시간보다 적었고, 30도 이상 시간은 62시간으로 5월 9시간보다 많았습니다. 평일 낮·주말 주간의 대여소·시간별 음의 차이 중 관측된 강수·고온·공휴일 구간 비중은 45.1%였지만 기타 시간에도 감소가 남았습니다. 강수량 값 없음은 무강수로 바꾸지 않았으므로 기타 시간을 완전한 무강수로 해석하지 않습니다.

같은 1~5월 학습 데이터와 6월 평가 행에서 날씨 없음·관측 날씨 모델을 비교하면 악화 대여소 7곳의 통합 MAE는 5.024에서 4.464로 11.2% 줄었고 7곳 모두 개선됐습니다. 주말 주간과 평일 저녁은 각각 19.0%, 14.9% 개선됐지만 평일 아침과 낮은 10.6%, 12.7% 악화됐습니다. 강수 확인 구간은 76.6% 개선된 반면 고온 구간은 23.5% 악화됐으며, 30도 이상 시간은 학습 구간 9시간과 6월 62시간으로 분포 차이가 컸습니다. 관측 날씨 결과는 예보 모델 성능이 아닌 회고적 상한선입니다.

공휴일 모델 실험은 한국천문연구원 월력요항, 국가법령정보센터 공휴일 규정과 선거관리위원회 일정을 기준으로 2026년 1~6월 공휴일을 관리합니다. 3~5월에서는 공휴일 MAE가 3.5% 나빠졌고 6월에서는 8.7% 좋아져 기간별 방향이 달랐습니다. 공휴일 여부 하나만으로 명절, 대체공휴일, 기념일과 선거일을 같은 방식으로 처리하기 어려우므로 현재는 운영 모델 입력값 채택을 보류합니다.

날씨 결합 분석은 `mart.seoul_weather_hourly`의 서울 108 관측값을 사용합니다. 강수량과 적설량 NULL은 0으로 채우지 않으며, 의미표가 없는 날씨 상태 코드는 모델에서 제외합니다. 관측 날씨를 사용한 결과는 회고적 성능이므로 운영 예측에는 예측 시점에 제공되는 예보 날씨가 필요합니다.

관측 날씨 영향 분석은 서울 전체 유효 대여소의 시간 수요를 사용합니다. 월·평일 여부·시간대별 평균을 100으로 둔 보정 수요 지수로 기온, 강수, 습도와 수요의 관계를 비교하며, 관계를 인과관계로 표현하지 않습니다.

운영 예보 날씨는 `mart.seoul_weather_forecast_hourly`을 사용합니다. 같은 예보 대상 시각의 발표판을 모두 보존하며, 분석에서는 예측 시점 이전에 발표된 최신 예보만 선택합니다. 6·12·24시간 후보를 3~5월로 비교한 결과 6시간 예측을 선택했고, 6월 holdout에서 통합 MAE가 2.956에서 2.777로 6.0% 줄었습니다. 21대 이상 고수요 MAE는 10.5% 줄고 200곳 중 196곳이 개선됐지만 평일 낮은 4.1% 악화됐습니다.

이 결과의 직접 적용 범위는 1~2월 활동량 상위 200개 대여소입니다. 이들은 3~6월 활성 대여소 2,808곳 중 일부이며 전체 수요의 24.0%를 담당했습니다. 따라서 현재 모델을 서울 전체 예측이라고 표현하지 않으며, 상세 범위는 [예보 수요 모델 운영 적용 범위](docs/forecast_model_operational_scope.md)를 따릅니다.


전체 대여소 기본 모델은 7일 전 수요 25%와 과거 요일·시간 평균 75%를 혼합하고, 7일 전 수요가 5대 이상이면 7일 전 값을 유지합니다. 6월 전체 MAE는 10.2%, 5대 이상 수요 MAE는 6.7% 줄었고 저·중·고활동 집단이 모두 개선됐습니다. 6월 활성 대여소 수요 커버리지는 100%였습니다. 상세 규칙은 [전체 대여소 수요 프로필 모델](docs/all_station_profile_model.md)을 따릅니다.

전체 대여소 공통 6시간 예보 모델은 6월 전체 MAE를 프로필보다 3.4% 줄였지만 저활동 집단 MAE가 11.7% 악화됐습니다. 따라서 전체 공통 모델 채택은 보류하고, 기존 프로필을 전체 기본 후보로 유지합니다. 상세 결과는 [전체 대여소 6시간 예보 모델](docs/all_station_forecast_model.md)을 따릅니다.

운영 연동용 테이블, 시간 의미와 fallback 기준은 [시간당 대여소 수요 예측 serving 계약](docs/prediction_serving_contract.md)에 정리했습니다. 파이프라인 구현과 8월 3일 누락 복구가 완료됐습니다.

10분 뒤 대여 가능 자전거 수는 `현재 재고 - 예상 대여 + 예상 반납` 구조로 검증합니다. 수요·날씨 모델은 피크 구간에서 개선됐지만 전체 순재고 변화 기준을 통과하지 못했습니다. 이후 현재 재고와 최근 20분 변화를 직접 학습한 모델은 정수 재고 기준으로 8월 24~25일 전체 MAE를 0.6275에서 0.6217로, 8월 27일 최신 구간을 0.4645에서 0.4621로 줄였습니다. 아직 운영 모델은 바꾸지 않았으며, `direct_inventory_gradient_boosting_v1_candidate`의 근거와 남은 조건은 [상태 이력 기반 10분 재고 예측 모델](docs/direct_ten_minute_inventory_model.md)을 따릅니다.

## 전체 대여소 예보 모델 검증 완료

station_id 범주 수 제한 없이 전체 대여소를 다루는 모델까지 검증했습니다. 예보 날씨의 추가 신호는 확인됐지만 활동량 집단별 안전 기준을 통과하지 못했으므로, 분석 단계에서 무리하게 하나의 모델로 통합하지 않습니다.

## 향후 단계

1. 직접 10분 재고 모델을 최소 일주일 이상의 연속 상태 이력에서 walk-forward 검증합니다.
2. 전체 MAE, 재고 변동 구간 MAE, 저재고 재현율 개선이 반복되면 파이프라인에 배포 후보를 전달합니다.
3. 채택 모델의 artifact 버전, fallback, 고정 10분 경계와 백엔드 조회 시각을 통합 테스트합니다.
4. 수요·날씨 모델은 재고 모델의 보조 특성으로 다시 검증하되 미래 정보 누출을 허용하지 않습니다.
