\from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import seaborn as sns
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_absolute_percentage_error, r2_score, root_mean_squared_error
from sklearn.model_selection import train_test_split
import streamlit as st

# ---------------------------------------------------------
# 1. 페이지 기본 설정
# ---------------------------------------------------------
st.set_page_config(
    page_title="다이아몬드 가격 분석 및 예측 보고서",
    page_icon="💎",
    layout="wide",
)


# ---------------------------------------------------------
# 2. 데이터 로드 및 정제 (캐싱 적용)
# ---------------------------------------------------------
@st.cache_data
def load_and_prepare_data():
  base_dir = Path(__file__).resolve().parent
  clean_path = base_dir / "diamonds_clean.csv"
  raw_path = base_dir / "diamonds.csv"

  if clean_path.exists():
    df = pd.read_csv(clean_path)
  else:
    if raw_path.exists():
      raw = pd.read_csv(raw_path)
    else:
      # GitHub 저장소에 CSV 파일이 없을 경우 seaborn 내장 diamonds 원본 자동 로드
      raw = sns.load_dataset("diamonds")

    # 1단계: 중복 146건 제거
    raw = raw.drop_duplicates(keep="first").reset_index(drop=True)
    # 2단계: 치수 이상치 22건 제거
    mask = (
        (raw["x"] == 0)
        | (raw["y"] == 0)
        | (raw["z"] == 0)
        | (raw["y"] > 20)
        | (raw["z"] > 10)
    )
    df = raw[~mask].reset_index(drop=True)

  df["log_carat"] = np.log(df["carat"])
  df["log_price"] = np.log(df["price"])

  cut_cats = ["Fair", "Good", "Very Good", "Premium", "Ideal"]
  color_cats = ["J", "I", "H", "G", "F", "E", "D"]
  clarity_cats = ["I1", "SI2", "SI1", "VS2", "VS1", "VVS2", "VVS1", "IF"]

  df["cut"] = pd.Categorical(df["cut"], categories=cut_cats, ordered=True)
  df["color"] = pd.Categorical(
      df["color"], categories=color_cats, ordered=True
  )
  df["clarity"] = pd.Categorical(
      df["clarity"], categories=clarity_cats, ordered=True
  )

  return df


@st.cache_resource
def train_model(df):
  dummies = pd.get_dummies(
      df[["cut", "color", "clarity"]], drop_first=True, dtype=int
  )
  X = pd.concat([df[["log_carat"]], dummies], axis=1)
  y_log = df["log_price"]
  y_raw = df["price"]

  # 가격 구간 기준 8:2 층화 추출 (교차검증 미사용)
  price_bins = pd.qcut(y_log, q=10, labels=False)
  X_train, X_test, y_tr_log, y_te_log, y_tr_raw, y_te_raw = train_test_split(
      X, y_log, y_raw, test_size=0.2, random_state=42, stratify=price_bins
  )

  model = LinearRegression()
  model.fit(X_train, y_tr_log)

  # 예측 및 Duan's Smearing 역변환 보정
  tr_pred_log = model.predict(X_train)
  te_pred_log = model.predict(X_test)
  smearing_factor = float(np.mean(np.exp(y_tr_log - tr_pred_log)))

  tr_pred_raw = np.exp(tr_pred_log) * smearing_factor
  te_pred_raw = np.exp(te_pred_log) * smearing_factor

  metrics = {
      "train_r2_log": r2_score(y_tr_log, tr_pred_log),
      "test_r2_log": r2_score(y_te_log, te_pred_log),
      "test_rmse_log": root_mean_squared_error(y_te_log, te_pred_log),
      "test_mae_log": mean_absolute_error(y_te_log, te_pred_log),
      "train_r2_raw": r2_score(y_tr_raw, tr_pred_raw),
      "test_r2_raw": r2_score(y_te_raw, te_pred_raw),
      "test_rmse_raw": root_mean_squared_error(y_te_raw, te_pred_raw),
      "test_mae_raw": mean_absolute_error(y_te_raw, te_pred_raw),
      "test_mape_raw": mean_absolute_percentage_error(y_te_raw, te_pred_raw)
      * 100,
      "smearing": smearing_factor,
      "n_train": len(X_train),
      "n_test": len(X_test),
  }

  coef_df = pd.DataFrame({
      "Feature": X.columns,
      "Coef (β)": model.coef_,
      "Multiplier (exp(β))": np.exp(model.coef_),
      "Change vs Ref (%)": (np.exp(model.coef_) - 1) * 100,
  })

  eval_df = pd.DataFrame({
      "Actual ($)": y_te_raw.values,
      "Predicted ($)": te_pred_raw,
      "Residual ($)": y_te_raw.values - te_pred_raw,
      "Actual_Log": y_te_log.values,
      "Pred_Log": te_pred_log,
      "Residual_Log": y_te_log.values - te_pred_log,
      "Abs_Pct_Err": np.abs(
          (te_pred_raw - y_te_raw.values) / y_te_raw.values
      )
      * 100,
  })

  return model, list(X.columns), smearing_factor, metrics, coef_df, eval_df


df = load_and_prepare_data()
model, feature_cols, smearing_factor, metrics, coef_df, eval_df = train_model(df)

# ---------------------------------------------------------
# 3. 헤더 및 핵심 지표 요약
# ---------------------------------------------------------
st.title("💎 다이아몬드 가격 분석 및 선형 회귀 예측 보고서")
st.markdown(
    "Kaggle `diamonds.csv` 데이터셋을 기반으로 데이터 정제, 교란효과(Confounding Effect) 검증, "
    "4Cs 핵심 변수 선정 및 **Log-Log 다중 선형 회귀 모델**을 구축·평가한 분석 리포트입니다."
)

col1, col2, col3, col4 = st.columns(4)
col1.metric("최종 분석 데이터", f"{len(df):,} 건", "원본 53,940건 중 168건 정제")
col2.metric("독립변수 구성", "4Cs (18 피처)", "log(carat) + 원-핫 인코딩")
col3.metric("Test R² (로그 스케일)", f"{metrics['test_r2_log']:.4f}", "8:2 층화 분할")
col4.metric(
    "Test MAE (달러 환산)",
    f"${metrics['test_mae_raw']:.2f}",
    f"MAPE {metrics['test_mape_raw']:.2f}%",
)

st.divider()

# ---------------------------------------------------------
# 4. 탭 구성
# ---------------------------------------------------------
tab1, tab2, tab3, tab4 = st.tabs([
    "1. 데이터 정제 및 요약",
    "2. 교란효과 분석 (Confounding)",
    "3. 평가 데이터 성능 및 잔차 진단",
    "4. 실시간 가격 예측 시뮬레이터",
])

# === TAB 1: 데이터 정제 및 요약 ===
with tab1:
  st.subheader("데이터 전처리 파이프라인 요약")
  prep_summary = pd.DataFrame({
      "단계": ["원본 데이터", "1단계: 중복 제거", "2단계: 치수 이상치 제거"],
      "처리 내용": [
          "Kaggle 원본 로드 (diamonds.csv)",
          "모든 컬럼 완전 일치 중복 행 삭제",
          "x, y, z 중 0 포함(19건) 및 극단 오타(y>20, z>10, 3건) 삭제",
      ],
      "제거 건수": ["-", "-146건", "-22건"],
      "잔여 행 수": ["53,940", "53,794", "53,772"],
  })
  st.table(prep_summary)

  st.subheader("주요 변수 기술통계 (정제 후 53,772건)")
  desc_df = (
      df[["carat", "depth", "table", "x", "y", "z", "price"]]
      .describe()
      .T[["count", "mean", "std", "min", "50%", "max"]]
  )
  desc_df.columns = [
      "건수",
      "평균(Mean)",
      "표준편차(Std)",
      "최솟값",
      "중앙값(50%)",
      "최댓값",
  ]
  st.dataframe(desc_df.round(2), use_container_width=True)

  c1, c2 = st.columns(2)
  with c1:
    fig_price = px.histogram(
        df,
        x="price",
        nbins=50,
        title="원본 가격(price) 분포 (우측 편향)",
        color_discrete_sequence=["#3B82F6"],
    )
    st.plotly_chart(fig_price, use_container_width=True)
  with c2:
    fig_log_price = px.histogram(
        df,
        x="log_price",
        nbins=50,
        title="로그 변환 가격(log_price) 분포 (정규형 개선)",
        color_discrete_sequence=["#10B981"],
    )
    st.plotly_chart(fig_log_price, use_container_width=True)

# === TAB 2: 교란효과 분석 ===
with tab2:
  st.subheader("범주형 등급과 가격 간의 역전 현상 및 교란효과(Carat) 검증")
  st.info(
      "**핵심 발견:** 전체 데이터 단순 평균으로는 등급이 낮을수록(`Fair`, `J`, `I1`) 가격이 높게 나타납니다. "
      "이는 대형 원석(`carat`이 큼)일수록 내포물과 색조가 포함될 확률이 높아 낮은 등급을 받는 **교란효과** 때문입니다."
  )

  target_cat = st.selectbox("확인할 등급 변수 선택", ["clarity", "color", "cut"])

  c1, c2 = st.columns(2)
  with c1:
    agg_all = (
        df.groupby(target_cat, observed=False)
        .agg(
            평균가격=("price", "mean"),
            평균캐럿=("carat", "mean"),
            건수=("price", "count"),
        )
        .reset_index()
    )
    fig_all = px.bar(
        agg_all,
        x=target_cat,
        y="평균가격",
        text=agg_all["평균캐럿"].apply(lambda x: f"{x:.2f}ct"),
        title=f"[전체 데이터] {target_cat}별 평균 가격 (등급 상승 시 가격 하락 역전)",
        color="평균캐럿",
        color_continuous_scale="Reds",
    )
    st.plotly_chart(fig_all, use_container_width=True)

  with c2:
    sub_1ct = df[(df["carat"] >= 0.99) & (df["carat"] <= 1.05)]
    agg_sub = (
        sub_1ct.groupby(target_cat, observed=False)
        .agg(평균가격=("price", "mean"), 건수=("price", "count"))
        .reset_index()
    )
    fig_sub = px.bar(
        agg_sub,
        x=target_cat,
        y="평균가격",
        text=agg_sub["평균가격"].apply(lambda x: f"${x:,.0f}"),
        title=f"[무게 통제: 0.99~1.05ct 고정] {target_cat}별 평균 가격 (정상 상승 복원)",
        color_discrete_sequence=["#10B981"],
    )
    st.plotly_chart(fig_sub, use_container_width=True)

# === TAB 3: 평가 데이터 성능 및 잔차 진단 ===
with tab3:
  st.subheader("평가 데이터(Test Set, n=10,755) 모델 성능 요약")
  m_col1, m_col2, m_col3, m_col4 = st.columns(4)
  m_col1.metric("Test R² (Log)", f"{metrics['test_r2_log']:.4f}", f"RMSE(log): {metrics['test_rmse_log']:.4f}")
  m_col2.metric("Test R² (Dollar)", f"{metrics['test_r2_raw']:.4f}")
  m_col3.metric("Test RMSE (Dollar)", f"${metrics['test_rmse_raw']:.2f}")
  m_col4.metric("Test MAE (Dollar)", f"${metrics['test_mae_raw']:.2f}", f"MAPE: {metrics['test_mape_raw']:.2f}%")

  st.markdown(
      f"- **회귀식:** $\\ln(\\text{{price}}) = {model.intercept_:.4f} + 1.8846 \\cdot \\ln(\\text{{carat}}) + \\sum \\beta_{{\\text{{4Cs}}}}$\n"
      f"- **역변환 보정계수 (Duan's Smearing Factor):** `{smearing_factor:.6f}`"
  )

  # 가격 구간별 오차 테이블
  eval_df["가격 구간"] = pd.cut(
      eval_df["Actual ($)"],
      bins=[0, 1000, 3000, 7000, 20000],
      labels=["$1,000 미만", "$1,000 ~ $3,000", "$3,000 ~ $7,000", "$7,000 초과"],
  )
  tier_summary = []
  for tier, grp in eval_df.groupby("가격 구간", observed=False):
    tier_summary.append({
        "실제 가격 구간": tier,
        "표본 수 (n)": len(grp),
        "RMSE ($)": root_mean_squared_error(grp["Actual ($)"], grp["Predicted ($)"]),
        "MAE ($)": mean_absolute_error(grp["Actual ($)"], grp["Predicted ($)"]),
        "MAPE (%)": grp["Abs_Pct_Err"].mean(),
        "평균 편향 (예측-실제, $)": (grp["Predicted ($)"] - grp["Actual ($)"]).mean(),
    })
  st.markdown("**가격 구간별 예측 오차 및 편향(Bias) 분석**")
  st.dataframe(
      pd.DataFrame(tier_summary).style.format({
          "RMSE ($)": "${:,.2f}",
          "MAE ($)": "${:,.2f}",
          "MAPE (%)": "{:.2f}%",
          "평균 편향 (예측-실제, $)": "${:+,.2f}",
      }),
      use_container_width=True,
  )

  # 2x2 진단 시각화 (샘플 2,500건 렌더링)
  sample_eval = eval_df.sample(n=min(2500, len(eval_df)), random_state=42)
  res_std = eval_df["Residual_Log"].std()

  v1, v2 = st.columns(2)
  with v1:
    fig_s1 = px.scatter(
        sample_eval,
        x="Actual ($)",
        y="Predicted ($)",
        opacity=0.35,
        title="1. 실제 가격 vs 예측 가격 ($ Scale)",
        color_discrete_sequence=["#2563EB"],
    )
    max_v = max(sample_eval["Actual ($)"].max(), sample_eval["Predicted ($)"].max())
    fig_s1.add_trace(
        go.Scatter(x=[0, max_v], y=[0, max_v], mode="lines", name="y = x", line=dict(color="red", dash="dash"))
    )
    st.plotly_chart(fig_s1, use_container_width=True)

    fig_s3 = px.scatter(
        sample_eval,
        x="Pred_Log",
        y="Residual_Log",
        opacity=0.35,
        title="3. 예측값 대비 로그 잔차 (Residuals vs Fitted)",
        labels={"Pred_Log": "Predicted ln(Price)", "Residual_Log": "Log Residual"},
        color_discrete_sequence=["#7C3AED"],
    )
    fig_s3.add_hline(y=0, line_dash="dash", line_color="red")
    fig_s3.add_hline(y=2 * res_std, line_dash="dot", line_color="gray")
    fig_s3.add_hline(y=-2 * res_std, line_dash="dot", line_color="gray")
    st.plotly_chart(fig_s3, use_container_width=True)

  with v2:
    fig_s2 = px.scatter(
        sample_eval,
        x="Actual_Log",
        y="Pred_Log",
        opacity=0.35,
        title="2. 실제 로그 가격 vs 예측 로그 가격 (Log Scale)",
        labels={"Actual_Log": "Actual ln(Price)", "Pred_Log": "Predicted ln(Price)"},
        color_discrete_sequence=["#059669"],
    )
    min_l, max_l = sample_eval["Actual_Log"].min(), sample_eval["Actual_Log"].max()
    fig_s2.add_trace(
        go.Scatter(x=[min_l, max_l], y=[min_l, max_l], mode="lines", name="y = x", line=dict(color="red", dash="dash"))
    )
    st.plotly_chart(fig_s2, use_container_width=True)

    fig_s4 = px.histogram(
        eval_df,
        x="Residual_Log",
        nbins=50,
        title="4. 로그 잔차 분포 (정규성 및 대칭성 확인)",
        labels={"Residual_Log": "Log Residual"},
        color_discrete_sequence=["#D97706"],
    )
    fig_s4.add_vline(x=0, line_dash="dash", line_color="red")
    st.plotly_chart(fig_s4, use_container_width=True)

  with st.expander("학습된 전체 회귀계수(β) 및 등급별 가격 배수 상세 보기"):
    st.dataframe(
        coef_df.style.format({
            "Coef (β)": "{:+.4f}",
            "Multiplier (exp(β))": "{:.3f}x",
            "Change vs Ref (%)": "{:+.2f}%",
        }),
        use_container_width=True,
    )

# === TAB 4: 실시간 예측 시뮬레이터 ===
with tab4:
  st.subheader("다이아몬드 4Cs 스펙 기반 가격 예측 시뮬레이터")
  st.write("학습된 Log-Log 선형 회귀 모델을 사용해 입력한 스펙의 예상 시장 가격을 계산합니다.")

  in_c1, in_c2, in_c3, in_c4 = st.columns(4)
  with in_c1:
    in_carat = st.number_input("무게 (Carat)", min_value=0.20, max_value=5.00, value=1.00, step=0.05)
  with in_c2:
    in_cut = st.selectbox("커팅 등급 (Cut)", ["Fair", "Good", "Very Good", "Premium", "Ideal"], index=4)
  with in_c3:
    in_color = st.selectbox("색상 등급 (Color)", ["J", "I", "H", "G", "F", "E", "D"], index=3)
  with in_c4:
    in_clarity = st.selectbox(
        "투명도 등급 (Clarity)", ["I1", "SI2", "SI1", "VS2", "VS1", "VVS2", "VVS1", "IF"], index=3
    )

  input_dict = {col: 0 for col in feature_cols}
  input_dict["log_carat"] = np.log(in_carat)
  if f"cut_{in_cut}" in input_dict:
    input_dict[f"cut_{in_cut}"] = 1
  if f"color_{in_color}" in input_dict:
    input_dict[f"color_{in_color}"] = 1
  if f"clarity_{in_clarity}" in input_dict:
    input_dict[f"clarity_{in_clarity}"] = 1

  input_X = pd.DataFrame([input_dict])[feature_cols]
  pred_log_val = model.predict(input_X)[0]
  pred_dollar = np.exp(pred_log_val) * smearing_factor

  similar_df = df[
      (df["carat"].between(in_carat - 0.03, in_carat + 0.03))
      & (df["cut"] == in_cut)
      & (df["color"] == in_color)
      & (df["clarity"] == in_clarity)
  ]

  res_c1, res_c2, res_c3 = st.columns(3)
  res_c1.metric("모델 예측 가격", f"${pred_dollar:,.2f}")
  res_c2.metric("캐럿당 단가 (Price/Carat)", f"${pred_dollar / in_carat:,.2f}")
  if len(similar_df) > 0:
    res_c3.metric(
        f"실제 데이터 유사 스펙 평균 (n={len(similar_df)})",
        f"${similar_df['price'].mean():,.2f}",
        f"범위: ${similar_df['price'].min():,} ~ ${similar_df['price'].max():,}",
    )
  else:
    res_c3.metric("실제 데이터 동일 스펙 표본", "0건", "직접 일치 표본 없음")
