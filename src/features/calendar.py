from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd


KASI_2026_CALENDAR_URL = "https://www.kasi.re.kr/kor/post/newsMaterial/32031"
PUBLIC_HOLIDAY_RULE_URL = (
    "https://law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1033028575"
)
LOCAL_ELECTION_SCHEDULE_URL = (
    "https://su.nec.go.kr/su/bbs/B0000263/view.do?category1=su"
    "&deleteCd=0&menuNo=200001&nttId=273718&pageIndex=1"
)
CALENDAR_START = date(2026, 1, 1)
CALENDAR_END = date(2026, 6, 30)


@dataclass(frozen=True)
class PublicHoliday:
    holiday_date: date
    holiday_name: str
    source_url: str


PUBLIC_HOLIDAYS_2026_H1 = (
    PublicHoliday(date(2026, 1, 1), "신정", PUBLIC_HOLIDAY_RULE_URL),
    PublicHoliday(date(2026, 2, 16), "설날 연휴", KASI_2026_CALENDAR_URL),
    PublicHoliday(date(2026, 2, 17), "설날", KASI_2026_CALENDAR_URL),
    PublicHoliday(date(2026, 2, 18), "설날 연휴", KASI_2026_CALENDAR_URL),
    PublicHoliday(date(2026, 3, 1), "삼일절", KASI_2026_CALENDAR_URL),
    PublicHoliday(date(2026, 3, 2), "삼일절 대체공휴일", KASI_2026_CALENDAR_URL),
    PublicHoliday(date(2026, 5, 5), "어린이날", PUBLIC_HOLIDAY_RULE_URL),
    PublicHoliday(date(2026, 5, 24), "부처님오신날", KASI_2026_CALENDAR_URL),
    PublicHoliday(
        date(2026, 5, 25),
        "부처님오신날 대체공휴일",
        KASI_2026_CALENDAR_URL,
    ),
    PublicHoliday(
        date(2026, 6, 3),
        "제9회 전국동시지방선거일",
        LOCAL_ELECTION_SCHEDULE_URL,
    ),
    PublicHoliday(date(2026, 6, 6), "현충일", PUBLIC_HOLIDAY_RULE_URL),
)


def add_public_holiday_features(
    frame: pd.DataFrame,
    timestamp_column: str = "demand_at",
) -> pd.DataFrame:
    if timestamp_column not in frame.columns:
        raise ValueError(f"Required column is missing: {timestamp_column}")

    featured = frame.copy()
    if featured.empty:
        featured["holiday_name"] = pd.Series(dtype="object")
        featured["is_public_holiday"] = pd.Series(dtype="int8")
        return featured

    timestamps = pd.to_datetime(featured[timestamp_column], errors="coerce")
    if timestamps.isna().any():
        raise ValueError(f"{timestamp_column} contains an invalid timestamp.")

    observed_dates = timestamps.dt.date
    if observed_dates.min() < CALENDAR_START or observed_dates.max() > CALENDAR_END:
        raise ValueError(
            "The public holiday calendar currently supports only "
            f"{CALENDAR_START} through {CALENDAR_END}."
        )

    holiday_names = {
        holiday.holiday_date: holiday.holiday_name
        for holiday in PUBLIC_HOLIDAYS_2026_H1
    }
    featured["holiday_name"] = observed_dates.map(holiday_names)
    featured["is_public_holiday"] = (
        featured["holiday_name"].notna().astype("int8")
    )
    return featured


def build_public_holiday_reference() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "holiday_date": holiday.holiday_date,
                "holiday_name": holiday.holiday_name,
                "source_url": holiday.source_url,
            }
            for holiday in PUBLIC_HOLIDAYS_2026_H1
        ]
    )
